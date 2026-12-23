"""The wiring in office_server.py: pages, /api/info, settings that never return keys, first-start redirect.

    uv run python -m unittest discover -s tests

No network, no AI calls. Data and settings go to a temporary folder.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="essay-server-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("ESSAY_ENV_FILE", str(Path(_TMP) / ".env"))

from fastapi.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

import api_settings  # noqa: E402
import documents  # noqa: E402
import llm  # noqa: E402
import office_server  # noqa: E402
import rubric  # noqa: E402
import settings_store  # noqa: E402

FAKE = "sk-fake-0123456789abcdefXYZ"


class ServerTest(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp(prefix="essay-server-test-"))
        for p in (mock.patch.object(settings_store, "ENV_PATH", d / ".env"),
                  mock.patch.object(rubric, "KEY_FILE", d / "marking_key.json"),
                  mock.patch.dict(os.environ, {"ESSAY_DEMO": "1", "AI_PROVIDER": "openai"})):
            p.start()
            self.addCleanup(p.stop)
        # no lifespan (no "with"): the tests never open a database or the data folder
        self.c = TestClient(office_server.app, base_url="http://localhost")

    def test_pages(self):
        for path in ("/", "/settings", "/key", "/office", "/view/all"):
            r = self.c.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertIn("text/html", r.headers["content-type"])

    def test_info_follows_the_active_key(self):
        key = rubric.load_key()
        key["dimensions"][0]["label"] = "Inhalt & Aufgabe"
        self.assertEqual(self.c.put("/api/key", json={"key": key}).status_code, 200)
        d = self.c.get("/api/info").json()["dimensions"]
        self.assertEqual([x["id"] for x in d], ["content", "communicative", "organisation", "language"])
        self.assertEqual((d[0]["label"], d[0]["max"]), ("Inhalt & Aufgabe", 5))

    def test_saved_key_is_never_returned(self):
        r = self.c.post("/api/settings", json={"provider": "openai", "tier": "best", "api_key": FAKE})
        self.assertEqual(r.status_code, 200)
        self.assertIn(FAKE, settings_store.ENV_PATH.read_text())
        self.assertNotIn(FAKE, r.text)
        for path in ("/api/settings", "/api/info", "/settings"):
            self.assertNotIn(FAKE, self.c.get(path).text, path)

    def test_other_sites_cannot_change_or_stop_anything(self):
        h = {"origin": "https://evil.example"}
        self.assertEqual(self.c.post("/api/settings", json={"provider": "openai"}, headers=h).status_code, 403)
        self.assertEqual(self.c.put("/api/key", json={}, headers=h).status_code, 403)
        self.assertEqual(self.c.post("/api/quit", headers=h).status_code, 403)

    def test_sandboxed_frames_and_other_hosts_are_refused(self):
        for path in ("/api/settings", "/api/key/reset", "/api/quit", "/api/submit", "/api/extract", "/api/runs/x/resume"):
            for origin in ("null", "https://evil.example"):
                self.assertEqual(self.c.post(path, headers={"origin": origin}).status_code, 403, (path, origin))
        for path in ("/", "/api/runs", "/api/settings", "/files/progress.xlsx"):
            self.assertEqual(self.c.get(path, headers={"host": "evil.example"}).status_code, 403, path)
        self.assertEqual(self.c.get("/office").headers["x-frame-options"], "SAMEORIGIN")

    def test_websocket_checks_who_connects(self):
        for h in ({"origin": "https://evil.example"}, {"origin": "null"}, {"host": "evil.example"}):
            with self.assertRaises(WebSocketDisconnect, msg=str(h)):
                with self.c.websocket_connect("ws://localhost/ws/office", headers=h):
                    pass
        with self.c.websocket_connect("ws://localhost/ws/office", headers={"origin": "http://localhost:8000"}) as ws:
            self.assertEqual(ws.receive_json()["type"], "snapshot")

    def test_info_language_is_the_feedback_language(self):
        key = rubric.load_key()
        key["language"] = "Deutsch"
        self.c.put("/api/key", json={"key": key})
        info = self.c.get("/api/info").json()
        self.assertEqual((info["language"], info["essay_language"]), (llm.DEFAULT_LANGUAGE, "Deutsch"))

    def test_text_files_keep_their_accents(self):
        text = "Schöne Grüße für die Prüfung"
        for enc in ("utf-8", "utf-8-sig", "cp1252", "utf-16"):
            self.assertEqual(office_server.extract_text("a.txt", text.encode(enc)), text, enc)

    def test_damaged_word_file_is_explained(self):
        r = self.c.post("/api/extract", files={"file": ("a.docx", b"not a zip")})
        self.assertEqual(r.status_code, 400)
        self.assertIn("cannot be read", r.json()["detail"])

    def test_only_word_and_text_uploads(self):
        r = self.c.post("/api/submit", data={"topic": "t", "student_id": "S", "essay": "word " * 60},
                        files={"file": ("evil.html", b"<script>1</script>")})
        self.assertEqual(r.status_code, 400)

    def test_translations_have_the_same_keys(self):
        d = {c: json.loads((office_server.HERE / f"static/i18n/{c}.json").read_text(encoding="utf-8"))
             for c in ("en", "de", "fr", "it")}
        for c in ("de", "fr", "it"):
            self.assertEqual(set(d["en"]), set(d[c]), c)
        for text in (api_settings.WRONG_HOST, api_settings.WRONG_ORIGIN, office_server.WRONG_FILE):
            self.assertIn(text, d["en"].values())  # the pages translate a server message by its English text

    def test_first_start_opens_settings_once(self):
        with mock.patch.object(office_server, "needs_setup", return_value=True):
            r = self.c.get("/", follow_redirects=False)
            self.assertEqual((r.status_code, r.headers["location"]), (303, "/settings?first=1"))
            self.assertEqual(self.c.get("/", follow_redirects=False).status_code, 200)  # the cookie remembers

    def test_provider_errors_are_plain(self):
        class AuthenticationError(Exception):
            status_code = 401
        text = office_server.plain_error(AuthenticationError(FAKE))
        self.assertIn("key was not accepted", text)
        self.assertNotIn(FAKE, text)
        self.assertEqual(office_server.plain_error(RuntimeError("no answer")), "no answer")

    def test_report_matches_reasons_to_similar_labels(self):
        key = rubric.load_key()
        labels = ["Sprache Form", "Sprache Inhalt", "Aufbau", "Wirkung"]
        for d, label in zip(key["dimensions"], labels):
            d["label"] = label
        review = {"per_dimension": [{"dimension": x, "why": f"why {x}"} for x in labels]}
        with mock.patch.object(documents, "DATA", Path(_TMP) / "report"):
            page = documents.build_visual_report("r1", "S-1", "t", {d: 3 for d in rubric.DIMENSIONS}, {}, review,
                                                 key=key).read_text(encoding="utf-8")
        for x in labels:
            self.assertEqual(page.count(f"why {x}"), 1, x)


if __name__ == "__main__":
    unittest.main()

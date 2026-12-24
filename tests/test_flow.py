"""Whole essays in demo mode: submit, decide, files. No network, no AI calls; everything goes to a temporary folder.

    uv run python -m unittest tests.test_flow -v
"""
import asyncio
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="essay-flow-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("ESSAY_ENV_FILE", str(Path(_TMP) / ".env"))

from docx import Document  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

import documents  # noqa: E402
import graph  # noqa: E402
import llm  # noqa: E402
import office_server as srv  # noqa: E402
import rubric  # noqa: E402

ESSAY = ("Pets are good for people.\x0cHowever, some owners goed away and left them alone. " * 12).strip()
BANDS = {d: 2 for d in rubric.DIMENSIONS}


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp(prefix="essay-flow-test-"))
        for p in (mock.patch.object(documents, "DATA", self.data), mock.patch.object(srv, "DATA", self.data),
                  mock.patch.object(srv, "RUNS_FILE", self.data / "runs.json"),
                  mock.patch.object(rubric, "KEY_FILE", self.data / "marking_key.json"),
                  mock.patch.object(llm, "asyncio", SimpleNamespace(sleep=mock.AsyncMock())),  # no pauses for the office
                  mock.patch.dict(os.environ, {"ESSAY_DEMO": "1", "UI_LANGUAGE": ""})):
            p.start()
            self.addCleanup(p.stop)
        srv.runs.clear()
        srv.agents["human_review"].update(state="idle", run_id=None, payload=None)
        c = TestClient(srv.app, base_url="http://localhost")
        self.c = c.__enter__()
        self.addCleanup(c.__exit__, None, None, None)

    def wait(self, run_id, status):
        for _ in range(400):
            r = srv.runs[run_id]
            if r["status"] == status:
                time.sleep(0.05)  # let drive() finish
                return r
            if r["status"] == "error":
                self.fail(r["error"])
            time.sleep(0.05)
        self.fail(f"{run_id} is {srv.runs[run_id]['status']}, not {status}")

    def submit(self, sid="S-1", language="English"):
        r = self.c.post("/api/submit", data={"topic": "Are pets good?", "student_id": sid, "essay": ESSAY, "language": language})
        self.assertEqual(r.status_code, 200, r.text)
        self.wait(r.json()["run_id"], "waiting")
        return r.json()["run_id"]

    def decide(self, run_id, **value):
        return self.c.post(f"/api/runs/{run_id}/resume", json=value)

    def report(self, run_id):
        return (self.data / "runs" / run_id / "visualization report.html").read_text(encoding="utf-8")

    def test_changed_scores_reach_every_file(self):
        rid = self.submit("=S-1", "Deutsch")
        self.assertIn('lang="de"', self.report(rid))
        self.assertIn("vorgeschlagene Note", self.report(rid))
        self.assertNotIn("googleapis", self.report(rid))
        notes = Document(self.data / "runs" / rid / "essay notes.docx")
        self.assertIn("Anfangsstufe (0-5)", [c.text for c in notes.tables[0].rows[0].cells])
        for bad in ({}, {**BANDS, "content": 3.5}, {**BANDS, "content": ""}, {**BANDS, "content": 6}, {**BANDS, "content": True},
                    {"content": 2}):
            self.assertEqual(self.decide(rid, action="override", scores=bad).status_code, 400, bad)
        self.assertEqual(self.decide(rid, action="override", scores=BANDS, comment="=ok").status_code, 200)
        r = self.wait(rid, "done")
        self.assertEqual((r["decision"]["final_total"], r["decision"]["final_grade"]), (8, 3.0))
        page = self.report(rid)
        for text in ("bestätigte Note, von der Lehrperson geändert", "8 von 20 Punkten", ">3.0<", "=ok"):
            self.assertIn(text, page)
        self.assertNotIn("vorgeschlagene Note", page)
        ws = load_workbook(self.data / "progress.xlsx")["Grades"]
        row = {h.value: c for h, c in zip(ws[1], ws[2])}
        self.assertEqual((row["Teacher comment"].value, row["Teacher comment"].data_type), ("=ok", "s"))
        self.assertEqual(row["Student ID"].data_type, "s")
        checks = {c["id"]: c for c in self.c.get(f"/api/runs/{rid}/detail").json()["checks"]}
        self.assertTrue(checks["actions"]["ok"], checks["actions"])
        # downloads: the report opens, everything else is a download, private files are not served
        self.assertNotIn("content-disposition", self.c.get(r["files"]["visual report"]).headers)
        self.assertIn("attachment", self.c.get(r["files"]["package"]).headers["content-disposition"])
        for p in ("runs.json", "RUNS.JSON", "checkpoints.sqlite", "checkpoints.sqlite-wal", "%00", "runs", "marking_key.json"):
            self.assertEqual(self.c.get(f"/files/{p}").status_code, 404, p)

    def test_office_shows_the_next_waiting_essay(self):
        a, b, c = self.submit("S-1"), self.submit("S-2"), self.submit("S-3")
        h = srv.agents["human_review"]
        self.assertEqual((h["state"], h["run_id"]), ("waiting", a))
        self.decide(a, action="approve")
        self.wait(a, "done")
        self.assertEqual((h["state"], h["run_id"], h["payload"]["student_id"]), ("waiting", b, "S-2"))
        self.assertEqual(self.decide(b, action="reject", feedback="Content is too low").status_code, 200)
        self.wait(b, "waiting")
        self.assertEqual(srv.runs[b]["round"], 2)
        self.assertEqual(h["state"], "waiting")
        self.assertIn(h["run_id"], (b, c))

    def test_office_gets_the_bands_and_the_changes(self):
        sent = []

        async def record(msg):
            sent.append(msg)

        with mock.patch.object(srv, "broadcast", record):
            rid = self.submit()
            said = {m["agent"]: m["score"] for m in sent if m["type"] == "say" and m["score"] is not None}
            self.assertEqual(set(said), set(rubric.DIMENSIONS))
            self.assertEqual(srv.tables[rid], said)
            found = [m["payload"]["found"] for m in sent if m["type"] == "agent" and "found" in (m["payload"] or {})]
            self.assertEqual(len(found), 4)
            with self.c.websocket_connect("ws://localhost/ws/office", headers={"origin": "http://localhost"}) as ws:
                self.assertEqual(ws.receive_json()["tables"][rid], said)
            self.decide(rid, action="override", scores=BANDS)
            r = self.wait(rid, "done")
        self.assertEqual(set(r["proposed"]), set(rubric.DIMENSIONS))
        self.assertEqual(r["decision"]["final"], BANDS)
        self.assertEqual(self.c.delete(f"/api/runs/{rid}").status_code, 200)
        self.assertNotIn(rid, srv.tables)

    def test_a_running_marking_can_be_stopped_and_deleted(self):
        started, real = [], llm.ask

        async def ask(agent, task, *a, **k):
            if task.startswith("debate"):
                started.append(agent)
                await asyncio.Event().wait()  # an answer that never comes
            return await real(agent, task, *a, **k)

        def send(sid):
            started.clear()
            rid = self.c.post("/api/submit", data={"topic": "Pets?", "student_id": sid, "essay": ESSAY}).json()["run_id"]
            for _ in range(200):
                if started:
                    break
                time.sleep(0.05)
            self.assertTrue(started)
            return rid

        with mock.patch.object(graph.llm, "ask", ask):
            rid = send("S-1")
            self.assertEqual(self.c.delete(f"/api/runs/{rid}").status_code, 200)
            self.assertNotIn(rid, srv.runs)
            self.assertFalse((self.data / "runs" / rid).exists())
            for d in (srv.tasks, srv.tables, srv.open_nodes, srv.borrowed, srv.last_done):
                self.assertNotIn(rid, d)
            self.assertNotIn(rid, [a["run_id"] for a in srv.agents.values()])
            rid = send("S-2")  # Excel is open: the essay stays, stopped, and can be continued
            with mock.patch.object(srv.docs, "change_progress_rows", side_effect=documents.ProgressFileLocked("Close it in Excel")):
                self.assertEqual(self.c.delete(f"/api/runs/{rid}").status_code, 409)
            self.assertEqual(srv.runs[rid]["status"], "error")
        self.assertEqual(self.c.post(f"/api/runs/{rid}/retry").status_code, 200)
        self.wait(rid, "waiting")

    def test_locked_workbook_can_be_tried_again(self):
        rid = self.submit()
        with mock.patch.object(documents, "_update_progress_workbook", side_effect=PermissionError(13, "x")):
            self.decide(rid, action="approve")
            for _ in range(200):
                if srv.runs[rid]["status"] == "error":
                    break
                time.sleep(0.05)
        self.assertIn("Close it in Excel", srv.runs[rid]["error"])
        self.assertEqual(self.c.post(f"/api/runs/{rid}/retry").status_code, 200)
        self.assertEqual(self.wait(rid, "done")["decision"]["action"], "approve")
        self.assertIn("package", srv.runs[rid]["files"])
        self.assertEqual(self.c.post(f"/api/runs/{rid}/retry").status_code, 409)

    def test_error_at_the_table_frees_everybody_and_hides_the_key(self):
        class AuthenticationError(Exception):
            status_code = 401

        real = llm.ask

        async def ask(agent, task, *a, **k):
            if task.startswith("debate"):
                raise AuthenticationError("Incorrect API key provided: sk-FRAGMENT")
            return await real(agent, task, *a, **k)

        with mock.patch.object(graph.llm, "ask", ask):
            rid = self.c.post("/api/submit", data={"topic": "Pets?", "student_id": "S-9", "essay": ESSAY}).json()["run_id"]
            for _ in range(200):
                if srv.runs[rid]["status"] == "error":
                    break
                time.sleep(0.05)
            time.sleep(0.1)
        self.assertEqual({srv.agents[d]["state"] for d in rubric.DIMENSIONS}, {"idle"})
        for f in (self.data / "runs" / rid / "trace.jsonl", self.data / "runs.json"):
            self.assertNotIn("FRAGMENT", f.read_text(encoding="utf-8"))
        self.assertEqual(self.c.post(f"/api/runs/{rid}/retry").status_code, 200)
        self.wait(rid, "waiting")

    def test_moved_data_folder(self):
        values = {"notes_path": "/old/computer/data/runs/r1/essay notes.docx", "viz_path": "C:\\old\\runs\\r1\\visualization report.html",
                  "package_path": "/old/computer/data/packages/gone.zip"}
        d = self.data / "runs" / "r1"
        d.mkdir(parents=True)
        for n in ("essay notes.docx", "visualization report.html"):
            (d / n).write_text("x")
        self.assertEqual(srv.files_for("r1", values), {"essay notes": "/files/runs/r1/essay notes.docx",
                                                       "visual report": "/files/runs/r1/visualization report.html"})


if __name__ == "__main__":
    unittest.main()

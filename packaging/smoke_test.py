"""Smoke test for a built app (or the source launcher), in demo mode only: no AI is called.

    python packaging/smoke_test.py macOS      # tests dist/Agent Essay Grader.app
    python packaging/smoke_test.py Windows    # tests dist/Agent Essay Grader/Agent Essay Grader.exe
    python packaging/smoke_test.py source     # tests packaging/launcher.py with the current Python

It starts the app with a throw-away data folder and settings file, checks the pages answer,
grades the sample essay up to the teacher's approval step, approves it, checks the files
landed in the throw-away data folder (not inside the app), then stops the app.
Only the Python standard library is used.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = int(os.environ.get("SMOKE_PORT", "8765"))
BASE = f"http://127.0.0.1:{PORT}"


def command(kind: str) -> list[str]:
    if kind == "macOS":
        return [str(ROOT / "dist" / "Agent Essay Grader.app" / "Contents" / "MacOS" / "Agent Essay Grader")]
    if kind == "Windows":
        return [str(ROOT / "dist" / "Agent Essay Grader" / "Agent Essay Grader.exe")]
    return [sys.executable, str(ROOT / "packaging" / "launcher.py")]


def get(path: str, timeout: float = 5.0) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception:
        return 0, b""


def post(path: str, body: bytes, content_type: str) -> tuple[int, bytes]:
    req = urllib.request.Request(BASE + path, data=body, method="POST", headers={"Content-Type": content_type})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def multipart(fields: dict[str, str], files: dict[str, Path]) -> tuple[bytes, str]:
    b = uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        out.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for k, p in files.items():
        out.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{p.name}"\r\n'
                   f"Content-Type: application/octet-stream\r\n\r\n".encode() + p.read_bytes() + b"\r\n")
    out.append(f"--{b}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={b}"


def fail(msg: str, proc: subprocess.Popen | None = None) -> None:
    print("SMOKE TEST FAILED:", msg)
    if proc is not None:
        proc.terminate()
        try:
            out, _ = proc.communicate(timeout=10)
            print(out.decode(errors="replace")[-4000:])
        except Exception:
            proc.kill()
    sys.exit(1)


def main() -> None:
    kind = sys.argv[1] if len(sys.argv) > 1 else "source"
    tmp = Path(tempfile.mkdtemp(prefix="essay-smoke-"))
    data, envf = tmp / "My essays", tmp / "settings" / ".env"
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY")}
    env.update(ESSAY_DEMO="1", NO_BROWSER="1", PORT=str(PORT), ESSAY_DATA_DIR=str(data), ESSAY_ENV_FILE=str(envf),
               PYTHONUNBUFFERED="1")
    cmd = command(kind)
    print("Starting:", " ".join(cmd))
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=str(tmp))
    try:
        for _ in range(240):
            status, body = get("/api/info", 1.0)
            if status == 200:
                break
            if proc.poll() is not None:
                fail("the app stopped before it answered", proc)
            time.sleep(0.5)
        else:
            fail("the app did not answer within 2 minutes", proc)
        info = json.loads(body)
        if not info.get("demo"):
            fail("the app is not in demo mode", proc)
        for page in ("/", "/office", "/settings", "/key", "/static/i18n/i18n.js", "/static/i18n/de.json", "/api/settings"):
            if get(page)[0] != 200:
                fail(f"page {page} did not load", proc)
        status, body = get("/api/key/templates")
        if status != 200 or len(json.loads(body).get("templates", [])) != 4:
            fail("the four ready marking keys are missing", proc)

        topic_status, topic = post("/api/extract", *multipart({}, {"file": ROOT / "samples" / "topic.docx"}))
        if topic_status != 200:
            fail("could not read samples/topic.docx", proc)
        body, ctype = multipart({"topic": json.loads(topic)["text"], "student_id": "S-0001", "language": "English"},
                                {"file": ROOT / "samples" / "sample_essay.docx"})
        s, r = post("/api/submit", body, ctype)
        if s != 200:
            fail(f"submit answered {s}: {r[:300]!r}", proc)
        run_id = json.loads(r)["run_id"]

        def wait_for(states: set[str]) -> dict:
            for _ in range(240):
                runs = {x["run_id"]: x for x in json.loads(get("/api/runs")[1] or b"[]")}
                st = runs.get(run_id, {}).get("status")
                if st in states:
                    return runs[run_id]
                if st == "error":
                    fail(f"the run failed: {runs[run_id].get('error')}", proc)
                time.sleep(0.5)
            fail(f"the run did not reach {states}", proc)
            return {}

        wait_for({"waiting"})
        s, _ = post(f"/api/runs/{run_id}/resume", json.dumps({"action": "approve"}).encode(), "application/json")
        if s != 200:
            fail(f"approve answered {s}", proc)
        wait_for({"done"})

        written = [p for p in data.rglob("*") if p.is_file()]
        if not (data / "runs" / run_id).is_dir() or not any(p.suffix == ".xlsx" for p in written):
            fail(f"expected the run folder and progress.xlsx in {data}, found {len(written)} files", proc)
        print(f"OK: graded the sample essay in demo mode; {len(written)} files written to the data folder.")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    main()

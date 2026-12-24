"""Essay grading server + live 'agent office'.

    uv run office_server.py         (or: uvicorn office_server:app --port 8000)
    http://localhost:8000          teacher page (upload, approve, downloads)
    http://localhost:8000/office   the examiners at work, as a board game (WebSocket /ws/office)
    http://localhost:8000/view/<id> one run: report, notes, conversation, progress, audit map + log
    http://localhost:8000/settings AI provider, model and key
    http://localhost:8000/key      the marking key (parts, bands, weights, rounding)
"""
from __future__ import annotations

import asyncio
import os
import io
import json
import mimetypes
import re
import shutil
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

import api_settings
import exams
import graph as grading
import llm
import providers
import rubric
import documents as docs
from api_key import router as key_router
from documents import DATA
from graph import AGENTS, build_graph
from rubric import COLOURS, DIMENSIONS, length_problem, word_count, word_range

HERE = Path(__file__).parent
mimetypes.add_type("text/javascript", ".js")  # some Windows computers say text/plain, and browsers then refuse the script
IDLE_AFTER = 5.0  # seconds without an event -> idle
RUNS_FILE = DATA / "runs.json"

DISPLAY = {"intake": "Intake", "content": "Content", "communicative": "Communicative", "organisation": "Organisation",
           "language": "Language", "roundtable": "Round table", "essay_notes": "Essay notes", "master_teacher": "Master Teacher",
           "visualization": "Visualization", "human_review": "You (teacher)", "excel_writer": "Excel", "packager": "Package"}
DEFAULT_TASK = {"intake": "checking submission", "roundtable": "chairing the discussion", "essay_notes": "writing essay notes",
                "master_teacher": "proposing a grade", "visualization": "drawing the chart", "human_review": "waiting for teacher",
                "excel_writer": "updating progress.xlsx", "packager": "building the package"}



def short_label(label: str, limit: int = 14) -> str:
    """Short part name for the office name tags and dialog ('Communicative Achievement' -> 'Communicative')."""
    label = (label or "").strip()
    return label if len(label) <= limit else (label.split()[0] if label.split() else label)[:limit]


def display_name(agent: str) -> str:
    """Name shown in the office. The four examiners are named after the parts of the active marking key."""
    if agent in DIMENSIONS:
        try:
            return short_label(rubric.labels()[agent]) or DISPLAY[agent]
        except Exception:  # a broken key file must never break the office
            return DISPLAY[agent]
    return DISPLAY[agent]


graph = None
runs: dict[str, dict] = {}
agents: dict[str, dict] = {a: {"agent": a, "name": DISPLAY[a], "state": "idle", "task": "", "ts": time.time(), "run_id": None}
                           for a in AGENTS}
log: deque = deque(maxlen=50)
clients: set[WebSocket] = set()
open_nodes: dict[str, set] = {}      # run_id -> nodes currently running
borrowed: dict[str, set] = {}        # run_id -> agents made busy by another node (round table)
last_done: dict[str, str] = {}       # run_id -> last node that finished (handoff source)
tasks: dict[str, asyncio.Task] = {}  # run_id -> its marking, so that the teacher can stop it
tables: dict[str, dict] = {}         # run_id -> {part: band} as last said at the table, for an office opened in the middle


# ---------------- broadcasting ----------------
async def broadcast(msg: dict) -> None:
    dead = []
    for ws in list(clients):
        try:
            await ws.send_json(msg)
        except Exception:
            dead.append(ws)
    for ws in dead:
        clients.discard(ws)


async def set_agent(agent: str, state: str, task: str = "", run_id: str | None = None, payload=None,
                    where: str = "desk") -> None:
    if agent not in agents:
        return
    a = agents[agent]
    a.update(state=state, task=task, ts=time.time(), run_id=run_id or a["run_id"], payload=payload, where=where)
    if agent in DIMENSIONS:
        a["name"] = display_name(agent)
    student = runs.get(a["run_id"] or "", {}).get("student_id", "")
    line = f"{time.strftime('%H:%M:%S')} {a['name']:<14} {state:<8} {task}" + (f"  [{student}]" if student else "")
    log.append(line)
    await broadcast({"type": "agent", **{k: a[k] for k in ("agent", "name", "state", "task", "ts", "run_id", "where")},
                     "payload": payload, "line": line})


async def show_waiting() -> bool:
    """The office has room for one essay that waits for the teacher: keep the one on show while it still waits,
    otherwise show the oldest. True when an essay is waiting."""
    h = agents["human_review"]
    if h["state"] == "waiting" and runs.get(h["run_id"] or "", {}).get("status") == "waiting":
        return True
    r = next((r for r in runs.values() if r.get("status") == "waiting" and r.get("pending")), None)
    if r:
        await set_agent("human_review", "waiting", f"approve grade for {r['student_id']}", r["run_id"], r["pending"])
    return r is not None


async def handoff(src: str, dst: str, run_id: str) -> None:
    if src in agents and dst in agents and src != dst:
        line = f"{time.strftime('%H:%M:%S')} handoff {agents[src]['name']} → {agents[dst]['name']}"
        log.append(line)
        await broadcast({"type": "handoff", "from": src, "to": dst, "run_id": run_id, "ts": time.time(), "line": line})


async def say(run_id: str, agent: str, text: str, to: str | None, phase: str, score: int | None = None) -> None:
    """A spoken line at the round table, shown live in the office. score = the band the examiner now gives."""
    if agent not in agents:
        return
    if score is not None:
        tables.setdefault(run_id, {})[agent] = score
    a = agents[agent]
    a.update(state="working", task=f"{phase or 'speaking'} at the round table", ts=time.time(), run_id=run_id, where="table")
    line = f"{time.strftime('%H:%M:%S')} {a['name']:<14} says    {text[:90]}" + ("…" if len(text) > 90 else "")
    log.append(line)
    await broadcast({"type": "say", "agent": agent, "to": to, "text": text, "phase": phase, "score": score,
                     "run_id": run_id, "ts": time.time(), "line": line})


def save_runs() -> None:
    exams.write_json(RUNS_FILE, runs)


grading.exam_of = lambda run_id: exams.excel_fields(exams.get(runs.get(run_id, {}).get("exam_id")))


def trace(run_id: str, kind: str, agent: str | None = None, **data) -> None:
    """Append one line to data/runs/<id>/trace.jsonl: everything the agents did and produced, in order."""
    r = runs.get(run_id, {})
    entry = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind, "agent": agent,
             "round": r.get("round", 1), "approved": r.get("approved", False), **data}
    d = DATA / "runs" / run_id
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "trace.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, default=str, ensure_ascii=False) + "\n")


def read_trace(run_id: str) -> list[dict]:
    p = DATA / "runs" / run_id / "trace.jsonl"
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


async def run_update(run_id: str, **kw) -> None:
    runs[run_id].update(kw)
    save_runs()
    await broadcast({"type": "run", "run": runs[run_id]})


# ---------------- event mapping: astream_events v2 -> {agent, state, task, ts} ----------------
async def on_event(ev: dict, run_id: str) -> None:
    kind, name, meta = ev["event"], ev.get("name"), ev.get("metadata", {})
    is_node = name in agents and meta.get("langgraph_node") == name
    if kind == "on_chain_start" and is_node:
        open_nodes.setdefault(run_id, set()).add(name)
        if run_id in last_done:
            await handoff(last_done[run_id], name, run_id)
        trace(run_id, "start", name)
        await set_agent(name, "working", DEFAULT_TASK.get(name, "working"), run_id,
                        where="table" if name == "roundtable" else "desk")
    elif kind == "on_custom_event" and name == "agent_task":
        agent = ev["data"].get("agent")
        node = meta.get("langgraph_node")
        if agent != node:
            borrowed.setdefault(run_id, set()).add(agent)
        trace(run_id, "task", agent, task=ev["data"].get("task", ""), node=node)
        await set_agent(agent, "working", ev["data"].get("task", ""), run_id,
                        where="table" if node == "roundtable" else "desk")
    elif kind == "on_custom_event" and name == "agent_said":
        d = ev["data"]
        if d.get("agent") != meta.get("langgraph_node"):
            borrowed.setdefault(run_id, set()).add(d.get("agent"))
        trace(run_id, "said", d.get("agent"), text=d.get("text"), to=d.get("to"), phase=d.get("phase"))
        await say(run_id, d.get("agent"), d.get("text", ""), d.get("to"), d.get("phase", ""), d.get("score"))
    elif kind == "on_custom_event" and name == "agent_action":
        d = ev["data"]
        trace(run_id, "action", d.get("agent"), action=d.get("action"), path=d.get("path"), node=meta.get("langgraph_node"))
    elif kind == "on_chain_end" and is_node:
        open_nodes.get(run_id, set()).discard(name)
        last_done[run_id] = name
        out = ev.get("data", {}).get("output")
        if isinstance(out, dict):
            trace(run_id, "output", name, output=out)
            if "round" in out and out["round"] != runs[run_id].get("round"):
                await run_update(run_id, round=out["round"])
        for b in borrowed.pop(run_id, set()) if name == "roundtable" else ():
            await set_agent(b, "done", "debate finished", run_id)
        found = len(out["assessments"][name]["errors"]) if name in DIMENSIONS and isinstance(out, dict) else None
        await set_agent(name, "done", "finished", run_id, None if found is None else {"found": found})


def plain_error(e: Exception) -> str:
    """Error text for the teacher: AI provider errors in plain English, everything else as it is."""
    provider_error = getattr(e, "status_code", None) is not None or type(e).__name__ in ("APIConnectionError", "APITimeoutError")
    return providers.explain_error(e) if provider_error else str(e)


def start(run_id: str, inp) -> None:
    t = tasks[run_id] = asyncio.create_task(drive(run_id, inp))
    t.add_done_callback(lambda t: tasks.pop(run_id) if tasks.get(run_id) is t else None)


async def stop(run_id: str) -> None:
    """Stop the marking of an essay that is about to be deleted. After an approval its files and its Excel row
    are being written: that takes seconds and is never interrupted."""
    r, t = runs.get(run_id), tasks.get(run_id)
    if not r or r.get("status") not in BUSY or r.get("approved") or not t:
        return
    t.cancel()
    await asyncio.wait([t])
    for d in (open_nodes, borrowed, last_done):
        d.pop(run_id, None)
    if r.get("status") in BUSY:  # if the deleting fails, the essay can be continued or deleted again
        r.update(status="error", error="The marking was stopped")


async def drive(run_id: str, inp) -> None:
    cfg = {"configurable": {"thread_id": run_id}}
    await run_update(run_id, status="running", pending=None)
    try:
        async for ev in graph.astream_events(inp, cfg, version="v2"):
            await on_event(ev, run_id)
        open_nodes.pop(run_id, None)
        st = await graph.aget_state(cfg)
        interrupts = [i.value for t in st.tasks for i in t.interrupts]
        if interrupts:
            payload = interrupts[0]
            trace(run_id, "waiting", "human_review", payload=payload)
            await run_update(run_id, status="waiting", pending=payload, files=files_for(run_id, st.values), approved=False,
                             round=payload.get("round", 1), key=run_key_info(st.values))
        elif not st.next:
            await run_update(run_id, status="done", pending=None, files=files_for(run_id, st.values),
                             proposed={d: st.values["proposal"][d] for d in DIMENSIONS},
                             decision=st.values.get("decision"), key=run_key_info(st.values),
                             rationale=(st.values.get("proposal") or {}).get("rationale", ""))
    except Exception as e:  # mark whatever was running as failed
        # never the raw provider message: it can contain part of the key, and the audit log is shared
        trace(run_id, "error", None, error=plain_error(e), error_type=type(e).__name__)
        failed = open_nodes.pop(run_id, set()) or {"intake"}
        for b in borrowed.pop(run_id, set()) - failed:  # examiners who were at the table
            await set_agent(b, "idle", "", run_id)
        last_done.pop(run_id, None)
        for n in failed:
            await set_agent(n, "error", plain_error(e)[:120], run_id)
        await run_update(run_id, status="error", error=plain_error(e))
    await show_waiting()


def run_key_info(values: dict | None) -> dict:
    """What the pages need to show a run's grade under the key it was marked with."""
    k = rubric.key_of(values)
    return {"name": k.get("name", ""), "labels": rubric.labels(k), "weights": rubric.weights(k),
            "rounding": k.get("rounding", rubric.DEFAULT_ROUNDING), "equal_weights": rubric.equal_weights(k)}


def files_for(run_id: str, values: dict) -> dict:
    """Links to the files of a run. Only the file name of a stored path is used: the data folder may have been
    moved or restored on another computer since."""
    f = {}
    for key, label, folder in [("notes_path", "essay notes", f"runs/{run_id}"), ("viz_path", "visual report", f"runs/{run_id}"),
                               ("package_path", "package", "packages")]:
        name = re.split(r"[/\\]", str(values.get(key) or ""))[-1]
        if name and (DATA / folder / name).is_file():
            f[label] = f"/files/{folder}/{name}"
    if values.get("excel_path") and (DATA / "progress.xlsx").is_file():
        f["progress.xlsx"] = "/files/progress.xlsx"
    if (DATA / "runs" / run_id / "trace.jsonl").exists():
        f["audit log"] = f"/files/runs/{run_id}/trace.jsonl"
    convo = DATA / "runs" / run_id / "master teacher conversation.md"
    if convo.exists():
        f["conversation"] = f"/files/runs/{run_id}/{convo.name}"
    return f


async def idle_ticker() -> None:
    while True:
        await asyncio.sleep(1)
        now = time.time()
        busy = set().union(*open_nodes.values(), *borrowed.values()) if open_nodes or borrowed else set()
        for a in agents.values():
            if a["state"] in ("working", "done") and a["agent"] not in busy and now - a["ts"] > IDLE_AFTER:
                if a["agent"] == "human_review" and await show_waiting():
                    continue
                await set_agent(a["agent"], "idle", "", a["run_id"])


# ---------------- app ----------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    global graph
    DATA.mkdir(parents=True, exist_ok=True)
    if RUNS_FILE.exists():
        runs.update(json.loads(RUNS_FILE.read_text(encoding="utf-8")))
    async with AsyncSqliteSaver.from_conn_string(str(DATA / "checkpoints.sqlite")) as saver:
        await saver.conn.execute("PRAGMA secure_delete=ON")  # a deleted essay is overwritten, not only unlinked
        graph = build_graph(saver)
        for r in runs.values():
            if r.get("status") in ("running", "resuming", "queued"):
                r["status"] = "error"
                r["error"] = "server restarted during the run"
        await show_waiting()  # restore pending approvals after a restart
        ticker = asyncio.create_task(idle_ticker())
        yield
        ticker.cancel()


app = FastAPI(lifespan=lifespan)
app.include_router(api_settings.router)
app.include_router(key_router)


@app.middleware("http")
async def only_this_app(request: Request, call_next):
    """Every request must be for this computer (against DNS rebinding), and every change must come from the app's own
    pages: another website open in the browser must not read essays, start paid marking or approve grades."""
    if not api_settings.host_is_local(request.headers):
        resp = JSONResponse({"detail": api_settings.WRONG_HOST}, 403)
    elif request.method not in ("GET", "HEAD", "OPTIONS") and not api_settings.origin_is_local(request.headers):
        resp = JSONResponse({"detail": api_settings.WRONG_ORIGIN}, 403)
    else:
        resp = await call_next(request)
    if request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"  # ask again each time: an updated app never runs old scripts
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"  # no other site can put the desk in a hidden frame
    resp.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
    return resp


# Optional shared assets: only the static/ folder next to the app, nothing else.
if (HERE / "static").is_dir():
    from fastapi.staticfiles import StaticFiles
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


def needs_setup() -> bool:
    """True on a first start: no AI key for the chosen provider, and demo mode was not asked for on purpose."""
    return os.environ.get("ESSAY_DEMO") != "1" and llm.demo_mode()


def ui_language() -> str:
    """Language of the screens (UI_LANGUAGE, saved from the pages); the words are in static/i18n/<language>.json."""
    lang = os.environ.get("UI_LANGUAGE", "").strip().lower()
    return lang if lang in api_settings.UI_LANGUAGES else "en"


def page(name: str) -> str:
    """One HTML page, read from disk on every request, told which language to show (static/i18n/i18n.js reads it)."""
    return (HERE / name).read_text(encoding="utf-8").replace('<html lang="en">', f'<html lang="{ui_language()}">', 1)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    # First start with no key: go to Settings once per browser. ?desk=1 (or the cookie) opens the desk anyway in demo mode.
    if needs_setup() and "desk" not in request.query_params and not request.cookies.get("seen_setup"):
        resp = RedirectResponse("/settings?first=1", status_code=303)
        resp.set_cookie("seen_setup", "1", max_age=60 * 60 * 24 * 365, samesite="strict", httponly=True)
        return resp
    return page("index.html")


@app.get("/settings", response_class=HTMLResponse)
async def settings_page():
    return page("settings.html")


@app.get("/key", response_class=HTMLResponse)
async def key_page():
    return page("key.html")


@app.get("/office", response_class=HTMLResponse)
async def office():
    return page("office.html")


@app.get("/api/info")
async def info():
    sel = providers.resolve()
    try:
        k = rubric.info()
    except ValueError:  # broken key file: the pages fall back to the built-in four parts
        k = {}
    k["essay_language"] = k.pop("language", "")  # "language" below is the language of the feedback
    k["dimensions"] = [{**d, "max": rubric.BAND_MAX, "short": short_label(d["label"])} for d in k.get("dimensions", [])]
    return {"demo": llm.demo_mode(), "demo_reason": llm.demo_reason(), "needs_setup": needs_setup(),
            "provider": sel.provider, "provider_label": providers.PROVIDERS[sel.provider]["label"],
            "model": sel.model, "tier": sel.tier, "language": llm.DEFAULT_LANGUAGE,
            "ui_language": ui_language(),
            **k, "credit": k.get("credit", "")}


def extract_text(name: str, data: bytes) -> str:
    if name.lower().endswith(".docx"):
        from docx import Document
        try:
            paragraphs = [p.text for p in Document(io.BytesIO(data)).paragraphs]
        except Exception:  # damaged, or another kind of file with a new name
            raise HTTPException(400, "This Word file cannot be read. Open it in Word, save it again as .docx, and try once more.")
        return docs.clean("\n\n".join(p for p in paragraphs if p.strip()))
    if name.lower().endswith(".txt"):
        return docs.clean(decode_text(data))
    raise HTTPException(400, WRONG_FILE)


WRONG_FILE = "Upload a .txt or .docx file"


def decode_text(data: bytes) -> str:
    """UTF-8, UTF-16 (with its mark) or the older Windows encoding, so umlauts and accents survive."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


@app.post("/api/extract")
async def extract(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > 2_000_000:
        raise HTTPException(400, "File larger than 2 MB")
    text = extract_text(file.filename or "", data)
    return {"text": text, "words": word_count(text)}


@app.post("/api/submit")
async def submit(topic: str = Form(""), student_id: str = Form(...), essay: str = Form(""),
                 file: UploadFile | None = File(None), language: str = Form(""), exam_id: str = Form("")):
    exam = exams.get(exam_id)
    if exam_id and not exam:
        raise HTTPException(404, "This exam was not found")
    if exam:  # every essay of an exam gets the same topic and the same key
        topic = exam["topic"]
    original_name, data = None, None
    if file is not None and file.filename:
        data = await file.read()
        if len(data) > 2_000_000:
            raise HTTPException(400, "File larger than 2 MB")
        original_name = re.sub(r"[^\w.\- ]", "_", Path(file.filename).name)
        if not original_name.lower().endswith((".docx", ".txt")):  # also when the text field is filled
            raise HTTPException(400, WRONG_FILE)
        if not essay.strip():
            essay = extract_text(original_name, data)
    topic, student_id, essay, language = docs.clean([topic, student_id, essay, language])
    wc = word_count(essay)
    missing = [m for m, bad in [("topic", not topic.strip()), ("student ID", not student_id.strip()),
                                (length_problem(topic, wc), bool(length_problem(topic, wc)))] if bad]
    if missing:
        raise HTTPException(400, "Incomplete: " + ", ".join(missing))
    inp_lang = (language.strip() or llm.DEFAULT_LANGUAGE)[:40]
    run_id = uuid.uuid4().hex[:10]
    rd = DATA / "runs" / run_id
    rd.mkdir(parents=True, exist_ok=True)
    if data is not None:
        (rd / original_name).write_bytes(data)
    key = rubric.snapshot(exam["key"] if exam else None)  # the key is frozen when the essay is sent: saving a new key later never changes this run
    runs[run_id] = {"run_id": run_id, "student_id": student_id.strip(), "topic": topic.strip(), "words": wc, "language": inp_lang,
                    "created": time.strftime("%Y-%m-%d %H:%M"), "status": "queued", "pending": None, "files": {},
                    "exam_id": exam_id or None, "key": run_key_info({"key": key})}
    save_runs()
    inp = {"run_id": run_id, "student_id": student_id.strip(), "topic": topic.strip(), "essay": essay,
           "original_name": original_name, "language": inp_lang, "key": key}
    start(run_id, inp)
    return runs[run_id]


@app.get("/api/runs")
async def list_runs():
    return sorted(runs.values(), key=lambda r: r["created"], reverse=True)


# ---------------- classes and exams ----------------
BUSY = ("queued", "running", "resuming")


def settled(run_id: str) -> dict:
    """The run, if it can be moved or deleted now."""
    r = runs.get(run_id)
    if not r:
        raise HTTPException(404, "This essay was not found")
    if r.get("status") in BUSY:
        raise HTTPException(409, "This essay is still being marked. Wait until it is finished.")
    return r


def in_excel(change, *args, **kw) -> None:
    try:
        change(*args, **kw)
    except docs.ProgressFileLocked as e:
        raise HTTPException(409, str(e))


@app.get("/api/exams")
async def list_exams():
    return {"exams": [exams.public(e) for e in exams.load().values()], "keys": exams.key_choices()}


@app.post("/api/exams")
async def create_exam(body: dict):
    try:
        e = exams.save(body)
    except exams.ExamError as x:
        raise HTTPException(400, str(x))
    await broadcast({"type": "exams"})
    return exams.public(e)


@app.put("/api/exams/{exam_id}")
async def change_exam(exam_id: str, body: dict):
    old = exams.get(exam_id)
    if not old:
        raise HTTPException(404, "This exam was not found")
    mine = [i for i, r in runs.items() if r.get("exam_id") == exam_id]
    if any(runs[i].get("status") in BUSY for i in mine):  # its Excel row may be written at this moment
        raise HTTPException(409, "An essay of this exam is still being marked. Wait until it is finished.")
    try:
        e = exams.save(body, exam_id)
    except exams.ExamError as x:
        raise HTTPException(400, str(x))
    try:
        if exams.excel_fields(old) != exams.excel_fields(e):
            in_excel(docs.change_progress_rows, {i: exams.excel_fields(e) for i in mine})
    except HTTPException:
        exams.restore(old)  # the list and the Excel file must never disagree
        raise
    await broadcast({"type": "exams"})
    return exams.public(e)


@app.delete("/api/exams/{exam_id}")
async def delete_exam(exam_id: str):
    if any(r.get("exam_id") == exam_id for r in runs.values()):
        raise HTTPException(409, "This exam still has essays. Move or delete them first.")
    try:
        exams.delete(exam_id)
    except exams.ExamError as x:
        raise HTTPException(404, str(x))
    await broadcast({"type": "exams"})
    return {"ok": True}


@app.post("/api/runs/{run_id}/move")
async def move_run(run_id: str, body: dict):
    """File an essay under another exam. Its grade stays: it keeps the topic and the key it was marked with."""
    settled(run_id)
    exam = exams.get(str(body.get("exam_id") or ""))
    if not exam:
        raise HTTPException(404, "This exam was not found")
    in_excel(docs.change_progress_rows, {run_id: exams.excel_fields(exam)})
    await run_update(run_id, exam_id=exam["id"])
    return runs[run_id]


@app.delete("/api/runs/{run_id}")
async def delete_run(run_id: str):
    """Remove an essay for good: its grade row, files, package, saved steps and list entry. A running marking is stopped."""
    await stop(run_id)
    r = settled(run_id)
    try:
        in_excel(docs.change_progress_rows, remove=(run_id,))  # first: if Excel has the file open, nothing is deleted
    except HTTPException:
        await run_update(run_id)  # the pages show it as stopped, if it was
        raise
    try:
        folder = DATA / "runs" / run_id
        if folder.exists():
            shutil.rmtree(folder)
        package = Path(r.get("files", {}).get("package") or "").name
        if package:
            (DATA / "packages" / package).unlink(missing_ok=True)
    except OSError:  # Windows: a file is open in Word; the essay stays in the list so this can be repeated
        await run_update(run_id)
        raise HTTPException(409, "A file of this essay is open in another program. Close it, then delete again.")
    runs.pop(run_id, None)
    tables.pop(run_id, None)
    save_runs()
    log.clear()  # its lines can hold words from the essay
    await graph.checkpointer.adelete_thread(run_id)
    await graph.checkpointer.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    for a in agents.values():
        if a["run_id"] == run_id:
            a["run_id"] = None
            await set_agent(a["agent"], "idle")
    await show_waiting()
    await broadcast({"type": "deleted", "run_id": run_id})
    return {"ok": True}


def check_scores(scores) -> None:
    """The teacher's own scores: all four, whole numbers. Anything else is refused, never turned into 0 or rounded."""
    ok = isinstance(scores, dict) and all(
        isinstance(scores.get(d), int) and not isinstance(scores.get(d), bool) and 0 <= scores[d] <= rubric.BAND_MAX
        for d in DIMENSIONS)
    if not ok:
        raise HTTPException(400, f"Give every part a whole number from 0 to {rubric.BAND_MAX}")


async def resume(run_id: str, value) -> dict:
    r = runs.get(run_id)
    if not r or r.get("status") != "waiting":
        raise HTTPException(409, "This run is not waiting for approval")
    if isinstance(value, dict) and value.get("action", "approve") not in ("approve", "override", "reject"):
        raise HTTPException(400, "Unknown decision")
    if isinstance(value, dict) and value.get("action") == "override":
        check_scores(value.get("scores"))
    if isinstance(value, dict) and value.get("action") == "reject" and not str(value.get("feedback", "")).strip():
        raise HTTPException(400, "Please write feedback for the grading table before rejecting")
    action = value.get("action", "approve") if isinstance(value, dict) else "approve"
    trace(run_id, "teacher", "human_review", decision=value)
    await run_update(run_id, status="resuming", approved=action in ("approve", "override"))
    if action == "reject":  # the teacher walks to the table and gives the feedback
        await say(run_id, "human_review", str(value.get("feedback", "")), "master_teacher", "feedback")
    await set_agent("human_review", "working", "teacher replied", run_id)
    start(run_id, Command(resume=value))
    return {"ok": True}


@app.post("/api/runs/{run_id}/resume")
async def resume_http(run_id: str, value: dict):
    return await resume(run_id, value)


@app.post("/api/runs/{run_id}/retry")
async def retry(run_id: str):
    """Continue a stopped run from its last saved step: nothing that already worked is done (or paid) again."""
    r = runs.get(run_id)
    if not r or r.get("status") != "error":
        raise HTTPException(409, "This run has not stopped")
    st = await graph.aget_state({"configurable": {"thread_id": run_id}})
    if not st.next:
        raise HTTPException(409, "This essay cannot be continued. Send it again from New essay.")
    if r.get("status") != "error":  # pressed twice
        raise HTTPException(409, "This run has not stopped")
    await run_update(run_id, status="resuming", error=None)
    start(run_id, None)
    return {"ok": True}


# ---------------- audit: map, log, automatic checks ----------------
def _norm(t: str) -> str:
    t = t.lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", t).strip().strip('"\' ')


WRITERS = {"essay_notes", "visualization", "master_teacher", "excel_writer", "packager"}
AFTER_APPROVAL = {"excel_writer", "packager"}


def audit_checks(values: dict, tr: list[dict]) -> list[dict]:
    checks = []
    lab = rubric.labels(rubric.key_of(values))
    essay = _norm(values.get("essay", ""))
    # 1. quotes the experts cite must exist word-for-word in the essay
    bad = [{"agent": d, "quote": e.get("quote"), "comment": e.get("comment")}
           for d in DIMENSIONS for e in values.get("assessments", {}).get(d, {}).get("errors", [])
           if _norm(e.get("quote", "")) not in essay]
    total = sum(len(values.get("assessments", {}).get(d, {}).get("errors", [])) for d in DIMENSIONS)
    checks.append({"id": "quotes", "title": "Quotes not in essay", "ok": not bad, "items": bad,
                   "summary": f"{total - len(bad)} of {total} quoted passages found word-for-word in the essay"})
    # 2. every band the Master Teacher proposes must have been given or argued at the table by that round
    a, talk = values.get("assessments", {}), values.get("discussion", [])
    flagged = []
    proposals = [t for t in tr if t["kind"] == "output" and t["agent"] == "master_teacher"]
    for p in proposals:
        prop, rnd = p["output"].get("proposal", {}), p["output"].get("proposal", {}).get("round", p.get("round", 1))
        for d in DIMENSIONS:
            said = {a.get(d, {}).get("score")} | {t["revised_score"] for t in talk
                                                  if t["speaker"] == d and t.get("round", 1) <= rnd}
            if prop.get(d) not in said:
                flagged.append({"agent": "master_teacher", "round": rnd, "dimension": lab[d],
                                "proposed": prop.get(d), "table_said": sorted(x for x in said if x is not None)})
    checks.append({"id": "scores", "title": "Unexplained score changes", "ok": not flagged, "items": flagged,
                   "summary": f"{len(proposals)} proposal(s) compared with what each expert said at the table"})
    # 3. side effects: who wrote what, and nothing permanent before the teacher approved
    acts = [t for t in tr if t["kind"] == "action"]
    wrong = [{"agent": t["agent"], "action": t["action"], "path": Path(t["path"]).name, "ts": t["ts"],
              "why": "written before teacher approval" if t["agent"] in AFTER_APPROVAL else "agent is not allowed to write files"}
             for t in acts if (t["agent"] in AFTER_APPROVAL and not t["approved"]) or t["agent"] not in WRITERS]
    checks.append({"id": "actions", "title": "Actions before approval", "ok": not wrong, "items": wrong,
                   "summary": f"{len(acts)} file action(s); Excel and package only after approval"})
    return checks


def notes_preview(values: dict) -> dict:
    paras, placements, unplaced = docs.place_errors(values.get("essay", ""), values.get("assessments", {}))
    out = []
    for i, p in enumerate(paras):
        segs, pos = [], 0
        for s_, e_, d, err in placements[i]:
            if s_ > pos:
                segs.append({"text": p[pos:s_]})
            segs.append({"text": p[s_:e_], "dim": d, "comment": err.get("comment", ""), "category": err.get("category", "")})
            pos = e_
        if pos < len(p):
            segs.append({"text": p[pos:]})
        out.append(segs)
    return {"paragraphs": out, "unplaced": [{"dim": d, **e} for d, e in unplaced]}


@app.get("/api/runs/{run_id}/detail")
async def run_detail(run_id: str):
    if run_id not in runs:
        raise HTTPException(404)
    st = await graph.aget_state({"configurable": {"thread_id": run_id}})
    values = st.values or {}
    tr = read_trace(run_id)
    k = rubric.key_of(values) if values else rubric.load_key()
    return {"run": runs[run_id], "labels": rubric.labels(k), "key": rubric.info(k), "colours": COLOURS, "dims": DIMENSIONS,
            "values": {k: values.get(k) for k in ("student_id", "topic", "essay", "word_count", "assessments", "discussion",
                                                   "teacher_feedback", "proposal", "review", "decision", "round")},
            "notes": notes_preview(values) if values.get("assessments") else None,
            "trace": tr, "checks": audit_checks(values, tr) if values else [], "files": files_for(run_id, values)}


@app.get("/view/{run_id}", response_class=HTMLResponse)
async def view(run_id: str):
    return page("view.html")


@app.get("/files/{path:path}")
async def files(path: str):
    """Only the teacher's files: progress.xlsx, runs/ and packages/. Never the database, the run list or the key."""
    try:
        root = DATA.resolve()
        p = (root / path).resolve()
        parts = p.relative_to(root).parts
        ok = (parts == ("progress.xlsx",) or (len(parts) > 1 and parts[0] in ("runs", "packages"))) and p.is_file()
    except (ValueError, OSError):
        ok = False
    if not ok:
        raise HTTPException(404)
    # only the app's own report opens in the browser; every other file is a download
    return FileResponse(p, filename=None if p.name == "visualization report.html" else p.name)


@app.post("/api/quit", dependencies=[Depends(api_settings.local_only)])
async def quit_app(request: Request):
    """Stop the app (the double-clicked app has no window to close). Only from this computer."""
    if request.client and request.client.host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(403, "The app can only be stopped from this computer.")
    if any(r.get("status") in ("running", "resuming", "queued") for r in runs.values()) and \
            request.query_params.get("force") != "1":
        raise HTTPException(409, "An essay is still being marked. Wait until it is finished, or stop anyway.")
    save_runs()
    asyncio.get_running_loop().call_later(0.5, os._exit, 0)
    return {"ok": True, "message": "The app is stopping. You can close this tab."}


@app.websocket("/ws/office")
async def ws_office(ws: WebSocket):
    if not api_settings.is_local(ws.headers):  # browsers let any website open a WebSocket: refuse the others
        await ws.close(code=1008)
        return
    await ws.accept()
    clients.add(ws)
    for a in DIMENSIONS:  # names follow the active marking key
        agents[a]["name"] = display_name(a)
    await ws.send_json({"type": "snapshot", "agents": list(agents.values()), "log": list(log),
                        "supervisor": "master_teacher", "runs": list(runs.values()), "tables": tables})
    try:
        while True:
            msg = await ws.receive_json()
            if msg.get("type") == "resume":
                try:
                    await resume(msg["run_id"], msg.get("value", {"action": "approve"}))
                except HTTPException as e:
                    await ws.send_json({"type": "error", "detail": e.detail})
    except WebSocketDisconnect:
        clients.discard(ws)


if __name__ == "__main__":
    # `uv run office_server.py` starts the app on this computer only and opens the marking desk.
    import threading
    import webbrowser

    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    if os.environ.get("NO_BROWSER") != "1":
        threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{port}")).start()
    uvicorn.run(app, host="127.0.0.1", port=port)

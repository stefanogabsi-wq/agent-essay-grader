"""Essay grading server + live 'agent office'.

    uv run office_server.py         (or: uvicorn office_server:app --port 8000)
    http://localhost:8000          teacher page (upload, approve, downloads)
    http://localhost:8000/office   pixel-art agent office (WebSocket /ws/office)
    http://localhost:8000/view/<id> one run: report, notes, conversation, progress, audit map + log
"""
from __future__ import annotations

import asyncio
import os
import io
import json
import re
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

import llm
import documents as docs
from documents import DATA
from graph import AGENTS, build_graph
from rubric import COLOURS, DIMENSIONS, KEY, LABELS, length_problem, word_count, word_range

HERE = Path(__file__).parent
IDLE_AFTER = 5.0  # seconds without an event -> idle
RUNS_FILE = DATA / "runs.json"

DISPLAY = {"intake": "Intake", "content": "Content", "communicative": "Communicative", "organisation": "Organisation",
           "language": "Language", "roundtable": "Round table", "essay_notes": "Essay notes", "master_teacher": "Master Teacher",
           "visualization": "Visualization", "human_review": "You (teacher)", "excel_writer": "Excel", "packager": "Package"}
DEFAULT_TASK = {"intake": "checking submission", "roundtable": "chairing the discussion", "essay_notes": "writing essay notes",
                "master_teacher": "proposing a grade", "visualization": "drawing the chart", "human_review": "waiting for teacher",
                "excel_writer": "updating progress.xlsx", "packager": "building the package"}

graph = None
runs: dict[str, dict] = {}
agents: dict[str, dict] = {a: {"agent": a, "name": DISPLAY[a], "state": "idle", "task": "", "ts": time.time(), "run_id": None}
                           for a in AGENTS}
log: deque = deque(maxlen=50)
clients: set[WebSocket] = set()
open_nodes: dict[str, set] = {}      # run_id -> nodes currently running
borrowed: dict[str, set] = {}        # run_id -> agents made busy by another node (round table)
last_done: dict[str, str] = {}       # run_id -> last node that finished (handoff source)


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
    student = runs.get(a["run_id"] or "", {}).get("student_id", "")
    line = f"{time.strftime('%H:%M:%S')} {DISPLAY[agent]:<14} {state:<8} {task}" + (f"  [{student}]" if student else "")
    log.append(line)
    await broadcast({"type": "agent", **{k: a[k] for k in ("agent", "name", "state", "task", "ts", "run_id", "where")},
                     "payload": payload, "line": line})


async def handoff(src: str, dst: str, run_id: str) -> None:
    if src in agents and dst in agents and src != dst:
        line = f"{time.strftime('%H:%M:%S')} handoff {DISPLAY[src]} → {DISPLAY[dst]}"
        log.append(line)
        await broadcast({"type": "handoff", "from": src, "to": dst, "run_id": run_id, "ts": time.time(), "line": line})


async def say(run_id: str, agent: str, text: str, to: str | None, phase: str) -> None:
    """A spoken line at the round table: shown live as a speech bubble in the office."""
    if agent not in agents:
        return
    a = agents[agent]
    a.update(state="working", task=f"{phase or 'speaking'} at the round table", ts=time.time(), run_id=run_id, where="table")
    line = f"{time.strftime('%H:%M:%S')} {DISPLAY[agent]:<14} says    {text[:90]}" + ("…" if len(text) > 90 else "")
    log.append(line)
    await broadcast({"type": "say", "agent": agent, "to": to, "text": text, "phase": phase, "run_id": run_id,
                     "ts": time.time(), "line": line})


def save_runs() -> None:
    DATA.mkdir(exist_ok=True)
    RUNS_FILE.write_text(json.dumps(runs, indent=1, default=str), encoding="utf-8")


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
        await say(run_id, d.get("agent"), d.get("text", ""), d.get("to"), d.get("phase", ""))
    elif kind == "on_custom_event" and name == "agent_action":
        d = ev["data"]
        trace(run_id, "action", d.get("agent"), action=d.get("action"), path=d.get("path"), node=meta.get("langgraph_node"))
    elif kind == "on_chain_end" and is_node:
        open_nodes.get(run_id, set()).discard(name)
        last_done[run_id] = name
        out = ev.get("data", {}).get("output")
        if isinstance(out, dict):
            trace(run_id, "output", name, output=out)
            if "round" in out:
                runs[run_id]["round"] = out["round"]
        for b in borrowed.pop(run_id, set()) if name == "roundtable" else ():
            await set_agent(b, "done", "debate finished", run_id)
        await set_agent(name, "done", "finished", run_id)


async def drive(run_id: str, inp) -> None:
    cfg = {"configurable": {"thread_id": run_id}}
    await run_update(run_id, status="running", pending=None)
    try:
        async for ev in graph.astream_events(inp, cfg, version="v2"):
            await on_event(ev, run_id)
    except Exception as e:  # mark whatever was running as failed
        trace(run_id, "error", None, error=str(e))
        for n in open_nodes.pop(run_id, set()) or {"intake"}:
            await set_agent(n, "error", str(e)[:120], run_id)
        await run_update(run_id, status="error", error=str(e))
        return
    st = await graph.aget_state(cfg)
    interrupts = [i.value for t in st.tasks for i in t.interrupts]
    if interrupts:
        payload = interrupts[0]
        trace(run_id, "waiting", "human_review", payload=payload)
        await set_agent("human_review", "waiting", f"approve grade for {runs[run_id]['student_id']}", run_id, payload)
        await run_update(run_id, status="waiting", pending=payload, files=files_for(run_id, st.values),
                         round=payload.get("round", 1))
    elif not st.next:
        await run_update(run_id, status="done", pending=None, files=files_for(run_id, st.values),
                         decision=st.values.get("decision"))


def files_for(run_id: str, values: dict) -> dict:
    f = {}
    for key, label in [("notes_path", "essay notes"), ("viz_path", "visual report"), ("package_path", "package")]:
        if values.get(key):
            f[label] = "/files/" + str(Path(values[key]).relative_to(DATA))
    if values.get("excel_path"):
        f["progress.xlsx"] = "/files/progress.xlsx"
    if (DATA / "runs" / run_id / "trace.jsonl").exists():
        f["audit log"] = f"/files/runs/{run_id}/trace.jsonl"
    convo = DATA / "runs" / run_id / "master teacher conversation.md"
    if convo.exists():
        f["conversation"] = "/files/" + str(convo.relative_to(DATA))
    return f


async def idle_ticker() -> None:
    while True:
        await asyncio.sleep(1)
        now = time.time()
        busy = set().union(*open_nodes.values(), *borrowed.values()) if open_nodes or borrowed else set()
        for a in agents.values():
            if a["state"] in ("working", "done") and a["agent"] not in busy and now - a["ts"] > IDLE_AFTER:
                await set_agent(a["agent"], "idle", "", a["run_id"])


# ---------------- app ----------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    global graph
    DATA.mkdir(exist_ok=True)
    if RUNS_FILE.exists():
        runs.update(json.loads(RUNS_FILE.read_text(encoding="utf-8")))
    async with AsyncSqliteSaver.from_conn_string(str(DATA / "checkpoints.sqlite")) as saver:
        graph = build_graph(saver)
        for r in runs.values():  # restore pending approvals after a restart
            if r.get("status") == "waiting":
                agents["human_review"].update(state="waiting", run_id=r["run_id"], payload=r["pending"],
                                              task=f"approve grade for {r['student_id']}")
            elif r.get("status") == "running":
                r["status"] = "error"
                r["error"] = "server restarted during the run"
        ticker = asyncio.create_task(idle_ticker())
        yield
        ticker.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/", response_class=HTMLResponse)
async def index():
    return (HERE / "index.html").read_text(encoding="utf-8")


@app.get("/office", response_class=HTMLResponse)
async def office():
    return (HERE / "office.html").read_text(encoding="utf-8")


@app.get("/api/info")
async def info():
    return {"demo": llm.demo_mode(), "model": llm.MODEL, "language": llm.DEFAULT_LANGUAGE,
            "key": KEY.get("name", ""), "credit": KEY.get("credit", "")}


def extract_text(name: str, data: bytes) -> str:
    if name.lower().endswith(".docx"):
        from docx import Document
        return "\n\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs if p.text.strip())
    if name.lower().endswith(".txt"):
        return data.decode("utf-8", errors="replace")
    raise HTTPException(400, "Upload a .txt or .docx file")


@app.post("/api/extract")
async def extract(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > 2_000_000:
        raise HTTPException(400, "File larger than 2 MB")
    text = extract_text(file.filename or "", data)
    return {"text": text, "words": word_count(text)}


@app.post("/api/submit")
async def submit(topic: str = Form(...), student_id: str = Form(...), essay: str = Form(""),
                 file: UploadFile | None = File(None), language: str = Form("")):
    original_name, data = None, None
    if file is not None and file.filename:
        data = await file.read()
        if len(data) > 2_000_000:
            raise HTTPException(400, "File larger than 2 MB")
        original_name = re.sub(r"[^\w.\- ]", "_", Path(file.filename).name)
        if not essay.strip():
            essay = extract_text(original_name, data)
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
    runs[run_id] = {"run_id": run_id, "student_id": student_id.strip(), "topic": topic.strip(), "words": wc, "language": inp_lang,
                    "created": time.strftime("%Y-%m-%d %H:%M"), "status": "queued", "pending": None, "files": {}}
    save_runs()
    inp = {"run_id": run_id, "student_id": student_id.strip(), "topic": topic.strip(), "essay": essay,
           "original_name": original_name, "language": inp_lang}
    asyncio.create_task(drive(run_id, inp))
    return runs[run_id]


@app.get("/api/runs")
async def list_runs():
    return sorted(runs.values(), key=lambda r: r["created"], reverse=True)


async def resume(run_id: str, value) -> dict:
    r = runs.get(run_id)
    if not r or r.get("status") != "waiting":
        raise HTTPException(409, "This run is not waiting for approval")
    if isinstance(value, dict) and value.get("action") == "reject" and not str(value.get("feedback", "")).strip():
        raise HTTPException(400, "Please write feedback for the grading table before rejecting")
    action = value.get("action", "approve") if isinstance(value, dict) else "approve"
    trace(run_id, "teacher", "human_review", decision=value)
    if action == "reject":  # the teacher walks to the table and gives the feedback
        await say(run_id, "human_review", value.get("feedback", ""), "master_teacher", "feedback")
    await run_update(run_id, status="resuming", approved=action in ("approve", "override"))
    await set_agent("human_review", "working", "teacher replied", run_id)
    asyncio.create_task(drive(run_id, Command(resume=value)))
    return {"ok": True}


@app.post("/api/runs/{run_id}/resume")
async def resume_http(run_id: str, value: dict):
    return await resume(run_id, value)


# ---------------- audit: map, log, automatic checks ----------------
def _norm(t: str) -> str:
    t = t.lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", t).strip().strip('"\' ')


WRITERS = {"essay_notes", "visualization", "master_teacher", "excel_writer", "packager"}
AFTER_APPROVAL = {"excel_writer", "packager"}


def audit_checks(values: dict, tr: list[dict]) -> list[dict]:
    checks = []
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
                flagged.append({"agent": "master_teacher", "round": rnd, "dimension": LABELS[d],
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
    return {"run": runs[run_id], "labels": LABELS, "colours": COLOURS, "dims": DIMENSIONS,
            "values": {k: values.get(k) for k in ("student_id", "topic", "essay", "word_count", "assessments", "discussion",
                                                   "teacher_feedback", "proposal", "review", "decision", "round")},
            "notes": notes_preview(values) if values.get("assessments") else None,
            "trace": tr, "checks": audit_checks(values, tr) if values else [], "files": files_for(run_id, values)}


@app.get("/api/progress")
async def progress():
    return docs.read_progress()


@app.get("/view/{run_id}", response_class=HTMLResponse)
async def view(run_id: str):
    return (HERE / "view.html").read_text(encoding="utf-8")


@app.get("/files/{path:path}")
async def files(path: str):
    p = (DATA / path).resolve()
    if not p.is_relative_to(DATA.resolve()) or not p.is_file() or p.name in ("runs.json", "checkpoints.sqlite"):
        raise HTTPException(404)
    return FileResponse(p, filename=p.name if p.suffix != ".html" else None)


@app.websocket("/ws/office")
async def ws_office(ws: WebSocket):
    await ws.accept()
    clients.add(ws)
    await ws.send_json({"type": "snapshot", "agents": list(agents.values()), "log": list(log),
                        "supervisor": "master_teacher", "runs": list(runs.values())})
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

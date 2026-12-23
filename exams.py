"""Classes and exams: data/exams.json.

An exam is one task given to one class on one date. It holds the topic and its own copy of the marking key, so every
essay of the exam is marked against the same words even if the teacher changes the key later.
A class is only a name on its exams; there is no list of students.
Essays sent before exams existed have no exam: the pages show them under "Earlier essays".
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
import uuid
from datetime import date
from pathlib import Path

import documents as docs
import rubric

LIMITS = {"class_name": 60, "title": 120, "topic": 8000, "topic_file": 200}
FIELDS = {"class_name": "class", "title": "title", "date": "date", "topic": "topic"}


class ExamError(ValueError):
    """Something the teacher can correct; the text is shown on the page."""


def write_json(path: Path, value) -> None:
    """Write beside the old file, then swap: a crash while saving never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, indent=1, default=str)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _file() -> Path:
    return docs.DATA / "exams.json"


def load() -> dict[str, dict]:
    p = _file()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def get(exam_id: str | None) -> dict | None:
    return load().get(exam_id or "")


def public(e: dict) -> dict:
    """An exam for the pages: everything except the full text of its key."""
    return {**{k: v for k, v in e.items() if k != "key"}, "key_name": e["key"].get("name", "")}


def excel_fields(e: dict | None) -> dict:
    return {"Class": e["class_name"], "Exam": e["title"], "Exam date": e["date"]} if e else \
           {"Class": None, "Exam": None, "Exam date": None}


def key_choices() -> list[dict]:
    """Keys a new exam can use: the one on the Marking key page, the ready keys, and the keys of other exams."""
    out = [{"id": "active", "kind": "active", "name": rubric.load_key()["name"]}]
    out += [{"id": f"template:{t['id']}", "kind": "ready", "name": t["name"]} for t in rubric.list_templates()]
    seen = []
    for e in sorted(load().values(), key=lambda e: e["created"], reverse=True):  # newest first, each key once
        if e["key"] not in seen:
            seen.append(e["key"])
            out.append({"id": f"exam:{e['id']}", "kind": "exam", "name": e["key"].get("name", ""),
                        "exam": f"{e['class_name']}, {e['title']}"})
    return out


def _key(choice: str) -> dict:
    kind, _, ref = (choice or "active").partition(":")
    if kind == "active":
        return rubric.snapshot()
    if kind == "template":
        try:
            return rubric.load_template(ref)
        except FileNotFoundError:
            raise ExamError("There is no ready key with this name")
    other = get(ref) if kind == "exam" else None
    if not other:
        raise ExamError("This marking key was not found. Choose another one.")
    return rubric.snapshot(other["key"])


def _clean(body: dict) -> dict:
    out = {}
    for k in ("class_name", "title", "date", "topic", "topic_file"):
        v = docs.clean(str(body.get(k) or "")).strip()
        out[k] = v if k == "topic" else re.sub(r"\s+", " ", v)
        if len(out[k]) > LIMITS.get(k, 20):
            raise ExamError(f"This text is too long: {FIELDS.get(k, 'file name')}")
    missing = [name for k, name in FIELDS.items() if not out[k]]
    if missing:
        raise ExamError("Incomplete: " + ", ".join(missing))
    try:
        out["date"] = date.fromisoformat(out["date"]).isoformat()
    except ValueError:
        raise ExamError("Choose a valid date")
    return out


def save(body: dict, exam_id: str | None = None) -> dict:
    """Create an exam, or change one. Without a "key" choice an existing exam keeps its key."""
    all_ = load()
    old = all_.get(exam_id) if exam_id else None
    if exam_id and not old:
        raise ExamError("This exam was not found")
    new = _clean(body)
    # one spelling per class: "3B" typed for an existing "3b" is the same class
    same = next((e["class_name"] for i, e in all_.items()
                 if i != exam_id and e["class_name"].casefold() == new["class_name"].casefold()), None)
    new["class_name"] = same or new["class_name"]
    mark = lambda e: (e["class_name"].casefold(), e["title"].casefold(), e["date"])  # noqa: E731
    if any(mark(e) == mark(new) for i, e in all_.items() if i != exam_id):
        raise ExamError("This class already has an exam with this title and date")
    key = old["key"] if old and not body.get("key") else _key(str(body.get("key") or "active"))
    exam = {"id": exam_id or uuid.uuid4().hex[:10], **new, "key": key,
            "created": old["created"] if old else time.strftime("%Y-%m-%d %H:%M:%S")}
    all_[exam["id"]] = exam
    write_json(_file(), all_)
    return exam


def restore(exam: dict) -> None:
    write_json(_file(), {**load(), exam["id"]: exam})


def delete(exam_id: str) -> None:
    all_ = load()
    if all_.pop(exam_id, None) is None:
        raise ExamError("This exam was not found")
    write_json(_file(), all_)

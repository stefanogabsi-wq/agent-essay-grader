"""AI calls with structured outputs, plus an offline demo mode.

The provider (Anthropic, OpenAI, Google Gemini, Mistral or Azure OpenAI) and the model come from the
settings in .env (see providers.py and settings_store.py) and are read on every call, so a change saved
from the settings page applies without a restart.

Demo mode (no AI, no cost) is on when ESSAY_DEMO=1, or when the selected provider has no key.
"""
from __future__ import annotations

import asyncio
import contextvars
import os
import random
import re
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

import providers
import settings_store


def load_env_file(path: Path | None = None) -> None:
    """Read the API keys and other KEY=value lines from the local .env file.
    The file wins over the shell, so a stale key or token in the Terminal cannot shadow it."""
    path = path or settings_store.ENV_PATH
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'").strip("\u201c\u201d\u2018\u2019").strip()
        if k.startswith("export "):
            k = k[len("export "):].strip()
        if v:
            os.environ[k] = v
            if k == "ANTHROPIC_API_KEY":
                os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)


load_env_file()


def current_model() -> str:
    """Model id the agents use right now (for Azure: the deployment name)."""
    return providers.resolve().model


def current_provider() -> str:
    return providers.current_provider()


def __getattr__(name: str):
    # llm.MODEL / llm.PROVIDER stay available for office_server.py and check_key.py, but follow the live settings.
    if name == "MODEL":
        return current_model()
    if name == "PROVIDER":
        return current_provider()
    raise AttributeError(f"module 'llm' has no attribute {name!r}")


# Language the agents write their feedback in. Default from .env, chosen per essay on the upload form.
DEFAULT_LANGUAGE = os.environ.get("FEEDBACK_LANGUAGE", "English")
LANGUAGE: contextvars.ContextVar[str] = contextvars.ContextVar("language", default=DEFAULT_LANGUAGE)

T = TypeVar("T", bound=BaseModel)


# ---------- output schemas ----------
class EssayError(BaseModel):
    quote: str  # exact short excerpt copied from the essay
    comment: str  # max ~15 words, addressed to the teacher
    category: str  # e.g. tense, spelling, linking, off-topic


class Assessment(BaseModel):
    score: int
    band_justification: str
    strengths: list[str]
    improvements: list[str]
    errors: list[EssayError]


class TableTurn(BaseModel):
    comment: str
    replying_to: str
    revised_score: int
    changed_mind: bool


class ChairQuestion(BaseModel):
    to: str  # content | communicative | organisation | language
    question: str


class ChairTurn(BaseModel):
    remarks: str
    questions: list[ChairQuestion]


class Proposal(BaseModel):
    content: int
    communicative: int
    organisation: int
    language: int
    rationale: str
    consensus_notes: str
    feedback_for_student: str


class DimReview(BaseModel):
    dimension: str
    why: str


class VizReview(BaseModel):
    headline: str
    per_dimension: list[DimReview]
    next_steps: list[str]


# ---------- mode ----------
def demo_mode() -> bool:
    """Demo when ESSAY_DEMO=1 or the selected provider has no key (Azure: key, endpoint and deployment)."""
    return providers.demo_reason() is not None


def demo_reason() -> str | None:
    return providers.demo_reason()


_adapter = None
_adapter_fp: tuple | None = None


def _get_adapter():
    """One client per settings combination: a new key or provider saved from the settings page makes a new one."""
    global _adapter, _adapter_fp
    sel = providers.resolve()
    if _adapter is None or _adapter_fp != sel.fingerprint():
        _adapter, _adapter_fp = providers.make_adapter(sel), sel.fingerprint()
    return _adapter


def reset_client() -> None:
    global _adapter, _adapter_fp
    _adapter, _adapter_fp = None, None


async def announce(agent: str, task: str) -> None:
    """Tell the office view which agent is doing what (shows up in astream_events v2)."""
    try:
        from langchain_core.callbacks.manager import adispatch_custom_event

        await adispatch_custom_event("agent_task", {"agent": agent, "task": task})
    except Exception:
        pass  # called outside a graph run


async def record_action(agent: str, action: str, path) -> None:
    """Report a side effect (file written) so the audit log can list every action and when it happened."""
    try:
        from langchain_core.callbacks.manager import adispatch_custom_event

        await adispatch_custom_event("agent_action", {"agent": agent, "action": action, "path": str(path)})
    except Exception:
        pass


async def say(agent: str, text: str, to: str | None = None, phase: str = "", score: int | None = None) -> None:
    """A spoken turn at the round table: the office shows it live. score = the band the examiner now gives."""
    try:
        from langchain_core.callbacks.manager import adispatch_custom_event

        await adispatch_custom_event("agent_said", {"agent": agent, "text": text, "to": to, "phase": phase, "score": score})
        await asyncio.sleep(0.8 if demo_mode() else 0.3)  # let the office show the bubble
    except Exception:
        pass


async def ask(agent: str, task: str, system: str, user: str, schema: type[T],
              effort: str = "medium", demo=None) -> T:
    await announce(agent, task)
    if demo_mode():
        await asyncio.sleep(random.uniform(1.2, 3.0))  # so the office view has something to show
        return demo()
    adapter = _get_adapter()
    lang = LANGUAGE.get()
    if lang.strip().lower() != "english":
        system += (f"\n\nWrite all your own text (comments, remarks, questions, reasons, advice) in {lang}. "
                   "Anything quoted from the essay stays exactly as the student wrote it.")
    try:
        return await adapter.parse(system, user, schema, effort=effort, max_tokens=16000)
    except providers.NoUsableOutput as e:
        raise RuntimeError(f"{agent}: {e}") from e


# ---------- demo helpers: cheap heuristics so the whole flow runs offline ----------
LINKERS = ["however", "moreover", "furthermore", "in addition", "on the other hand", "therefore",
           "firstly", "secondly", "finally", "in conclusion", "although", "whereas", "because", "so"]
MISSPELL = {"recieve": "receive", "definately": "definitely", "goverment": "government", "enviroment": "environment",
            "wich": "which", "becouse": "because", "beleive": "believe", "untill": "until", "alot": "a lot",
            "peoples": "people", "informations": "information", "advices": "advice", "goed": "went", "buyed": "bought"}


def _paras(text): return [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]


def demo_assessment(dim: str, essay: str, topic: str) -> Assessment:
    low = essay.lower()
    paras = _paras(essay)
    links = [l for l in LINKERS if re.search(rf"\b{l}\b", low)]
    errs: list[EssayError] = []
    if dim == "language":
        for w, fix in MISSPELL.items():
            m = re.search(rf"\b{w}\b", essay, re.I)
            if m:
                errs.append(EssayError(quote=m.group(0), comment=f"Spelling/form: '{fix}'.", category="spelling"))
        m = re.search(r"(?<=[.!?] )[a-z]\w+|\bi\b", essay)
        if m:
            errs.append(EssayError(quote=m.group(0), comment="Capital letter needed.", category="punctuation"))
        score = max(1, 4 - len(errs) // 2)
    elif dim == "organisation":
        score = 1 if len(paras) < 2 else min(5, 2 + min(len(links), 3))
        if len(paras) < 3:
            errs.append(EssayError(quote=essay.split()[0], comment="Use clear paragraphs: intro, body, conclusion.", category="paragraphing"))
    elif dim == "content":
        hits = sum(1 for w in re.findall(r"\w{4,}", topic.lower()) if w in low)
        score = 3 + (hits > 1) + (len(essay.split()) > 220)
    else:
        score = 3 + (("?" in essay) or ("!" in essay)) + (len(links) >= 3)
    score = max(0, min(5, score))
    sent = re.split(r"(?<=[.!?])\s+", essay.strip())
    return Assessment(
        score=score,
        band_justification=f"[demo] Closest to band {score} of the key for this dimension.",
        strengths=[f"[demo] {len(paras)} paragraph(s), {len(links)} different linkers."],
        improvements=["[demo] Develop each idea with an example."],
        errors=errs or [EssayError(quote=sent[0][:40].strip(), comment="[demo] Could be more precise.", category="clarity")],
    )


def demo_turn(score: int, feedback: str = "", label: str = "") -> TableTurn:
    if feedback and label and label.split()[0].lower() in feedback.lower() and score < 5:
        return TableTurn(comment=f"[demo] The teacher's feedback concerns {label}; I re-read the essay and move up one band.",
                         replying_to="teacher", revised_score=score + 1, changed_mind=True)
    return TableTurn(comment=f"[demo] Chair, I keep my band {score}; my colleagues' points are consistent with it.",
                     replying_to="chair", revised_score=score, changed_mind=False)


def demo_chair(scores: dict, k: int, feedback: str = "") -> ChairTurn:
    lo, hi = min(scores, key=scores.get), max(scores, key=scores.get)
    opener = f"[demo] The teacher says: '{feedback}'. " if feedback and k == 1 else "[demo] "
    return ChairTurn(remarks=opener + f"Bands range from {scores[lo]} to {scores[hi]}. Let's test the extremes.",
                     questions=[ChairQuestion(to=lo, question="Is your band too severe given the key?"),
                                ChairQuestion(to=hi, question="What evidence supports the top band?")])


def demo_proposal(scores: dict) -> Proposal:
    return Proposal(**scores, rationale="[demo] The table agreed; scores kept as discussed.",
                    consensus_notes="[demo] No disagreement larger than one band.",
                    feedback_for_student="[demo] Good effort. Work on linking ideas and checking spelling.")


def demo_viz(scores: dict) -> VizReview:
    from rubric import DIMENSIONS, LABELS
    return VizReview(headline=f"[demo] {sum(scores.values())}/20 overall",
                     per_dimension=[DimReview(dimension=LABELS[d], why=f"[demo] Band {scores[d]} descriptor fits best.") for d in DIMENSIONS],
                     next_steps=["[demo] Plan paragraphs before writing.", "[demo] Proof-read for spelling."])

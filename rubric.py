"""Marking key and grade maths.

The key itself (dimension names and band descriptors) lives in rubric.json so each teacher can use their own.
Set RUBRIC_FILE in .env to point at another file. The four dimension ids are fixed: one AI examiner per dimension.

Four dimensions, 25% each, every dimension scored 0-5 -> total out of 20.
"""
import json
import os
import re
from pathlib import Path

DIMENSIONS = ["content", "communicative", "organisation", "language"]

# Hex colours for HTML/Excel and the Word highlight colour used in 'essay notes'.
COLOURS = {
    "content": "#2B59C3",
    "communicative": "#0F7F86",
    "organisation": "#B76E00",
    "language": "#8E3FA8",
}
WORD_HIGHLIGHT = {  # names of docx.enum.text.WD_COLOR_INDEX members
    "content": "TURQUOISE",
    "communicative": "BRIGHT_GREEN",
    "organisation": "YELLOW",
    "language": "PINK",
}


def _load_key() -> dict:
    path = Path(os.environ.get("RUBRIC_FILE") or Path(__file__).with_name("rubric.json"))
    key = json.loads(path.read_text(encoding="utf-8"))
    dims = {d["id"]: d for d in key["dimensions"]}
    missing = [d for d in DIMENSIONS if d not in dims]
    if missing:
        raise ValueError(f"{path.name}: dimensions {missing} are missing; keep the ids {DIMENSIONS}")
    for d in DIMENSIONS:
        if sorted(dims[d]["bands"]) != [str(b) for b in range(6)]:
            raise ValueError(f"{path.name}: '{d}' needs band descriptors for 0, 1, 2, 3, 4 and 5")
    return key


KEY = _load_key()
_DIMS = {d["id"]: d for d in KEY["dimensions"]}
LABELS = {d: _DIMS[d]["label"] for d in DIMENSIONS}
BANDS = {d: {int(b): t for b, t in _DIMS[d]["bands"].items()} for d in DIMENSIONS}
LEARNER = KEY.get("learner", "")  # who wrote the essays, told to every examiner


def band_table(dim: str) -> str:
    return "\n".join(f"Band {b}: {BANDS[dim][b]}" for b in range(5, -1, -1))


def full_key() -> str:
    return "\n\n".join(f"{LABELS[d]} (25%)\n{band_table(d)}" for d in DIMENSIONS)


ABSOLUTE_MIN_WORDS = 20  # below this it is not an essay


def word_count(text: str) -> int:
    return len([w for w in text.split() if any(c.isalnum() for c in w)])


def word_range(topic: str) -> tuple[int, int] | None:
    """Word range written in the topic, e.g. 'Write 140 - 190 words' -> (140, 190). None if the topic gives none."""
    m = re.search(r"(\d{2,4})\s*(?:-|–|—|to)\s*(\d{2,4})\s*words", topic or "", re.I)
    if not m:
        return None
    lo, hi = sorted((int(m.group(1)), int(m.group(2))))
    return lo, hi


def length_problem(topic: str, words: int) -> str | None:
    """Reason to refuse the essay, or None. Only the minimum of the topic's range blocks; too long is left to the examiners."""
    if words < ABSOLUTE_MIN_WORDS:
        return f"at least {ABSOLUTE_MIN_WORDS} words (has {words})"
    r = word_range(topic)
    if r and words < r[0]:
        return f"at least {r[0]} words, as the topic asks (has {words})"
    return None


MAX_POINTS = 20


def swiss_grade(points: float, max_points: int = MAX_POINTS) -> float:
    """Swiss 1-6 scale: ((points made * 5) / maximum points) + 1, rounded to 0.1.
    To use another scale, change this function (the rest of the app calls only this)."""
    from decimal import ROUND_HALF_UP, Decimal
    exact = Decimal(str(points)) * 5 / Decimal(max_points) + 1
    return float(exact.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))

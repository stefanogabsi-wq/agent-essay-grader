"""Marking key and grade maths.

The key has exactly four parts, one AI examiner per part. Their ids are fixed internally
(content, communicative, organisation, language); everything a teacher sees is editable:
part label, description, the six band descriptors (0-5), the weight of each part (must add up to 100),
the learner sentence, the key name and how the grade is rounded.

Where the active key comes from (first that exists wins):
  1. data/marking_key.json   saved by the teacher in the app (PUT /api/key)
  2. RUBRIC_FILE             path set in .env (older setups)
  3. rubric.json             shipped default (Cambridge B2 English)
Ready-made starting points live in keys/*.json.

The active key is read again for every new essay (load_key). A run stores a copy of the key it started with
in its state, so saving a new key never changes an essay that is already being marked.

Grade (Swiss 1-6): grade = 1 + 5 * weighted score, where weighted score = sum(weight% * band/5) / 100.
With equal weights this is the familiar (points * 5 / 20) + 1. The grade is then rounded to one decimal,
a quarter or a half, as the key says.
"""
from __future__ import annotations

import copy
import json
import os
import re
import tempfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

HERE = Path(__file__).parent
DIMENSIONS = ["content", "communicative", "organisation", "language"]
BAND_MAX = 5
MAX_POINTS = BAND_MAX * len(DIMENSIONS)  # 20: raw band points, shown when the weights are equal

# Where the teacher's own key is saved. Module-level so tests (and a future data folder setting) can point elsewhere.
# Follows ESSAY_DATA_DIR like documents.DATA, so the installed app keeps the key with the teacher's other work.
KEY_FILE = (Path(os.environ["ESSAY_DATA_DIR"]).expanduser() if os.environ.get("ESSAY_DATA_DIR") else HERE / "data") \
    / "marking_key.json"
KEYS_DIR = HERE / "keys"

ROUNDINGS = {"decimal": Decimal("0.1"), "quarter": Decimal("0.25"), "half": Decimal("0.5")}
ROUNDING_TEXT = {"decimal": "rounded to one decimal", "quarter": "rounded to the nearest quarter",
                 "half": "rounded to the nearest half"}
DEFAULT_ROUNDING = "half"
DEFAULT_WEIGHT = 25

# Limits used by validate_key (characters).
LIMITS = {"name": 120, "language": 40, "credit": 400, "about": 600, "learner": 400, "based_on": 40,
          "label": 60, "description": 400, "band": 600}
MIN_WEIGHT, MAX_WEIGHT = 5, 85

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
# Stable Excel column names per part, so renaming a part never splits the progress workbook into new columns.
EXCEL_COLUMNS = {
    "content": "Content",
    "communicative": "Communicative Achievement",
    "organisation": "Organisation",
    "language": "Language",
}


class KeyValidationError(ValueError):
    """The marking key is not valid. .errors lists every problem in plain English."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))



# ---------------- validation ----------------
def _text(v, field: str, errors: list[str], limit: int, required: bool = True) -> str:
    if v is None:
        v = ""
    if not isinstance(v, str):
        errors.append(f"{field} must be text")
        return ""
    v = v.strip()
    if required and not v:
        errors.append(f"{field} is empty")
    if len(v) > limit:
        errors.append(f"{field} is longer than {limit} characters ({len(v)})")
    return v


def validate_key(raw, *, fill_defaults: bool = False) -> dict:
    """Check a marking key and return it cleaned (parts in fixed order, text trimmed, unknown fields dropped).

    Strict by default, for keys sent by the app: exactly the four parts, six bands each, whole-number weights
    that add up to 100, a known rounding. With fill_defaults=True (keys read from files written before weights
    existed) missing weights become 25 each, a missing rounding becomes 'half' and a missing description is empty.
    Raises KeyValidationError listing every problem."""
    errors: list[str] = []
    if not isinstance(raw, dict):
        raise KeyValidationError(["the marking key must be a JSON object"])
    out: dict = {
        "name": _text(raw.get("name"), "Key name", errors, LIMITS["name"], required=not fill_defaults) or "Marking key",
        "language": _text(raw.get("language"), "Essay language", errors, LIMITS["language"], required=False),
        "credit": _text(raw.get("credit"), "Credit", errors, LIMITS["credit"], required=False),
        "about": _text(raw.get("about"), "About", errors, LIMITS["about"], required=False),
        "learner": _text(raw.get("learner"), "Learner sentence", errors, LIMITS["learner"], required=False),
    }
    if raw.get("based_on"):
        out["based_on"] = _text(raw.get("based_on"), "Based on", errors, LIMITS["based_on"], required=False)

    rounding = raw.get("rounding")
    if rounding is None and fill_defaults:
        rounding = DEFAULT_ROUNDING
    if not isinstance(rounding, str) or rounding not in ROUNDINGS:
        errors.append(f"Rounding must be one of {', '.join(ROUNDINGS)}")
        rounding = DEFAULT_ROUNDING
    out["rounding"] = rounding

    dims = raw.get("dimensions")
    if not isinstance(dims, list):
        raise KeyValidationError(errors + ["the key needs a list of four parts ('dimensions')"])
    by_id: dict[str, dict] = {}
    for d in dims:
        if not isinstance(d, dict) or d.get("id") not in DIMENSIONS:
            errors.append(f"unknown part {d.get('id') if isinstance(d, dict) else d!r}; the part ids are {', '.join(DIMENSIONS)}")
            continue
        if d["id"] in by_id:
            errors.append(f"part '{d['id']}' appears twice")
            continue
        by_id[d["id"]] = d
    missing = [i for i in DIMENSIONS if i not in by_id]
    if missing:
        errors.append(f"parts missing: {', '.join(missing)}; the key needs exactly four parts")

    clean_dims, total = [], 0
    for i in DIMENSIONS:
        d = by_id.get(i)
        if d is None:
            continue
        name = f"Part '{i}'"
        label = _text(d.get("label"), f"{name} label", errors, LIMITS["label"])
        desc = _text(d.get("description"), f"{name} description", errors, LIMITS["description"], required=False)
        w = d.get("weight")
        if w is None and fill_defaults:
            w = DEFAULT_WEIGHT
        if isinstance(w, float) and w.is_integer():
            w = int(w)
        if isinstance(w, bool) or not isinstance(w, int):
            errors.append(f"{label or name} weight must be a whole number of percent")
            w = 0
        elif not MIN_WEIGHT <= w <= MAX_WEIGHT:
            errors.append(f"{label or name} weight must be between {MIN_WEIGHT}% and {MAX_WEIGHT}% (is {w}%)")
        total += w
        bands_raw = d.get("bands")
        bands: dict[str, str] = {}
        if not isinstance(bands_raw, dict):
            errors.append(f"{label or name} needs band descriptors for 0, 1, 2, 3, 4 and 5")
        else:
            keys = sorted(str(k) for k in bands_raw)
            if keys != [str(b) for b in range(BAND_MAX + 1)]:
                errors.append(f"{label or name} needs exactly the bands 0, 1, 2, 3, 4 and 5")
            for b in range(BAND_MAX + 1):
                v = bands_raw.get(str(b), bands_raw.get(b))
                bands[str(b)] = _text(v, f"{label or name} band {b}", errors, LIMITS["band"])
        clean_dims.append({"id": i, "label": label, "description": desc, "weight": w,
                           "bands": {str(b): bands.get(str(b), "") for b in range(BAND_MAX, -1, -1)}})
    if not missing and total != 100:
        errors.append(f"the weights add up to {total}%; they must add up to 100%")
    if errors:
        raise KeyValidationError(errors)
    out["dimensions"] = clean_dims
    return out


# ---------------- loading and saving ----------------
def default_path() -> Path:
    return Path(os.environ.get("RUBRIC_FILE") or HERE / "rubric.json")


def _read(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_default_key() -> dict:
    """The shipped key (rubric.json) or the file named in RUBRIC_FILE. Older files without weights or rounding
    get 25% each and 'half'."""
    path = default_path()
    try:
        return validate_key(_read(path), fill_defaults=True)
    except KeyValidationError as e:
        raise ValueError(f"{path.name}: {e}") from None


def saved_key() -> dict | None:
    """The teacher's saved key, or None if there is none or it cannot be read."""
    try:
        if KEY_FILE.is_file():
            return validate_key(_read(KEY_FILE), fill_defaults=True)
    except (OSError, ValueError):
        return None
    return None


def key_source() -> str:
    """'saved' when the teacher's own key is active, 'default' otherwise, 'default (saved key unreadable)' on a bad file."""
    if not KEY_FILE.is_file():
        return "default"
    return "saved" if saved_key() is not None else "default (saved key unreadable)"


def load_key() -> dict:
    """The key to use for the next essay. Read from disk every time, so a saved key works without a restart."""
    return saved_key() or load_default_key()


def save_key(raw) -> dict:
    """Validate strictly and save as the active key. Returns the cleaned key. Writes atomically."""
    key = validate_key(raw)
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=KEY_FILE.parent, prefix=".marking_key.", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(key, f, ensure_ascii=False, indent=2)
        os.replace(tmp, KEY_FILE)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return key


def list_templates() -> list[dict]:
    """Ready keys in keys/: id, name, language, about."""
    out = []
    for p in sorted(KEYS_DIR.glob("*.json")):
        try:
            k = validate_key(_read(p), fill_defaults=True)
        except (OSError, ValueError):
            continue
        out.append({"id": p.stem, "name": k["name"], "language": k["language"], "about": k["about"],
                    "credit": k["credit"]})
    return out


def load_template(template_id: str) -> dict:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", template_id or ""):
        raise FileNotFoundError(template_id)
    p = KEYS_DIR / f"{template_id}.json"
    if not p.is_file():
        raise FileNotFoundError(template_id)
    k = validate_key(_read(p), fill_defaults=True)
    k["based_on"] = template_id
    return k


def reset_key(template_id: str | None = None) -> dict:
    """Start again from a ready key (saved as the active key), or with no template remove the saved key
    so the default (rubric.json / RUBRIC_FILE) is used again."""
    if template_id:
        return save_key(load_template(template_id))
    KEY_FILE.unlink(missing_ok=True)
    return load_default_key()


def legacy_key() -> dict:
    """Key for runs started before keys were stored in the run: the default key with equal weights and
    one-decimal rounding, which is exactly how those runs were graded."""
    k = load_default_key()
    for d in k["dimensions"]:
        d["weight"] = DEFAULT_WEIGHT
    k["rounding"] = "decimal"
    return k


def snapshot(key: dict | None = None) -> dict:
    """A deep copy of a key to store in a run's state."""
    return copy.deepcopy(key if key is not None else load_key())


def key_of(state: dict | None) -> dict:
    """The key a run was started with (its snapshot), or legacy_key() for older runs."""
    k = (state or {}).get("key")
    return k if isinstance(k, dict) and k.get("dimensions") else legacy_key()


# ---------------- reading a key ----------------
def _dims(key: dict) -> dict:
    return {d["id"]: d for d in key["dimensions"]}


def labels(key: dict | None = None) -> dict:
    key = key or load_key()
    return {d: _dims(key)[d]["label"] for d in DIMENSIONS}


def weights(key: dict | None = None) -> dict:
    key = key or load_key()
    return {d: int(_dims(key)[d].get("weight", DEFAULT_WEIGHT)) for d in DIMENSIONS}


def equal_weights(key: dict | None = None) -> bool:
    return len(set(weights(key).values())) == 1


def bands(key: dict | None = None) -> dict:
    key = key or load_key()
    return {d: {int(b): t for b, t in _dims(key)[d]["bands"].items()} for d in DIMENSIONS}


def band_table(dim: str, key: dict | None = None) -> str:
    b = bands(key)[dim]
    return "\n".join(f"Band {n}: {b[n]}" for n in range(BAND_MAX, -1, -1))


def full_key(key: dict | None = None) -> str:
    key = key or load_key()
    lab, w, ds = labels(key), weights(key), _dims(key)
    parts = []
    for d in DIMENSIONS:
        head = f"{lab[d]} ({w[d]}% of the grade)"
        if ds[d].get("description"):
            head += f": {ds[d]['description']}"
        parts.append(f"{head}\n{band_table(d, key)}")
    return "\n\n".join(parts)


def info(key: dict | None = None) -> dict:
    """Short description of a key for the app: name, parts with label and weight, rounding."""
    key = key or load_key()
    lab, w = labels(key), weights(key)
    return {"key": key.get("name", ""), "credit": key.get("credit", ""), "language": key.get("language", ""),
            "rounding": key.get("rounding", DEFAULT_ROUNDING), "equal_weights": equal_weights(key),
            "dimensions": [{"id": d, "label": lab[d], "weight": w[d]} for d in DIMENSIONS]}


# ---------------- grade maths ----------------
def round_grade(value, rounding: str = DEFAULT_ROUNDING) -> float:
    """Round a 1-6 grade to one decimal, a quarter or a half (halves go up: 4.25 -> 4.5 with 'half')."""
    step = ROUNDINGS.get(rounding)
    if step is None:
        raise ValueError(f"rounding must be one of {', '.join(ROUNDINGS)}")
    v = Decimal(str(value))
    r = (v / step).quantize(Decimal(1), rounding=ROUND_HALF_UP) * step
    return float(min(Decimal(6), max(Decimal(1), r)))


def grade_for(scores: dict, key: dict | None = None) -> dict:
    """Points, weighted percentage and Swiss grade for four bands (0-5) under a key.

    points  = sum of bands (out of 20, meaningful when the weights are equal)
    percent = weighted score in % (equals points / 20 * 100 with equal weights)
    grade   = 1 + 5 * percent / 100, rounded as the key says"""
    key = key or load_key()
    w = weights(key)
    s = {d: max(0, min(BAND_MAX, int(scores.get(d, 0) or 0))) for d in DIMENSIONS}
    weighted = sum(Decimal(w[d]) * Decimal(s[d]) for d in DIMENSIONS) / Decimal(BAND_MAX)  # 0..100
    exact = 1 + 5 * weighted / 100
    rounding = key.get("rounding", DEFAULT_ROUNDING)
    pct = float(weighted.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    return {"points": sum(s.values()), "max_points": MAX_POINTS, "percent": int(pct) if pct.is_integer() else pct,
            "exact": float(exact.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)),
            "grade": round_grade(exact, rounding), "rounding": rounding, "equal_weights": equal_weights(key)}


def grade_formula(key: dict | None = None) -> str:
    """One plain-English line describing how the grade is computed."""
    key = key or load_key()
    how = ROUNDING_TEXT.get(key.get("rounding", DEFAULT_ROUNDING), "")
    if equal_weights(key):
        return f"Grade = (points × 5 / {MAX_POINTS}) + 1, {how}"
    return f"Grade = 1 + 5 × weighted score, {how}"


def swiss_grade(points: float, max_points: int = MAX_POINTS, rounding: str = "decimal") -> float:
    """Swiss 1-6 scale from raw points with equal weights: ((points * 5) / max_points) + 1.
    Kept for older callers; new code uses grade_for(scores, key)."""
    exact = Decimal(str(points)) * 5 / Decimal(max_points) + 1
    return round_grade(exact, rounding)


# ---------------- essay length ----------------
ABSOLUTE_MIN_WORDS = 20  # below this it is not an essay


def word_count(text: str) -> int:
    return len([w for w in text.split() if any(c.isalnum() for c in w)])


def word_range(topic: str) -> tuple[int, int] | None:
    """Word range written in the topic, e.g. 'Write 140 - 190 words' -> (140, 190). None if the topic gives none.
    Also understands Wörter / mots / parole, and 'entre 150 et 180 mots', 'tra 120 e 150 parole'."""
    m = re.search(r"(\d{2,4})\s*(?:-|–|—|to|bis|à|a|and|und|et|ed|e)\s*(\d{2,4})\s*(?:words|wörter|worte|mots|parole)", topic or "", re.I)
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


# ---------------- backwards compatibility ----------------
# Older code reads rubric.KEY / LABELS / BANDS / LEARNER. They now reflect the active key at the moment they are read.
# Note: `from rubric import LABELS` copies the value once at import; call labels() for the current key.
def __getattr__(name: str):
    if name == "KEY":
        return load_key()
    if name == "LABELS":
        return labels()
    if name == "BANDS":
        return bands()
    if name == "LEARNER":
        return load_key().get("learner", "")
    if name == "WEIGHTS":
        return weights()
    raise AttributeError(f"module 'rubric' has no attribute {name!r}")


# Fail fast at start-up if the shipped key is broken, as before.
load_default_key()

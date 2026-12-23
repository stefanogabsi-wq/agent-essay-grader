"""Read and write the app's settings in the local .env file (the same file the app already uses).

- Only the keys in KNOWN_KEYS can be written. Every other line, comment and blank line is kept as it is.
- Writes are atomic (temporary file + rename) and the file is made readable by its owner only.
- `apply()` also updates os.environ, so the running app uses the new settings without a restart.
- Secrets (API keys) are write-only: nothing here returns them; `key_status()` says only whether one is set.
"""
from __future__ import annotations

import os
import re
import tempfile
import threading
from pathlib import Path

ENV_PATH = Path(os.environ.get("ESSAY_ENV_FILE") or Path(__file__).with_name(".env"))

SECRET_KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "MISTRAL_API_KEY", "AZURE_OPENAI_API_KEY")
KNOWN_KEYS = ("AI_PROVIDER", "AI_MODEL_TIER", "AI_MODEL", *SECRET_KEYS, "AZURE_OPENAI_ENDPOINT",
              "AZURE_OPENAI_DEPLOYMENT", "AZURE_OPENAI_API_VERSION", "SUPPORT_EMAIL", "UI_LANGUAGE")

_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
_QUOTES = "\"'“”‘’"
_lock = threading.Lock()


def _clean(v: str) -> str:
    return v.strip().strip(_QUOTES).strip()


def read(path: Path | None = None) -> dict[str, str]:
    """All KEY=value pairs in the file (comments skipped). Callers must not send secret values anywhere."""
    p = path or ENV_PATH
    out: dict[str, str] = {}
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = _LINE.match(line)
        if m:
            out[m.group(1)] = _clean(m.group(2))
    return out


def _format(key: str, value: str) -> str:
    if any(c in value for c in "\n\r"):
        raise ValueError(f"{key}: line breaks are not allowed")
    if value and (re.search(r"\s|#|['\"]", value)):
        value = '"' + value.replace('"', "") + '"'
    return f"{key}={value}"


def write(updates: dict[str, str | None], path: Path | None = None) -> None:
    """Set (str) or remove (None) known keys in the file, keeping every other line. Empty string = set but empty."""
    p = path or ENV_PATH
    bad = [k for k in updates if k not in KNOWN_KEYS]
    if bad:
        raise ValueError(f"Not a setting this app can change: {', '.join(bad)}")
    with _lock:
        lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
        done: set[str] = set()
        out: list[str] = []
        for line in lines:
            m = None if line.lstrip().startswith("#") else _LINE.match(line)
            k = m.group(1) if m else None
            if k in updates:
                if k in done:  # a duplicate line would shadow the new value: drop it
                    continue
                done.add(k)
                if updates[k] is not None:
                    out.append(_format(k, updates[k]))
                continue
            out.append(line)
        new = [k for k, v in updates.items() if k not in done and v is not None]
        if new:
            if out and out[-1].strip():
                out.append("")
            out += [_format(k, updates[k]) for k in new]
        text = "\n".join(out) + "\n"
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".env.", dir=p.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.chmod(tmp, 0o600)
            os.replace(tmp, p)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


def apply(updates: dict[str, str | None], path: Path | None = None) -> None:
    """Write to the file and to os.environ, so the change takes effect immediately."""
    write(updates, path)
    for k, v in updates.items():
        if v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
        if k == "ANTHROPIC_API_KEY" and v:
            os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)  # same rule as llm.load_env_file


def key_status() -> dict[str, bool]:
    """Which secret keys are set (in the running app). Never the keys themselves."""
    return {k: bool((os.environ.get(k) or "").strip()) for k in SECRET_KEYS}

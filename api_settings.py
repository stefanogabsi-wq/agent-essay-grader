"""Settings API: choose the AI provider and model, paste a key, test it.

    GET  /api/settings       providers, models per tier, cost estimates, which keys are set, the current choice
    POST /api/settings       save (keys are write-only: send one to set it, never read back)
    POST /api/settings/test  ONE tiny real call to check a key (saved, or pasted but not yet saved)

Include it in office_server.py with `app.include_router(api_settings.router)`.
The app listens on 127.0.0.1 only; on top of that, requests that change settings must come from the app's own
pages (Host and Origin are checked), so a web page in another tab cannot rewrite the .env file.
"""
from __future__ import annotations

import asyncio
import ipaddress
import os
import re
from typing import Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError, field_validator

import providers
import settings_store

router = APIRouter()

UI_LANGUAGES = {"en": "English", "de": "Deutsch", "fr": "Français", "it": "Italiano"}
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,119}$")
_KEY_RE = re.compile(r"^[\x21-\x7e]{16,400}$")  # printable ASCII, no spaces
_EMAIL_RE = re.compile(r"^[^@\s<>\"']{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")
_API_VERSION_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}(-preview)?|v1|preview|latest)$")
TEST_TIMEOUT = 30


def _host_only(h: str) -> str:
    h = (h or "").strip().lower()
    if h.startswith("["):
        return h[: h.find("]") + 1]
    return h.rsplit(":", 1)[0] if h.count(":") == 1 else h


WRONG_HOST = "The app only answers on this computer."
WRONG_ORIGIN = "Only the app's own pages can do this."


def host_is_local(headers) -> bool:
    """False when the page was opened under another name (DNS rebinding)."""
    host = _host_only(headers.get("host", ""))
    return not host or host in _LOCAL_HOSTS


def origin_is_local(headers) -> bool:
    """False when another website sent the request. 'null' (a sandboxed frame on any site) counts as another website;
    no Origin at all (curl, tests) is fine."""
    origin = headers.get("origin")
    if not origin:
        return True
    try:
        return (urlparse(origin).hostname or "").lower() in {"localhost", "127.0.0.1", "::1"}
    except ValueError:
        return False


def is_local(headers) -> bool:
    return host_is_local(headers) and origin_is_local(headers)


def local_only(request: Request) -> None:
    """Refuse requests that do not come from the app itself (DNS rebinding, cross-site form posts)."""
    if not host_is_local(request.headers):
        raise HTTPException(403, WRONG_HOST)
    if not origin_is_local(request.headers):
        raise HTTPException(403, WRONG_ORIGIN)


# ---------------------------------------------------------------- validation helpers
def clean_key(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip().strip("\"'“”‘’").strip()
    if not v:
        return None
    if not _KEY_RE.match(v):
        raise ValueError("That does not look like an API key: paste it again, without spaces or line breaks.")
    return v


def clean_endpoint(v: str | None) -> str | None:
    if v is None or not v.strip():
        return None
    v = v.strip().rstrip("/")
    if len(v) > 300:
        raise ValueError("The Azure endpoint is too long: copy only the address, like https://your-school.openai.azure.com")
    u = urlparse(v)
    if u.scheme != "https" or not u.hostname:
        raise ValueError("The Azure endpoint must start with https://")
    if u.username or u.password or u.query or u.fragment:
        raise ValueError("The Azure endpoint must be a plain address like https://your-school.openai.azure.com")
    host = u.hostname.lower()
    try:
        ipaddress.ip_address(host)
        raise ValueError("The Azure endpoint must be a name like your-school.openai.azure.com, not a number address.")
    except ValueError as e:
        if "Azure endpoint" in str(e):
            raise
    if host in _LOCAL_HOSTS or "." not in host:
        raise ValueError("The Azure endpoint must be your school's Azure address.")
    return f"https://{u.netloc}{u.path}"


class SettingsIn(BaseModel):
    provider: Literal["anthropic", "openai", "gemini", "mistral", "azure"] | None = None
    tier: Literal["best", "lower", "custom"] | None = None
    model: str | None = Field(None, description="Advanced: any model name (used when tier is custom)")
    api_key: str | None = Field(None, description="Key for the chosen provider. Write-only; empty keeps the saved key.")
    clear_key: bool = False
    azure_endpoint: str | None = None
    azure_deployment: str | None = None
    azure_api_version: str | None = None
    support_email: str | None = None
    ui_language: str | None = None

    @field_validator("model", "azure_deployment")
    @classmethod
    def _model(cls, v):
        if v is None or not v.strip():
            return None
        v = v.strip()
        if not _MODEL_RE.match(v):
            raise ValueError("Use only letters, digits and . _ - : / @ + (no spaces), at most 120 characters.")
        return v

    @field_validator("api_key")
    @classmethod
    def _key(cls, v):
        return clean_key(v)

    @field_validator("azure_endpoint")
    @classmethod
    def _endpoint(cls, v):
        return clean_endpoint(v)

    @field_validator("azure_api_version")
    @classmethod
    def _version(cls, v):
        if v is None or not v.strip():
            return None
        v = v.strip()
        if not _API_VERSION_RE.match(v):
            raise ValueError("The API version looks like 2024-10-21 (ask your school IT).")
        return v

    @field_validator("support_email")
    @classmethod
    def _email(cls, v):
        if v is None:
            return None
        v = v.strip()
        if v and not _EMAIL_RE.match(v):
            raise ValueError("That does not look like an email address.")
        return v

    @field_validator("ui_language")
    @classmethod
    def _ui(cls, v):
        if v is None or not v.strip():
            return None
        v = v.strip().lower()
        if v not in UI_LANGUAGES:
            raise ValueError(f"Choose one of: {', '.join(UI_LANGUAGES)}")
        return v


def parse_body(raw) -> SettingsIn:
    """Validate the form. Errors name the field and the problem but never repeat what was typed (it may be a key)."""
    if not isinstance(raw, dict):
        raise HTTPException(422, [{"field": "", "message": "Send the settings as a JSON object."}])
    try:
        return SettingsIn.model_validate(raw)
    except ValidationError as e:
        raise HTTPException(422, [{"field": ".".join(map(str, err["loc"])) or "",
                                   "message": str(err.get("ctx", {}).get("error") or err["msg"]).removeprefix("Value error, ")}
                                  for err in e.errors(include_input=False, include_url=False)])


# ---------------------------------------------------------------- GET
def settings_payload() -> dict:
    keys = settings_store.key_status()
    cur = providers.resolve()
    plist = []
    for pid, spec in providers.PROVIDERS.items():
        models = {tier: {"id": m["id"], "label": m["label"], "tier_label": providers.TIER_LABELS[tier],
                         "price_per_million": {"input": m["input"], "output": m["output"], "currency": providers.CURRENCY},
                         "estimate": providers.estimate(m)}
                  for tier, m in spec["models"].items()}
        key_set = keys.get(spec["key_env"], False)
        if pid == "anthropic" and not key_set:
            key_set = bool(os.environ.get("ANTHROPIC_AUTH_TOKEN"))
        plist.append({
            "id": pid, "label": spec["label"], "key_env": spec["key_env"], "key_set": key_set,
            "key_url": spec["key_url"], "key_hint": spec["key_hint"], "pricing_url": spec["pricing_url"],
            "models": models, "tiers": list(models) + ["custom"] if models else ["custom"],
            "needs": ["api_key", "azure_endpoint", "azure_deployment", "azure_api_version"] if pid == "azure" else ["api_key"],
            "estimate_note": None if models else "Your school's Azure contract sets the price; ask your school IT.",
        })
    known = providers.price_for(cur.provider, cur.model)
    reason = providers.demo_reason()
    return {
        "providers": plist,
        "tier_labels": providers.TIER_LABELS,
        "current": {
            "provider": cur.provider, "provider_label": providers.PROVIDERS[cur.provider]["label"],
            "tier": cur.tier, "model": cur.model,
            "custom_model": cur.model if cur.tier == "custom" and cur.provider != "azure" else "",
            "estimate": providers.estimate(known),
            "azure": {"endpoint": os.environ.get("AZURE_OPENAI_ENDPOINT", ""),
                      "deployment": os.environ.get("AZURE_OPENAI_DEPLOYMENT", ""),
                      "api_version": os.environ.get("AZURE_OPENAI_API_VERSION", "") or providers.AZURE_DEFAULT_API_VERSION},
        },
        "keys_set": keys,
        "demo": reason is not None, "demo_reason": reason,
        "estimate_note": providers.ESTIMATE_NOTE, "price_date": providers.PRICE_DATE, "currency": providers.CURRENCY,
        "calls_per_essay": providers.CALLS_PER_ESSAY, "class_size": providers.CLASS_SIZE,
        "support_email": os.environ.get("SUPPORT_EMAIL", ""),
        "ui_language": os.environ.get("UI_LANGUAGE", "") or "en", "ui_languages": UI_LANGUAGES,
    }


@router.get("/api/settings")
async def get_settings():
    return settings_payload()


# ---------------------------------------------------------------- POST save
def updates_for(body: SettingsIn) -> dict[str, str | None]:
    """Translate the form into .env changes. Only fields that were sent change anything."""
    provider = body.provider or providers.current_provider()
    changed = provider != providers.current_provider()
    u: dict[str, str | None] = {}
    if body.provider:
        u["AI_PROVIDER"] = body.provider
    if body.tier:
        if body.tier == "custom" and provider != "azure" and not (
                body.model or (not changed and (os.environ.get("AI_MODEL") or providers.resolve().tier == "custom"))):
            raise HTTPException(422, [{"field": "model", "message": "Type a model name for the advanced choice."}])
        u["AI_MODEL_TIER"] = body.tier
    elif changed:
        u["AI_MODEL_TIER"] = "best"
    if body.model is not None:
        u["AI_MODEL"] = body.model
    elif changed or body.tier in ("best", "lower"):
        u["AI_MODEL"] = None  # a stale name, or one from another provider, must not come back later
    key_env = providers.PROVIDERS[provider]["key_env"]
    if body.clear_key:
        u[key_env] = None
    elif body.api_key:
        u[key_env] = body.api_key
    if body.azure_endpoint is not None:
        u["AZURE_OPENAI_ENDPOINT"] = body.azure_endpoint
    if body.azure_deployment is not None:
        u["AZURE_OPENAI_DEPLOYMENT"] = body.azure_deployment
    if body.azure_api_version is not None:
        u["AZURE_OPENAI_API_VERSION"] = body.azure_api_version
    if body.support_email is not None:
        u["SUPPORT_EMAIL"] = body.support_email or None
    if body.ui_language is not None:
        u["UI_LANGUAGE"] = body.ui_language
    return u


@router.post("/api/settings", dependencies=[Depends(local_only)])
async def save_settings(raw: dict = Body(...)):
    body = parse_body(raw)
    u = updates_for(body)
    if u:
        try:
            settings_store.apply(u)
        except OSError:
            raise HTTPException(500, "Could not save the settings file. Check that the app folder is not read-only.")
        try:
            import llm
            llm.reset_client()
        except Exception:
            pass
    return {"saved": sorted(k for k in u if k not in settings_store.SECRET_KEYS)
                     + (["api_key"] if any(k in settings_store.SECRET_KEYS for k in u) else []),
            **settings_payload()}


# ---------------------------------------------------------------- POST test
@router.post("/api/settings/test", dependencies=[Depends(local_only)])
async def test_settings(raw: dict = Body(default_factory=dict)):
    """One tiny real call with the given (or saved) settings. Costs a fraction of a cent. Never echoes the key."""
    body = parse_body(raw)
    if os.environ.get("ESSAY_DEMO") == "1":
        return {"ok": False, "demo": True, "message": "Demo mode is on (ESSAY_DEMO=1), so no call was made."}
    override = {k: v for k, v in {
        "provider": body.provider, "tier": body.tier, "model": body.model, "api_key": body.api_key,
        "azure_endpoint": body.azure_endpoint, "azure_deployment": body.azure_deployment,
        "azure_api_version": body.azure_api_version}.items() if v}
    sel = providers.resolve(**override)
    label = providers.PROVIDERS[sel.provider]["label"]
    if not providers.has_credentials(sel):
        need = "a key, an endpoint and a deployment name" if sel.provider == "azure" else "a key"
        return {"ok": False, "message": f"Paste {need} for {label} first."}
    try:
        adapter = providers.make_adapter(sel)
        model = await asyncio.wait_for(adapter.ping(), TEST_TIMEOUT)
    except asyncio.TimeoutError:
        return {"ok": False, "provider": sel.provider, "model": sel.model,
                "message": "The provider did not answer within 30 seconds. Try again in a minute."}
    except Exception as e:  # noqa: BLE001 - every failure becomes a plain message, never a stack trace or key
        return {"ok": False, "provider": sel.provider, "model": sel.model, "message": providers.explain_error(e)}
    return {"ok": True, "provider": sel.provider, "model": sel.model,
            "message": f"It works: {label} answered with model {model}."}

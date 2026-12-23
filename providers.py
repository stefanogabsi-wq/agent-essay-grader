"""AI providers: which companies the app can talk to, their models, prices and one adapter per API style.

Teachers paste the key they already have and pick a provider. Everything here reads the current settings
from os.environ on every call, so a change saved from the settings page applies without a restart.

Adapters
- Anthropic (Claude): the anthropic SDK with structured outputs, exactly as before.
- OpenAI, Google Gemini, Mistral: the official openai SDK against each provider's OpenAI-compatible endpoint.
- Microsoft Azure OpenAI: openai.AsyncAzureOpenAI (endpoint + deployment name + key + api version).

Structured output for the OpenAI-compatible providers:
1. response_format json_schema (strict) built from the pydantic model;
2. if the provider or model rejects that, JSON mode with the schema written into the system prompt;
3. the answer is always validated with pydantic; one retry with the validation error if it does not fit.
"""
from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

# ---------------------------------------------------------------- catalogue
# Prices in US dollars per million tokens, standard (not batch) rates, read from each provider's official
# pricing page on PRICE_DATE. They change: the settings page shows them as an estimate with this date.
PRICE_DATE = "2026-12-22"
CURRENCY = "USD"

PROVIDERS: dict[str, dict[str, Any]] = {
    "anthropic": {
        "label": "Anthropic (Claude)",
        "kind": "anthropic",
        "key_env": "ANTHROPIC_API_KEY",
        "key_url": "https://platform.claude.com/settings/keys",
        "key_hint": "Starts with sk-ant-",
        "pricing_url": "https://platform.claude.com/docs/en/about-claude/pricing",
        "models": {
            "best": {"id": "claude-opus-5-5", "label": "Claude Opus 5.5", "input": 4.00, "output": 20.00},
            "lower": {"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5", "input": 2.00, "output": 10.00},
        },
    },
    "openai": {
        "label": "OpenAI (GPT)",
        "kind": "openai",
        "key_env": "OPENAI_API_KEY",
        "key_url": "https://platform.openai.com/api-keys",
        "key_hint": "Starts with sk-",
        "pricing_url": "https://developers.openai.com/api/docs/pricing",
        "base_url": None,  # SDK default
        "models": {
            "best": {"id": "gpt-6.3-astra", "label": "GPT-6.3 Astra", "input": 8.00, "output": 40.00},
            "lower": {"id": "gpt-6.2-sol", "label": "GPT-6.2 Sol", "input": 2.00, "output": 10.00},
        },
    },
    "gemini": {
        "label": "Google (Gemini)",
        "kind": "openai",
        "key_env": "GEMINI_API_KEY",
        "key_url": "https://aistudio.google.com/apikey",
        "key_hint": "Starts with AIza",
        "pricing_url": "https://aistudio.google.com/docs/pricing",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "models": {
            "best": {"id": "gemini-4-carbon", "label": "Gemini 4 Carbon", "input": 4.00, "output": 20.00},
            # Introductory price $0.75 / $3.75 ends 2026-12-31; the estimate uses the price from 2027-01-01.
            "lower": {"id": "gemini-3.8-flash", "label": "Gemini 3.8 Flash", "input": 1.50, "output": 7.50},
        },
    },
    "mistral": {
        "label": "Mistral (EU)",
        "kind": "openai",
        "key_env": "MISTRAL_API_KEY",
        "key_url": "https://console.mistral.ai/api-keys",
        "key_hint": "32 letters and digits",
        "pricing_url": "https://docs.mistral.ai/inference/pricing",
        "base_url": "https://api.mistral.ai/v1",
        "models": {
            "best": {"id": "mistral-large-latest", "label": "Mistral Large 4", "input": 0.70, "output": 2.10},
            "lower": {"id": "mistral-small-latest", "label": "Mistral Small 4", "input": 0.15, "output": 0.60},
        },
    },
    "azure": {
        "label": "Microsoft Azure OpenAI (school IT)",
        "kind": "azure",
        "key_env": "AZURE_OPENAI_API_KEY",
        "key_url": "https://portal.azure.com/#view/Microsoft_Azure_ProjectOxford/CognitiveServicesHub/~/OpenAI",
        "key_hint": "Ask your school IT for the key, endpoint and deployment name",
        "pricing_url": "https://azure.microsoft.com/pricing/details/cognitive-services/openai-service/",
        # The deployment chosen by school IT decides the model; tiers do not apply.
        "models": {},
    },
}
PROVIDER_IDS = list(PROVIDERS)
DEFAULT_PROVIDER = "anthropic"
TIERS = ("best", "lower", "custom")
TIER_LABELS = {"best": "Best quality", "lower": "Lower cost", "custom": "Advanced: any model name"}
AZURE_DEFAULT_API_VERSION = "2024-10-21"  # latest dated GA data-plane version; supports json_schema output

# Which reasoning-effort words each API style accepts (graph.py asks for low / medium / high).
EFFORT_PARAM = {"openai": True, "gemini": True, "mistral": False, "azure": True}

# ---------------------------------------------------------------- cost estimate
# One essay = 16 AI calls (graph.py): 4 examiners, 2 debate rounds x (1 chair + 4 replies), 1 master teacher
# proposal, 1 chart explanation. Tokens estimated from the prompts in graph.py with the Cambridge B2 key
# (about 950 tokens) and a 250-word essay (about 450 tokens); output includes the model's thinking.
CALL_PROFILE = [
    # (what, calls, input tokens per call, output tokens per call)
    ("examiner assessment", 4, 1_000, 2_000),
    ("chair question", 2, 2_500, 500),
    ("examiner reply", 8, 3_300, 450),
    ("master teacher proposal", 1, 3_500, 2_700),
    ("chart explanation", 1, 1_300, 600),
]
CALLS_PER_ESSAY = sum(c[1] for c in CALL_PROFILE)
TOKENS_IN = sum(c[1] * c[2] for c in CALL_PROFILE)
TOKENS_OUT = sum(c[1] * c[3] for c in CALL_PROFILE)
CLASS_SIZE = 25
ESTIMATE_NOTE = (f"Estimate only, based on prices published on {PRICE_DATE} and about {CALLS_PER_ESSAY} AI calls per essay "
                 f"(about {TOKENS_IN // 1000}k tokens in, {TOKENS_OUT // 1000}k out). Longer essays, sending an essay back "
                 "to the table, and price changes make it higher. Your provider's bill is what counts.")


def estimate(price: dict | None) -> dict | None:
    """Estimated cost per essay and per class of 25, in USD, for a model price {'input': $/M, 'output': $/M}."""
    if not price or price.get("input") is None:
        return None
    per_essay = (TOKENS_IN * price["input"] + TOKENS_OUT * price["output"]) / 1_000_000
    return {"per_essay": round(per_essay, 2), "per_class": round(per_essay * CLASS_SIZE, 2),
            "class_size": CLASS_SIZE, "currency": CURRENCY, "price_date": PRICE_DATE, "is_estimate": True}


def price_for(provider: str, model_id: str) -> dict | None:
    for m in PROVIDERS.get(provider, {}).get("models", {}).values():
        if m["id"] == model_id:
            return m
    return None


# ---------------------------------------------------------------- current selection (from os.environ)
@dataclass
class Selection:
    provider: str
    tier: str
    model: str  # model id sent to the API (Azure: the deployment name)
    api_key: str = field(default="", repr=False)
    base_url: str | None = None
    azure_endpoint: str = ""
    azure_deployment: str = ""
    azure_api_version: str = AZURE_DEFAULT_API_VERSION

    def fingerprint(self) -> tuple:
        return (self.provider, self.model, self.api_key, self.base_url, self.azure_endpoint,
                self.azure_deployment, self.azure_api_version)


def _env(name: str, env: dict | None = None) -> str:
    return ((env if env is not None else os.environ).get(name) or "").strip()


def current_provider(env: dict | None = None) -> str:
    p = _env("AI_PROVIDER", env).lower()
    return p if p in PROVIDERS else DEFAULT_PROVIDER


def current_tier(env: dict | None = None) -> str:
    t = _env("AI_MODEL_TIER", env).lower()
    if t in TIERS:
        return t
    # Older installs set ESSAY_MODEL for Claude: treat it as an explicit model choice.
    if current_provider(env) == "anthropic" and _env("ESSAY_MODEL", env) and not _env("AI_MODEL", env):
        return "custom"
    return "best"


def resolve(env: dict | None = None, **override) -> Selection:
    """The provider, model and credentials to use now. `override` lets the settings test use unsaved values."""
    provider = override.get("provider") or current_provider(env)
    if provider not in PROVIDERS:
        raise ValueError(f"Unknown provider: {provider}")
    spec = PROVIDERS[provider]
    same = provider == current_provider(env)
    tier = override.get("tier") or (current_tier(env) if same else "best")
    custom = override.get("model") or ((_env("AI_MODEL", env) or (_env("ESSAY_MODEL", env) if provider == "anthropic" else ""))
                                       if same else "")
    key = override.get("api_key") or _env(spec["key_env"], env)
    if provider == "azure":
        dep = override.get("azure_deployment") or _env("AZURE_OPENAI_DEPLOYMENT", env)
        return Selection(provider, "custom", dep, key,
                         azure_endpoint=override.get("azure_endpoint") or _env("AZURE_OPENAI_ENDPOINT", env),
                         azure_deployment=dep,
                         azure_api_version=override.get("azure_api_version") or _env("AZURE_OPENAI_API_VERSION", env)
                         or AZURE_DEFAULT_API_VERSION)
    if tier == "custom" and custom:
        model = custom
    else:
        tier = "lower" if tier == "lower" else "best"
        model = spec["models"][tier]["id"]
    return Selection(provider, tier, model, key, base_url=spec.get("base_url"))


def has_credentials(sel: Selection, env: dict | None = None) -> bool:
    if sel.provider == "anthropic":
        if sel.api_key or _env("ANTHROPIC_AUTH_TOKEN", env):
            return True
        # `ant auth login` profile: only its existence is checked, the folder is never read.
        return (Path.home() / ".config" / "anthropic").exists()
    if sel.provider == "azure":
        return bool(sel.api_key and sel.azure_endpoint and sel.azure_deployment)
    return bool(sel.api_key)


def demo_reason(env: dict | None = None) -> str | None:
    """Why the app runs in demo mode, or None when it uses a real AI."""
    if _env("ESSAY_DEMO", env) == "1":
        return "ESSAY_DEMO=1 is set"
    sel = resolve(env)
    if not has_credentials(sel, env):
        if sel.provider == "azure":
            return "Azure OpenAI needs a key, an endpoint and a deployment name"
        return f"no {PROVIDERS[sel.provider]['label']} key is saved"
    return None


# ---------------------------------------------------------------- JSON schema helpers
def strict_schema(model: type[BaseModel]) -> dict:
    """pydantic JSON schema made strict-mode friendly: $refs inlined, every property required,
    additionalProperties false, no defaults/titles that some providers reject."""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(copy.deepcopy(defs[node["$ref"].rsplit("/", 1)[-1]]))
            out = {k: walk(v) for k, v in node.items() if k not in ("title", "default")}
            if out.get("type") == "object" and "properties" in out:
                out["required"] = list(out["properties"])
                out["additionalProperties"] = False
            return out
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(raw)


def extract_json(text: str) -> str:
    """The JSON object inside a reply that may wrap it in ```json fences or a sentence."""
    t = (text or "").strip()
    if not t.startswith("{"):  # a fence inside a JSON string is part of the answer
        m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
        if m:
            t = m.group(1).strip()
    if not t.startswith("{"):
        a, b = t.find("{"), t.rfind("}")
        if a != -1 and b > a:
            t = t[a:b + 1]
    return t


class NoUsableOutput(RuntimeError):
    pass


# ---------------------------------------------------------------- adapters
class AnthropicAdapter:
    def __init__(self, sel: Selection, client=None):
        self.sel = sel
        if client is None:
            import anthropic
            client = anthropic.AsyncAnthropic(api_key=sel.api_key) if sel.api_key else anthropic.AsyncAnthropic()
        self.client = client

    async def parse(self, system: str, user: str, schema: type[T], effort: str = "medium", max_tokens: int = 16000) -> T:
        resp = await self.client.beta.messages.parse(
            model=self.sel.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_format=schema,
            output_config={"effort": effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            raise NoUsableOutput(f"model returned no usable output (stop_reason={resp.stop_reason})")
        return resp.parsed_output

    async def ping(self) -> str:
        await self.client.messages.create(model=self.sel.model, max_tokens=16,
                                          messages=[{"role": "user", "content": "Reply with the word OK."}])
        return self.sel.model


class OpenAICompatAdapter:
    """OpenAI, Gemini and Mistral through their OpenAI-compatible chat completions endpoints."""

    # (provider, model) pairs that rejected json_schema or reasoning_effort, so later calls skip straight to what works.
    no_schema: set = set()
    no_effort: set = set()

    def __init__(self, sel: Selection, client=None):
        self.sel = sel
        self.client = client or self._make_client()

    def _make_client(self):
        import openai
        return openai.AsyncOpenAI(api_key=self.sel.api_key, base_url=self.sel.base_url)

    @property
    def _key(self):
        return (self.sel.provider, self.sel.model)

    def _limit(self, n: int) -> dict:
        # OpenAI (and Azure) reasoning models want max_completion_tokens; Gemini and Mistral take max_tokens.
        return {"max_completion_tokens": n} if self.sel.provider in ("openai", "azure") else {"max_tokens": n}

    async def _create(self, messages: list, response_format: dict, effort: str, max_tokens: int):
        import openai
        kwargs = {"model": self.sel.model, "messages": messages, "response_format": response_format,
                  **self._limit(max_tokens)}
        use_effort = EFFORT_PARAM.get(self.sel.provider, False) and self._key not in self.no_effort
        if use_effort:
            kwargs["reasoning_effort"] = effort
        try:
            return await self.client.chat.completions.create(**kwargs)
        except (openai.BadRequestError, openai.UnprocessableEntityError) as e:
            # Gemini calls this feature "thinking"
            if use_effort and any(w in str(e).lower() for w in ("reasoning", "thinking", "effort")):
                OpenAICompatAdapter.no_effort.add(self._key)
                kwargs.pop("reasoning_effort")
                return await self.client.chat.completions.create(**kwargs)
            raise

    @staticmethod
    def _content(resp) -> str:
        msg = resp.choices[0].message
        if getattr(msg, "refusal", None):
            raise NoUsableOutput(f"model refused: {msg.refusal}")
        if not msg.content:
            raise NoUsableOutput(f"model returned no text (finish_reason={resp.choices[0].finish_reason})")
        return msg.content

    async def parse(self, system: str, user: str, schema: type[T], effort: str = "medium", max_tokens: int = 16000) -> T:
        import openai
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        sch = strict_schema(schema)
        if self._key not in self.no_schema:
            fmt = {"type": "json_schema", "json_schema": {"name": schema.__name__, "schema": sch, "strict": True}}
            try:
                resp = await self._create(messages, fmt, effort, max_tokens)
                text = self._content(resp)
                try:
                    return schema.model_validate_json(extract_json(text))
                except ValidationError as err:
                    return await self._retry(messages, text, err, schema, fmt, effort, max_tokens)
            except (openai.BadRequestError, openai.UnprocessableEntityError) as e:
                if not _schema_rejected(e):
                    raise
                OpenAICompatAdapter.no_schema.add(self._key)
        # JSON mode: the schema goes into the prompt, pydantic checks the result.
        messages[0] = {"role": "system", "content": system + "\n\nAnswer with one JSON object only, no other text. "
                       "It must match this JSON schema exactly (all fields required):\n" + json.dumps(sch)}
        fmt = {"type": "json_object"}
        resp = await self._create(messages, fmt, effort, max_tokens)
        text = self._content(resp)
        try:
            return schema.model_validate_json(extract_json(text))
        except ValidationError as err:
            return await self._retry(messages, text, err, schema, fmt, effort, max_tokens)

    async def _retry(self, messages, text, err, schema, fmt, effort, max_tokens):
        """One more try, telling the model what did not fit."""
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in err.errors()[:8])
        msgs = messages + [{"role": "assistant", "content": text},
                           {"role": "user", "content": f"That JSON does not match the schema ({problems}). "
                                                       "Send the corrected JSON object only."}]
        resp = await self._create(msgs, fmt, effort, max_tokens)
        try:
            return schema.model_validate_json(extract_json(self._content(resp)))
        except ValidationError as e2:
            raise NoUsableOutput(f"answer did not match the expected format twice: {e2.errors()[0]['msg']}") from e2

    async def ping(self) -> str:
        resp = await self.client.chat.completions.create(
            model=self.sel.model, messages=[{"role": "user", "content": "Reply with the word OK."}], **self._limit(16))
        return getattr(resp, "model", None) or self.sel.model


class AzureAdapter(OpenAICompatAdapter):
    def _make_client(self):
        import openai
        return openai.AsyncAzureOpenAI(api_key=self.sel.api_key, azure_endpoint=self.sel.azure_endpoint,
                                       azure_deployment=self.sel.azure_deployment, api_version=self.sel.azure_api_version)


def _schema_rejected(e: Exception) -> bool:
    s = str(e).lower()
    return any(w in s for w in ("response_format", "json_schema", "schema", "structured", "strict"))


def make_adapter(sel: Selection, client=None):
    kind = PROVIDERS[sel.provider]["kind"]
    if kind == "anthropic":
        return AnthropicAdapter(sel, client)
    if kind == "azure":
        return AzureAdapter(sel, client)
    return OpenAICompatAdapter(sel, client)


# ---------------------------------------------------------------- friendly errors for the key test
def explain_error(e: Exception) -> str:
    """Plain-English reason a call failed. Never includes the key."""
    name = type(e).__name__
    status = getattr(e, "status_code", None)
    if name == "AuthenticationError" or status == 401:
        return "The key was not accepted. Copy it again from your provider's website and paste it without spaces."
    if name == "PermissionDeniedError" or status == 403:
        return "The key works but is not allowed to use this model. Check the key's permissions or pick another model."
    if name == "NotFoundError" or status == 404:
        return "The model or deployment name was not found. Check the spelling, or choose another model."
    if name == "RateLimitError" or status == 429:
        return "The provider says you are over your limit or out of credit. Check billing on your provider's website."
    if name in ("APIConnectionError", "APITimeoutError", "ConnectError", "TimeoutException"):
        return "Could not reach the provider. Check your internet connection or your school's firewall."
    if name in ("BadRequestError", "UnprocessableEntityError") or status in (400, 422):
        return "The provider rejected the request. Check the model name (and for Azure the API version)."
    return "The call to the provider failed. Check the key, the model name and your internet connection."

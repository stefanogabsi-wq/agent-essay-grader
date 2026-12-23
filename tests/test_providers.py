"""Provider adapters, settings file and settings API. No network: every AI client is a mock.

    uv run python -m unittest tests.test_providers -v
"""
import asyncio
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

# Isolate from the real .env and the real home folder BEFORE the app modules are imported.
_TMP = tempfile.mkdtemp(prefix="essay-providers-test-")
os.environ["ESSAY_ENV_FILE"] = str(Path(_TMP) / ".env")
os.environ["HOME"] = _TMP
_PROVIDER_VARS = ["AI_PROVIDER", "AI_MODEL_TIER", "AI_MODEL", "ESSAY_MODEL", "ESSAY_DEMO", "ANTHROPIC_API_KEY",
                  "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "GEMINI_API_KEY", "MISTRAL_API_KEY", "AZURE_OPENAI_API_KEY",
                  "AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_DEPLOYMENT", "AZURE_OPENAI_API_VERSION", "SUPPORT_EMAIL",
                  "UI_LANGUAGE"]
for _v in _PROVIDER_VARS:
    os.environ.pop(_v, None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import openai  # noqa: E402

import api_settings  # noqa: E402
import llm  # noqa: E402
import providers  # noqa: E402
import settings_store  # noqa: E402

try:
    import httpx2 as _httpx  # what openai >= 3 uses for its errors
except ImportError:  # pragma: no cover
    import httpx as _httpx

FAKE_KEY = "sk-test-0123456789abcdefFAKEKEY"  # not a real key; never sent anywhere


def bad_request(msg: str) -> openai.BadRequestError:
    resp = _httpx.Response(400, request=_httpx.Request("POST", "https://example.invalid/v1/chat/completions"))
    return openai.BadRequestError(msg, response=resp, body=None)


def unprocessable(msg: str) -> openai.UnprocessableEntityError:
    resp = _httpx.Response(422, request=_httpx.Request("POST", "https://example.invalid/v1/chat/completions"))
    return openai.UnprocessableEntityError(msg, response=resp, body=None)


def auth_error() -> openai.AuthenticationError:
    resp = _httpx.Response(401, request=_httpx.Request("POST", "https://example.invalid/v1/chat/completions"))
    return openai.AuthenticationError("invalid api key", response=resp, body=None)


def chat_reply(content: str, refusal=None, finish="stop"):
    return SimpleNamespace(model="mock-model", choices=[
        SimpleNamespace(message=SimpleNamespace(content=content, refusal=refusal), finish_reason=finish)])


def fake_openai_client(*replies):
    create = mock.AsyncMock(side_effect=list(replies))
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))), create


GOOD_ASSESSMENT = {"score": 4, "band_justification": "Fits band 4.", "strengths": ["clear"], "improvements": ["more examples"],
                   "errors": [{"quote": "I goed", "comment": "Past tense: went.", "category": "tense"}]}


def run(coro):
    return asyncio.run(coro)


class EnvCase(unittest.TestCase):
    """Each test starts with no provider settings and an empty settings file."""

    def setUp(self):
        self._saved = {k: os.environ.get(k) for k in _PROVIDER_VARS}
        for k in _PROVIDER_VARS:
            os.environ.pop(k, None)
        settings_store.ENV_PATH.unlink(missing_ok=True)
        providers.OpenAICompatAdapter.no_schema.clear()
        providers.OpenAICompatAdapter.no_effort.clear()
        llm.reset_client()

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------------------------------------------------------------- catalogue and selection
class CatalogueTests(EnvCase):
    def test_five_providers_no_perplexity(self):
        self.assertEqual(set(providers.PROVIDERS), {"anthropic", "openai", "gemini", "mistral", "azure"})

    def test_anthropic_models(self):
        m = providers.PROVIDERS["anthropic"]["models"]
        self.assertEqual(m["best"]["id"], "claude-opus-5-5")
        self.assertEqual(m["lower"]["id"], "claude-sonnet-5-5")

    def test_every_tier_has_price_and_estimate(self):
        for pid, spec in providers.PROVIDERS.items():
            for tier, m in spec["models"].items():
                e = providers.estimate(m)
                self.assertGreater(e["per_essay"], 0, (pid, tier))
                self.assertAlmostEqual(e["per_class"], round(e["per_essay"] * 25, 2), delta=0.01 * 25)
                self.assertTrue(e["is_estimate"])
                self.assertEqual(e["price_date"], providers.PRICE_DATE)

    def test_sixteen_calls_per_essay(self):
        self.assertEqual(providers.CALLS_PER_ESSAY, 16)

    def test_lower_cost_is_cheaper(self):
        for pid, spec in providers.PROVIDERS.items():
            if spec["models"]:
                self.assertLess(providers.estimate(spec["models"]["lower"])["per_essay"],
                                providers.estimate(spec["models"]["best"])["per_essay"], pid)


class SelectionTests(EnvCase):
    def test_default_is_anthropic_best_and_demo_without_key(self):
        sel = providers.resolve()
        self.assertEqual((sel.provider, sel.tier, sel.model), ("anthropic", "best", "claude-opus-5-5"))
        self.assertTrue(llm.demo_mode())
        self.assertIn("key", llm.demo_reason())

    def test_key_turns_demo_off_and_essay_demo_forces_it(self):
        os.environ["ANTHROPIC_API_KEY"] = FAKE_KEY
        self.assertFalse(llm.demo_mode())
        os.environ["ESSAY_DEMO"] = "1"
        self.assertTrue(llm.demo_mode())

    def test_demo_follows_selected_provider_key(self):
        os.environ["ANTHROPIC_API_KEY"] = FAKE_KEY
        os.environ["AI_PROVIDER"] = "mistral"
        self.assertTrue(llm.demo_mode())  # the Anthropic key does not count for Mistral
        os.environ["MISTRAL_API_KEY"] = FAKE_KEY
        self.assertFalse(llm.demo_mode())

    def test_azure_needs_key_endpoint_and_deployment(self):
        os.environ.update(AI_PROVIDER="azure", AZURE_OPENAI_API_KEY=FAKE_KEY)
        self.assertTrue(llm.demo_mode())
        os.environ["AZURE_OPENAI_ENDPOINT"] = "https://school.openai.azure.com"
        self.assertTrue(llm.demo_mode())
        os.environ["AZURE_OPENAI_DEPLOYMENT"] = "grader-gpt"
        self.assertFalse(llm.demo_mode())
        self.assertEqual(llm.MODEL, "grader-gpt")
        self.assertEqual(providers.resolve().azure_api_version, providers.AZURE_DEFAULT_API_VERSION)

    def test_tiers_and_custom_model(self):
        os.environ.update(AI_PROVIDER="openai", AI_MODEL_TIER="lower")
        self.assertEqual(llm.MODEL, providers.PROVIDERS["openai"]["models"]["lower"]["id"])
        os.environ.update(AI_MODEL_TIER="custom", AI_MODEL="my-model-1")
        self.assertEqual(llm.MODEL, "my-model-1")
        os.environ["AI_MODEL_TIER"] = "best"
        self.assertEqual(llm.MODEL, providers.PROVIDERS["openai"]["models"]["best"]["id"])

    def test_legacy_essay_model_still_works_for_claude(self):
        os.environ["ESSAY_MODEL"] = "claude-sonnet-5-5"
        self.assertEqual(llm.MODEL, "claude-sonnet-5-5")

    def test_unknown_provider_falls_back(self):
        os.environ["AI_PROVIDER"] = "perplexity"
        self.assertEqual(providers.current_provider(), "anthropic")

    def test_override_for_unsaved_test(self):
        sel = providers.resolve(provider="gemini", api_key=FAKE_KEY)
        self.assertEqual(sel.model, providers.PROVIDERS["gemini"]["models"]["best"]["id"])
        self.assertEqual(sel.base_url, "https://generativelanguage.googleapis.com/v1beta/openai/")


# ---------------------------------------------------------------- schema helpers
class SchemaTests(unittest.TestCase):
    def test_strict_schema_inlines_refs_and_requires_all(self):
        s = providers.strict_schema(llm.Assessment)
        self.assertNotIn("$defs", json.dumps(s))
        self.assertNotIn("$ref", json.dumps(s))
        self.assertFalse(s["additionalProperties"])
        self.assertEqual(set(s["required"]), set(llm.Assessment.model_fields))
        item = s["properties"]["errors"]["items"]
        self.assertFalse(item["additionalProperties"])
        self.assertEqual(set(item["required"]), {"quote", "comment", "category"})

    def test_extract_json_from_fences(self):
        self.assertEqual(providers.extract_json('Here:\n```json\n{"a": 1}\n```'), '{"a": 1}')
        self.assertEqual(providers.extract_json('Sure! {"a": 1} hope it helps'), '{"a": 1}')
        fenced = '{"question": "Why ```x``` here?"}'
        self.assertEqual(providers.extract_json(fenced), fenced)


# ---------------------------------------------------------------- adapters
class AnthropicAdapterTests(EnvCase):
    def test_parse_uses_structured_outputs(self):
        parsed = llm.Assessment(**GOOD_ASSESSMENT)
        parse = mock.AsyncMock(return_value=SimpleNamespace(stop_reason="end_turn", parsed_output=parsed))
        client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))
        a = providers.make_adapter(providers.resolve(api_key=FAKE_KEY), client)
        self.assertIsInstance(a, providers.AnthropicAdapter)
        out = run(a.parse("sys", "user", llm.Assessment, effort="high"))
        self.assertEqual(out.score, 4)
        kw = parse.call_args.kwargs
        self.assertEqual(kw["model"], "claude-opus-5-5")
        self.assertIs(kw["output_format"], llm.Assessment)
        self.assertEqual(kw["output_config"], {"effort": "high"})

    def test_refusal_raises(self):
        parse = mock.AsyncMock(return_value=SimpleNamespace(stop_reason="refusal", parsed_output=None))
        client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))
        a = providers.make_adapter(providers.resolve(api_key=FAKE_KEY), client)
        with self.assertRaises(providers.NoUsableOutput):
            run(a.parse("s", "u", llm.Assessment))

    def test_ping_is_tiny(self):
        create = mock.AsyncMock(return_value=SimpleNamespace())
        client = SimpleNamespace(messages=SimpleNamespace(create=create))
        a = providers.make_adapter(providers.resolve(api_key=FAKE_KEY), client)
        run(a.ping())
        self.assertLessEqual(create.call_args.kwargs["max_tokens"], 16)


class OpenAICompatTests(EnvCase):
    def adapter(self, provider, *replies, **override):
        client, create = fake_openai_client(*replies)
        sel = providers.resolve(provider=provider, api_key=FAKE_KEY, **override)
        return providers.make_adapter(sel, client), create

    def test_openai_json_schema_success(self):
        a, create = self.adapter("openai", chat_reply(json.dumps(GOOD_ASSESSMENT)))
        out = run(a.parse("sys", "user", llm.Assessment, effort="medium"))
        self.assertEqual(out.errors[0].quote, "I goed")
        kw = create.call_args.kwargs
        self.assertEqual(kw["response_format"]["type"], "json_schema")
        self.assertTrue(kw["response_format"]["json_schema"]["strict"])
        self.assertEqual(kw["reasoning_effort"], "medium")
        self.assertIn("max_completion_tokens", kw)
        self.assertEqual(kw["messages"][0], {"role": "system", "content": "sys"})

    def test_mistral_sends_no_reasoning_effort_and_uses_max_tokens(self):
        a, create = self.adapter("mistral", chat_reply(json.dumps(GOOD_ASSESSMENT)))
        run(a.parse("s", "u", llm.Assessment))
        kw = create.call_args.kwargs
        self.assertNotIn("reasoning_effort", kw)
        self.assertIn("max_tokens", kw)
        self.assertEqual(kw["model"], "mistral-large-latest")

    def test_gemini_schema_rejected_falls_back_to_json_mode(self):
        a, create = self.adapter("gemini", bad_request("Invalid response_format: json_schema not supported"),
                                 chat_reply("```json\n" + json.dumps(GOOD_ASSESSMENT) + "\n```"))
        out = run(a.parse("sys", "u", llm.Assessment))
        self.assertEqual(out.score, 4)
        second = create.call_args_list[1].kwargs
        self.assertEqual(second["response_format"], {"type": "json_object"})
        self.assertIn("JSON schema", second["messages"][0]["content"])
        # remembered: the next call goes straight to JSON mode
        a2, create2 = self.adapter("gemini", chat_reply(json.dumps(GOOD_ASSESSMENT)))
        run(a2.parse("s", "u", llm.Assessment))
        self.assertEqual(create2.call_count, 1)
        self.assertEqual(create2.call_args.kwargs["response_format"], {"type": "json_object"})

    def test_invalid_json_gets_one_retry(self):
        a, create = self.adapter("openai", chat_reply('{"score": "four"}'), chat_reply(json.dumps(GOOD_ASSESSMENT)))
        out = run(a.parse("s", "u", llm.Assessment))
        self.assertEqual(out.score, 4)
        self.assertEqual(create.call_count, 2)
        retry_msgs = create.call_args_list[1].kwargs["messages"]
        self.assertEqual(retry_msgs[-2]["role"], "assistant")
        self.assertIn("does not match", retry_msgs[-1]["content"])

    def test_invalid_twice_raises(self):
        a, _ = self.adapter("openai", chat_reply("not json"), chat_reply('{"score": 1}'))
        with self.assertRaises(providers.NoUsableOutput):
            run(a.parse("s", "u", llm.Assessment))

    def test_reasoning_effort_rejected_is_dropped(self):
        a, create = self.adapter("openai", bad_request("Unsupported parameter: 'reasoning_effort'"),
                                 chat_reply(json.dumps(GOOD_ASSESSMENT)))
        run(a.parse("s", "u", llm.Assessment))
        self.assertNotIn("reasoning_effort", create.call_args_list[1].kwargs)
        self.assertEqual(create.call_args_list[1].kwargs["response_format"]["type"], "json_schema")

    def test_422_is_handled_like_400(self):
        with mock.patch.object(providers.OpenAICompatAdapter, "no_schema", set()):
            a, create = self.adapter("mistral", unprocessable("response_format json_schema is not supported"),
                                     chat_reply(json.dumps(GOOD_ASSESSMENT)))
            self.assertEqual(run(a.parse("s", "u", llm.Assessment)).score, 4)
            self.assertEqual(create.call_args_list[1].kwargs["response_format"], {"type": "json_object"})
        self.assertIn("rejected the request", providers.explain_error(unprocessable("x")))

    def test_gemini_thinking_rejected_drops_effort(self):
        with mock.patch.object(providers.OpenAICompatAdapter, "no_effort", set()), \
                mock.patch.object(providers.OpenAICompatAdapter, "no_schema", set()):
            a, create = self.adapter("gemini", bad_request("Thinking is not supported for this model"),
                                     chat_reply(json.dumps(GOOD_ASSESSMENT)))
            run(a.parse("s", "u", llm.Assessment))
            self.assertNotIn("reasoning_effort", create.call_args_list[1].kwargs)

    def test_refusal_raises(self):
        a, _ = self.adapter("openai", chat_reply(None, refusal="I can't help with that"))
        with self.assertRaises(providers.NoUsableOutput):
            run(a.parse("s", "u", llm.Assessment))

    def test_other_bad_request_is_not_swallowed(self):
        a, _ = self.adapter("openai", bad_request("model gpt-x does not exist"))
        with self.assertRaises(openai.BadRequestError):
            run(a.parse("s", "u", llm.Assessment))

    def test_real_clients_are_built_without_network(self):
        sel = providers.resolve(provider="mistral", api_key=FAKE_KEY)
        a = providers.make_adapter(sel)
        self.assertIn("api.mistral.ai", str(a.client.base_url))


class AzureTests(EnvCase):
    def sel(self):
        return providers.resolve(provider="azure", api_key=FAKE_KEY, azure_endpoint="https://school.openai.azure.com",
                                 azure_deployment="grader-gpt", azure_api_version="2024-10-21")

    def test_builds_async_azure_client(self):
        a = providers.make_adapter(self.sel())
        self.assertIsInstance(a, providers.AzureAdapter)
        self.assertIsInstance(a.client, openai.AsyncAzureOpenAI)
        self.assertIn("school.openai.azure.com", str(a.client.base_url))
        self.assertIn("grader-gpt", str(a.client.base_url))

    def test_parse_with_mock(self):
        client, create = fake_openai_client(chat_reply(json.dumps(GOOD_ASSESSMENT)))
        a = providers.make_adapter(self.sel(), client)
        out = run(a.parse("s", "u", llm.Assessment, effort="low"))
        self.assertEqual(out.score, 4)
        kw = create.call_args.kwargs
        self.assertEqual(kw["model"], "grader-gpt")
        self.assertIn("max_completion_tokens", kw)


class ExplainErrorTests(unittest.TestCase):
    def test_messages_are_plain_and_keyless(self):
        msg = providers.explain_error(auth_error())
        self.assertIn("not accepted", msg)
        self.assertNotIn(FAKE_KEY, msg)
        self.assertIn("model", providers.explain_error(bad_request("x")))


# ---------------------------------------------------------------- llm.ask wiring
class AskTests(EnvCase):
    def test_ask_uses_selected_adapter_and_language(self):
        os.environ.update(AI_PROVIDER="openai", OPENAI_API_KEY=FAKE_KEY)
        fake = SimpleNamespace(parse=mock.AsyncMock(return_value=llm.Assessment(**GOOD_ASSESSMENT)))
        with mock.patch.object(providers, "make_adapter", return_value=fake) as mk, \
                mock.patch.object(llm, "announce", mock.AsyncMock()):
            async def go():
                llm.LANGUAGE.set("Deutsch")
                return await llm.ask("content", "t", "SYSTEM", "USER", llm.Assessment, effort="low", demo=lambda: None)
            out = run(go())
        self.assertEqual(out.score, 4)
        self.assertEqual(mk.call_args.args[0].provider, "openai")
        system = fake.parse.call_args.args[0]
        self.assertTrue(system.startswith("SYSTEM") and "Deutsch" in system)
        self.assertEqual(fake.parse.call_args.kwargs["effort"], "low")

    def test_ask_in_demo_mode_makes_no_call(self):
        os.environ["ESSAY_DEMO"] = "1"
        with mock.patch.object(providers, "make_adapter") as mk, mock.patch.object(llm.asyncio, "sleep", mock.AsyncMock()), \
                mock.patch.object(llm, "announce", mock.AsyncMock()):
            out = run(llm.ask("content", "t", "s", "u", llm.Assessment, demo=lambda: "DEMO"))
        self.assertEqual(out, "DEMO")
        mk.assert_not_called()

    def test_client_rebuilt_when_settings_change(self):
        os.environ.update(AI_PROVIDER="openai", OPENAI_API_KEY=FAKE_KEY)
        a1 = llm._get_adapter()
        self.assertIs(llm._get_adapter(), a1)
        os.environ["AI_MODEL_TIER"] = "lower"
        self.assertIsNot(llm._get_adapter(), a1)

    def test_public_api_unchanged(self):
        for name in ("ask", "say", "announce", "record_action", "demo_mode", "demo_assessment", "demo_turn", "demo_chair",
                     "demo_proposal", "demo_viz", "MODEL", "DEFAULT_LANGUAGE", "LANGUAGE", "Assessment", "TableTurn",
                     "ChairTurn", "Proposal", "VizReview"):
            self.assertTrue(hasattr(llm, name), name)


# ---------------------------------------------------------------- settings file
class SettingsStoreTests(EnvCase):
    ORIGINAL = ("# my comment\nANTHROPIC_API_KEY=old-value-1234567890\nFEEDBACK_LANGUAGE=Deutsch\n\n"
                "# another\nRUBRIC_FILE=my-key.json\nAI_PROVIDER=anthropic\nAI_PROVIDER=openai\n")

    def test_preserves_unknown_lines_and_comments(self):
        p = settings_store.ENV_PATH
        p.write_text(self.ORIGINAL, encoding="utf-8")
        settings_store.write({"AI_PROVIDER": "mistral", "MISTRAL_API_KEY": "new-key-abcdefghijkl", "ANTHROPIC_API_KEY": None})
        text = p.read_text(encoding="utf-8")
        for keep in ("# my comment", "FEEDBACK_LANGUAGE=Deutsch", "# another", "RUBRIC_FILE=my-key.json"):
            self.assertIn(keep, text)
        self.assertNotIn("ANTHROPIC_API_KEY", text)
        self.assertEqual(text.count("AI_PROVIDER="), 1)  # duplicate dropped, first one updated in place
        self.assertLess(text.index("AI_PROVIDER=mistral"), text.index("MISTRAL_API_KEY"))  # updated in place
        self.assertTrue(text.rstrip().endswith("MISTRAL_API_KEY=new-key-abcdefghijkl"))
        self.assertEqual(settings_store.read()["AI_PROVIDER"], "mistral")
        self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)

    def test_rejects_unknown_keys_and_line_breaks(self):
        with self.assertRaises(ValueError):
            settings_store.write({"PATH": "/tmp"})
        with self.assertRaises(ValueError):
            settings_store.write({"AI_MODEL": "a\nESSAY_DEMO=1"})

    def test_apply_updates_environment(self):
        settings_store.apply({"AI_PROVIDER": "gemini", "GEMINI_API_KEY": FAKE_KEY})
        self.assertEqual(os.environ["AI_PROVIDER"], "gemini")
        self.assertFalse(llm.demo_mode())
        settings_store.apply({"GEMINI_API_KEY": None})
        self.assertNotIn("GEMINI_API_KEY", os.environ)
        self.assertTrue(llm.demo_mode())

    def test_llm_reads_file_written_by_store(self):
        settings_store.write({"AI_PROVIDER": "mistral", "MISTRAL_API_KEY": FAKE_KEY})
        llm.load_env_file()
        self.assertEqual(providers.current_provider(), "mistral")


# ---------------------------------------------------------------- settings API
class SettingsApiTests(EnvCase):
    def setUp(self):
        super().setUp()
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app = FastAPI()
        app.include_router(api_settings.router)
        self.c = TestClient(app, base_url="http://127.0.0.1:8000")

    def test_get_lists_providers_and_never_returns_keys(self):
        os.environ["ANTHROPIC_API_KEY"] = FAKE_KEY
        r = self.c.get("/api/settings")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(FAKE_KEY, r.text)
        self.assertNotIn(FAKE_KEY[:10], r.text)
        d = r.json()
        self.assertEqual([p["id"] for p in d["providers"]], ["anthropic", "openai", "gemini", "mistral", "azure"])
        self.assertTrue(d["keys_set"]["ANTHROPIC_API_KEY"])
        self.assertFalse(d["keys_set"]["OPENAI_API_KEY"])
        self.assertEqual(d["current"]["model"], "claude-opus-5-5")
        self.assertFalse(d["demo"])
        self.assertIn("Estimate", d["estimate_note"])
        self.assertEqual(d["providers"][0]["models"]["best"]["estimate"]["class_size"], 25)

    def test_save_then_get(self):
        r = self.c.post("/api/settings", json={"provider": "openai", "tier": "lower", "api_key": FAKE_KEY})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn(FAKE_KEY, r.text)
        self.assertIn("OPENAI_API_KEY=" + FAKE_KEY, settings_store.ENV_PATH.read_text())
        d = self.c.get("/api/settings").json()
        self.assertEqual(d["current"]["provider"], "openai")
        self.assertEqual(d["current"]["tier"], "lower")
        self.assertTrue(d["keys_set"]["OPENAI_API_KEY"])
        self.assertFalse(d["demo"])

    def test_empty_key_keeps_saved_key_and_clear_removes_it(self):
        self.c.post("/api/settings", json={"provider": "mistral", "api_key": FAKE_KEY})
        self.c.post("/api/settings", json={"provider": "mistral", "api_key": ""})
        self.assertTrue(self.c.get("/api/settings").json()["keys_set"]["MISTRAL_API_KEY"])
        self.c.post("/api/settings", json={"provider": "mistral", "clear_key": True})
        self.assertFalse(self.c.get("/api/settings").json()["keys_set"]["MISTRAL_API_KEY"])

    def test_bad_key_is_rejected_without_echo(self):
        bad = "sk-has a space-123456789"
        r = self.c.post("/api/settings", json={"provider": "openai", "api_key": bad})
        self.assertEqual(r.status_code, 422)
        self.assertNotIn("has a space", r.text)

    def test_azure_requires_https(self):
        r = self.c.post("/api/settings", json={"provider": "azure", "azure_endpoint": "http://school.openai.azure.com"})
        self.assertEqual(r.status_code, 422)
        self.assertIn("https", r.text)
        r = self.c.post("/api/settings", json={"provider": "azure", "azure_endpoint": "https://127.0.0.1"})
        self.assertEqual(r.status_code, 422)
        r = self.c.post("/api/settings", json={"provider": "azure", "azure_endpoint": "https://school.openai.azure.com/",
                                               "azure_deployment": "grader", "azure_api_version": "2024-10-21",
                                               "api_key": FAKE_KEY})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["current"]["azure"]["endpoint"], "https://school.openai.azure.com")
        self.assertFalse(r.json()["demo"])

    def test_validation(self):
        for body in ({"provider": "perplexity"}, {"tier": "cheap"}, {"tier": "custom", "model": "has space"},
                     {"support_email": "not-an-email"}, {"ui_language": "es"}, {"azure_api_version": "latest; rm"}):
            self.assertEqual(self.c.post("/api/settings", json=body).status_code, 422, body)
        self.assertEqual(self.c.post("/api/settings", json={"tier": "custom"}).status_code, 422)
        ok = self.c.post("/api/settings", json={"support_email": "it@school.ch", "ui_language": "de"})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["ui_language"], "de")

    def test_model_name_is_not_kept_for_another_provider(self):
        post = lambda b: self.c.post("/api/settings", json=b)  # noqa: E731
        self.assertEqual(post({"provider": "anthropic", "tier": "custom", "model": "claude-x"}).status_code, 200)
        self.assertEqual(post({"provider": "openai", "tier": "custom", "model": ""}).status_code, 422)
        cur = post({"provider": "openai"}).json()["current"]
        self.assertEqual((cur["provider"], cur["tier"]), ("openai", "best"))
        self.assertNotEqual(cur["model"], "claude-x")

    def test_older_model_setting_is_shown(self):
        with mock.patch.dict(os.environ, {"AI_PROVIDER": "anthropic", "ESSAY_MODEL": "claude-old"}):
            self.assertEqual(self.c.get("/api/settings").json()["current"]["custom_model"], "claude-old")

    def test_endpoint_length(self):
        r = self.c.post("/api/settings", json={"provider": "azure", "azure_endpoint": "https://a.b/" + "x" * 400})
        self.assertEqual(r.status_code, 422)

    def test_foreign_origin_and_host_are_refused(self):
        r = self.c.post("/api/settings", json={"provider": "openai"}, headers={"Origin": "https://evil.example"})
        self.assertEqual(r.status_code, 403)
        r = self.c.post("/api/settings", json={"provider": "openai"}, headers={"Host": "evil.example"})
        self.assertEqual(r.status_code, 403)
        r = self.c.post("/api/settings", json={"provider": "openai"}, headers={"Origin": "http://localhost:8000"})
        self.assertEqual(r.status_code, 200)

    def test_key_test_ok_with_mock(self):
        fake = SimpleNamespace(ping=mock.AsyncMock(return_value="gpt-6.2-sol"))
        with mock.patch.object(providers, "make_adapter", return_value=fake) as mk:
            r = self.c.post("/api/settings/test", json={"provider": "openai", "tier": "lower", "api_key": FAKE_KEY})
        d = r.json()
        self.assertTrue(d["ok"], d)
        self.assertNotIn(FAKE_KEY, r.text)
        self.assertEqual(mk.call_args.args[0].api_key, FAKE_KEY)
        fake.ping.assert_awaited_once()
        self.assertFalse(settings_store.ENV_PATH.exists())  # testing does not save

    def test_key_test_failure_is_plain_english(self):
        fake = SimpleNamespace(ping=mock.AsyncMock(side_effect=auth_error()))
        with mock.patch.object(providers, "make_adapter", return_value=fake):
            d = self.c.post("/api/settings/test", json={"provider": "openai", "api_key": FAKE_KEY}).json()
        self.assertFalse(d["ok"])
        self.assertIn("not accepted", d["message"])

    def test_key_test_without_key_or_in_demo_makes_no_call(self):
        with mock.patch.object(providers, "make_adapter") as mk:
            d = self.c.post("/api/settings/test", json={"provider": "gemini"}).json()
            self.assertFalse(d["ok"])
            os.environ["ESSAY_DEMO"] = "1"
            d = self.c.post("/api/settings/test", json={"provider": "gemini", "api_key": FAKE_KEY}).json()
            self.assertTrue(d["demo"])
        mk.assert_not_called()


if __name__ == "__main__":
    unittest.main()

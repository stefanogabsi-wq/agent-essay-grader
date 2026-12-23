"""Check the AI key saved in .env without printing it.

    uv run check_key.py

Shows the chosen provider and model, whether a key is set (its length only), then makes ONE tiny real call
(a fraction of a cent) and prints the provider's answer in plain English.
"""
import asyncio
import os

import llm  # loads .env
import providers
import settings_store

sel = providers.resolve()
spec = providers.PROVIDERS[sel.provider]
print("provider:", spec["label"], "| model:", sel.model or "(none)")
if os.environ.get("ESSAY_DEMO") == "1":
    raise SystemExit("DEMO: ESSAY_DEMO=1 is set, so the app does not use any AI. Remove it to check a key.")
if not providers.has_credentials(sel):
    need = "AZURE_OPENAI_API_KEY, AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_DEPLOYMENT" if sel.provider == "azure" \
        else spec["key_env"]
    raise SystemExit(f"NO KEY: {settings_store.ENV_PATH} has no {need} value yet. Add your key on the Settings page of the app.")
if sel.api_key:
    print("key length:", len(sel.api_key), "| spaces inside:", any(c.isspace() for c in sel.api_key))


async def main() -> None:
    try:
        model = await asyncio.wait_for(providers.make_adapter(sel).ping(), 30)
        print(f"{spec['label']} says: OK - key works, model {model} answered")
    except Exception as e:  # noqa: BLE001
        print(f"{spec['label']} says: {providers.explain_error(e)} ({type(e).__name__})")


asyncio.run(main())

"""Check the API key in .env without printing it: shows only prefix, length and Anthropic's answer."""
import json
import os
import urllib.error
import urllib.request

import llm  # loads .env

key = os.environ.get("ANTHROPIC_API_KEY", "")
if not key:
    raise SystemExit("NO KEY: .env has no ANTHROPIC_API_KEY value yet (did you save the file?)")
print("prefix:", key[:13], "| length:", len(key), "| spaces inside:", any(c.isspace() for c in key))
req = urllib.request.Request("https://api.anthropic.com/v1/models?limit=100",
                             headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
try:
    with urllib.request.urlopen(req, timeout=20) as r:
        ids = [m["id"] for m in json.load(r)["data"]]
        print("Anthropic says: 200 OK - key works")
        print("model", llm.MODEL, "available:", llm.MODEL in ids)
except urllib.error.HTTPError as e:
    body = e.read().decode(errors="replace")
    print("Anthropic says:", e.code, json.loads(body).get("error", {}).get("message", body)[:200])

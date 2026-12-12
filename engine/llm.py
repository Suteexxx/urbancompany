"""Minimal Groq client (OpenAI-compatible endpoint). Key from env or st.secrets."""
import json
import os
import time

import threading

import requests

import config

URL = "https://api.groq.com/openai/v1/chat/completions"


class LLMError(Exception):
    pass


def get_key():
    from engine.keys import get_secret
    return get_secret("GROQ_API_KEY")


USAGE = {"calls": 0, "tokens": 0, "wait_s": 0.0}
_lock = threading.Lock()


def chat_json(system: str, user: str, model: str | None = None,
              max_tokens: int = 700, retries: int = 8) -> str:
    """Returns the raw JSON string produced by the model.
    Rate limits (HTTP 429) are waited out; they never count as a bad record."""
    key = get_key()
    if not key:
        raise LLMError("GROQ_API_KEY not set")
    model = model or config.GROQ_MODEL
    payload = {"model": model, "temperature": 0, "seed": config.SEED,
               "max_tokens": max_tokens, "response_format": {"type": "json_object"},
               "messages": [{"role": "system", "content": system},
                            {"role": "user", "content": user}]}
    if "gpt-oss" in model:      # low reasoning = far fewer hidden tokens and much faster
        payload["reasoning_effort"] = os.environ.get("GROQ_REASONING", "low")
    for attempt in range(retries):
        try:
            r = requests.post(URL, json=payload, timeout=90,
                              headers={"Authorization": f"Bearer {key}"})
        except requests.RequestException as e:
            if attempt == retries - 1:
                raise LLMError(f"network: {e}")
            time.sleep(2 ** min(attempt, 4))
            continue
        if r.status_code == 429:                       # rate limit: wait, then retry
            wait = min(float(r.headers.get("retry-after", 2 ** (attempt + 1))), 60)
            with _lock:
                USAGE["wait_s"] += wait
            print(f"    rate limited by Groq, waiting {wait:.0f}s ...", flush=True)
            time.sleep(wait)
            continue
        if r.status_code != 200:
            raise LLMError(f"HTTP {r.status_code}: {r.text[:200]}")
        body = r.json()
        with _lock:
            USAGE["calls"] += 1
            USAGE["tokens"] += (body.get("usage") or {}).get("total_tokens", 0)
        return body["choices"][0]["message"]["content"]
    raise LLMError("rate_limited: gave up after repeated 429s")


def parse_json(text: str):
    try:
        return json.loads(text)
    except Exception:
        return None

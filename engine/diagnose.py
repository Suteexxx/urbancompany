"""python run.py diagnose  ->  tests each key with one tiny call, prints the exact reason."""
import config
from engine import llm, web
from engine.keys import get_secret


def _mask(v):
    return "MISSING" if not v else f"set ({len(v)} chars, starts '{v[:4]}')"


def run():
    import os
    from pathlib import Path
    env = Path(config.ROOT) / ".env"
    print(f".env file: {'found at ' + str(env) if env.exists() else 'NOT FOUND in ' + str(config.ROOT)}")
    for k in ("GROQ_API_KEY", "FIRECRAWL_API_KEY", "TAVILY_API_KEY"):
        print(f"  {k}: {_mask(get_secret(k))}")
    print()
    tests = [
        ("Firecrawl search (open web)", lambda: web.firecrawl_search("urban company review", 2)),
        ("Firecrawl search (site:reddit.com)", lambda: web.firecrawl_search("site:reddit.com urban company review", 2)),
        ("Tavily search (open web)", lambda: web.tavily_search("urban company review", 2)),
        ("Tavily search (reddit.com only)", lambda: web.tavily_search("urban company review", 2, "reddit.com")),
    ]
    for name, fn in tests:
        try:
            items = fn()
            usable = [i for i in items if i["text"].strip()]
            print(f"OK    {name}: {len(items)} results, {len(usable)} with text")
        except Exception as e:
            print(f"FAIL  {name}: {e}")
    try:
        out = llm.chat_json('Return JSON {"ok": true}', "ping", max_tokens=50)
        print(f"OK    Groq ({config.GROQ_MODEL}): {out[:60]}")
    except Exception as e:
        print(f"FAIL  Groq: {e}")

import json

import pytest

from engine import web
from engine import filter_records as F


class Resp:
    def __init__(self, status=200, data=None):
        self.status_code, self._d, self.text, self.headers = status, data or {}, json.dumps(data or {}), {}

    def json(self):
        return self._d


FC_OK = {"success": True, "data": [
    {"url": "https://www.reddit.com/r/bangalore/comments/abc/uc_ac",
     "title": "Urban Company AC service - worth it?",
     "markdown": ("I booked Urban Company again last month for AC service and the technician "
                  "was on time and polite. Will rebook next summer.\n\n"
                  "Reply\n\nOur local guy charges less but never shows up, so I went back to the app "
                  "even though the price was higher this time around.")}]}
TV_OK = {"results": [{"url": "https://www.quora.com/uc", "title": "UC experience",
                      "raw_content": "I used Urban Company twice and then stopped because the "
                                     "professional quality was inconsistent every single time."}]}


def patch_post(monkeypatch, handler):
    calls = []

    def fake(url, json=None, headers=None, timeout=None):
        calls.append(url)
        return handler(url, json)
    monkeypatch.setattr(web.requests, "post", fake)
    monkeypatch.setattr(web.time, "sleep", lambda *_: None)
    return calls


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setenv("FIRECRAWL_API_KEY", "fc")
    monkeypatch.setenv("TAVILY_API_KEY", "tv")


def test_firecrawl_primary_used_first(monkeypatch):
    calls = patch_post(monkeypatch, lambda u, p: Resp(200, FC_OK))
    items, provider, notes = web.search_with_fallback("urban company", 5, "reddit.com")
    assert provider == "firecrawl" and len(items) == 1 and not notes
    assert calls == ["https://api.firecrawl.dev/v1/search"]


def test_site_prefix_sent_to_firecrawl(monkeypatch):
    sent = {}
    patch_post(monkeypatch, lambda u, p: (sent.update(p), Resp(200, FC_OK))[1])
    web.search_with_fallback("urban company", 5, "reddit.com")
    assert sent["query"] == "site:reddit.com urban company"
    assert sent["scrapeOptions"]["formats"] == ["markdown"]


@pytest.mark.parametrize("status", [402, 401, 500])
def test_falls_back_to_tavily_when_firecrawl_fails(monkeypatch, status):
    def handler(url, payload):
        return Resp(status, {"error": "x"}) if "firecrawl" in url else Resp(200, TV_OK)
    calls = patch_post(monkeypatch, handler)
    items, provider, notes = web.search_with_fallback("urban company", 5, "quora.com")
    assert provider == "tavily" and len(items) == 1
    assert any("firecrawl" in n for n in notes)
    assert calls[-1] == "https://api.tavily.com/search"


def test_falls_back_when_firecrawl_returns_nothing(monkeypatch):
    def handler(url, payload):
        return Resp(200, {"data": []}) if "firecrawl" in url else Resp(200, TV_OK)
    patch_post(monkeypatch, handler)
    assert web.search_with_fallback("q", 5)[1] == "tavily"


def test_falls_back_when_firecrawl_key_missing(monkeypatch):
    monkeypatch.delenv("FIRECRAWL_API_KEY")
    patch_post(monkeypatch, lambda u, p: Resp(200, TV_OK))
    items, provider, notes = web.search_with_fallback("q", 5)
    assert provider == "tavily" and "FIRECRAWL_API_KEY not set" in notes[0]


def test_both_fail_returns_empty_with_notes(monkeypatch):
    patch_post(monkeypatch, lambda u, p: Resp(500, {}))
    items, provider, notes = web.search_with_fallback("q", 5)
    assert items == [] and provider == "none" and len(notes) == 2


def test_rate_limit_retries_then_succeeds(monkeypatch):
    state = {"n": 0}

    def handler(url, payload):
        state["n"] += 1
        return Resp(429) if state["n"] < 3 else Resp(200, FC_OK)
    patch_post(monkeypatch, handler)
    assert web.search_with_fallback("q", 5)[1] == "firecrawl"


def test_scrape_falls_back_to_tavily_extract(monkeypatch):
    def handler(url, payload):
        if "firecrawl" in url:
            return Resp(402, {})
        return Resp(200, {"results": [{"raw_content": "Repeat users grew steadily this quarter."}]})
    patch_post(monkeypatch, handler)
    text, provider, notes = web.scrape_with_fallback("https://x.test/doc.pdf")
    assert provider == "tavily" and "Repeat users" in text


def test_source_mapping():
    assert web.source_for("https://www.reddit.com/r/x") == "reddit"
    assert web.source_for("https://m.youtube.com/watch?v=1") == "youtube"
    assert web.source_for("https://in.trustpilot.com/x") == "trustpilot"
    assert web.source_for("https://random.blog/post") == "web_other"


def test_clean_and_chunk_removes_boilerplate_images_links():
    md = ("![logo](http://a/b.png)\n\n[Sign up](http://x) to continue\n\n"
          "I booked [Urban Company](https://urbancompany.com) for **bathroom cleaning** and the "
          "pro was great, so I booked again the next month without hesitation at all.\n\n"
          "Upvote\n\nShort")
    chunks = web.chunk_text(md)
    assert len(chunks) == 1
    c = chunks[0]
    assert "http" not in c and "**" not in c and "Upvote" not in c and "Sign up" not in c
    assert "Urban Company" in c and "bathroom cleaning" in c


def test_long_paragraph_is_split():
    long = " ".join(f"Sentence number {i} says something useful about booking." for i in range(60))
    chunks = web.chunk_text(long)
    assert len(chunks) > 1 and all(len(c) <= web.CHUNK_MAX + 100 for c in chunks)


def test_page_level_uc_relevance_passes_filter(monkeypatch):
    recs = web.page_to_records(
        "https://www.reddit.com/r/bangalore/comments/abc", "Urban Company AC service - worth it?",
        "Booked a technician for my AC and the service was great, would book again next year for sure.\n\n"
        "A second comment about something else entirely, but the pro charged more than quoted once.",
        "firecrawl", "q")
    assert recs and all(r["meta"]["page_about_uc"] for r in recs)
    assert recs[0]["source"] == "reddit" and recs[0]["thread_id"] == recs[0]["url"]
    kept, funnel = F.filter_records(recs)
    assert len(kept) == len(recs)


def test_collect_end_to_end_writes_files(tmp_path, monkeypatch):
    monkeypatch.setenv("UC_DATA_DIR", str(tmp_path))
    import config
    monkeypatch.setattr(config, "WEB_TARGETS", [
        {"source": "reddit", "domain": "reddit.com", "queries": ["a", "b"]}])

    def handler(url, payload):
        return Resp(200, FC_OK)
    patch_post(monkeypatch, handler)
    recs = web.collect(results_per_query=3)
    assert recs and (tmp_path / "raw" / "web.jsonl").exists()
    log = json.loads((tmp_path / "raw" / "web_log.json").read_text())
    assert len(log) == 2 and log[0]["provider"] == "firecrawl"
    assert log[1]["chunks"] == 0          # same URL already collected -> not duplicated


def test_diagnose_reports_missing_keys(monkeypatch, capsys):
    monkeypatch.delenv("FIRECRAWL_API_KEY")
    monkeypatch.delenv("TAVILY_API_KEY")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    from engine import diagnose
    diagnose.run()
    out = capsys.readouterr().out
    assert "FIRECRAWL_API_KEY: MISSING" in out and "FAIL  Tavily" in out and "FAIL  Groq" in out


def test_cli_preflight_messages_without_keys(tmp_path):
    """No keys -> clear message and no crash (runs the real CLI in a clean env)."""
    import os, subprocess, sys
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    env = {k: v for k, v in os.environ.items()
           if k not in ("GROQ_API_KEY", "FIRECRAWL_API_KEY", "TAVILY_API_KEY")}
    env["UC_DATA_DIR"] = str(tmp_path)
    env["HOME"] = str(tmp_path)
    env["UC_ENV_FILE"] = str(tmp_path / "no.env")      # never read the developer's real .env
    run = lambda *a: subprocess.run([sys.executable, "run.py", *a], cwd=root, env=env,
                                    capture_output=True, text=True, timeout=120)
    r = run("collect", "web", "--max-queries", "1")
    assert "Missing key(s)" in r.stdout and r.returncode == 0
    r = run("label")
    assert "Missing key(s): GROQ_API_KEY" in r.stdout
    r = run("filter")
    assert "No raw data found" in r.stdout
    r = run("diagnose")
    assert "FIRECRAWL_API_KEY: MISSING" in r.stdout and "FAIL  Groq" in r.stdout

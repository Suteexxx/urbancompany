"""Web collection with Firecrawl (primary) and Tavily (automatic backup).

Only PUBLIC pages are fetched, through the two providers' official APIs. Nothing
here logs in anywhere. Each query records which provider answered, so the app can
show the yield honestly. Some sites (YouTube comments, parts of Reddit) may come
back thin or empty - the log shows exactly how thin."""
import json
import re
import time
from urllib.parse import urlparse

import requests

import config
from engine.common import make_record, dedupe, write_jsonl
from engine.keys import get_secret

FIRECRAWL = "https://api.firecrawl.dev/v1"
TAVILY = "https://api.tavily.com"
CHUNK_TARGET, CHUNK_MAX, MAX_CHUNKS_PER_PAGE = 350, 900, 60

DOMAIN_TO_SOURCE = {"reddit.com": "reddit", "youtube.com": "youtube",
                    "trustpilot.com": "trustpilot", "mouthshut.com": "mouthshut",
                    "quora.com": "quora", "consumercomplaints.in": "consumer_complaints"}
BOILERPLATE = re.compile(
    r"(cookie|sign up|log in|login|privacy policy|terms of (use|service)|upvote|"
    r"downvote|^reply$|^share$|award|open in app|skip to|subscribe|advertisement|"
    r"all rights reserved|follow us|download the app)", re.I)


class ProviderError(Exception):
    pass


# ------------------------------------------------------------ HTTP layer ---
def _post(url, key, payload, retries=3, timeout=120):
    for attempt in range(retries):
        try:
            r = requests.post(url, json=payload, timeout=timeout,
                              headers={"Authorization": f"Bearer {key}"})
        except requests.RequestException as e:
            if attempt == retries - 1:
                raise ProviderError(str(e))
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 429:
            time.sleep(min(2 ** (attempt + 1), 20))
            continue
        if r.status_code >= 400:
            raise ProviderError(f"HTTP {r.status_code}: {r.text[:150]}")
        return r.json()
    raise ProviderError("rate limited")


# ------------------------------------------------------------- Firecrawl ---
def firecrawl_search(query, limit):
    key = get_secret("FIRECRAWL_API_KEY")
    if not key:
        raise ProviderError("FIRECRAWL_API_KEY not set")
    data = _post(f"{FIRECRAWL}/search", key, {
        "query": query, "limit": limit, "lang": "en", "country": "in",
        "scrapeOptions": {"formats": ["markdown"]}})
    items = data.get("data", [])
    if isinstance(items, dict):                    # newer response shape
        items = items.get("web", [])
    return [{"url": i.get("url"),
             "title": i.get("title") or (i.get("metadata") or {}).get("title", ""),
             "text": i.get("markdown") or ""} for i in items if i.get("url")]


def firecrawl_scrape(url):
    key = get_secret("FIRECRAWL_API_KEY")
    if not key:
        raise ProviderError("FIRECRAWL_API_KEY not set")
    data = _post(f"{FIRECRAWL}/scrape", key,
                 {"url": url, "formats": ["markdown"], "onlyMainContent": True})
    d = data.get("data") or {}
    return d.get("markdown") or ""


# ---------------------------------------------------------------- Tavily ---
def tavily_search(query, limit, domain=None):
    key = get_secret("TAVILY_API_KEY")
    if not key:
        raise ProviderError("TAVILY_API_KEY not set")
    payload = {"query": query, "search_depth": "advanced", "max_results": min(limit, 20),
               "include_raw_content": True}
    if domain:
        payload["include_domains"] = [domain]
    data = _post(f"{TAVILY}/search", key, payload)
    return [{"url": i["url"], "title": i.get("title", ""),
             "text": i.get("raw_content") or i.get("content") or ""}
            for i in data.get("results", []) if i.get("url")]


def tavily_extract(url):
    key = get_secret("TAVILY_API_KEY")
    if not key:
        raise ProviderError("TAVILY_API_KEY not set")
    data = _post(f"{TAVILY}/extract", key, {"urls": [url]})
    res = data.get("results", [])
    return (res[0].get("raw_content") or "") if res else ""


# -------------------------------------------------- fallback orchestration ---
def search_with_fallback(query, limit, domain=None):
    """Returns (items, provider_used, notes)."""
    notes = []
    q = f"site:{domain} {query}" if domain else query
    try:
        items = [i for i in firecrawl_search(q, limit) if i["text"].strip()]
        if items:
            return items, "firecrawl", notes
        notes.append("firecrawl: no usable pages")
    except ProviderError as e:
        notes.append(f"firecrawl: {e}")
    try:
        items = [i for i in tavily_search(query, limit, domain) if i["text"].strip()]
        if items:
            return items, "tavily", notes
        notes.append("tavily: no usable pages")
    except ProviderError as e:
        notes.append(f"tavily: {e}")
    return [], "none", notes


def scrape_with_fallback(url):
    notes = []
    for name, fn in (("firecrawl", firecrawl_scrape), ("tavily", tavily_extract)):
        try:
            text = fn(url)
            if text.strip():
                return text, name, notes
            notes.append(f"{name}: empty")
        except ProviderError as e:
            notes.append(f"{name}: {e}")
    return "", "none", notes


# ------------------------------------------------------ pages -> records ---
def source_for(url, default="web_other"):
    host = (urlparse(url).netloc or "").lower()
    for dom, name in DOMAIN_TO_SOURCE.items():
        if host == dom or host.endswith("." + dom):
            return name
    return default


def clean_markdown(text):
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text or "")            # images
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)                 # links -> text
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"(\*\*|__)", "", t)
    t = re.sub(r"(?m)^\s{0,3}(#{1,6}|>)\s*", "", t)
    return t


def _split_long(p):
    if len(p) <= CHUNK_MAX:
        return [p]
    out, cur = [], ""
    for s in re.split(r"(?<=[.!?])\s+", p):
        if len(cur) + len(s) > CHUNK_MAX and cur:
            out.append(cur)
            cur = ""
        cur = f"{cur} {s}".strip()
    return out + ([cur] if cur else [])


def chunk_text(text):
    """Group paragraphs into ~350-900 character evidence chunks."""
    paras = []
    for p in re.split(r"\n\s*\n", clean_markdown(text)):
        p = re.sub(r"\s+", " ", p).strip()
        if len(p) >= 25 and not BOILERPLATE.search(p):
            paras.extend(_split_long(p))
    chunks, cur = [], ""
    for p in paras:
        cur = f"{cur} {p}".strip()
        if len(cur) >= CHUNK_TARGET:
            chunks.append(cur)
            cur = ""
    if cur:
        chunks.append(cur)
    return chunks[:MAX_CHUNKS_PER_PAGE]


def page_to_records(url, title, text, provider, query, default_source="web_other"):
    from engine.filter_records import UC_RE
    about_uc = bool(UC_RE.search(f"{title} {text}"))
    src = source_for(url, default_source)
    return [make_record(src, c, url, None, url, page_title=title, provider=provider,
                        query=query, page_about_uc=about_uc)
            for c in chunk_text(text)]


# ----------------------------------------------------------------- driver ---
def collect(max_queries=None, results_per_query=None):
    results_per_query = results_per_query or config.WEB_RESULTS_PER_QUERY
    jobs = [(t, q) for t in config.WEB_TARGETS for q in t["queries"]]
    if max_queries:
        jobs = jobs[:max_queries]
    records, log, seen_urls = [], [], set()
    for i, (target, q) in enumerate(jobs, 1):
        items, provider, notes = search_with_fallback(q, results_per_query, target.get("domain"))
        n_chunks = 0
        for it in items:
            if it["url"] in seen_urls:
                continue
            seen_urls.add(it["url"])
            recs = page_to_records(it["url"], it["title"], it["text"], provider, q,
                                   target.get("source", "web_other"))
            records.extend(recs)
            n_chunks += len(recs)
        log.append({"query": q, "target": target["source"], "provider": provider,
                    "pages": len(items), "chunks": n_chunks, "notes": notes})
        print(f"  [{i}/{len(jobs)}] {target['source']:>18s} | {provider:9s} | "
              f"{len(items)} pages -> {n_chunks} chunks | {q[:48]}")
        if not items:
            for n in notes:
                print(f"        why: {n}")
    records = dedupe(records)
    write_jsonl(config.raw_dir() / "web.jsonl", records)
    (config.raw_dir() / "web_log.json").write_text(json.dumps(log, indent=2))
    by_src = {}
    for r in records:
        by_src[r["source"]] = by_src.get(r["source"], 0) + 1
    print(f"web: saved {len(records)} chunks from {len(seen_urls)} pages: {by_src}")
    if not records:
        print("\n!! Nothing was collected. Run  python run.py diagnose  to see which key or "
              "provider is failing.")
    return records


def collect_company_docs_web(min_chars=200):
    """Public shareholder letters / transcripts through Firecrawl (Tavily backup)."""
    records = []
    for url in config.COMPANY_DOC_URLS:
        text, provider, notes = scrape_with_fallback(url)
        paras = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) >= min_chars]
        print(f"  company doc via {provider}: {len(paras)} paragraphs | {url[-60:]} {notes or ''}")
        for i, p in enumerate(paras):
            records.append(make_record("uc_company_doc", p, url, None, url,
                                       paragraph=i, provider=provider))
    records = dedupe(records)
    write_jsonl(config.raw_dir() / "company_docs_web.jsonl", records)
    return records

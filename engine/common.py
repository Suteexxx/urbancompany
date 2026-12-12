"""Shared helpers: record schema, JSONL io, de-duplication."""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path


def norm(text) -> str:
    """Collapse whitespace only. Used for storage AND for the quote check."""
    return re.sub(r"\s+", " ", text or "").strip()


def text_key(text: str) -> str:
    return hashlib.sha1(norm(text).lower().encode()).hexdigest()


def iso(ts) -> str | None:
    if ts is None:
        return None
    if isinstance(ts, (int, float)):
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
    if isinstance(ts, datetime):
        return ts.isoformat()
    return str(ts)


def make_record(source, text, url="", date=None, thread_id=None, rating=None, **meta):
    text = norm(text)
    rid = hashlib.sha1(f"{source}|{url}|{text}".encode()).hexdigest()[:16]
    return {"id": rid, "source": source, "date": iso(date), "text": text,
            "url": url, "thread_id": str(thread_id or rid),
            "rating": rating, "meta": meta}


def write_jsonl(path, records, mode="w"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, mode, encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def read_jsonl(path) -> list:
    path = Path(path)
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def dedupe(records):
    """Drop records whose normalised text was already seen."""
    seen, out = set(), []
    for r in records:
        k = text_key(r["text"])
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def counts_by_source(records) -> dict:
    out = {}
    for r in records:
        out[r["source"]] = out.get(r["source"], 0) + 1
    return out

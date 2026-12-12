"""TEST-ONLY synthetic data. Every text starts with [TEST]. This is never used by
the real app; it only lets pytest prove the pipeline and dashboard work."""
import json
import random

from codebook import CODEBOOK, FIELDS, NEEDS
from engine.common import write_jsonl
from engine.gates import check_label

SOURCES = ["playstore", "appstore", "reddit", "youtube"]


def make_label(rng, text):
    for _ in range(200):
        lab = {f: rng.choice(CODEBOOK[f]["values"]) for f in FIELDS}
        lab["unmet_need"] = rng.choice(NEEDS + ["none"])
        lab["quote"] = text[:40]
        if not check_label(lab, text):
            return lab
    raise RuntimeError("could not generate a valid label")


def build(dirpath, n=160, seed=7):
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        src = rng.choice(SOURCES)
        text = f"[TEST] synthetic record {i} about urban company booking and service number {i}"
        rating = rng.randint(1, 5) if src in ("playstore", "appstore") else None
        rows.append({"id": f"t{i:04d}", "source": src, "date": "2026-01-01", "text": text,
                     "url": f"https://example.test/{i}", "thread_id": f"th{i}", "rating": rating,
                     "meta": {}, "label": make_label(rng, text), "attempts": 1})
    write_jsonl(dirpath / "labels.jsonl", rows)
    funnel = {"1_raw": {s: 100 for s in SOURCES}, "2_deduplicated": {s: 90 for s in SOURCES},
              "3_about_urban_company": {s: 60 for s in SOURCES},
              "4_experience_or_rebooking_signal": {s: 50 for s in SOURCES},
              "5_min_length": {s: 48 for s in SOURCES}}
    (dirpath / "funnel.json").write_text(json.dumps(funnel))
    (dirpath / "gate_stats.json").write_text(json.dumps(
        {"first_pass_ok": 140, "retry_ok": 20, "excluded": 4,
         "errors": {"quote_not_verbatim": 15, "bad_value:drop_trigger": 5}}))
    (dirpath / "play_histogram.json").write_text(json.dumps(
        {"counts_1_to_5": [300, 80, 120, 400, 1600], "ratings": 2500}))
    (dirpath / "web_log.json").write_text(json.dumps([
        {"query": "q1", "target": "reddit", "provider": "firecrawl", "pages": 8, "chunks": 40, "notes": []},
        {"query": "q2", "target": "quora", "provider": "tavily", "pages": 3, "chunks": 9,
         "notes": ["firecrawl: HTTP 402"]},
        {"query": "q3", "target": "youtube", "provider": "none", "pages": 0, "chunks": 0,
         "notes": ["firecrawl: no usable pages", "tavily: no usable pages"]}]))
    return rows

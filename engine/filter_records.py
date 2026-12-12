"""Keyword filter: keep records that are ABOUT Urban Company AND describe an
experience / rebooking behaviour. Prints counts per source at every step."""
import json
import re
from collections import OrderedDict

import config
from engine.common import read_jsonl, write_jsonl, dedupe, counts_by_source

UC_RE = re.compile(
    r"\burban\s*company\b|\burbanclap\b|\burban\s*co\b|\buc\s+(app|pro|professional|"
    r"partner|technician|service)\b|\binstahelp\b|\bnative\s+(water\s*)?purifier\b|"
    r"\burban\s*company'?s\b", re.I)

SIGNAL_RE = re.compile(
    r"\b(book(ed|ing|ings)?|re-?book(ed|ing)?|again|repeat|second time|third time|"
    r"every (month|year|time|week)|regular(ly)?|always (use|book)|stopped using|"
    r"never again|switch(ed)?|went back|local (guy|mechanic|plumber|electrician|"
    r"beautician|salon|provider)|neighbou?r|whatsapp|society group|technician|"
    r"professional|pro\b|charge[sd]?|price[sd]?|refund|cancel(led|lled)?|rework|"
    r"warranty|re-?visit|used (it|them|uc)|tried|experience|service)\b", re.I)

RETENTION_RE = re.compile(
    r"\b(repeat|retention|retained|returning|frequency|cohort|re-?book|"
    r"transacting users?|first-time users?|churn)\b", re.I)

OFFICIAL_APP_SOURCES = {"playstore", "appstore"}   # already about the app


def load_raw():
    recs = []
    for f in sorted(config.raw_dir().glob("*.jsonl")):
        if f.name.startswith("company_docs"):
            continue
        recs.extend(read_jsonl(f))
    return recs


def filter_records(records):
    funnel = OrderedDict()
    funnel["1_raw"] = counts_by_source(records)
    recs = dedupe(records)
    funnel["2_deduplicated"] = counts_by_source(recs)
    # a web chunk counts as "about UC" if it names UC OR its whole page does
    recs = [r for r in recs if r["source"] in OFFICIAL_APP_SOURCES
            or UC_RE.search(r["text"]) or (r.get("meta") or {}).get("page_about_uc")]
    funnel["3_about_urban_company"] = counts_by_source(recs)
    recs = [r for r in recs if SIGNAL_RE.search(r["text"])]
    funnel["4_experience_or_rebooking_signal"] = counts_by_source(recs)
    recs = [r for r in recs if len(r["text"]) >= config.MIN_TEXT_CHARS]
    funnel["5_min_length"] = counts_by_source(recs)
    return recs, funnel


def print_funnel(funnel):
    sources = sorted({s for step in funnel.values() for s in step})
    print(f"{'step':36s}" + "".join(f"{s:>12s}" for s in sources) + f"{'TOTAL':>10s}")
    for step, c in funnel.items():
        print(f"{step:36s}" + "".join(f"{c.get(s, 0):>12d}" for s in sources)
              + f"{sum(c.values()):>10d}")


def company_context():
    recs = []
    for f in sorted(config.raw_dir().glob("company_docs*.jsonl")):
        recs.extend(read_jsonl(f))
    keep = [r for r in recs if RETENTION_RE.search(r["text"])]
    write_jsonl(config.processed_dir() / "company_context.jsonl", keep)
    print(f"company docs: {len(recs)} paragraphs, {len(keep)} mention retention/repeat")
    return keep


def run():
    recs, funnel = filter_records(load_raw())
    print_funnel(funnel)
    write_jsonl(config.processed_dir() / "filtered.jsonl", recs)
    (config.processed_dir() / "funnel.json").write_text(json.dumps(funnel, indent=2))
    company_context()
    wl = config.raw_dir() / "web_log.json"
    if wl.exists():
        (config.processed_dir() / "web_log.json").write_text(wl.read_text())
    hist = config.raw_dir() / "play_histogram.json"
    if hist.exists():      # keep a copy with the processed data (raw/ is not committed)
        (config.processed_dir() / "play_histogram.json").write_text(hist.read_text())
    return recs

"""Manual imports for sources that forbid scraping.

1) data/manual/*.csv  -> customer voice (Trustpilot / complaint forums you
   copied from, within their terms). Columns: text (required), source, date,
   url, rating, thread_id.
2) data/manual/company_docs/*.pdf|txt -> Urban Company shareholder letters and
   earnings-call transcripts (public documents). Used for TRIANGULATION only,
   never labelled as customer voice."""
import csv

import config
from engine.common import make_record, dedupe, write_jsonl


def collect_forum_csv():
    records = []
    for f in sorted(config.manual_dir().glob("*.csv")):
        with open(f, encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                if not (row.get("text") or "").strip():
                    continue
                rating = row.get("rating")
                records.append(make_record(
                    row.get("source") or "manual_forum", row["text"],
                    row.get("url", ""), row.get("date") or None,
                    row.get("thread_id") or f.stem,
                    rating=int(rating) if rating and rating.isdigit() else None,
                    file=f.name))
    records = dedupe(records)
    write_jsonl(config.raw_dir() / "manual_forum.jsonl", records)
    print(f"manual forums: saved {len(records)} records")
    return records


def _read_doc(path):
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
    return path.read_text(encoding="utf-8", errors="ignore")


def collect_company_docs(min_chars=200):
    records = []
    folder = config.manual_dir() / "company_docs"
    for f in sorted(folder.glob("*")):
        if f.suffix.lower() not in {".pdf", ".txt", ".md"}:
            continue
        for i, para in enumerate(p for p in _read_doc(f).split("\n\n")):
            if len(para.strip()) >= min_chars:
                records.append(make_record("uc_company_doc", para, f.name, None,
                                           f"{f.name}", paragraph=i))
    records = dedupe(records)
    write_jsonl(config.raw_dir() / "company_docs.jsonl", records)
    print(f"company docs: saved {len(records)} paragraphs")
    return records

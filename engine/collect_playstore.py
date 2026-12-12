"""Google Play reviews (public listing) via google-play-scraper.
Collected PER STAR so negative reviews do not dominate, and the app's public
star histogram (all raters, not just reviewers) is saved for bias correction.
Check Google Play's terms before running at scale; keep volumes modest."""
import json

import config
from engine.common import make_record, dedupe, write_jsonl


def collect(per_star=300):
    from google_play_scraper import Sort, app, reviews
    pkg = config.PLAY_PACKAGE
    info = app(pkg, lang="en", country="in")
    hist = info.get("histogram")
    config.raw_dir().mkdir(parents=True, exist_ok=True)
    if hist:
        (config.raw_dir() / "play_histogram.json").write_text(
            json.dumps({"counts_1_to_5": list(hist), "ratings": info.get("ratings")}))
    records = []
    for star in range(1, 6):
        rows, _ = reviews(pkg, lang="en", country="in", sort=Sort.NEWEST,
                          count=per_star, filter_score_with=star)
        for r in rows:
            records.append(make_record(
                "playstore", r["content"],
                f"https://play.google.com/store/apps/details?id={pkg}&reviewId={r['reviewId']}",
                r["at"], r["reviewId"], rating=r["score"],
                thumbs_up=r.get("thumbsUpCount")))
        print(f"  playstore {star}-star: {len(rows)}")
    records = dedupe(records)
    write_jsonl(config.raw_dir() / "playstore.jsonl", records)
    print(f"playstore: saved {len(records)} records")
    return records

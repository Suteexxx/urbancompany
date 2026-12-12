"""App Store reviews through Apple's public iTunes Search + customer-review RSS
feed (no login). The feed exposes at most ~500 most-recent reviews."""
import time

import requests

import config
from engine.common import make_record, dedupe, write_jsonl


def resolve_app_id():
    if config.APPSTORE_ID:
        return str(config.APPSTORE_ID)
    r = requests.get("https://itunes.apple.com/search", timeout=30, params={
        "term": config.APPSTORE_SEARCH_TERM, "country": "in",
        "entity": "software", "limit": 5})
    r.raise_for_status()
    for item in r.json().get("results", []):
        if "urban" in item["trackName"].lower() and "company" in item["trackName"].lower():
            print(f"  appstore app: {item['trackName']} (id {item['trackId']})")
            return str(item["trackId"])
    raise RuntimeError("Could not resolve the App Store id; set APPSTORE_ID in config.py")


def collect(pages=10):
    app_id = resolve_app_id()
    records = []
    for p in range(1, pages + 1):
        url = (f"https://itunes.apple.com/in/rss/customerreviews/page={p}/"
               f"id={app_id}/sortby=mostrecent/json")
        r = requests.get(url, timeout=30)
        if r.status_code != 200:
            break
        entries = r.json().get("feed", {}).get("entry", [])
        if isinstance(entries, dict):
            entries = [entries]
        for e in entries:
            if "im:rating" not in e:      # first entry is the app itself
                continue
            text = f"{e['title']['label']}. {e['content']['label']}"
            records.append(make_record(
                "appstore", text, f"https://apps.apple.com/in/app/id{app_id}",
                e["updated"]["label"], e["id"]["label"],
                rating=int(e["im:rating"]["label"]),
                version=e.get("im:version", {}).get("label")))
        time.sleep(1.0)
    records = dedupe(records)
    write_jsonl(config.raw_dir() / "appstore.jsonl", records)
    print(f"appstore: saved {len(records)} records")
    return records

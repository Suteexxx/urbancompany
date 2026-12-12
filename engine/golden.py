"""Golden set: 20 records for HUMAN labelling without seeing AI labels."""
import csv
import json
import random

import config
from codebook import FIELDS, RISK_FIELD
from engine.common import read_jsonl


def export_golden(n=config.GOLDEN_SIZE, seed=config.SEED):
    labels = read_jsonl(config.processed_dir() / "labels.jsonl")
    rng = random.Random(seed)
    by_src = {}
    for r in labels:
        by_src.setdefault(r["source"], []).append(r)
    chosen = []
    keys = sorted(by_src)
    for k in keys:
        rng.shuffle(by_src[k])
    while len(chosen) < n and any(by_src[k] for k in keys):
        for k in keys:
            if by_src[k] and len(chosen) < n:
                chosen.append(by_src[k].pop())
    path = config.golden_dir() / "golden_blind.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "source", "rating", "text", "url"] + FIELDS)
        for r in chosen:
            w.writerow([r["id"], r["source"], r.get("rating") or "", r["text"], r["url"]] + [""] * len(FIELDS))
    print(f"wrote {path} ({len(chosen)} rows) - fill the empty columns WITHOUT looking at AI labels")
    return path


def kappa(a, b):
    from sklearn.metrics import cohen_kappa_score
    if len(set(a) | set(b)) < 2:
        return None
    return float(cohen_kappa_score(a, b))


def score_golden(csv_path=None):
    csv_path = csv_path or (config.golden_dir() / "golden_blind.csv")
    ai = {r["id"]: r for r in read_jsonl(config.processed_dir() / "labels.jsonl")}
    with open(csv_path, encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f)
                if any((r.get(k) or "").strip() for k in FIELDS)]
    per_field, wrong = {}, []
    for f in FIELDS:
        human, model = [], []
        for r in rows:
            h = (r.get(f) or "").strip()
            if not h or r["id"] not in ai:
                continue
            m = ai[r["id"]]["label"][f]
            if f == RISK_FIELD:
                h, m = int(h), int(m)
            else:
                m = str(m)
            human.append(h)
            model.append(m)
            if h != m:
                wrong.append({"id": r["id"], "field": f, "human": h, "ai": m,
                              "quote": ai[r["id"]]["label"]["quote"]})
        if human:
            agree = sum(h == m for h, m in zip(human, model)) / len(human)
            entry = {"n": len(human), "agreement": agree, "kappa": kappa(human, model)}
            if f == RISK_FIELD:
                entry["within_1"] = sum(abs(h - m) <= 1 for h, m in zip(human, model)) / len(human)
            per_field[f] = entry
    overall = (sum(v["agreement"] * v["n"] for v in per_field.values())
               / max(sum(v["n"] for v in per_field.values()), 1))
    out = {"records_scored": len(rows), "overall_agreement": overall,
           "per_field": per_field, "disagreements": wrong}
    (config.processed_dir() / "golden_scores.json").write_text(json.dumps(out, indent=2))
    return out

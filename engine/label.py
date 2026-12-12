"""AI labelling: stratified fixed-seed sample -> LLM -> gates -> retry once."""
import argparse
import json
import random
from collections import Counter, defaultdict

import config
from codebook import FIELDS, prompt_block
from engine import llm
from engine.common import read_jsonl, write_jsonl
from engine.gates import check_label

SYSTEM = f"""You are a careful qualitative research coder for a study of repeat
booking of home services in India ({config.PRODUCT}).
Read ONE public post/review and fill the codebook. Rules:
1. Use ONLY what the text says. If something is not stated, choose the neutral
   value (none / none_stated / unclear). Never guess.
2. City may be taken from the subreddit/page title context if given; otherwise only if stated.
   The text may be one chunk of a longer page: label only what this chunk says.
3. "quote" must be copied WORD FOR WORD from the text (8-250 characters). Do not
   fix spelling, do not paraphrase, do not add ellipses.
4. continuation_risk must be an integer 0-3. Logic: a 'lapsed' customer or a
   'churned_or_stopping' stage has risk 2 or 3; a drop_trigger other than 'none'
   means risk >= 1; 'continued_multiple' means risk 0 or 1.
5. Return ONLY a JSON object with exactly these keys: {", ".join(FIELDS)}, quote.

CODEBOOK
{prompt_block()}
"""


def build_user_prompt(rec, feedback=None):
    ctx = [f"source: {rec['source']}"]
    if rec.get("rating") is not None:
        ctx.append(f"star_rating: {rec['rating']}")
    meta = rec.get("meta") or {}
    if meta.get("subreddit"):
        ctx.append(f"subreddit: r/{meta['subreddit']}")
    if meta.get("page_title"):
        ctx.append(f"page_title: {meta['page_title'][:150]}")
    msg = "\n".join(ctx) + f"\n\nTEXT:\n{rec['text'][:3000]}"
    if feedback:
        msg += ("\n\nYour previous answer failed these checks: "
                + "; ".join(feedback) + ". Fix them and return the JSON again.")
    return msg


def stratum(rec):
    r = rec.get("rating")
    b = "unrated" if r is None else ("neg" if r <= 2 else "mid" if r == 3 else "pos")
    return f"{rec['source']}|{b}"


def stratified_sample(records, n, seed=config.SEED, max_per_thread=config.MAX_PER_THREAD):
    """Fixed seed; <= max_per_thread per thread; round-robin over
    source x star-bucket strata so no single voice dominates."""
    rng = random.Random(seed)
    recs = sorted(records, key=lambda r: r["id"])
    rng.shuffle(recs)
    per_thread, capped = Counter(), []
    for r in recs:
        if per_thread[r["thread_id"]] < max_per_thread:
            capped.append(r)
            per_thread[r["thread_id"]] += 1
    buckets = defaultdict(list)
    for r in capped:
        buckets[stratum(r)].append(r)
    keys, out = sorted(buckets), []
    while len(out) < n and any(buckets[k] for k in keys):
        for k in keys:
            if buckets[k] and len(out) < n:
                out.append(buckets[k].pop())
    return out


def label_record(rec, call=llm.chat_json):
    """Returns (label|None, attempts, errors_first_try, final_errors)."""
    first_errors, feedback = None, None
    for attempt in (1, 2):
        try:
            raw = call(SYSTEM, build_user_prompt(rec, feedback))
        except llm.LLMError as e:
            return None, attempt, first_errors or [f"llm_error:{e}"], [f"llm_error:{e}"]
        label = llm.parse_json(raw)
        errors = check_label(label, rec["text"])
        if first_errors is None:
            first_errors = errors
        if not errors:
            return label, attempt, first_errors, []
        feedback = errors
    return None, 2, first_errors, errors


def _recount(out_dir, stats):
    """Rebuild headline counts from the files themselves (always consistent)."""
    labels = read_jsonl(out_dir / "labels.jsonl")
    stats["first_pass_ok"] = sum(1 for r in labels if r.get("attempts") == 1)
    stats["retry_ok"] = sum(1 for r in labels if r.get("attempts") == 2)
    stats["excluded"] = len(read_jsonl(out_dir / "exclusions.jsonl"))
    return stats


def run(sample_size=config.SAMPLE_SIZE, limit=None, call=llm.chat_json,
        workers=1, model=None):
    import time
    from concurrent.futures import ThreadPoolExecutor, as_completed
    out_dir = config.processed_dir()
    if model:
        base = call
        call = lambda system, user, **kw: base(system, user, model=model, **kw)
    filtered = read_jsonl(out_dir / "filtered.jsonl")
    if not filtered:
        print("No filtered records found. Run:  python run.py filter")
        return {"first_pass_ok": 0, "retry_ok": 0, "excluded": 0, "errors": {}}
    done = {r["id"] for r in read_jsonl(out_dir / "labels.jsonl")}
    done |= {r["id"] for r in read_jsonl(out_dir / "exclusions.jsonl")}
    sample = stratified_sample(filtered, sample_size)
    todo = [r for r in sample if r["id"] not in done][: limit or None]
    print(f"sample {len(sample)} | already done {len(sample) - len(todo)} | "
          f"to label now {len(todo)} | workers {workers}")
    stats_path = out_dir / "gate_stats.json"
    stats = json.loads(stats_path.read_text()) if stats_path.exists() else {
        "first_pass_ok": 0, "retry_ok": 0, "excluded": 0, "errors": {}}
    t0, deferred = time.time(), 0

    def handle(rec, result):
        nonlocal deferred
        label, attempts, first_errors, final_errors = result
        if label is None and any(e.startswith("llm_error") for e in final_errors):
            deferred += 1             # API trouble, NOT a bad record: retry on the next run
            return
        for e in first_errors:
            key = e.split(":")[0] + (":" + e.split(":")[1].split("=")[0] if ":" in e else "")
            stats["errors"][key] = stats["errors"].get(key, 0) + 1
        if label is not None:
            write_jsonl(out_dir / "labels.jsonl", [{**rec, "label": label, "attempts": attempts}], "a")
        else:
            write_jsonl(out_dir / "exclusions.jsonl",
                        [{"id": rec["id"], "source": rec["source"], "errors": final_errors}], "a")

    def progress(i):
        el = time.time() - t0
        rate = i / el * 60 if el else 0
        eta = (len(todo) - i) / (i / el) / 60 if i and el else 0
        print(f"  {i}/{len(todo)} | {rate:.1f} records/min | ETA {eta:.0f} min | "
              f"tokens/call {llm.USAGE['tokens'] // max(llm.USAGE['calls'], 1)} | "
              f"waited on rate limits {llm.USAGE['wait_s'] / 60:.1f} min | deferred {deferred}", flush=True)

    i = 0
    try:
        if workers <= 1:
            for rec in todo:
                handle(rec, label_record(rec, call))
                i += 1
                if i % 5 == 0 or i == len(todo):
                    progress(i)
        else:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = {ex.submit(label_record, rec, call): rec for rec in todo}
                for fut in as_completed(futs):
                    handle(futs[fut], fut.result())
                    i += 1
                    if i % 5 == 0 or i == len(todo):
                        progress(i)
    except KeyboardInterrupt:
        print("\nStopped by you. Everything finished so far is saved; run the same command to resume.")
    finally:
        stats_path.write_text(json.dumps(_recount(out_dir, stats), indent=2))
    if deferred:
        print(f"{deferred} records hit API errors/rate limits and were NOT excluded: re-run to retry them.")
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample-size", type=int, default=config.SAMPLE_SIZE)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--model")
    a = ap.parse_args()
    run(a.sample_size, a.limit, workers=a.workers, model=a.model)

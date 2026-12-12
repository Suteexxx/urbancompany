import json

from engine import filter_records as F
from engine import label as L
from engine.common import dedupe, make_record, write_jsonl, read_jsonl
from tests.fixtures import build, SOURCES


def rec(source, text, thread="t", rating=None):
    return make_record(source, text, url=f"u/{abs(hash(text))}", thread_id=thread, rating=rating)


def test_dedupe_ignores_case_and_whitespace():
    a, b = rec("reddit", "Hello  World"), rec("youtube", "hello world")
    assert len(dedupe([a, b])) == 1


def test_filter_funnel_counts():
    rs = [rec("reddit", "I booked Urban Company again for AC service and it was fine"),
          rec("reddit", "My neighbour likes Urban Company"),            # no experience signal? (neighbour matches)
          rec("reddit", "Totally unrelated post about cricket scores today"),
          rec("playstore", "The technician came on time and the service was good", rating=5),
          rec("playstore", "ok", rating=5)]
    kept, funnel = F.filter_records(rs)
    assert funnel["1_raw"] == {"reddit": 3, "playstore": 2}
    assert funnel["3_about_urban_company"] == {"reddit": 2, "playstore": 2}
    assert funnel["5_min_length"]["playstore"] == 1
    assert all(r["text"] != "ok" for r in kept)


def test_sample_is_deterministic_and_caps_per_thread():
    rs = [rec("reddit", f"post number {i} about urban company", thread=f"T{i % 5}") for i in range(60)]
    a = L.stratified_sample(rs, 20, seed=42)
    b = L.stratified_sample(rs, 20, seed=42)
    assert [r["id"] for r in a] == [r["id"] for r in b]
    from collections import Counter
    assert max(Counter(r["thread_id"] for r in a).values()) <= 2
    assert len(a) == 10            # 5 threads x 2


def test_sample_balances_sources_and_star_buckets():
    rs = ([rec("playstore", f"neg {i} urban company service", rating=1, thread=f"n{i}") for i in range(50)]
          + [rec("playstore", f"pos {i} urban company service", rating=5, thread=f"p{i}") for i in range(50)])
    s = L.stratified_sample(rs, 20)
    assert sum(1 for r in s if r["rating"] == 1) == 10


def test_full_label_run_with_fake_llm(tmp_path, monkeypatch):
    monkeypatch.setenv("UC_DATA_DIR", str(tmp_path))
    from tests.test_gates import GOOD, TEXT
    recs = [make_record("reddit", TEXT + f" #{i}", url=f"u{i}", thread_id=f"t{i}") for i in range(6)]
    write_jsonl(tmp_path / "processed" / "filtered.jsonl", recs)
    calls = {"n": 0}

    def fake(system, user, **kw):
        calls["n"] += 1
        d = dict(GOOD)
        if "TEXT:" in user and "#5" in user:      # one record always fails the quote gate
            d["quote"] = "invented quote that is not there"
        return json.dumps(d)
    stats = L.run(sample_size=6, call=fake)
    assert stats["excluded"] == 1
    assert stats["first_pass_ok"] == 5
    assert len(read_jsonl(tmp_path / "processed" / "labels.jsonl")) == 5
    assert read_jsonl(tmp_path / "processed" / "exclusions.jsonl")[0]["errors"]
    # resume: nothing left to do
    before = calls["n"]
    L.run(sample_size=6, call=fake)
    assert calls["n"] == before


def test_golden_export_and_score(tmp_path, monkeypatch):
    monkeypatch.setenv("UC_DATA_DIR", str(tmp_path))
    from engine import golden
    from codebook import FIELDS
    import csv
    build(tmp_path / "processed", n=40)
    path = golden.export_golden(n=20)
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 20 and all(r["drop_trigger"] == "" for r in rows)
    ai = {r["id"]: r["label"] for r in read_jsonl(tmp_path / "processed" / "labels.jsonl")}
    for r in rows[:10]:                  # human copies AI labels exactly, except one field
        for f in FIELDS:
            r[f] = str(ai[r["id"]][f])
    rows[0]["drop_trigger"] = "other" if ai[rows[0]["id"]]["drop_trigger"] != "other" else "none"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    res = golden.score_golden(path)
    assert res["records_scored"] == 10
    assert res["per_field"]["drop_trigger"]["agreement"] == 0.9
    assert res["per_field"]["unmet_need"]["agreement"] == 1.0
    assert any(d["field"] == "drop_trigger" for d in res["disagreements"])


def test_rate_limit_errors_are_deferred_not_excluded(tmp_path, monkeypatch):
    monkeypatch.setenv("UC_DATA_DIR", str(tmp_path))
    from tests.test_gates import GOOD, TEXT
    from engine import llm
    recs = [make_record("reddit", TEXT + f" #{i}", url=f"u{i}", thread_id=f"t{i}") for i in range(4)]
    write_jsonl(tmp_path / "processed" / "filtered.jsonl", recs)

    def limited(system, user, **kw):
        raise llm.LLMError("rate_limited: gave up after repeated 429s")
    L.run(sample_size=4, call=limited)
    assert read_jsonl(tmp_path / "processed" / "exclusions.jsonl") == []     # nothing lost
    ok = lambda s, u, **kw: json.dumps(GOOD)
    stats = L.run(sample_size=4, call=ok)                                    # re-run picks them up
    assert stats["first_pass_ok"] == 4 and stats["excluded"] == 0


def test_parallel_workers_give_same_result(tmp_path, monkeypatch):
    monkeypatch.setenv("UC_DATA_DIR", str(tmp_path))
    from tests.test_gates import GOOD, TEXT
    recs = [make_record("reddit", TEXT + f" #{i}", url=f"u{i}", thread_id=f"t{i}") for i in range(12)]
    write_jsonl(tmp_path / "processed" / "filtered.jsonl", recs)
    stats = L.run(sample_size=12, call=lambda s, u, **kw: json.dumps(GOOD), workers=4)
    assert stats["first_pass_ok"] == 12
    assert len({r["id"] for r in read_jsonl(tmp_path / "processed" / "labels.jsonl")}) == 12


def test_model_override_is_passed_through(tmp_path, monkeypatch):
    monkeypatch.setenv("UC_DATA_DIR", str(tmp_path))
    from tests.test_gates import GOOD, TEXT
    seen = []
    recs = [make_record("reddit", TEXT + " #1", url="u1", thread_id="t1")]
    write_jsonl(tmp_path / "processed" / "filtered.jsonl", recs)

    def fake(system, user, model=None, **kw):
        seen.append(model)
        return json.dumps(GOOD)
    L.run(sample_size=1, call=fake, model="llama-3.3-70b-versatile")
    assert seen == ["llama-3.3-70b-versatile"]

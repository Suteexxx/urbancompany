import json

from engine import analysis as A
from engine import ask
from tests.fixtures import build


def df_from(tmp_path):
    build(tmp_path, n=60)
    return A.load_labels(tmp_path / "labels.jsonl")


def test_fallback_when_llm_unavailable(tmp_path):
    df = df_from(tmp_path)

    def boom(*a, **k):
        raise RuntimeError("no key")
    res = ask.answer(df, "why do customers stop booking after service", call=boom)
    assert res["mode"] == "fallback" and len(res["evidence"]) > 0


def test_llm_answer_with_invented_quote_is_rejected(tmp_path):
    df = df_from(tmp_path)
    ev_ids = list(ask.retrieve(df, "booking service").id)

    def liar(*a, **k):
        return json.dumps({"answer": 'People say "this quote is invented by the model".',
                           "cited_ids": ev_ids[:1]})
    assert ask.answer(df, "booking service", call=liar)["mode"] == "fallback"


def test_llm_answer_citing_unknown_ids_is_rejected(tmp_path):
    df = df_from(tmp_path)
    liar = lambda *a, **k: json.dumps({"answer": "fine", "cited_ids": ["zzz"]})
    assert ask.answer(df, "booking service", call=liar)["mode"] == "fallback"


def test_valid_llm_answer_is_accepted(tmp_path):
    df = df_from(tmp_path)
    ids = list(ask.retrieve(df, "booking service").id)
    ok = lambda *a, **k: json.dumps({"answer": "Evidence is mixed.", "cited_ids": ids[:2]})
    assert ask.answer(df, "booking service", call=ok)["mode"] == "llm"

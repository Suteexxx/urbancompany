import copy

from engine.gates import check_label
from engine import label as L

TEXT = "The pro came late and charged extra, so I will not book urban company again."
GOOD = {"post_booking_expectation": "punctual_and_reliable", "need_trigger": "unclear",
        "turn_to_next": "local_provider", "rebook_driver": "none",
        "drop_trigger": "late_or_no_show", "outside_app_channel": "calls_local_provider",
        "rebook_status": "lapsed", "continuation_risk": 3, "journey_stage": "churned_or_stopping",
        "customer_tenure": "second_to_third", "service_category": "unclear", "city": "unclear",
        "household_type": "unclear", "discovery_channel": "unclear",
        "unmet_need": "reliable_arrival_slot", "quote": "The pro came late and charged extra"}


def bad(**kw):
    d = copy.deepcopy(GOOD)
    d.update(kw)
    return d


def test_good_label_passes():
    assert check_label(GOOD, TEXT) == []


def test_quote_must_be_verbatim():
    assert "quote_not_verbatim" in check_label(bad(quote="The pro arrived late"), TEXT)


def test_quote_whitespace_only_difference_is_ok():
    assert check_label(bad(quote="The pro  came   late"), TEXT) == []


def test_quote_case_sensitive():
    assert "quote_not_verbatim" in check_label(bad(quote="the pro came late and charged extra"), TEXT)


def test_value_must_be_in_codebook():
    errs = check_label(bad(drop_trigger="made_up_reason"), TEXT)
    assert any(e.startswith("bad_value:drop_trigger") for e in errs)


def test_risk_must_be_int_0_to_3():
    assert any(e.startswith("bad_value:continuation_risk") for e in check_label(bad(continuation_risk=4), TEXT))
    assert any(e.startswith("bad_value:continuation_risk") for e in check_label(bad(continuation_risk="3"), TEXT))
    assert any(e.startswith("bad_value:continuation_risk") for e in check_label(bad(continuation_risk=True), TEXT))


def test_missing_and_unknown_fields():
    d = copy.deepcopy(GOOD); del d["city"]
    assert "missing_field:city" in check_label(d, TEXT)
    assert "unknown_field:extra" in check_label(bad(extra=1), TEXT)
    assert check_label("not a dict", TEXT) == ["invalid_json"]


def test_logic_stopped_cannot_have_low_risk():
    assert "logic:R1_stopped_stage_needs_risk_2_or_3" in check_label(bad(continuation_risk=1), TEXT)


def test_logic_lapsed_needs_high_risk():
    assert "logic:R2_lapsed_needs_risk_2_or_3" in check_label(
        bad(journey_stage="post_service", continuation_risk=0, drop_trigger="none"), TEXT)


def test_logic_continued_multiple_low_risk():
    errs = check_label(bad(rebook_status="continued_multiple", journey_stage="rebooking",
                           continuation_risk=3), TEXT)
    assert "logic:R3_continued_multiple_needs_risk_0_or_1" in errs


def test_logic_drop_trigger_needs_risk():
    errs = check_label(bad(rebook_status="single_booking_active", journey_stage="post_service",
                           continuation_risk=0), TEXT)
    assert "logic:R4_drop_trigger_needs_risk_1_plus" in errs


def test_retry_then_success_and_exclusion():
    rec = {"id": "x", "source": "reddit", "text": TEXT, "rating": None, "meta": {}}
    import json
    calls = []

    def flaky(system, user, **kw):
        calls.append(user)
        return json.dumps(bad(quote="not in text at all") if len(calls) == 1 else GOOD)
    label, attempts, first, final = L.label_record(rec, flaky)
    assert attempts == 2 and label == GOOD and first and not final
    assert "failed these checks" in calls[1]

    always_bad = lambda s, u, **kw: json.dumps(bad(quote="nope nope nope"))
    label, attempts, first, final = L.label_record(rec, always_bad)
    assert label is None and attempts == 2 and final

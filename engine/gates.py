"""Quality gates run in code on EVERY AI label."""
from codebook import CODEBOOK, FIELDS, RISK_FIELD, value_ok
from engine.common import norm

MIN_QUOTE_CHARS = 8


def logic_errors(l: dict) -> list:
    e = []
    risk = l[RISK_FIELD]
    if l["journey_stage"] == "churned_or_stopping" and risk < 2:
        e.append("logic:R1_stopped_stage_needs_risk_2_or_3")
    if l["rebook_status"] == "lapsed" and risk < 2:
        e.append("logic:R2_lapsed_needs_risk_2_or_3")
    if l["rebook_status"] == "continued_multiple" and risk > 1:
        e.append("logic:R3_continued_multiple_needs_risk_0_or_1")
    if l["drop_trigger"] != "none" and risk < 1:
        e.append("logic:R4_drop_trigger_needs_risk_1_plus")
    if l["customer_tenure"] == "long_term_repeat" and l["rebook_status"] == "single_booking_active":
        e.append("logic:R5_long_term_repeat_vs_single_booking")
    if l["customer_tenure"] == "first_booking" and l["rebook_status"] == "continued_multiple":
        e.append("logic:R6_first_booking_vs_continued_multiple")
    return e


def check_label(label, record_text: str) -> list:
    """Return a list of error codes (empty list = passed)."""
    if not isinstance(label, dict):
        return ["invalid_json"]
    errors = []
    for f in FIELDS + ["quote"]:
        if f not in label:
            errors.append(f"missing_field:{f}")
    for f in label:
        if f not in CODEBOOK and f != "quote":
            errors.append(f"unknown_field:{f}")
    if errors:
        return errors
    for f in FIELDS:
        if not value_ok(f, label[f]):
            errors.append(f"bad_value:{f}={label[f]!r}")
    q = label["quote"]
    if not isinstance(q, str) or len(norm(q)) < MIN_QUOTE_CHARS:
        errors.append("quote_empty_or_too_short")
    elif norm(q) not in norm(record_text):
        errors.append("quote_not_verbatim")
    if not any(e.startswith("bad_value") for e in errors):
        errors += logic_errors(label)
    return errors

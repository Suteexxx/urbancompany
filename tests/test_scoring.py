import pandas as pd
import pytest

from codebook import NEEDS
from engine import analysis as A


def frame(rows):
    df = pd.DataFrame(rows)
    df["rating"] = df.get("rating")
    df["rating_bucket"] = "unrated"
    return df


def test_score_formula_by_hand():
    # 4 records; 2 name price (risk 3, first booking), 1 names pro continuity (risk 1, long term)
    df = frame([
        {"unmet_need": "transparent_final_price", "continuation_risk": 3, "customer_tenure": "first_booking"},
        {"unmet_need": "transparent_final_price", "continuation_risk": 3, "customer_tenure": "first_booking"},
        {"unmet_need": "same_professional_continuity", "continuation_risk": 1, "customer_tenure": "long_term_repeat"},
        {"unmet_need": "none", "continuation_risk": 0, "customer_tenure": "unclear"},
    ])
    w = pd.Series(1.0, index=df.index)
    ctrl = {"transparent_final_price": 1.0, "same_professional_continuity": 0.5}
    s = A.opportunity_scores(df, w, ctrl).set_index("need")
    price = 0.5 * 1.0 * 1.0 * 1.0               # reach .5, closeness 3/3, first-year 1, ctrl 1
    pro = 0.25 * (1 / 3) * 0.3 * 0.5
    assert s.loc["transparent_final_price", "raw"] == pytest.approx(price)
    assert s.loc["same_professional_continuity", "raw"] == pytest.approx(pro)
    assert s.loc["transparent_final_price", "score"] == pytest.approx(100.0)
    assert s.loc["same_professional_continuity", "score"] == pytest.approx(100 * pro / price)
    assert s.loc["transparent_final_price", "n"] == 2


def test_top_score_is_100_and_zero_controllability_zeroes_score():
    df = frame([{"unmet_need": n, "continuation_risk": 2, "customer_tenure": "first_booking"} for n in NEEDS])
    w = pd.Series(1.0, index=df.index)
    ctrl = {n: 1.0 for n in NEEDS}
    ctrl[NEEDS[0]] = 0.0
    s = A.opportunity_scores(df, w, ctrl).set_index("need")
    assert s.score.max() == pytest.approx(100.0)
    assert s.loc[NEEDS[0], "score"] == 0.0


def test_weights_change_reach():
    df = frame([
        {"unmet_need": "transparent_final_price", "continuation_risk": 2, "customer_tenure": "first_booking"},
        {"unmet_need": "fast_dispute_resolution", "continuation_risk": 2, "customer_tenure": "first_booking"}])
    w = pd.Series([3.0, 1.0])
    s = A.opportunity_scores(df, w, {n: 1.0 for n in NEEDS}).set_index("need")
    assert s.loc["transparent_final_price", "reach_pct"] == pytest.approx(75.0)


def test_exponent_zero_ignores_factor():
    df = frame([{"unmet_need": "transparent_final_price", "continuation_risk": 1, "customer_tenure": "first_booking"},
                {"unmet_need": "fast_dispute_resolution", "continuation_risk": 3, "customer_tenure": "first_booking"}])
    w = pd.Series(1.0, index=df.index)
    ctrl = {n: 1.0 for n in NEEDS}
    s = A.opportunity_scores(df, w, ctrl, exps=(1, 0, 1, 1)).set_index("need")
    assert s.loc["transparent_final_price", "score"] == pytest.approx(100.0)
    assert s.loc["fast_dispute_resolution", "score"] == pytest.approx(100.0)


def test_post_stratification_matches_public_histogram():
    df = pd.DataFrame({"rating": [1, 1, 1, 1, 5], "source": "playstore"})
    df["rating_bucket"] = ["neg_1_2"] * 4 + ["pos_4_5"]
    hist = [10, 10, 0, 40, 40]          # public: 20% neg, 0% mid, 80% pos
    w = A.compute_weights(df, "histogram", histogram=hist)
    neg_share = w[df.rating_bucket == "neg_1_2"].sum() / w.sum()
    assert neg_share == pytest.approx(0.20)
    assert w.mean() == pytest.approx(1.0)


def test_manual_discount_downweights_negative_only():
    df = pd.DataFrame({"rating": [1, 5, None]})
    df["rating_bucket"] = ["neg_1_2", "pos_4_5", "unrated"]
    df["source"] = "x"
    w = A.compute_weights(df, "manual", neg_discount=0.5)
    assert w.iloc[0] < w.iloc[1] and w.iloc[1] == pytest.approx(w.iloc[2])


def test_wcount_drops_noninformative_and_reports_pct():
    df = pd.DataFrame({"drop_trigger": ["none", "late_or_no_show", "late_or_no_show", "local_is_cheaper"]})
    t = A.wcount(df, "drop_trigger", pd.Series(1.0, index=df.index)).set_index("drop_trigger")
    assert t.loc["late_or_no_show", "n"] == 2
    assert t.loc["late_or_no_show", "pct"] == pytest.approx(200 / 3)

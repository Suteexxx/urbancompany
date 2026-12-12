"""ALL counting and scoring happens here, in code. The AI never counts."""
import numpy as np
import pandas as pd

from codebook import (CODEBOOK, DEFAULT_CONTROLLABILITY, FIELDS, NEEDS,
                      NON_INFORMATIVE, RISK_FIELD, TENURE_WEIGHT)
from engine.common import read_jsonl

SMALL_N = 10


# ---------------------------------------------------------------- loading ---
def load_labels(path) -> pd.DataFrame:
    rows = []
    for r in read_jsonl(path):
        row = {k: r.get(k) for k in ("id", "source", "date", "text", "url", "thread_id", "rating")}
        row.update(r["label"])
        rows.append(row)
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["rating"] = pd.to_numeric(df["rating"], errors="coerce")
    df["rating_bucket"] = np.select(
        [df.rating.isna(), df.rating <= 2, df.rating == 3],
        ["unrated", "neg_1_2", "mid_3"], default="pos_4_5")
    df["group"] = np.select(
        [df[RISK_FIELD] >= 2,
         df.rebook_status.isin(["continued_multiple", "continued_once_more"]) & (df[RISK_FIELD] <= 1)],
        ["at_risk", "continuer"], default="active_uncertain")
    return df


# ---------------------------------------------------- bias-aware weights ---
def compute_weights(df, mode="none", histogram=None, neg_discount=1.0, source_weights=None):
    """mode: none | histogram | manual.
    histogram = [n1..n5] public star counts of ALL raters -> post-stratification
    of rated records to the real star mix (corrects over-representation of
    unhappy reviewers). manual = down-weight 1-2 star records."""
    w = pd.Series(1.0, index=df.index)
    if mode == "histogram" and histogram and sum(histogram) > 0:
        tot = float(sum(histogram))
        pop = {"neg_1_2": (histogram[0] + histogram[1]) / tot,
               "mid_3": histogram[2] / tot,
               "pos_4_5": (histogram[3] + histogram[4]) / tot}
        rated = df[df.rating_bucket != "unrated"]
        for b, p in pop.items():
            share = (rated.rating_bucket == b).sum() / max(len(rated), 1)
            if share > 0:
                w[df.rating_bucket == b] = p / share
    elif mode == "manual":
        w[df.rating_bucket == "neg_1_2"] = neg_discount
    if source_weights:
        w = w * df.source.map(source_weights).fillna(1.0)
    return w * len(w) / w.sum()          # mean weight = 1


# ------------------------------------------------------------- counting ---
def wcount(df, field, w, drop_noninformative=True, order=None):
    """Raw n and weighted % per value, among informative records."""
    d = df[[field]].copy()
    d["w"] = w
    if drop_noninformative:
        d = d[~d[field].isin(NON_INFORMATIVE)]
    if d.empty:
        return pd.DataFrame(columns=[field, "n", "pct"])
    g = d.groupby(field).agg(n=("w", "size"), wsum=("w", "sum")).reset_index()
    g["pct"] = 100 * g.wsum / g.wsum.sum()
    g = g.drop(columns="wsum")
    if order:
        g[field] = pd.Categorical(g[field], order, ordered=True)
        return g.sort_values(field)
    return g.sort_values("n", ascending=False)


def coverage(df, field):
    """Share of records where the field carried information."""
    return 100 * (~df[field].isin(NON_INFORMATIVE)).mean() if len(df) else 0.0


def group_sizes(df, w):
    g = df.assign(w=w).groupby("group").agg(n=("w", "size"), wsum=("w", "sum")).reset_index()
    g["pct"] = 100 * g.wsum / g.wsum.sum()
    return g.drop(columns="wsum")


def compare_groups(df, w, field):
    """Within-group weighted % of each value for continuers vs at-risk, plus the
    percentage-point gap (at_risk - continuer)."""
    out = {}
    for grp in ("continuer", "at_risk"):
        sub = df[df.group == grp]
        out[grp] = wcount(sub, field, w[sub.index], drop_noninformative=True)
    a = out["continuer"].rename(columns={"n": "n_continuer", "pct": "pct_continuer"})
    b = out["at_risk"].rename(columns={"n": "n_at_risk", "pct": "pct_at_risk"})
    m = a.merge(b, on=field, how="outer").fillna(0)
    m["gap_pp"] = m.pct_at_risk - m.pct_continuer
    m["small_n"] = (m.n_continuer < SMALL_N) | (m.n_at_risk < SMALL_N)
    return m.sort_values("gap_pp", ascending=False)


def at_risk_by_segment(df, w, seg):
    d = df[~df[seg].isin(NON_INFORMATIVE)].copy()
    d["w"] = w[d.index]
    d["risky"] = (d.group == "at_risk") * d.w
    g = d.groupby(seg).agg(n=("w", "size"), w=("w", "sum"), risky=("risky", "sum")).reset_index()
    g["at_risk_pct"] = 100 * g.risky / g.w
    g["small_n"] = g.n < SMALL_N
    return g.drop(columns=["w", "risky"]).sort_values("at_risk_pct", ascending=False)


def segment_crosstab(df, w, seg, target):
    d = df[~df[seg].isin(NON_INFORMATIVE) & ~df[target].isin(NON_INFORMATIVE)].copy()
    d["w"] = w[d.index]
    if d.empty:
        return pd.DataFrame(), pd.Series(dtype=int)
    ct = d.pivot_table(index=seg, columns=target, values="w", aggfunc="sum", fill_value=0)
    pct = 100 * ct.div(ct.sum(axis=1), axis=0)
    return pct, d.groupby(seg).size()


# ---------------------------------------------------------- opportunity ---
def opportunity_scores(df, w, controllability=None, exps=(1, 1, 1, 1)):
    """score = reach^a x closeness^b x first_year^c x controllability^d,
    scaled so the top opportunity = 100. Weights w make it bias-aware."""
    c = {**DEFAULT_CONTROLLABILITY, **(controllability or {})}
    a, b, cc, d = exps
    total = float(w.sum())
    rows = []
    for need in NEEDS:
        m = df.unmet_need == need
        wn = float(w[m].sum())
        if m.sum() == 0:
            reach = closeness = fy = 0.0
        else:
            reach = wn / total
            closeness = float((w[m] * df.loc[m, RISK_FIELD] / 3).sum() / wn)
            fy = float((w[m] * df.loc[m, "customer_tenure"].map(TENURE_WEIGHT)).sum() / wn)
        raw = (reach ** a) * (closeness ** b) * (fy ** cc) * (c[need] ** d) if reach > 0 else 0.0
        rows.append({"need": need, "n": int(m.sum()), "reach_pct": 100 * reach,
                     "closeness": closeness, "first_year": fy,
                     "controllability": c[need], "raw": raw})
    t = pd.DataFrame(rows)
    top = t.raw.max()
    t["score"] = 100 * t.raw / top if top > 0 else 0.0
    t["small_n"] = t.n < SMALL_N
    return t.sort_values("score", ascending=False).reset_index(drop=True)


def rank_stability(df, w, controllability=None, exps=(1, 1, 1, 1), iters=200, seed=42):
    """Bootstrap the records: how often does each need land in the top 1 / top 3?"""
    rng = np.random.default_rng(seed)
    top1, top3 = dict.fromkeys(NEEDS, 0), dict.fromkeys(NEEDS, 0)
    n = len(df)
    for _ in range(iters):
        idx = rng.integers(0, n, n)
        sub = df.iloc[idx].reset_index(drop=True)
        s = opportunity_scores(sub, w.iloc[idx].reset_index(drop=True), controllability, exps)
        if s.raw.max() <= 0:
            continue
        top1[s.need.iloc[0]] += 1
        for nd in s.need.iloc[:3]:
            top3[nd] += 1
    return pd.DataFrame({"need": NEEDS,
                         "pct_top1": [100 * top1[k] / iters for k in NEEDS],
                         "pct_top3": [100 * top3[k] / iters for k in NEEDS]}
                        ).sort_values("pct_top3", ascending=False)


def sensitivity(df, histogram, controllability=None, exps=(1, 1, 1, 1)):
    """Rank of every need under different bias-correction assumptions."""
    cfgs = [("raw voice", dict(mode="none")),
            ("neg x0.75", dict(mode="manual", neg_discount=0.75)),
            ("neg x0.50", dict(mode="manual", neg_discount=0.50)),
            ("neg x0.35", dict(mode="manual", neg_discount=0.35))]
    if histogram:
        cfgs.append(("public star mix", dict(mode="histogram", histogram=histogram)))
    ranks = {}
    for name, kw in cfgs:
        s = opportunity_scores(df, compute_weights(df, **kw), controllability, exps)
        s["rank"] = s.score.rank(ascending=False, method="min").astype(int)
        ranks[name] = s.set_index("need")["rank"]
    return pd.DataFrame(ranks).sort_values(list(ranks)[0])

"""Streamlit dashboard. Reads ONLY data/processed - it never collects data."""
import json

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import config
from codebook import (CODEBOOK, DEFAULT_CONTROLLABILITY, NEEDS, NON_INFORMATIVE,
                      RESEARCH_QUESTIONS)
from engine import analysis as A
from engine import ask as ASK
from engine.common import read_jsonl

st.set_page_config(page_title="Urban Company - repeat-booking discovery engine",
                   page_icon="🔎", layout="wide")
PAL = px.colors.qualitative.Safe
pretty = lambda s: str(s).replace("_", " ")

# --------------------------------------------------------------- data ---
PD = config.processed_dir()


@st.cache_data(show_spinner=False)
def load(path: str, stamp: float):
    return A.load_labels(path)


def read_json(name, default=None):
    p = PD / name
    return json.loads(p.read_text()) if p.exists() else default


labels_path = PD / "labels.jsonl"
st.title("🔎 Urban Company - repeat-booking discovery engine")
st.caption(f"Business metric: **{config.BUSINESS_METRIC}** · Target user: "
           f"*{config.TARGET_USER}*")
st.warning("Research tool, **not investment advice**. Quotes are **unverified user "
           "claims** from public posts. Public voice over-represents unhappy "
           "customers, and customers who silently left leave no trace - see "
           "*Quality and evals* for how this is handled.", icon="⚠️")

if not labels_path.exists():
    st.error("No labelled data found in data/processed/. Run the pipeline first:")
    st.code("python run.py collect\npython run.py filter\npython run.py label", language="bash")
    st.stop()

raw_df = load(str(labels_path), labels_path.stat().st_mtime)
if raw_df.empty:
    st.error("labels.jsonl is empty.")
    st.stop()

funnel = read_json("funnel.json", {})
gate = read_json("gate_stats.json", {"first_pass_ok": len(raw_df), "retry_ok": 0, "excluded": 0, "errors": {}})
golden = read_json("golden_scores.json")
hist_file = read_json("play_histogram.json")
histogram = hist_file["counts_1_to_5"] if hist_file else None

# ------------------------------------------------------------ sidebar ---
with st.sidebar:
    st.header("Controls")
    sources = sorted(raw_df.source.unique())
    sel_sources = st.multiselect("Sources", sources, default=sources)
    st.subheader("Voice-bias correction")
    modes = ["None (raw voice)", "Manual: discount 1-2 star voices"]
    if histogram:
        modes.insert(1, "Post-stratify to public star histogram")
    bias_choice = st.radio("Method", modes, index=1 if histogram else 0)
    neg_discount = 1.0
    if bias_choice.startswith("Manual"):
        neg_discount = st.slider("Weight of 1-2 star records", 0.2, 1.0, 0.6, 0.05)
    st.subheader("Score factor emphasis")
    st.caption("1 = as in the formula. 0 = ignore the factor. 2 = double emphasis.")
    exps = (st.slider("Reach", 0.0, 2.0, 1.0, 0.25), st.slider("Closeness to stopping", 0.0, 2.0, 1.0, 0.25),
            st.slider("First-year weight", 0.0, 2.0, 1.0, 0.25), st.slider("Controllability", 0.0, 2.0, 1.0, 0.25))
    with st.expander("Controllability by need (my judgement, 0-1)"):
        ctrl = {n: st.slider(pretty(n), 0.0, 1.0, DEFAULT_CONTROLLABILITY[n], 0.05, key=f"c_{n}")
                for n in NEEDS}

df = raw_df[raw_df.source.isin(sel_sources)].reset_index(drop=True)
if df.empty:
    st.warning("Select at least one source.")
    st.stop()
mode = ("histogram" if bias_choice.startswith("Post") else
        "manual" if bias_choice.startswith("Manual") else "none")
w = A.compute_weights(df, mode=mode, histogram=histogram, neg_discount=neg_discount)

# ---------------------------------------------------------------- KPIs ---
raw_total = sum(funnel.get("1_raw", {}).values()) if funnel else None
kept_total = sum(funnel.get("5_min_length", {}).values()) if funnel else None
c = st.columns(5)
c[0].metric("Collected (raw)", f"{raw_total:,}" if raw_total else "n/a")
c[1].metric("Relevant after filter", f"{kept_total:,}" if kept_total else "n/a")
c[2].metric("Labelled & passed gates", f"{len(df):,}")
c[3].metric("Excluded by gates", gate.get("excluded", 0))
c[4].metric("AI vs human agreement", f"{golden['overall_agreement']:.0%}" if golden else "not run yet")
st.caption("Counts below are raw record counts (n) plus bias-weighted shares (%). "
           "Where n < 10 a result shows a **pattern, not its size**.")


# ------------------------------------------------------------- helpers ---
def dist(field, kind="bar", title=None, order=None, key=None):
    t = A.wcount(df, field, w, order=order)
    if t.empty:
        st.info(f"No informative records for {pretty(field)}.")
        return
    cov = A.coverage(df, field)
    title = title or pretty(field)
    if kind == "pie":
        fig = px.pie(t, names=field, values="pct", hole=0.45, color_discrete_sequence=PAL,
                     hover_data=["n"], title=title)
        fig.update_traces(textinfo="percent+label")
        fig.update_layout(showlegend=False)
    else:
        t2 = t.sort_values("pct")
        fig = px.bar(t2, x="pct", y=field, orientation="h", hover_data=["n"], title=title,
                     text=[f"{p:.0f}% (n={n})" for p, n in zip(t2.pct, t2.n)],
                     color_discrete_sequence=[PAL[0]])
        fig.update_layout(yaxis_title=None, xaxis_title="weighted % of informative records")
        fig.update_yaxes(ticktext=[pretty(v) for v in t2[field]], tickvals=list(t2[field]))
    fig.update_layout(height=340, margin=dict(l=10, r=10, t=50, b=10))
    st.plotly_chart(fig, width="stretch", key=key or f"d_{field}_{kind}")
    small = " · **small sample: pattern, not size**" if t.n.sum() < A.SMALL_N else ""
    st.caption(f"n = {int(t.n.sum())} informative of {len(df)} records "
               f"({cov:.0f}% coverage){small}")


def heat(pct, sizes, title, key):
    if pct.empty:
        st.info("Not enough informative records for this cross-tab.")
        return
    pct = pct.copy()
    pct.index = [f"{pretty(i)} (n={sizes[i]})" for i in pct.index]
    pct.columns = [pretty(c) for c in pct.columns]
    fig = px.imshow(pct.round(0), text_auto=True, aspect="auto",
                    color_continuous_scale="Blues", title=title)
    fig.update_layout(height=max(300, 60 * len(pct)), margin=dict(l=10, r=10, t=50, b=10),
                      coloraxis_colorbar_title="% of row")
    st.plotly_chart(fig, width="stretch", key=key)


tabs = st.tabs(["Opportunity areas", "Research questions", "Continuers vs at-risk",
                "Segments", "Ask the engine", "Evidence explorer",
                "Quality and evals", "How it works"])

# ============================================================ OPPORTUNITIES
with tabs[0]:
    st.subheader("Ranked opportunity areas")
    st.caption("score = reach × closeness-to-stopping × first-year weight × controllability, "
               "scaled so the top = 100. Change weights in the sidebar.")
    sc = A.opportunity_scores(df, w, ctrl, exps)
    sc = sc[sc.n > 0]
    if sc.empty or sc.raw.max() == 0:
        st.info("No unmet needs were labelled yet.")
    else:
        s2 = sc.sort_values("score")
        fig = px.bar(s2, x="score", y="need", orientation="h", color="score",
                     color_continuous_scale="Blues", hover_data=["n", "reach_pct", "closeness"],
                     text=[f"{v:.0f}  (n={n})" for v, n in zip(s2.score, s2.n)])
        fig.update_layout(height=max(380, 40 * len(s2)), yaxis_title=None,
                          coloraxis_showscale=False, margin=dict(l=10, r=10, t=10, b=10))
        fig.update_yaxes(ticktext=[pretty(v) for v in s2.need], tickvals=list(s2.need))
        st.plotly_chart(fig, width="stretch", key="opp_bar")
        show = sc.assign(need=sc.need.map(pretty)).rename(columns={
            "reach_pct": "reach %", "first_year": "first-yr wt"})
        show["small n"] = show.small_n.map({True: "pattern only", False: ""})
        st.dataframe(show[["need", "n", "reach %", "closeness", "first-yr wt",
                           "controllability", "score", "small n"]].round(2),
                     width="stretch", hide_index=True)
        c1, c2 = st.columns(2)
        with c1:
            fig = px.scatter(sc, x="reach_pct", y="closeness", size=sc.score.clip(lower=1),
                             text=sc.need.map(pretty), color="controllability",
                             color_continuous_scale="Viridis", title="Reach vs closeness to stopping")
            fig.update_traces(textposition="top center")
            fig.update_layout(height=420, xaxis_title="reach (% of weighted records)",
                              yaxis_title="closeness to stopping (0-1)")
            st.plotly_chart(fig, width="stretch", key="opp_scatter")
        with c2:
            with st.spinner("Bootstrapping 200 resamples..."):
                rs = A.rank_stability(df, w, ctrl, exps)
            rs = rs[rs.pct_top3 > 0].sort_values("pct_top3")
            fig = px.bar(rs, x="pct_top3", y="need", orientation="h",
                         title="Rank stability: % of 200 resamples in top 3",
                         text=[f"{v:.0f}%" for v in rs.pct_top3], color_discrete_sequence=[PAL[2]])
            fig.update_yaxes(ticktext=[pretty(v) for v in rs.need], tickvals=list(rs.need))
            fig.update_layout(height=420, yaxis_title=None, xaxis_title="% of resamples")
            st.plotly_chart(fig, width="stretch", key="opp_stab")
        st.markdown("**Does the ranking survive different bias assumptions?** (rank 1 = best)")
        sens = A.sensitivity(df, histogram, ctrl, exps)
        sens = sens.loc[[n for n in sens.index if n in set(sc.need)]]
        sens.index = [pretty(i) for i in sens.index]
        fig = px.imshow(sens, text_auto=True, aspect="auto", color_continuous_scale="Blues_r")
        fig.update_layout(height=max(320, 36 * len(sens)), coloraxis_showscale=False,
                          margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, width="stretch", key="opp_sens")

# ====================================================== RESEARCH QUESTIONS
with tabs[1]:
    st.subheader("The eight research questions, answered with counts")
    st.markdown(f"**Q1.** {RESEARCH_QUESTIONS['Q1']}")
    dist("post_booking_expectation")
    st.divider()
    st.markdown(f"**Q2.** {RESEARCH_QUESTIONS['Q2']}")
    dist("need_trigger")
    st.divider()
    st.markdown(f"**Q3.** {RESEARCH_QUESTIONS['Q3']}")
    dist("turn_to_next", "pie")
    st.divider()
    st.markdown(f"**Q4.** {RESEARCH_QUESTIONS['Q4']}")
    a, b = st.columns(2)
    with a: dist("rebook_driver", title="Why they rebook / would rebook")
    with b: dist("drop_trigger", title="Why they stop / would not rebook")
    st.divider()
    st.markdown(f"**Q5.** {RESEARCH_QUESTIONS['Q5']}")
    a, b = st.columns([2, 1])
    with a: dist("outside_app_channel", "pie")
    with b:
        off = (~df.outside_app_channel.isin(NON_INFORMATIVE)).mean() * 100
        st.metric("Records mentioning an off-app channel", f"{off:.0f}%")
        d = (df.outside_app_channel == "deals_directly_with_professional").sum()
        st.metric("Deal directly with the professional", f"{d} records")
    st.divider()
    st.markdown(f"**Q6.** {RESEARCH_QUESTIONS['Q6']}")
    a, b, c3 = st.columns(3)
    with a: dist("rebook_status", "pie")
    with b: dist("continuation_risk", order=[0, 1, 2, 3], title="Continuation risk (0-3)")
    with c3: dist("customer_tenure", "pie")
    st.divider()
    st.markdown(f"**Q7.** {RESEARCH_QUESTIONS['Q7']} (details in the *Segments* tab)")
    a, b = st.columns(2)
    with a: dist("service_category", "pie")
    with b: dist("city", "pie")
    a, b = st.columns(2)
    with a: dist("household_type", "pie")
    with b: dist("discovery_channel", "pie")
    st.divider()
    st.markdown(f"**Q8.** {RESEARCH_QUESTIONS['Q8']}")
    dist("unmet_need")

# ================================================= CONTINUERS vs AT-RISK
with tabs[2]:
    st.subheader("Who comes back, and who is slipping away")
    st.caption("Continuers = booked again and risk 0-1. At-risk = risk 2-3 (leaning away or stopped). "
               "Based on each person's own account.")
    gs = A.group_sizes(df, w)
    a, b = st.columns([1, 2])
    with a:
        fig = px.pie(gs, names="group", values="pct", hole=0.45, hover_data=["n"],
                     color="group", color_discrete_map={"continuer": PAL[2], "at_risk": PAL[1],
                                                        "active_uncertain": "#bbbbbb"})
        fig.update_traces(textinfo="percent+label")
        fig.update_layout(showlegend=False, height=330, margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, width="stretch", key="grp_pie")
        st.dataframe(gs.round(1), hide_index=True, width="stretch")
    with b:
        rows = []
        for f in ["drop_trigger", "rebook_driver", "unmet_need", "outside_app_channel",
                  "turn_to_next", "service_category", "discovery_channel", "need_trigger"]:
            m = A.compare_groups(df, w, f)
            if len(m):
                m.insert(0, "field", f)
                m = m.rename(columns={f: "value"})
                rows.append(m)
        allg = pd.concat(rows) if rows else pd.DataFrame()
        if len(allg):
            top = pd.concat([allg.head(6), allg.tail(6)]).drop_duplicates(["field", "value"]).sort_values("gap_pp")
            top["label"] = top.field.map(pretty) + ": " + top.value.map(pretty)
            fig = px.bar(top, x="gap_pp", y="label", orientation="h",
                         color=top.gap_pp > 0, color_discrete_map={True: PAL[1], False: PAL[2]},
                         title="Biggest gaps: at-risk minus continuers (percentage points)")
            fig.update_layout(height=480, showlegend=False, yaxis_title=None,
                              margin=dict(l=10, r=10, t=50, b=10))
            st.plotly_chart(fig, width="stretch", key="grp_gap")
            st.caption("Right of zero = more common among at-risk customers; left = more common "
                       "among continuers. Rows with small n are shown in the tables below.")
    for f in ["drop_trigger", "rebook_driver", "unmet_need", "outside_app_channel", "discovery_channel"]:
        m = A.compare_groups(df, w, f)
        with st.expander(f"{pretty(f)}: continuers vs at-risk", expanded=f in ("drop_trigger", "rebook_driver")):
            if m.empty:
                st.info("Not enough informative records.")
                continue
            fig = go.Figure()
            fig.add_bar(name="continuers", x=m[f].map(pretty), y=m.pct_continuer, marker_color=PAL[2])
            fig.add_bar(name="at-risk", x=m[f].map(pretty), y=m.pct_at_risk, marker_color=PAL[1])
            fig.update_layout(barmode="group", height=340, yaxis_title="% within group",
                              margin=dict(l=10, r=10, t=10, b=10))
            st.plotly_chart(fig, width="stretch", key=f"grp_{f}")
            st.dataframe(m.rename(columns={f: "value"}).round(1), hide_index=True, width="stretch")
    st.markdown("#### Company signals (triangulation, not customer voice)")
    ctx = read_jsonl(PD / "company_context.jsonl")
    if ctx:
        st.metric("Shareholder-letter / transcript paragraphs mentioning repeat / retention", len(ctx))
        with st.expander("Show paragraphs"):
            for r in ctx[:15]:
                st.markdown(f"> {r['text'][:450]}…  \n*{r['url']}*")
    else:
        st.info("No company documents processed. Put PDFs in data/manual/company_docs/ and re-run "
                "`python run.py collect manual` then `python run.py filter`.")

# ============================================================== SEGMENTS
with tabs[3]:
    st.subheader("How patterns differ by segment")
    seg = st.selectbox("Segment by", ["service_category", "city", "household_type", "discovery_channel"],
                       format_func=pretty)
    risk = A.at_risk_by_segment(df, w, seg)
    a, b = st.columns([1, 2])
    with a:
        sizes = A.wcount(df, seg, w)
        if len(sizes):
            fig = px.pie(sizes, names=seg, values="n", hole=0.45, color_discrete_sequence=PAL,
                         title=f"Records by {pretty(seg)}")
            fig.update_traces(textinfo="percent+label")
            fig.update_layout(showlegend=False, height=360)
            st.plotly_chart(fig, width="stretch", key="seg_pie")
    with b:
        if len(risk):
            fig = px.bar(risk.sort_values("at_risk_pct"), x="at_risk_pct", y=seg, orientation="h",
                         text=[f"{p:.0f}% (n={n})" for p, n in zip(risk.sort_values('at_risk_pct').at_risk_pct,
                                                                 risk.sort_values('at_risk_pct').n)],
                         title=f"At-risk share by {pretty(seg)}", color_discrete_sequence=[PAL[1]])
            fig.update_yaxes(ticktext=[pretty(v) for v in risk.sort_values("at_risk_pct")[seg]],
                             tickvals=list(risk.sort_values("at_risk_pct")[seg]))
            fig.update_layout(height=360, yaxis_title=None, xaxis_title="% of segment records at risk")
            st.plotly_chart(fig, width="stretch", key="seg_risk")
        else:
            st.info("This segment field is mostly 'unclear' in the data.")
    for tgt in ("unmet_need", "drop_trigger", "rebook_driver"):
        pct, sz = A.segment_crosstab(df, w, seg, tgt)
        heat(pct, sz, f"{pretty(tgt)} by {pretty(seg)} (% of row)", f"seg_{tgt}")
    st.caption("Segment fields are only filled when the post states them, so n per cell is small. "
               "Treat differences as patterns to test, not measured sizes.")

# =========================================================== ASK THE ENGINE
with tabs[4]:
    st.subheader("Ask the engine")
    st.caption("Answers use ONLY the labelled evidence that matches your question. If the AI "
               "is unavailable or cites something not in the evidence, a counts-based fallback is shown.")
    with st.form("ask"):
        q = st.text_input("Your question", placeholder="Why do customers stop booking after AC service?")
        go_btn = st.form_submit_button("Ask")
    if go_btn and q.strip():
        res = ASK.answer(df, q.strip())
        label = {"llm": "AI summary from evidence", "fallback": "Fallback: counts from matched evidence",
                 "no_evidence": "No evidence"}[res["mode"]]
        st.markdown(f"**{label}**")
        st.write(res["answer"])
        ev = res["evidence"]
        if len(ev):
            st.markdown(f"**Evidence ({len(ev)} records)**")
            for r in ev.itertuples():
                st.markdown(f"> {r.text[:400]}{'…' if len(r.text) > 400 else ''}  \n"
                            f"*{r.source} · risk {r.continuation_risk} · {r.unmet_need} · "
                            f"[source]({r.url})*" if r.url.startswith("http") else
                            f"> {r.text[:400]}  \n*{r.source}*")

# ======================================================== EVIDENCE EXPLORER
with tabs[5]:
    st.subheader("Evidence explorer")
    a, b, c3 = st.columns(3)
    f_field = a.selectbox("Filter field", ["(none)"] + list(CODEBOOK), format_func=pretty)
    vals = sorted(df[f_field].astype(str).unique()) if f_field != "(none)" else []
    f_val = b.selectbox("Value", vals, format_func=pretty) if vals else None
    kw = c3.text_input("Text contains")
    ex = df.copy()
    if f_val is not None:
        ex = ex[ex[f_field].astype(str) == f_val]
    if kw:
        ex = ex[ex.text.str.contains(kw, case=False, regex=False)]
    st.caption(f"{len(ex)} records")
    cols = ["id", "source", "rating", "date", "group", "unmet_need", "drop_trigger",
            "rebook_driver", "continuation_risk", "service_category", "text"]
    st.dataframe(ex[cols], width="stretch", hide_index=True, height=360)
    st.download_button("Download filtered CSV", ex.drop(columns=["text"]).to_csv(index=False),
                       "evidence.csv", "text/csv")
    if len(ex):
        pick = st.selectbox("Open a record", ex.id.tolist())
        r = ex[ex.id == pick].iloc[0]
        st.write(r.text)
        st.json({k: (v.item() if hasattr(v, "item") else v) for k, v in r.items()
                 if k in CODEBOOK})
        if str(r.url).startswith("http"):
            st.markdown(f"[Open source]({r.url})")

# ======================================================== QUALITY AND EVALS
with tabs[6]:
    st.subheader("Quality and evals")
    st.markdown("#### 1. Data funnel (counts per source at every step)")
    if funnel:
        fd = pd.DataFrame([{"step": s, "source": src, "records": n}
                           for s, d in funnel.items() for src, n in d.items()])
        fig = px.bar(fd, x="step", y="records", color="source", barmode="group",
                     color_discrete_sequence=PAL)
        fig.update_layout(height=360, margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, width="stretch", key="q_funnel")
    else:
        st.info("funnel.json not found.")
    wlog = read_json("web_log.json", [])
    if wlog:
        st.markdown("**Web collection yield (Firecrawl primary, Tavily backup)**")
        wl = pd.DataFrame(wlog)
        a, b = st.columns(2)
        with a:
            pv = wl.provider.value_counts().rename_axis("provider").reset_index(name="queries")
            fig = px.pie(pv, names="provider", values="queries", hole=0.45,
                         title="Which provider answered each query",
                         color_discrete_sequence=PAL)
            fig.update_layout(height=300, margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig, width="stretch", key="q_provider")
        with b:
            ys = wl.groupby("target").chunks.sum().reset_index().sort_values("chunks")
            fig = px.bar(ys, x="chunks", y="target", orientation="h",
                         title="Evidence chunks collected per site",
                         color_discrete_sequence=[PAL[0]])
            fig.update_layout(height=300, margin=dict(l=10, r=10, t=40, b=10), yaxis_title=None)
            st.plotly_chart(fig, width="stretch", key="q_yield")
        empty = wl[wl.chunks == 0]
        if len(empty):
            with st.expander(f"{len(empty)} queries returned nothing (and why)"):
                st.dataframe(empty.astype({"notes": str})[["target", "query", "notes"]],
                             hide_index=True, width="stretch")
    st.markdown("#### 2. Quality gates on every AI label")
    tot = gate["first_pass_ok"] + gate["retry_ok"] + gate["excluded"]
    a, b = st.columns(2)
    with a:
        gd = pd.DataFrame({"outcome": ["passed first try", "passed after 1 retry", "excluded"],
                           "records": [gate["first_pass_ok"], gate["retry_ok"], gate["excluded"]]})
        fig = px.pie(gd, names="outcome", values="records", hole=0.45,
                     color_discrete_sequence=[PAL[2], PAL[3], PAL[1]])
        fig.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, width="stretch", key="q_gate")
        if tot:
            st.caption(f"{100 * gate['first_pass_ok'] / tot:.0f}% passed first try; "
                       f"{100 * gate['excluded'] / tot:.0f}% excluded.")
    with b:
        errs = pd.DataFrame(list(gate.get("errors", {}).items()), columns=["failure type", "count"])
        if len(errs):
            fig = px.bar(errs.sort_values("count"), x="count", y="failure type", orientation="h",
                         title="First-attempt failures by type", color_discrete_sequence=[PAL[1]])
            fig.update_layout(height=320, margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig, width="stretch", key="q_err")
        else:
            st.info("No gate failures logged.")
    ex_rows = read_jsonl(PD / "exclusions.jsonl")
    if ex_rows:
        with st.expander(f"Excluded records ({len(ex_rows)}) and why"):
            st.dataframe(pd.DataFrame(ex_rows).astype({"errors": str}), hide_index=True,
                         width="stretch")
    st.markdown("#### 3. Golden set: AI vs human labels")
    if golden:
        g = pd.DataFrame([{"field": k, **v} for k, v in golden["per_field"].items()])
        fig = px.bar(g.sort_values("agreement"), x="agreement", y="field", orientation="h",
                     text=[f"{v:.0%} (n={n})" for v, n in zip(g.sort_values("agreement").agreement,
                                                              g.sort_values("agreement").n)],
                     color_discrete_sequence=[PAL[0]])
        fig.update_layout(height=480, xaxis_tickformat=".0%", margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, width="stretch", key="q_golden")
        st.caption(f"Overall agreement {golden['overall_agreement']:.0%} on "
                   f"{golden['records_scored']} hand-labelled records. With 20 records each field has "
                   "a wide margin of error; treat low fields as 'AI unreliable here'.")
        if golden["disagreements"]:
            with st.expander(f"Where the AI was wrong ({len(golden['disagreements'])} disagreements)"):
                st.dataframe(pd.DataFrame(golden["disagreements"]), hide_index=True,
                             width="stretch")
    else:
        st.info("Golden set not scored yet: `python run.py golden-export`, fill the CSV by hand, "
                "then `python run.py golden-score`.")
    st.markdown("#### 4. How the two biases are handled")
    st.markdown("**Bias A - unhappy people post more.** (i) Play Store reviews are collected per "
                "star, (ii) sampling is balanced across source × star-bucket, (iii) records are "
                "re-weighted either to the app's **public star histogram** (all raters) or by a "
                "manual discount, and (iv) the ranking is re-run under 5 assumptions (heatmap in "
                "the first tab).")
    mix = df.rating_bucket.value_counts().rename_axis("bucket").reset_index(name="n")
    a, b = st.columns(2)
    with a:
        fig = px.pie(mix, names="bucket", values="n", hole=0.45, title="Star mix of labelled records",
                     color_discrete_sequence=PAL)
        fig.update_layout(height=300, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig, width="stretch", key="q_mix")
    with b:
        if histogram:
            h = pd.DataFrame({"stars": [1, 2, 3, 4, 5], "raters": histogram})
            fig = px.bar(h, x="stars", y="raters", title="Public Play Store histogram (all raters)",
                         color_discrete_sequence=[PAL[4]])
            fig.update_layout(height=300, margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig, width="stretch", key="q_hist")
        else:
            st.info("No public histogram saved (run the Play Store collector).")
    st.markdown("**Bias B - customers who left silently leave no trace.** The data cannot count them. "
                "What the engine does instead:")
    lap = (df.rebook_status == "lapsed").mean() * 100
    ar = (df.group == "at_risk").mean() * 100
    unk = (df.rebook_status == "unclear").mean() * 100
    m = st.columns(3)
    m[0].metric("Records of customers who describe having lapsed", f"{lap:.0f}%")
    m[1].metric("Records classed at-risk (risk 2-3)", f"{ar:.0f}%")
    m[2].metric("Records with no booking-history signal", f"{unk:.0f}%")
    nr = st.number_input("Optional: company-reported share of users who do NOT repeat (%), from a "
                         "shareholder letter you have read", 0.0, 100.0, 0.0, 1.0)
    if nr > 0 and ar > 0:
        st.metric("Implied under-representation of leavers in public voice", f"{nr / ar:.1f}x",
                  help="Company-reported non-repeat % divided by the at-risk % seen in public voice.")
        st.caption("Treat this as a rough calibration: it assumes one definition of 'non-repeat' "
                   "across sources, which will not be exact.")
    st.markdown("#### 5. Known limitations")
    st.markdown("- Public posts are not a random sample of customers.\n"
                "- Segment fields (city, household, channel) are often not stated.\n"
                "- AI labels contain errors; see the golden-set agreement above.\n"
                "- Controllability is a judgement call, adjustable in the sidebar.")

# ============================================================ HOW IT WORKS
with tabs[7]:
    st.subheader("How it works")
    st.markdown(f"""
**Pipeline** (all code in the repo; the app only reads `data/processed/`):

1. **Collect** - public web pages (Reddit threads, forums, Quora, review sites, YouTube pages) through
   the **Firecrawl** API, with **Tavily** as automatic backup if Firecrawl fails, is out of credits or
   returns nothing; optional keyless Play Store / App Store reviews; manual CSV imports; and Urban
   Company shareholder letters / transcripts (public documents, used only for triangulation). Pages
   are split into evidence chunks; every query logs which provider answered.
2. **Filter** - keep records that are *about Urban Company* **and** describe an experience or
   rebooking behaviour; counts are printed per source at each step.
3. **Codebook** - {len(CODEBOOK)} fields, each tied to one research question, each with a closed list of values.
4. **AI labelling** - fixed seed ({config.SEED}), ≤ {config.MAX_PER_THREAD} records per thread, balanced
   across source × star bucket. The LLM returns one value per field plus a supporting quote.
5. **Quality gates in code** - the quote must appear word for word; values must be in the codebook;
   logic rules must hold (e.g. a *lapsed* customer cannot have risk 0). One retry, then exclusion.
6. **Analysis in code** - all counts, comparisons and scores are computed with pandas, not by the AI.
7. **Golden set** - 20 records labelled by a human blind to the AI, with field-level agreement.

**Opportunity score** = reach × closeness to stopping × first-year weight × controllability, scaled
so the top = 100.

| Factor | Meaning | How computed |
|---|---|---|
| Reach | how common the need is | bias-weighted share of records naming it |
| Closeness to stopping | how near the people are to leaving | mean continuation_risk ÷ 3 |
| First-year weight | how early in the relationship | 1.0 first booking, 0.7 second-third, 0.3 long-term, 0.6 unclear |
| Controllability | how much the company can change it | my judgement (0-1), editable |

**Model:** `{config.GROQ_MODEL}` via Groq. The API key is read from `st.secrets` or an environment
variable and is never in the code.
""")

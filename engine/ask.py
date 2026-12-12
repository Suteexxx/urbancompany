"""Ask the engine: answer ONLY from matched, labelled evidence."""
import json
import re

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from codebook import FIELDS, NON_INFORMATIVE
from engine import llm

SYS = ("You answer a product researcher's question using ONLY the numbered evidence "
       "records given. Do not use outside knowledge. Return JSON: "
       '{"answer": "<=120 words, plain language", "cited_ids": ["..."]}. '
       "Any phrase you put in quotation marks must be copied exactly from the evidence. "
       "If the evidence cannot answer, say so.")


def _doc(row):
    labs = " ".join(f"{f} {str(row[f]).replace('_', ' ')}" for f in FIELDS
                    if str(row[f]) not in NON_INFORMATIVE)
    return f"{row['text']} {labs}"


def retrieve(df, question, k=8):
    if df.empty:
        return df.iloc[0:0]
    docs = df.apply(_doc, axis=1).tolist()
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), min_df=1)
    mat = vec.fit_transform(docs + [question])
    sims = linear_kernel(mat[-1], mat[:-1]).ravel()
    idx = sims.argsort()[::-1][:k]
    idx = [i for i in idx if sims[i] > 0]
    return df.iloc[idx].assign(match_score=[round(float(sims[i]), 3) for i in idx])


def _quotes_ok(answer: str, evidence: pd.DataFrame) -> bool:
    blob = " ".join(evidence.text.tolist()).lower()
    for q in re.findall(r"[\"“”]([^\"“”]{6,})[\"“”]", answer):
        if q.lower() not in blob:
            return False
    return True


def fallback(question, ev):
    lines = [f"Matched {len(ev)} labelled records (shown below). Top patterns among them:"]
    for f in ("drop_trigger", "rebook_driver", "unmet_need", "outside_app_channel"):
        vc = ev[~ev[f].isin(NON_INFORMATIVE)][f].value_counts().head(2)
        if len(vc):
            lines.append(f"- {f}: " + ", ".join(f"{k} (n={v})" for k, v in vc.items()))
    return "\n".join(lines)


def answer(df, question, k=8, call=llm.chat_json):
    ev = retrieve(df, question, k)
    if ev.empty:
        return {"mode": "no_evidence", "answer": "No matching evidence in the labelled data.",
                "evidence": ev}
    block = "\n".join(f"[{r.id}] ({r.source}, risk {r.continuation_risk}) {r.text[:500]}"
                      for r in ev.itertuples())
    try:
        raw = call(SYS, f"QUESTION: {question}\n\nEVIDENCE:\n{block}", max_tokens=500)
        data = llm.parse_json(raw) or {}
        ans, cited = data.get("answer", ""), data.get("cited_ids", [])
        if ans and set(cited) <= set(ev.id) and _quotes_ok(ans, ev):
            return {"mode": "llm", "answer": ans, "evidence": ev}
    except Exception:
        pass
    return {"mode": "fallback", "answer": fallback(question, ev), "evidence": ev}

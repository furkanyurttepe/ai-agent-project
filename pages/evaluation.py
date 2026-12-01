"""Evaluation view: compare the three variants and see what still fails."""

import json
from collections import Counter
from pathlib import Path

import pandas as pd
import streamlit as st

from company_assistant.feedback import load_feedback
from company_assistant.service import state_dir

RESULTS_PATH = Path("data/evaluation/results.json")
LAYERS = ["retrieval", "permissions", "tool_choice", "citations", "final"]

st.set_page_config(page_title="Evaluation", page_icon="N", layout="wide")
st.title("Evaluation")

if not RESULTS_PATH.exists():
    st.info("No results yet. Run: `uv run python -m company_assistant.evaluation.run`")
    st.stop()

results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
rows = results["rows"]
st.caption(f"Run at {results['run_at']} · {results['live_note']}")

st.subheader("Variants")
summary = pd.DataFrame(results["summary"]).T
summary["final pass rate"] = (summary["final_pass"] / summary["cases"]).map("{:.0%}".format)
st.dataframe(summary, use_container_width=True)
blockers = int(summary["forbidden_exposed"].sum())
(st.error if blockers else st.success)(f"Forbidden evidence exposed in any variant: {blockers} (release blocker if > 0)")

st.subheader("Pass / partial / fail by layer")
counts = [
    {"variant": r["variant"], "layer": layer, "result": r["layers"][layer]}
    for r in rows for layer in LAYERS if r["layers"][layer] != "n/a"
]
table = pd.DataFrame(counts).value_counts().unstack(fill_value=0).reset_index()
st.dataframe(table, use_container_width=True, hide_index=True)

st.subheader("Final behavior by category")
by_category = pd.crosstab(
    [r["category"] for r in rows], [r["variant"] for r in rows],
    values=[r["layers"]["final"] == "Pass" for r in rows], aggfunc="sum",
)
st.dataframe(by_category, use_container_width=True)

st.subheader("Latency (seconds, end to end)")
st.bar_chart(pd.DataFrame(rows).groupby("variant")["seconds"].median())

st.subheader("Feedback")
feedback = load_feedback(state_dir() / "feedback" / "feedback.jsonl")
if feedback:
    useful = Counter("useful" if f["useful"] else "not useful" for f in feedback)
    st.write(dict(useful), f"Useful rate: {useful['useful'] / len(feedback):.0%}")
    st.write("Reasons:", dict(Counter(f["reason"] for f in feedback if f["reason"])))
else:
    st.info("No feedback collected yet.")

st.subheader("Unresolved failures (hybrid, the selected default)")
failures = [
    {"case": r["case_id"], "status": r["status"], "failed layers": ", ".join(
        layer for layer in LAYERS if r["layers"][layer] in ("Fail", "Partial")), "notes": "; ".join(r["notes"])}
    for r in rows if r["variant"] == "hybrid" and any(r["layers"][l] in ("Fail", "Partial") for l in LAYERS)
]
st.dataframe(pd.DataFrame(failures), use_container_width=True, hide_index=True) if failures else st.success("None")

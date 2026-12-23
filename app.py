"""Streamlit chat UI: `streamlit run app.py`"""
from __future__ import annotations

import streamlit as st

from data_agent.agent import DataAnalystAgent
from data_agent.config import Settings
from data_agent.db import ensure_demo_db
from data_agent.sql_guard import get_schema

st.set_page_config(page_title="AI Data Analyst", page_icon="📊", layout="wide")
settings = Settings()
ensure_demo_db(settings.db_path)

EXAMPLES = [
    "What was monthly revenue in 2026 and which month was the best?",
    "Which product category has the highest gross margin?",
    "Top 5 cities by revenue from B2B customers",
    "How does the return rate differ by sales channel?",
]

with st.sidebar:
    st.header("📊 AI Data Analyst")
    st.caption(f"Model: `{settings.model}` · effort: `{settings.effort}`")
    st.subheader("Database schema")
    for table, cols in get_schema(settings.db_path).items():
        with st.expander(table):
            st.code("\n".join(f"{c['name']}: {c['type']}" for c in cols), language="text")
    st.subheader("Try asking")
    for ex in EXAMPLES:
        if st.button(ex, width="stretch"):
            st.session_state.pending = ex

if "history" not in st.session_state:
    st.session_state.history = []

for turn in st.session_state.history:
    with st.chat_message(turn["role"]):
        st.markdown(turn["content"])
        for chart in turn.get("charts", []):
            st.image(str(chart))

question = st.chat_input("Ask a business question about the shop data…")
question = question or st.session_state.pop("pending", None)
if question:
    st.session_state.history.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        status = st.status("Analyzing…", expanded=False)
        agent = DataAnalystAgent(
            settings=settings,
            on_step=lambda s: status.write(
                f"{'❌' if s.is_error else '✅'} `{s.tool}` "
                f"{s.input.get('purpose') or s.input.get('title') or ''}"),
        )
        result = agent.ask(question)
        status.update(label=f"Done · {len(result.steps)} tool calls", state="complete")
        st.markdown(result.answer)
        for chart in result.charts:
            st.image(str(chart))
        if result.queries:
            with st.expander("SQL used"):
                for q in result.queries:
                    st.code(q, language="sql")
    st.session_state.history.append(
        {"role": "assistant", "content": result.answer, "charts": result.charts})

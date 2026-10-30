"""Streamlit chat UI.  Run locally:  streamlit run chatbot/app.py   (after loading env vars)."""
from __future__ import annotations

import os
import uuid

import pandas as pd
import streamlit as st

import bq
import settings
from agent import Agent

st.set_page_config(page_title="Fernhill Analytics Assistant", page_icon="📊", layout="wide")

SAMPLES = [
    "What was net revenue by category in the latest full month?",
    "Show the monthly net revenue trend for the last 12 months.",
    "Which brands have the highest return rate?",
    "Why do customers return jeans?",
    "How many customers are in each RFM segment?",
    "What is the average hours to ship by country?",
]


def gate() -> bool:
    passcode = os.environ.get("APP_PASSCODE", "")
    if not passcode or st.session_state.get("unlocked"):
        return True
    st.title("Fernhill Analytics Assistant")
    entered = st.text_input("Passcode", type="password")
    if entered:
        if entered == passcode:
            st.session_state.unlocked = True
            st.rerun()
        st.error("Wrong passcode.")
    return False


def chart(df: pd.DataFrame) -> None:
    if df is None or df.empty or len(df.columns) < 2:
        return
    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    if not numeric:
        return
    first = df.columns[0]
    looks_like_time = any(w in first.lower() for w in ("date", "month", "week", "year", "day"))
    if looks_like_time and len(df) > 2:
        st.line_chart(df.set_index(first)[numeric])
    elif not pd.api.types.is_numeric_dtype(df[first]) and 1 < len(df) <= 30:
        st.bar_chart(df.set_index(first)[numeric[0]])


def render(turn) -> None:
    st.markdown(turn.answer)
    for call in turn.calls:
        if call.tool == "run_sql" and call.sql:
            with st.expander("SQL used" + (" (failed)" if call.error else ""), expanded=False):
                st.code(call.sql, language="sql")
                if call.error:
                    st.caption(call.error)
                elif call.rows is not None:
                    st.caption(f"{len(call.rows)} rows · {call.bytes_processed / 1e6:.1f} MB scanned")
                    st.dataframe(call.rows, use_container_width=True, hide_index=True)
        if call.tool == "search_reviews" and call.reviews:
            with st.expander(f"Reviews used ({len(call.reviews)})"):
                for r in call.reviews:
                    st.markdown(f"**#{r['review_id']}** · {r['product_name']} · {r['rating']}★ · {r.get('sentiment') or 'not enriched'}")
                    st.caption(r["review_text"])
    for call in turn.calls:
        if call.tool == "run_sql" and call.rows is not None and not call.error:
            chart(call.rows)
            break


if not gate():
    st.stop()

if "agent" not in st.session_state:
    st.session_state.agent = Agent()
    st.session_state.turns = []
    st.session_state.session_id = uuid.uuid4().hex[:12]

with st.sidebar:
    st.header("Fernhill Analytics")
    st.caption("Answers come from the governed semantic layer in BigQuery. Every answer shows its SQL.")
    for q in SAMPLES:
        if st.button(q, use_container_width=True):
            st.session_state.pending = q
    if st.button("New chat", type="primary", use_container_width=True):
        for k in ("agent", "turns", "pending"):
            st.session_state.pop(k, None)
        st.rerun()
    used = len(st.session_state.turns)
    st.caption(f"Questions this session: {used}/{settings.MAX_QUESTIONS}")

st.title("Ask about sales, customers, products and reviews")

for i, turn in enumerate(st.session_state.turns):
    with st.chat_message("user"):
        st.markdown(turn.question)
    with st.chat_message("assistant"):
        render(turn)
        c1, c2, _ = st.columns([1, 1, 10])
        if c1.button("👍", key=f"up{i}"):
            bq.log_event(session_id=st.session_state.session_id, event="feedback",
                         question=turn.question, feedback="up", status="ok")
        if c2.button("👎", key=f"down{i}"):
            bq.log_event(session_id=st.session_state.session_id, event="feedback",
                         question=turn.question, feedback="down", status="ok")

question = st.chat_input("Ask a question") or st.session_state.pop("pending", None)
if question:
    if len(st.session_state.turns) >= settings.MAX_QUESTIONS:
        st.warning("This demo session has reached its question limit. Start a new chat to continue.")
    else:
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            with st.spinner("Thinking ..."):
                turn = st.session_state.agent.ask(question)
            render(turn)
        st.session_state.turns.append(turn)
        bq.log_event(
            session_id=st.session_state.session_id, event="question", question=question,
            answer=turn.answer, sql=[c.sql for c in turn.calls if c.sql], tools=[c.tool for c in turn.calls],
            bytes_processed=sum(c.bytes_processed for c in turn.calls),
            latency_ms=turn.latency_ms, status=turn.status,
        )

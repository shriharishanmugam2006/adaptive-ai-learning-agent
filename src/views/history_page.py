"""Quiz History page with filtering, score trend chart, and past attempt review."""

from __future__ import annotations

import html

import altair as alt
import pandas as pd
import streamlit as st

from src.database import Database
from src.styles import (
    difficulty_badge_html,
    format_duration,
    render_hero,
    source_badge_html,
)


def render_history_page(db: Database, user: dict) -> None:
    """Display saved SQLite quiz history with filters, trend chart, and actions."""
    render_hero(
        "Quiz History",
        "Review all completed attempts saved in SQLite, compare scores over time, and retake past quizzes.",
    )

    attempts = db.get_user_attempts(user["id"])

    if not attempts:
        st.info("You haven't completed any quizzes yet. Once you submit a quiz, it will appear here.")
        if st.button("Generate Your First Quiz", type="primary"):
            st.session_state["page"] = "generate"
            st.rerun()
        return

    # Filters
    f1, f2, f3 = st.columns([1.6, 1.0, 1.25])
    with f1:
        search = st.text_input("Search by quiz title", placeholder="Filter quizzes…", key="hist_search")
    with f2:
        diff_filter = st.selectbox(
            "Difficulty",
            options=["All", "easy", "medium", "hard"],
            format_func=lambda x: x.title(),
            key="hist_diff",
        )
    with f3:
        source_filter = st.selectbox(
            "Source",
            options=["All", "gemini_ai", "local_ai", "sample_preview"],
            format_func=lambda x: {
                "All": "All Sources",
                "gemini_ai": "Gemini AI",
                "local_ai": "Local AI",
                "sample_preview": "Sample Preview",
            }[x],
            key="hist_source",
        )

    filtered = attempts
    if search.strip():
        needle = search.strip().lower()
        filtered = [a for a in filtered if needle in a["quiz_title"].lower()]
    if diff_filter != "All":
        filtered = [a for a in filtered if a["quiz_difficulty"] == diff_filter]
    if source_filter != "All":
        filtered = [a for a in filtered if a["quiz_source"] == source_filter]

    # Summary strip
    avg_pct = sum(float(a["percentage"]) for a in filtered) / len(filtered) if filtered else 0.0
    best_pct = max((float(a["percentage"]) for a in filtered), default=0.0)
    m1, m2, m3 = st.columns(3)
    m1.metric("Matching Attempts", str(len(filtered)))
    m2.metric("Average Score", f"{avg_pct:.1f}%")
    m3.metric("Best Score", f"{best_pct:.1f}%")

    if not filtered:
        st.warning("No attempts match the current filters.")
        return

    # Trend chart
    ordered = list(reversed(filtered))
    chart_df = pd.DataFrame(
        [
            {
                "Attempt": f"#{idx + 1}",
                "Score (%)": float(a["percentage"]),
                "Quiz": a["quiz_title"],
                "Date": a["completed_at"],
                "Difficulty": a["quiz_difficulty"].title(),
            }
            for idx, a in enumerate(ordered)
        ]
    )
    st.markdown("#### Score History Trend")
    line_chart = (
        alt.Chart(chart_df)
        .mark_line(color="#0284C7", strokeWidth=3, point={"color": "#0D9488", "size": 75, "filled": True})
        .encode(
            x=alt.X("Attempt:N", sort=None, axis=alt.Axis(title=None)),
            y=alt.Y("Score (%):Q", scale=alt.Scale(domain=[0, 100])),
            tooltip=["Quiz:N", "Difficulty:N", "Score (%):Q", "Date:N"],
        )
        .properties(height=230)
    )
    st.altair_chart(line_chart, use_container_width=True)

    st.markdown("#### Saved Attempts")
    for att in filtered:
        c_info, c_rev, c_ret, c_del = st.columns([2.7, 0.95, 0.95, 0.9])
        with c_info:
            doc_part = f" · {html.escape(att['document_filename'])}" if att.get("document_filename") else ""
            st.markdown(
                f"""
                <div class="info-card" style="padding: 0.85rem 1.05rem; margin-bottom: 0.5rem;">
                    <div style="font-weight:700; color:#0F2942; font-size:0.97rem;">
                        {html.escape(att['quiz_title'])}
                    </div>
                    <div style="margin-top:0.28rem;">
                        {difficulty_badge_html(att['quiz_difficulty'])}
                        {source_badge_html(att['quiz_source'])}
                        <span style="font-size:0.82rem; color:#334155; font-weight:600;">
                            {att['score']}/{att['total_questions']} ({att['percentage']:.1f}%)
                        </span>
                        <span style="font-size:0.8rem; color:#64748B;">
                            · {format_duration(att['time_taken_seconds'])} · {html.escape(att['completed_at'])} UTC{doc_part}
                        </span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with c_rev:
            st.markdown("<div style='height:0.55rem;'></div>", unsafe_allow_html=True)
            if st.button("Review", key=f"hist_rev_{att['id']}", type="primary", use_container_width=True):
                st.session_state["last_attempt_id"] = att["id"]
                st.session_state["page"] = "results"
                st.rerun()
        with c_ret:
            st.markdown("<div style='height:0.55rem;'></div>", unsafe_allow_html=True)
            if st.button("Retake", key=f"hist_ret_{att['id']}", use_container_width=True):
                st.session_state["selected_quiz_id"] = att["quiz_id"]
                st.session_state.pop("active_quiz", None)
                st.session_state["page"] = "quiz"
                st.rerun()
        with c_del:
            st.markdown("<div style='height:0.55rem;'></div>", unsafe_allow_html=True)
            if st.button("Delete", key=f"hist_del_{att['id']}", use_container_width=True):
                db.delete_attempt(user["id"], att["id"])
                if st.session_state.get("last_attempt_id") == att["id"]:
                    st.session_state.pop("last_attempt_id", None)
                st.toast("Attempt deleted from history.")
                st.rerun()

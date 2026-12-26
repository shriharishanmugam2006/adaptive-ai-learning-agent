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
    get_active_theme,
    get_theme_tokens,
    render_empty_state,
    render_hero,
    source_badge_html,
    style_altair_chart,
)


def render_history_page(db: Database, user: dict) -> None:
    """Display saved SQLite quiz history with filters, trend chart, and actions."""
    render_hero(
        "Quiz History",
        "Review all completed attempts saved in SQLite, compare scores over time, and retake past quizzes.",
    )

    attempts = db.get_user_attempts(user["id"])

    if not attempts:
        render_empty_state(
            "history",
            "No completed quizzes yet",
            "You haven't completed any quizzes yet. Once you submit a quiz, it will appear here.",
        )
        st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)
        _, btn_col, _ = st.columns([1.2, 1.0, 1.2])
        with btn_col:
            if st.button("Generate Your First Quiz", type="primary", use_container_width=True):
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
            options=["All", "openrouter_ai", "gemini_ai", "local_ai", "sample_preview"],
            format_func=lambda x: {
                "All": "All Sources",
                "openrouter_ai": "OpenRouter AI",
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
    _th = get_active_theme()
    _tk = get_theme_tokens(_th)
    line_chart = (
        alt.Chart(chart_df)
        .mark_line(color=_tk["accent"], strokeWidth=2.5, point={"color": _tk["secondary"], "size": 65, "filled": True})
        .encode(
            x=alt.X("Attempt:N", sort=None, axis=alt.Axis(title=None, labelAngle=0)),
            y=alt.Y("Score (%):Q", scale=alt.Scale(domain=[0, 100])),
            tooltip=["Quiz:N", "Difficulty:N", "Score (%):Q", "Date:N"],
        )
        .properties(height=230)
    )
    st.altair_chart(style_altair_chart(line_chart, _th), use_container_width=True)

    # Weak-topic identification (computed locally from SQLite attempt answers)
    topic_stats = db.get_topic_performance(user["id"]) if hasattr(db, "get_topic_performance") else []
    if topic_stats:
        st.markdown("#### Topic Accuracy & Weak Areas")
        tcols = st.columns(min(3, len(topic_stats)), gap="small")
        for idx, tp in enumerate(topic_stats[:6]):
            with tcols[idx % len(tcols)]:
                badge_cls = (
                    "badge-hard" if tp["accuracy"] < 55 else ("badge-sample" if tp["accuracy"] < 80 else "badge-easy")
                )
                label = "Needs Review" if tp["accuracy"] < 55 else ("Developing" if tp["accuracy"] < 80 else "Strong")
                st.markdown(
                    f"""
                    <div class="info-card" style="padding:0.75rem 0.9rem; margin-bottom:0.45rem;">
                        <div style="display:flex; justify-content:space-between; align-items:center; gap:0.4rem;">
                            <span style="font-weight:600; color:var(--heading); font-size:0.84rem;">{html.escape(tp['topic'])}</span>
                            <span class="badge {badge_cls}" style="margin:0;">{label}</span>
                        </div>
                        <div style="font-size:0.76rem; color:var(--text-muted); margin-top:0.25rem;">
                            {tp['correct']}/{tp['total']} correct ({tp['accuracy']:.1f}%)
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    st.markdown("#### Saved Attempts")
    for att in filtered:
        c_info, c_rev, c_ret, c_del = st.columns([2.7, 0.95, 0.95, 0.9])
        with c_info:
            doc_part = f" · {html.escape(att['document_filename'])}" if att.get("document_filename") else ""
            st.markdown(
                f"""
                <div class="info-card" style="padding: 0.85rem 1.05rem; margin-bottom: 0.5rem;">
                    <div style="font-weight:600; color:var(--heading); font-size:0.94rem;">
                        {html.escape(att['quiz_title'])}
                    </div>
                    <div style="margin-top:0.26rem;">
                        {difficulty_badge_html(att['quiz_difficulty'])}
                        {source_badge_html(att['quiz_source'])}
                        <span style="font-size:0.81rem; color:var(--body); font-weight:600;">
                            {att['score']}/{att['total_questions']} ({att['percentage']:.1f}%)
                        </span>
                        <span style="font-size:0.79rem; color:var(--muted);">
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

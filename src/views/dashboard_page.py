"""Dashboard page with KPIs, quick actions, score trend chart, and recent activity."""

from __future__ import annotations

import html
import altair as alt
import pandas as pd
import streamlit as st

from src.config import is_gemini_configured
from src.database import Database
from src.styles import (
    difficulty_badge_html,
    format_duration,
    render_hero,
    render_kpi_card,
    render_preview_banner,
    source_badge_html,
)


def render_dashboard_page(db: Database, user: dict) -> None:
    """Render the user's analytics dashboard."""
    first_name = user["full_name"].split()[0]
    render_hero(
        f"Welcome back, {first_name}",
        "Track your quiz progress, upload study material, and launch AI-generated assessments.",
    )

    if not is_gemini_configured():
        render_preview_banner()

    stats = db.get_dashboard_stats(user["id"])
    attempts = db.get_user_attempts(user["id"])
    quizzes = db.get_user_quizzes(user["id"])

    # KPI Row
    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        render_kpi_card(
            "Total Quizzes",
            str(stats["total_quizzes"]),
            f"{stats['documents_count']} uploaded document(s)",
            accent="navy",
        )
    with c2:
        render_kpi_card(
            "Completed Attempts",
            str(stats["completed_quizzes"]),
            f"{stats['total_questions_practiced']} questions practiced",
            accent="blue",
        )
    with c3:
        render_kpi_card(
            "Average Score",
            f"{stats['average_score']:.1f}%",
            f"{stats['total_correct']} total correct answers",
            accent="teal",
        )
    with c4:
        render_kpi_card(
            "Best Score",
            f"{stats['best_score']:.1f}%",
            "Highest completed attempt" if stats["completed_quizzes"] else "Take a quiz to begin",
            accent="sky",
        )

    st.markdown("<div style='height: 0.9rem;'></div>", unsafe_allow_html=True)

    # Quick Navigation Row
    st.markdown("#### Quick Actions")
    qa1, qa2, qa3, qa4 = st.columns(4, gap="small")
    with qa1:
        if st.button("Upload Document", type="primary", use_container_width=True, key="dash_upload"):
            st.session_state["page"] = "upload"
            st.rerun()
    with qa2:
        if st.button("Generate AI Quiz", use_container_width=True, key="dash_gen"):
            st.session_state["page"] = "generate"
            st.rerun()
    with qa3:
        if st.button("Take Saved Quiz", use_container_width=True, key="dash_take"):
            if quizzes:
                st.session_state["selected_quiz_id"] = quizzes[0]["id"]
                st.session_state["page"] = "quiz"
                st.rerun()
            else:
                st.session_state["page"] = "generate"
                st.rerun()
    with qa4:
        if st.button("View Quiz History", use_container_width=True, key="dash_hist"):
            st.session_state["page"] = "history"
            st.rerun()

    st.markdown("<div style='height: 0.8rem;'></div>", unsafe_allow_html=True)

    # Two-column layout: Performance Trend + Recent Activity
    col_chart, col_recent = st.columns([1.05, 1.0], gap="medium")

    with col_chart:
        st.markdown("#### Performance Trend")
        if attempts:
            ordered = list(reversed(attempts[:15]))
            df = pd.DataFrame(
                [
                    {
                        "Attempt": f"#{i + 1}",
                        "Order": i + 1,
                        "Score (%)": float(a["percentage"]),
                        "Quiz": a["quiz_title"],
                        "Difficulty": a["quiz_difficulty"].title(),
                    }
                    for i, a in enumerate(ordered)
                ]
            )
            chart = (
                alt.Chart(df)
                .mark_area(
                    line={"color": "#0284C7", "strokeWidth": 3},
                    color=alt.Gradient(
                        gradient="linear",
                        stops=[
                            alt.GradientStop(color="rgba(13, 148, 136, 0.28)", offset=0),
                            alt.GradientStop(color="rgba(2, 132, 199, 0.03)", offset=1),
                        ],
                        x1=1, x2=1, y1=1, y2=0,
                    ),
                    point={"color": "#0D9488", "size": 65, "filled": True},
                )
                .encode(
                    x=alt.X("Attempt:N", sort=None, axis=alt.Axis(title=None)),
                    y=alt.Y("Score (%):Q", scale=alt.Scale(domain=[0, 100])),
                    tooltip=["Quiz:N", "Difficulty:N", "Score (%):Q"],
                )
                .properties(height=270)
            )
            st.altair_chart(chart, use_container_width=True)
        else:
            st.markdown(
                """
                <div class="info-card" style="text-align: center; padding: 2.3rem 1.5rem;">
                    <h4 style="color:#0F2942; margin:0 0 0.4rem 0;">No quiz attempts yet</h4>
                    <p style="color:#475569; margin:0; font-size:0.92rem;">
                        Upload a PDF or TXT study document, generate a quiz (or load a labeled Sample Preview),
                        and complete your first attempt to see your score chart here.
                    </p>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with col_recent:
        st.markdown("#### Recent Activity")
        recent = stats["recent_attempts"]
        if recent:
            for item in recent:
                r1, r2 = st.columns([3.2, 1.1])
                with r1:
                    st.markdown(
                        f"""
                        <div class="info-card" style="padding: 0.78rem 1rem; margin-bottom: 0.5rem;">
                            <div style="font-weight:700; color:#0F2942; font-size:0.94rem;">
                                {html.escape(item['quiz_title'])}
                            </div>
                            <div style="margin-top:0.25rem;">
                                {difficulty_badge_html(item['quiz_difficulty'])}
                                {source_badge_html(item['quiz_source'])}
                                <span style="font-size:0.8rem; color:#475569;">
                                    {item['score']}/{item['total_questions']} ({item['percentage']:.1f}%) · {format_duration(item['time_taken_seconds'])}
                                </span>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with r2:
                    st.markdown("<div style='height:0.55rem;'></div>", unsafe_allow_html=True)
                    if st.button("Review", key=f"dash_rev_{item['id']}", use_container_width=True):
                        st.session_state["last_attempt_id"] = item["id"]
                        st.session_state["page"] = "results"
                        st.rerun()
        else:
            st.info("Your completed quiz attempts will appear here with quick review links.")

    # Ready-to-take quizzes shelf
    if quizzes:
        st.markdown("<div style='height: 0.6rem;'></div>", unsafe_allow_html=True)
        st.markdown("#### Your Saved Quizzes")
        for q in quizzes[:4]:
            qc1, qc2, qc3 = st.columns([3.4, 1.2, 1.0])
            with qc1:
                best_txt = (
                    f"Best: {q['best_percentage']:.1f}% ({q['attempt_count']} attempt(s))"
                    if q["attempt_count"]
                    else "Not attempted yet"
                )
                doc_txt = f" · Source: {html.escape(q['document_filename'])}" if q.get("document_filename") else ""
                st.markdown(
                    f"""
                    <div class="info-card" style="padding: 0.85rem 1.05rem; margin-bottom: 0.5rem;">
                        <div style="font-weight:700; color:#0F2942;">{html.escape(q['title'])}</div>
                        <div style="margin-top:0.28rem;">
                            {difficulty_badge_html(q['difficulty'])}
                            {source_badge_html(q['source'])}
                            <span style="font-size:0.81rem; color:#475569;">
                                {q['question_count']} Qs · {q['time_limit_minutes']} min · {best_txt}{doc_txt}
                            </span>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with qc2:
                st.markdown("<div style='height:0.55rem;'></div>", unsafe_allow_html=True)
                if st.button("Take Quiz", key=f"dash_start_{q['id']}", type="primary", use_container_width=True):
                    st.session_state["selected_quiz_id"] = q["id"]
                    st.session_state["page"] = "quiz"
                    st.rerun()
            with qc3:
                st.markdown("<div style='height:0.55rem;'></div>", unsafe_allow_html=True)
                if st.button("Delete", key=f"dash_del_{q['id']}", use_container_width=True):
                    db.delete_quiz(user["id"], q["id"])
                    st.toast("Quiz deleted.")
                    st.rerun()

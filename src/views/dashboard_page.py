"""Executive SaaS Dashboard with KPIs, learning progress, charts, and quick studio launch."""

from __future__ import annotations

import html
import altair as alt
import pandas as pd
import streamlit as st

from src.database import Database
from src.provider_manager import get_providers_summary
from src.styles import (
    difficulty_badge_html,
    format_duration,
    get_active_theme,
    get_theme_tokens,
    get_tool_accent,
    render_empty_state,
    render_hero,
    render_kpi_card,
    render_preview_banner,
    source_badge_html,
    style_altair_chart,
    svg_icon,
)


def render_dashboard_page(db: Database, user: dict) -> None:
    """Render the user's SaaS learning analytics dashboard."""
    theme = get_active_theme()
    t = get_theme_tokens(theme)
    first_name = user["full_name"].split()[0]

    render_hero(
        f"Welcome back, {first_name}",
        "Track your learning progress, review recent quiz performance, and launch AI study tools.",
    )

    summary = get_providers_summary(timeout=0.5)
    if not summary["any_ai_available"]:
        render_preview_banner()

    stats = db.get_dashboard_stats(user["id"])
    attempts = db.get_user_attempts(user["id"])
    quizzes = db.get_user_quizzes(user["id"])
    artifacts = db.get_user_studio_artifacts(user["id"], limit=50)

    # KPI Row
    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        render_kpi_card(
            "Total Quizzes",
            str(stats["total_quizzes"]),
            f"{stats['documents_count']} uploaded docs",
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
            f"{len(artifacts)} studio items saved" if artifacts else "Complete a quiz to track peak",
            accent="sky",
        )

    st.markdown("<div style='height:0.9rem;'></div>", unsafe_allow_html=True)

    # Quick Access to Learning Tools
    st.markdown("#### Quick Access")
    qa1, qa2, qa3, qa4, qa5 = st.columns(5, gap="small")
    with qa1:
        if st.button("AI Chat", type="primary", use_container_width=True, key="dash_chat"):
            st.session_state.pop("active_studio_artifact", None)
            st.session_state["page"] = "workspace"
            st.rerun()
    with qa2:
        if st.button("Upload Docs", use_container_width=True, key="dash_upload"):
            st.session_state["page"] = "upload"
            st.rerun()
    with qa3:
        if st.button("Learning Studio", use_container_width=True, key="dash_studio"):
            st.session_state["page"] = "studio"
            st.rerun()
    with qa4:
        if st.button("Generate Quiz", use_container_width=True, key="dash_gen"):
            st.session_state["page"] = "generate"
            st.rerun()
    with qa5:
        if st.button("Quiz History", use_container_width=True, key="dash_hist"):
            st.session_state["page"] = "history"
            st.rerun()

    st.markdown("<div style='height:0.85rem;'></div>", unsafe_allow_html=True)

    # Learning Progress bar + Score Trend + Recent Activity
    col_chart, col_recent = st.columns([1.15, 1.0], gap="medium")

    with col_chart:
        st.markdown("#### Performance Trend")
        if attempts:
            ordered = list(reversed(attempts[:15]))
            df = pd.DataFrame(
                [
                    {
                        "Attempt": f"#{i + 1}",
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
                    line={"color": t["accent"], "strokeWidth": 2.5},
                    color=alt.Gradient(
                        gradient="linear",
                        stops=[
                            alt.GradientStop(color=t["chart_fill_top"], offset=0),
                            alt.GradientStop(color=t["chart_fill_bot"], offset=1),
                        ],
                        x1=1, x2=1, y1=1, y2=0,
                    ),
                    point={"color": t["secondary"], "size": 60, "filled": True},
                )
                .encode(
                    x=alt.X("Attempt:N", sort=None, axis=alt.Axis(title=None, labelAngle=0)),
                    y=alt.Y("Score (%):Q", scale=alt.Scale(domain=[0, 100])),
                    tooltip=["Quiz:N", "Difficulty:N", "Score (%):Q"],
                )
                .properties(height=265)
            )
            st.altair_chart(style_altair_chart(chart, theme), use_container_width=True)
        else:
            render_empty_state(
                "infographic",
                "No quiz attempts yet",
                "Upload a PDF or TXT study document, generate a quiz, and complete your first attempt to see your score trend.",
            )

        # Learning Progress summary strip
        st.markdown("#### Learning Progress")
        mastery_pct = min(1.0, max(0.0, float(stats["average_score"]) / 100.0))
        st.progress(mastery_pct)
        lp1, lp2, lp3 = st.columns(3)
        lp1.caption(f"Accuracy goal: **{stats['average_score']:.1f}% / 100%**")
        lp2.caption(f"Docs processed: **{stats['documents_count']}**")
        lp3.caption(f"Studio materials: **{len(artifacts)}**")

    with col_recent:
        st.markdown("#### Recent Activity")
        recent = stats["recent_attempts"]
        if recent:
            for item in recent:
                r1, r2 = st.columns([2.5, 1.1])
                with r1:
                    st.markdown(
                        f"""
                        <div class="info-card" style="padding:0.75rem 0.95rem; margin-bottom:0.45rem;">
                            <div style="font-weight:600; color:var(--heading); font-size:0.9rem;">
                                {html.escape(item['quiz_title'])}
                            </div>
                            <div style="margin-top:0.24rem;">
                                {difficulty_badge_html(item['quiz_difficulty'])}
                                {source_badge_html(item['quiz_source'])}
                                <span style="font-size:0.78rem; color:var(--muted);">
                                    {item['score']}/{item['total_questions']} ({item['percentage']:.1f}%) · {format_duration(item['time_taken_seconds'])}
                                </span>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with r2:
                    st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)
                    if st.button("Review", key=f"dash_rev_{item['id']}", use_container_width=True):
                        st.session_state["last_attempt_id"] = item["id"]
                        st.session_state["page"] = "results"
                        st.rerun()
        else:
            render_empty_state(
                "history",
                "No recent activity",
                "Completed quizzes will appear here with quick review links.",
            )

    # Studio Quick Launch Strip
    st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)
    st.markdown("#### Learning Studio Tools")
    st_cols = st.columns(6, gap="small")
    tools = [
        ("flashcards", "Flashcards", "flashcards"),
        ("mindmap", "Mind Maps", "mindmap"),
        ("study_guide", "Study Guide", "guide"),
        ("quiz", "Practice Quiz", "quiz"),
        ("infographic", "Infographics", "infographic"),
        ("presentation", "Presentations", "presentation"),
    ]
    for col, (tkey, label, icon_name) in zip(st_cols, tools):
        accent_hex, soft_bg = get_tool_accent(tkey, theme)
        with col:
            st.markdown(
                f"""
                <div class="studio-card" style="text-align:center; padding:0.78rem 0.45rem; border-top:2.5px solid {accent_hex}; background:linear-gradient(180deg, {soft_bg}, var(--bg-card) 65%);">
                    <div style="margin-bottom:0.28rem;">{svg_icon(icon_name, size=18, color=accent_hex)}</div>
                    <div class="studio-card-title" style="font-size:0.8rem;">{label}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button("Open", key=f"dash_tool_{tkey}", use_container_width=True):
                if tkey == "quiz":
                    st.session_state["page"] = "generate"
                else:
                    st.session_state["page"] = "studio"
                    st.session_state["run_studio_tool"] = tkey
                st.rerun()

    # Ready-to-take quizzes shelf
    if quizzes:
        st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)
        st.markdown("#### Your Saved Quizzes")
        for q in quizzes[:4]:
            qc1, qc2, qc3 = st.columns([3.1, 1.15, 0.95])
            with qc1:
                best_txt = (
                    f"Best: {q['best_percentage']:.1f}% ({q['attempt_count']} attempt(s))"
                    if q["attempt_count"]
                    else "Not attempted yet"
                )
                doc_txt = f" · {html.escape(q['document_filename'])}" if q.get("document_filename") else ""
                st.markdown(
                    f"""
                    <div class="info-card" style="padding:0.8rem 1rem; margin-bottom:0.45rem;">
                        <div style="font-weight:600; color:var(--heading); font-size:0.92rem;">{html.escape(q['title'])}</div>
                        <div style="margin-top:0.24rem;">
                            {difficulty_badge_html(q['difficulty'])}
                            {source_badge_html(q['source'])}
                            <span style="font-size:0.79rem; color:var(--muted);">
                                {q['question_count']} Qs · {q['time_limit_minutes']} min · {best_txt}{doc_txt}
                            </span>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with qc2:
                st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)
                if st.button("Take Quiz", key=f"dash_start_{q['id']}", type="primary", use_container_width=True):
                    st.session_state["selected_quiz_id"] = q["id"]
                    st.session_state["page"] = "quiz"
                    st.rerun()
            with qc3:
                st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)
                if st.button("Delete", key=f"dash_del_{q['id']}", use_container_width=True):
                    db.delete_quiz(user["id"], q["id"])
                    st.toast("Quiz deleted.")
                    st.rerun()

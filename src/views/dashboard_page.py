"""Modern Academic Home Dashboard for Scholar AI."""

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
    render_kpi_card,
    render_preview_banner,
    source_badge_html,
    style_altair_chart,
    svg_icon,
)


def _hero_illustration_svg(theme: str) -> str:
    t = get_theme_tokens(theme)
    pri = t["accent"]
    sec = t["secondary"]
    card = t["card"]
    border = t["border"]
    soft = t["accent_soft"]
    return f"""
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 280 185" width="100%" style="max-width:290px;display:block;margin:auto;">
      <circle cx="145" cy="94" r="76" fill="{soft}" />
      <circle cx="226" cy="34" r="6" fill="{pri}" opacity="0.45" />
      <circle cx="48" cy="140" r="5" fill="{sec}" opacity="0.4" />
      <path d="M56 38 L59 46 L67 49 L59 52 L56 60 L53 52 L45 49 L53 46 Z" fill="{pri}" opacity="0.7" />
      <path d="M236 118 L238 123 L243 125 L238 127 L236 132 L234 127 L229 125 L234 123 Z" fill="{sec}" opacity="0.7" />
      <rect x="34" y="64" width="96" height="92" rx="14" fill="{card}" stroke="{border}" stroke-width="1.5" />
      <rect x="48" y="80" width="44" height="10" rx="5" fill="{pri}" opacity="0.85" />
      <rect x="48" y="99" width="68" height="7" rx="3.5" fill="{border}" />
      <rect x="48" y="113" width="58" height="7" rx="3.5" fill="{border}" />
      <rect x="48" y="127" width="42" height="7" rx="3.5" fill="{border}" />
      <rect x="122" y="34" width="124" height="114" rx="16" fill="{card}" stroke="{pri}" stroke-width="1.8" />
      <rect x="138" y="52" width="52" height="10" rx="5" fill="{sec}" opacity="0.22" />
      <rect x="138" y="72" width="90" height="8" rx="4" fill="{border}" />
      <rect x="138" y="90" width="90" height="18" rx="6" fill="{soft}" stroke="{pri}" stroke-width="1.2" />
      <circle cx="150" cy="99" r="4" fill="{pri}" />
      <rect x="138" y="116" width="90" height="18" rx="6" fill="{t['bg']}" stroke="{border}" stroke-width="1.2" />
      <circle cx="150" cy="125" r="4" fill="{border}" />
      <rect x="180" y="138" width="58" height="22" rx="8" fill="{pri}" />
      <text x="209" y="153" text-anchor="middle" font-size="9.5" font-weight="700" fill="#FFFFFF" font-family="Inter,sans-serif">LUMINA</text>
    </svg>
    """


def render_dashboard_page(db: Database, user: dict) -> None:
    """Render the Modern Academic Home page using real SQLite data."""
    theme = get_active_theme()
    t = get_theme_tokens(theme)

    # Hero Section: Understand. Explore. Create.
    hero_l, hero_r = st.columns([1.65, 1.0], gap="medium")
    with hero_l:
        st.markdown(
            f"""
            <div style="padding:0.75rem 0.2rem 0.35rem 0.2rem;">
                <span class="badge badge-medium">Lumina Learn · Academic AI Workspace</span>
                <h1 style="font-size:2.2rem; font-weight:800; line-height:1.15; margin:0.55rem 0 0.5rem 0; color:var(--heading); letter-spacing:-0.02em;">
                    Understand. <span style="color:var(--accent-color);">Explore.</span> Create.
                </h1>
                <p style="font-size:0.97rem; color:var(--text-secondary); line-height:1.6; max-width:580px; margin:0;">
                    Turn your study materials into deeper understanding, meaningful discoveries, and powerful learning resources.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        hb1, hb2, hb3 = st.columns([1.05, 1.25, 1.05], gap="small")
        with hb1:
            if st.button("Generate Quiz", type="primary", use_container_width=True, key="home_gen_quiz"):
                st.session_state["page"] = "generate"
                st.rerun()
        with hb2:
            if st.button("Upload Study Materials", use_container_width=True, key="home_upload_docs"):
                st.session_state["page"] = "upload"
                st.rerun()
        with hb3:
            if st.button("Open AI Workspace", use_container_width=True, key="home_open_ws"):
                st.session_state.pop("active_studio_artifact", None)
                st.session_state["page"] = "workspace"
                st.rerun()
    with hero_r:
        st.markdown(_hero_illustration_svg(theme), unsafe_allow_html=True)

    # Three Interactive Learning Pillar Cards: UNDERSTAND → EXPLORE → CREATE
    def _pillar_icon(kind: str, color: str) -> str:
        if kind == "book":
            return (
                f'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" '
                f'fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
                f'<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/>'
                f'<path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>'
            )
        if kind == "compass":
            return (
                f'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" '
                f'fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
                f'<circle cx="12" cy="12" r="10"/>'
                f'<polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/></svg>'
            )
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" '
            f'fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
            f'<path d="M12 3l1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3L12 3z"/></svg>'
        )

    st.markdown("<div style='height:0.6rem;'></div>", unsafe_allow_html=True)
    p1, p2, p3 = st.columns(3, gap="medium")

    with p1:
        with st.container(border=True):
            st.markdown(
                f"""
                <div style="display:flex; align-items:center; gap:0.65rem; margin-bottom:0.45rem;">
                    <div style="width:38px; height:38px; border-radius:10px; background:{t['accent_soft']};
                                display:flex; align-items:center; justify-content:center; flex-shrink:0;">
                        {_pillar_icon("book", t["accent"])}
                    </div>
                    <div>
                        <div style="font-size:0.68rem; font-weight:700; text-transform:uppercase; letter-spacing:0.06em; color:var(--accent-color);">Pillar 1</div>
                        <div style="font-size:1.08rem; font-weight:700; color:var(--heading);">Understand</div>
                    </div>
                </div>
                <p style="font-size:0.84rem; color:var(--text-secondary); line-height:1.5; margin:0 0 0.7rem 0; min-height:2.6rem;">
                    Make complex concepts simple and build a deeper understanding of your subjects.
                </p>
                """,
                unsafe_allow_html=True,
            )
            if st.button("Upload study materials", key="pillar_u_upload", use_container_width=True):
                st.session_state["page"] = "upload"
                st.rerun()
            if st.button("Generate summaries", key="pillar_u_summary", use_container_width=True):
                st.session_state.pop("active_studio_artifact", None)
                st.session_state["run_studio_tool"] = "summary"
                st.session_state["page"] = "workspace"
                st.rerun()
            if st.button("Explain concepts", key="pillar_u_explain", use_container_width=True):
                st.session_state.pop("active_studio_artifact", None)
                st.session_state["page"] = "workspace"
                st.rerun()
            if st.button("Create study notes", key="pillar_u_notes", use_container_width=True):
                st.session_state.pop("active_studio_artifact", None)
                st.session_state["run_studio_tool"] = "notes"
                st.session_state["page"] = "workspace"
                st.rerun()
            if st.button("Start Spark Study", key="pillar_u_spark", type="primary", use_container_width=True):
                st.session_state.pop("spark_active_lesson", None)
                st.session_state["spark_mode"] = "quick_spark"
                st.session_state["page"] = "spark"
                st.rerun()

    with p2:
        with st.container(border=True):
            st.markdown(
                f"""
                <div style="display:flex; align-items:center; gap:0.65rem; margin-bottom:0.45rem;">
                    <div style="width:38px; height:38px; border-radius:10px; background:{t['accent_soft']};
                                display:flex; align-items:center; justify-content:center; flex-shrink:0;">
                        {_pillar_icon("compass", t["accent"])}
                    </div>
                    <div>
                        <div style="font-size:0.68rem; font-weight:700; text-transform:uppercase; letter-spacing:0.06em; color:var(--accent-color);">Pillar 2</div>
                        <div style="font-size:1.08rem; font-weight:700; color:var(--heading);">Explore</div>
                    </div>
                </div>
                <p style="font-size:0.84rem; color:var(--text-secondary); line-height:1.5; margin:0 0 0.7rem 0; min-height:2.6rem;">
                    Ask questions, discover connections, and explore ideas across your learning sources.
                </p>
                """,
                unsafe_allow_html=True,
            )
            if st.button("Chat with documents", key="pillar_e_chat", use_container_width=True):
                st.session_state.pop("active_studio_artifact", None)
                st.session_state["page"] = "workspace"
                st.rerun()
            if st.button("Explore key topics", key="pillar_e_topics", use_container_width=True):
                st.session_state.pop("active_studio_artifact", None)
                st.session_state["run_studio_tool"] = "topics"
                st.session_state["page"] = "workspace"
                st.rerun()
            if st.button("Discover concept relationships", key="pillar_e_mindmap", use_container_width=True):
                st.session_state.pop("active_studio_artifact", None)
                st.session_state["run_studio_tool"] = "mindmap"
                st.session_state["page"] = "workspace"
                st.rerun()
            if st.button("Ask follow-up questions", key="pillar_e_followup", use_container_width=True):
                st.session_state.pop("active_studio_artifact", None)
                st.session_state["page"] = "workspace"
                st.rerun()

    with p3:
        with st.container(border=True):
            st.markdown(
                f"""
                <div style="display:flex; align-items:center; gap:0.65rem; margin-bottom:0.45rem;">
                    <div style="width:38px; height:38px; border-radius:10px; background:{t['accent_soft']};
                                display:flex; align-items:center; justify-content:center; flex-shrink:0;">
                        {_pillar_icon("sparkles", t["accent"])}
                    </div>
                    <div>
                        <div style="font-size:0.68rem; font-weight:700; text-transform:uppercase; letter-spacing:0.06em; color:var(--accent-color);">Pillar 3</div>
                        <div style="font-size:1.08rem; font-weight:700; color:var(--heading);">Create</div>
                    </div>
                </div>
                <p style="font-size:0.84rem; color:var(--text-secondary); line-height:1.5; margin:0 0 0.7rem 0; min-height:2.6rem;">
                    Transform knowledge into interactive learning experiences.
                </p>
                """,
                unsafe_allow_html=True,
            )
            if st.button("Generate quizzes", key="pillar_c_quiz", use_container_width=True):
                st.session_state["page"] = "generate"
                st.rerun()
            if st.button("Create flashcards", key="pillar_c_flashcards", use_container_width=True):
                st.session_state.pop("active_studio_artifact", None)
                st.session_state["run_studio_tool"] = "flashcards"
                st.session_state["page"] = "workspace"
                st.rerun()
            if st.button("Build mind maps", key="pillar_c_mindmap", use_container_width=True):
                st.session_state.pop("active_studio_artifact", None)
                st.session_state["run_studio_tool"] = "mindmap"
                st.session_state["page"] = "workspace"
                st.rerun()
            if st.button("Generate study guides", key="pillar_c_guide", use_container_width=True):
                st.session_state.pop("active_studio_artifact", None)
                st.session_state["run_studio_tool"] = "study_guide"
                st.session_state["page"] = "workspace"
                st.rerun()
            if st.button("Create presentations", key="pillar_c_pres", use_container_width=True):
                st.session_state.pop("active_studio_artifact", None)
                st.session_state["run_studio_tool"] = "presentation"
                st.session_state["page"] = "workspace"
                st.rerun()

    summary = get_providers_summary(timeout=0.5)
    if not summary["any_ai_available"]:
        render_preview_banner()

    stats = db.get_dashboard_stats(user["id"])
    attempts = db.get_user_attempts(user["id"])
    quizzes = db.get_user_quizzes(user["id"])
    docs = db.get_user_documents(user["id"], include_text=False)
    resumable = db.get_resumable_activities(user["id"], limit=6) if hasattr(db, "get_resumable_activities") else []

    # Personalized Welcome Header
    student_name = html.escape(user.get("full_name") or user.get("username") or "Student")
    st.markdown(
        f"""
        <div class="hero-banner" style="padding:1rem 1.3rem; margin-bottom:0.85rem;">
            <h1 style="font-size:1.45rem !important;">Welcome back, {student_name}</h1>
            <p>Pick up where you left off and keep making progress.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Real KPI Cards
    st.markdown("<div style='height:0.2rem;'></div>", unsafe_allow_html=True)
    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        render_kpi_card("Completed Quizzes", str(stats["completed_quizzes"]), f"{stats['total_quizzes']} saved quizzes", accent="navy")
    with c2:
        render_kpi_card("Average Quiz Score", f"{stats['average_score']:.1f}%", f"Best: {stats['best_score']:.1f}%", accent="blue")
    with c3:
        render_kpi_card("Study Materials", str(stats["documents_count"]), "PDF & TXT sources", accent="teal")
    with c4:
        render_kpi_card("Learning Sessions", str(len(resumable) + stats["completed_quizzes"]), f"{len(resumable)} in progress", accent="sky")

    # CONTINUE LEARNING (Resumable activities persisted in SQLite)
    st.markdown("<div style='height:0.85rem;'></div>", unsafe_allow_html=True)
    st.markdown("#### Continue Learning")
    st.caption("Resume your recent learning activities.")
    if resumable:
        cl_cols = st.columns(min(3, len(resumable)), gap="medium")
        for idx, act in enumerate(resumable):
            with cl_cols[idx % len(cl_cols)]:
                with st.container(border=True):
                    atype_label = str(act.get("activity_type") or "activity").replace("_", " ").title()
                    doc_part = f" · {act['document_filename']}" if act.get("document_filename") else ""
                    pct_val = float(act.get("progress_pct") or 0.0)
                    st.markdown(
                        f"**{html.escape(str(act.get('title', 'Activity')))}**\n\n"
                        f"<span style='font-size:0.78rem; color:var(--text-secondary);'>{html.escape(atype_label)} • {html.escape(str(act.get('progress_label') or f'{pct_val:.0f}%'))}{html.escape(doc_part)}</span>",
                        unsafe_allow_html=True,
                    )
                    st.progress(max(0.0, min(1.0, pct_val / 100.0)))
                    st.caption(f"Progress: **{pct_val:.0f}%** · Last active: {str(act.get('last_accessed_at', ''))[:16]}")
                    resume_label = (
                        "Resume Flashcards"
                        if act.get("activity_type") == "flashcards"
                        else (
                            "Resume Spark Study"
                            if act.get("activity_type") == "spark_study"
                            else "Continue"
                        )
                    )
                    if st.button(resume_label, key=f"cl_resume_{act['id']}", type="primary", use_container_width=True):
                        if act.get("activity_type") == "spark_study" and act.get("state"):
                            sstate = dict(act["state"])
                            if sstate.get("lesson"):
                                st.session_state["spark_active_lesson"] = sstate["lesson"]
                                st.session_state["spark_idx"] = int(sstate.get("idx", 0))
                                st.session_state["spark_completed"] = list(sstate.get("completed") or [])
                                st.session_state["spark_res_key"] = sstate.get("resource_key") or act["resource_key"]
                                st.session_state["spark_mode"] = sstate["lesson"].get("mode", "quick_spark")
                            st.session_state["page"] = "spark"
                        elif act.get("activity_type") == "quiz" and act.get("state"):
                            restored = dict(act["state"])
                            # Restore integer question ID keys in answers dict
                            raw_ans = restored.get("answers") or {}
                            restored["answers"] = {int(k): v for k, v in raw_ans.items() if str(k).isdigit()}
                            restored["submitting"] = False
                            st.session_state["selected_quiz_id"] = restored.get("quiz_id")
                            st.session_state["active_quiz"] = restored
                            st.session_state["page"] = "quiz"
                        elif act.get("activity_type") == "flashcards" and act.get("state"):
                            fstate = dict(act["state"])
                            art_id = fstate.get("artifact_id")
                            loaded_art = (
                                db.get_studio_artifact_by_id(user["id"], int(art_id))
                                if art_id
                                else None
                            )
                            if loaded_art:
                                st.session_state["active_studio_artifact"] = loaded_art
                                view_mode = fstate.get("view_mode") or "All Cards"
                                st.session_state[f"fc_filter_{art_id}"] = view_mode
                                st.session_state[f"fc_idx_{art_id}_{view_mode}"] = int(
                                    fstate.get("current_idx", 0)
                                )
                                doc_ids = fstate.get("selected_source_ids") or loaded_art.get("source_doc_ids") or []
                                if doc_ids:
                                    st.session_state["selected_source_ids"] = [
                                        int(x) for x in doc_ids if str(x).isdigit()
                                    ]
                                    st.session_state["selected_doc_id"] = st.session_state["selected_source_ids"][0]
                            st.session_state["page"] = "workspace"
                        else:
                            st.session_state["page"] = "workspace"
                        st.rerun()
    else:
        with st.container(border=True):
            st.markdown("You're all caught up! Start a new learning activity.")
            if st.button("Start New Quiz", key="cl_start_new", type="primary"):
                st.session_state["page"] = "generate"
                st.rerun()

    st.markdown("<div style='height:0.85rem;'></div>", unsafe_allow_html=True)

    # Two-column section: Performance Trend + Recent Activity
    col_chart, col_recent = st.columns([1.15, 1.0], gap="medium")
    with col_chart:
        st.markdown("#### Performance Over Time")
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
                    point={"color": t["secondary"], "size": 62, "filled": True},
                )
                .encode(
                    x=alt.X("Attempt:N", sort=None, axis=alt.Axis(title=None, labelAngle=0)),
                    y=alt.Y("Score (%):Q", scale=alt.Scale(domain=[0, 100])),
                    tooltip=["Quiz:N", "Difficulty:N", "Score (%):Q"],
                )
                .properties(height=255)
            )
            st.altair_chart(style_altair_chart(chart, theme), use_container_width=True)
        else:
            render_empty_state(
                "infographic",
                "No quiz attempts yet",
                "Upload a PDF or TXT study document, generate a quiz, and complete an attempt to see your progress chart.",
            )

    with col_recent:
        st.markdown("#### Recent Activity")
        recent = stats["recent_attempts"]
        if recent:
            for item in recent[:4]:
                with st.container(border=True):
                    r1, r2 = st.columns([2.5, 1.05], vertical_alignment="center")
                    with r1:
                        st.markdown(
                            f"""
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
                            """,
                            unsafe_allow_html=True,
                        )
                    with r2:
                        if st.button("Review", key=f"dash_rev_{item['id']}", use_container_width=True):
                            st.session_state["last_attempt_id"] = item["id"]
                            st.session_state["page"] = "results"
                            st.rerun()
        else:
            render_empty_state(
                "history",
                "No recent activity",
                "Your completed quizzes will appear here with quick review links.",
            )

    # Recently Uploaded Materials + Recently Generated Quizzes
    st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)
    col_docs, col_q = st.columns([1.0, 1.2], gap="medium")
    with col_docs:
        st.markdown("#### Recently Uploaded Materials")
        if docs:
            for doc in docs[:4]:
                with st.container(border=True):
                    dc1, dc2 = st.columns([2.8, 1.05], gap="small", vertical_alignment="center")
                    with dc1:
                        full_doc = db.get_document(user["id"], int(doc["id"]))
                        raw_text = str((full_doc or {}).get("extracted_text") or "")
                        is_txt = str(doc.get("file_type", "")).lower() == "txt"
                        dl_name = (
                            doc["filename"]
                            if is_txt
                            else f"{doc['filename'].rsplit('.', 1)[0]}.txt"
                        )
                        if raw_text:
                            st.download_button(
                                label=f"📄 {doc['filename']}",
                                data=raw_text.encode("utf-8"),
                                file_name=dl_name,
                                mime="text/plain",
                                key=f"dash_doc_dl_{doc['id']}",
                                type="tertiary",
                                help="Click filename to download extracted content",
                            )
                        else:
                            st.markdown(
                                f"<div style='font-weight:600; font-size:0.86rem; color:var(--heading);'>{html.escape(doc['filename'])}</div>",
                                unsafe_allow_html=True,
                            )
                        st.markdown(
                            f"<div style='font-size:0.74rem; color:var(--muted); margin-top:-0.35rem;'>{doc['file_type'].upper()} · {doc['word_count']:,} words</div>",
                            unsafe_allow_html=True,
                        )
                    with dc2:
                        if st.button("Open", key=f"dash_doc_open_{doc['id']}", use_container_width=True):
                            st.session_state["selected_doc_id"] = doc["id"]
                            st.session_state["selected_source_ids"] = [doc["id"]]
                            st.session_state["page"] = "upload"
                            st.rerun()
        else:
            render_empty_state("upload", "No study materials yet", "Upload a PDF or TXT file in My Library to get started.")

    with col_q:
        st.markdown("#### Recently Generated Quizzes")
        if quizzes:
            for q in quizzes[:4]:
                with st.container(border=True):
                    qc1, qc2 = st.columns([2.9, 1.05], gap="small")
                    with qc1:
                        st.markdown(
                            f"""
                            <div style="font-weight:600; font-size:0.9rem; color:var(--heading);">{html.escape(q['title'])}</div>
                            <div style="margin-top:0.22rem;">
                                {difficulty_badge_html(q['difficulty'])}
                                <span style="font-size:0.76rem; color:var(--muted);">{q['question_count']} Qs · {q['time_limit_minutes']} min</span>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                    with qc2:
                        if st.button("Start", key=f"dash_start_{q['id']}", type="primary", use_container_width=True):
                            st.session_state["selected_quiz_id"] = q["id"]
                            st.session_state["page"] = "quiz"
                            st.rerun()
        else:
            render_empty_state("quiz", "No quizzes generated yet", "Click Generate Quiz to create your first interactive assessment.")

    # Learning Studio 3x2 responsive grid (cohesive cards with Open button inside)
    st.markdown("<div style='height:0.55rem;'></div>", unsafe_allow_html=True)
    st.markdown("#### Learning Studio")
    tools = [
        ("flashcards", "Flashcards", "Flip cards with revision tracking", "flashcards"),
        ("mindmap", "Mind Maps", "Interactive topic tree", "mindmap"),
        ("study_guide", "Study Guide", "Summaries & key definitions", "guide"),
        ("quiz", "Practice Quiz", "Timed MCQs & auto scoring", "quiz"),
        ("infographic", "Infographics", "Visual flows & comparisons", "infographic"),
        ("presentation", "Presentations", "Study slides & export", "presentation"),
    ]
    for row_start in (0, 3):
        st_cols = st.columns(3, gap="medium")
        for col, (tkey, label, desc, icon_name) in zip(st_cols, tools[row_start : row_start + 3]):
            accent_hex, soft_bg = get_tool_accent(tkey, theme)
            with col:
                with st.container(border=True):
                    st.markdown(
                        f"""
                        <div style="display:flex; align-items:center; gap:0.55rem; margin-bottom:0.45rem;">
                            <div style="width:30px; height:30px; border-radius:8px; background:{soft_bg}; color:{accent_hex};
                                        display:flex; align-items:center; justify-content:center; flex-shrink:0;">
                                {svg_icon(icon_name, size=16, color=accent_hex)}
                            </div>
                            <div style="min-width:0;">
                                <div style="font-weight:600; font-size:0.88rem; color:var(--heading);">{label}</div>
                                <div style="font-size:0.73rem; color:var(--text-muted);">{desc}</div>
                            </div>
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

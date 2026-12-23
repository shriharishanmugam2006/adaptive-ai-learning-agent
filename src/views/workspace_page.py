"""Premium SaaS AI Chat (center) & Learning Studio workspace (right panel + hub)."""

from __future__ import annotations

import html
from typing import Any, Dict, List

import streamlit as st
import streamlit.components.v1 as components

from src.api_manager import (
    ConcurrencyLimitError,
    DuplicateRequestError,
    QuotaExceededError,
    QuizGenerationError,
    RateLimitExceededError,
    TransientAPIError,
)
from src.database import Database
from src.provider_manager import get_effective_provider_mode, get_providers_summary
from src.studio_ai import (
    answer_document_question,
    generate_studio_artifact,
    get_suggested_questions,
    stream_chat_with_fallback,
)
from src.studio_renderers import (
    build_flashcard_flip_html,
    build_infographic_html,
    build_interactive_mindmap_html,
    build_mindmap_markdown,
    build_mindmap_svg,
    build_presentation_html,
    build_presentation_markdown,
    build_study_guide_markdown,
)
from src.styles import (
    get_active_theme,
    get_theme_tokens,
    get_tool_accent,
    render_empty_state,
    svg_icon,
)

STUDIO_TOOLS = [
    ("flashcards", "Flashcards", "Flip cards with revision tracking", "flashcards"),
    ("mindmap", "Mind Maps", "Interactive zoom, pan & expandable tree", "mindmap"),
    ("study_guide", "Study Guide", "Summary, definitions & exam questions", "guide"),
    ("quiz", "Practice Quizzes", "Timed MCQs with automatic scoring", "quiz"),
    ("infographic", "Infographics", "Visual process flows & comparisons", "infographic"),
    ("presentation", "Presentations", "Structured slide deck & HTML export", "presentation"),
]


def _render_references(refs: List[Dict[str, str]]) -> None:
    if not refs:
        return
    unique_names: List[str] = []
    for r in refs:
        fn = str(r.get("filename", "Source"))
        if fn not in unique_names:
            unique_names.append(fn)
    chips = "".join(
        f'<span class="ref-chip">{html.escape(fn)}</span>'
        for fn in unique_names
    )
    st.markdown(f"<div style='margin-top:0.25rem;'>{chips}</div>", unsafe_allow_html=True)
    with st.expander(f"View {len(refs)} source excerpt(s)", expanded=False):
        for r in refs:
            st.markdown(f"**{r.get('filename', 'Source')}**")
            st.caption(r.get("excerpt", ""))


def _render_flashcards_workspace(
    db: Database, artifact: Dict[str, Any], user_id: int, theme: str
) -> None:
    cards: List[Dict[str, Any]] = list(artifact.get("content") or [])
    if not cards:
        render_empty_state("flashcards", "No flashcards available", "Generate flashcards from a selected document.")
        return

    art_id = artifact.get("id")
    know_count = sum(1 for c in cards if c.get("status") == "know")
    rev_count = sum(1 for c in cards if c.get("status") == "revise")
    st.progress(know_count / len(cards))
    st.caption(f"Mastered: **{know_count}/{len(cards)}** · Need Revision: **{rev_count}**")

    filt_key = f"fc_filter_{art_id or 'tmp'}"
    view_mode = st.radio(
        "Filter cards:",
        options=["All Cards", "Need Revision"],
        horizontal=True,
        key=filt_key,
        label_visibility="collapsed",
    )
    visible_indices = [
        i
        for i, c in enumerate(cards)
        if view_mode == "All Cards" or c.get("status") == "revise"
    ]
    if not visible_indices:
        st.success("All caught up — no cards are currently marked 'Need Revision'.")
        return

    idx_key = f"fc_idx_{art_id or 'tmp'}_{view_mode}"
    pos = int(st.session_state.get(idx_key, 0)) % len(visible_indices)
    real_idx = visible_indices[pos]
    card = cards[real_idx]

    status_label = (
        "Know"
        if card.get("status") == "know"
        else ("Need Revision" if card.get("status") == "revise" else "Unreviewed")
    )
    components.html(
        build_flashcard_flip_html(
            front=str(card.get("front", "")),
            back=str(card.get("back", "")),
            topic=str(card.get("topic", "Concept")),
            card_pos_label=f"{pos + 1}/{len(visible_indices)}",
            status_label=status_label,
            theme=theme,
        ),
        height=242,
        scrolling=False,
    )

    c1, c2, c3, c4 = st.columns(4, gap="small")
    with c1:
        if st.button("← Previous", key=f"fc_prev_{art_id}", use_container_width=True):
            st.session_state[idx_key] = (pos - 1) % len(visible_indices)
            st.rerun()
    with c2:
        if st.button("Know", key=f"fc_know_{art_id}_{real_idx}", type="primary", use_container_width=True):
            cards[real_idx]["status"] = "know"
            if art_id:
                db.update_studio_artifact_content(user_id, int(art_id), cards)
            artifact["content"] = cards
            st.session_state["active_studio_artifact"] = artifact
            st.session_state[idx_key] = (pos + 1) % len(visible_indices)
            st.rerun()
    with c3:
        if st.button("Need Revision", key=f"fc_rev_{art_id}_{real_idx}", use_container_width=True):
            cards[real_idx]["status"] = "revise"
            if art_id:
                db.update_studio_artifact_content(user_id, int(art_id), cards)
            artifact["content"] = cards
            st.session_state["active_studio_artifact"] = artifact
            st.session_state[idx_key] = (pos + 1) % len(visible_indices)
            st.rerun()
    with c4:
        if st.button("Next →", key=f"fc_next_{art_id}", use_container_width=True):
            st.session_state[idx_key] = (pos + 1) % len(visible_indices)
            st.rerun()


def _render_mindmap_workspace(artifact: Dict[str, Any], theme: str) -> None:
    data = artifact.get("content") or {}
    if not isinstance(data, dict) or not data.get("branches"):
        render_empty_state("mindmap", "No mind map available", "Generate a mind map from a selected document.")
        return

    components.html(build_interactive_mindmap_html(data, theme=theme), height=442, scrolling=False)

    st.caption("Expand branches to explore subtopics:")
    for br in data.get("branches", []):
        with st.expander(str(br.get("title", "Branch")), expanded=False):
            if br.get("summary"):
                st.write(br["summary"])
            for sub in br.get("subtopics", []):
                st.markdown(f"- {sub}")

    d1, d2 = st.columns(2)
    with d1:
        st.download_button(
            "Download Mind Map (.svg)",
            data=build_mindmap_svg(data, theme=theme).encode("utf-8"),
            file_name="mindmap.svg",
            mime="image/svg+xml",
            use_container_width=True,
            key=f"dl_mm_svg_{artifact.get('id') or 'tmp'}",
        )
    with d2:
        st.download_button(
            "Download Outline (.md)",
            data=build_mindmap_markdown(data).encode("utf-8"),
            file_name="mindmap.md",
            mime="text/markdown",
            use_container_width=True,
            key=f"dl_mm_md_{artifact.get('id') or 'tmp'}",
        )


def _render_study_guide_workspace(artifact: Dict[str, Any]) -> None:
    data = artifact.get("content") or {}
    if not isinstance(data, dict):
        render_empty_state("guide", "No study guide available", "Generate a study guide from a selected document.")
        return
    st.markdown(f"### {data.get('title', 'Study Guide')}")
    with st.expander("Chapter Summary", expanded=True):
        st.write(data.get("chapter_summary", ""))
    with st.expander("Important Definitions", expanded=True):
        for item in data.get("definitions", []):
            st.markdown(f"- **{item.get('term', '')}:** {item.get('definition', '')}")
    with st.expander("Key Concepts & Points", expanded=False):
        for kp in data.get("key_points", []):
            st.markdown(f"- {kp}")
    with st.expander("Important Exam Questions", expanded=False):
        for i, q in enumerate(data.get("important_questions", []), start=1):
            st.markdown(f"{i}. {q}")
    with st.expander("Easy Explanation", expanded=False):
        st.write(data.get("simple_explanation", ""))

    st.download_button(
        "Download Study Guide (.md)",
        data=build_study_guide_markdown(data).encode("utf-8"),
        file_name="study_guide.md",
        mime="text/markdown",
        use_container_width=True,
        key=f"dl_sg_{artifact.get('id') or 'tmp'}",
    )


def _render_infographic_workspace(artifact: Dict[str, Any], theme: str) -> None:
    data = artifact.get("content") or {}
    if not isinstance(data, dict):
        render_empty_state("infographic", "No infographic available", "Generate an infographic from a selected document.")
        return
    st.markdown(build_infographic_html(data, standalone=False, theme=theme), unsafe_allow_html=True)
    st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)
    st.download_button(
        "Download Infographic (.html)",
        data=build_infographic_html(data, standalone=True, theme=theme).encode("utf-8"),
        file_name="infographic.html",
        mime="text/html",
        use_container_width=True,
        key=f"dl_info_{artifact.get('id') or 'tmp'}",
    )


def _render_presentation_workspace(artifact: Dict[str, Any], theme: str) -> None:
    data = artifact.get("content") or {}
    slides = list(data.get("slides") or []) if isinstance(data, dict) else []
    if not slides:
        render_empty_state("presentation", "No slides available", "Generate a presentation from a selected document.")
        return

    art_id = artifact.get("id") or "tmp"
    sidx_key = f"slide_idx_{art_id}"
    idx = int(st.session_state.get(sidx_key, 0)) % len(slides)
    slide = slides[idx]

    bullets_html = "".join(
        f"<li style='margin:0.35rem 0;'>{html.escape(str(b))}</li>"
        for b in slide.get("bullets", [])
    )
    st.markdown(
        f"""
        <div class="q-card" style="padding:1.45rem 1.65rem;">
            <div style="font-size:0.72rem; font-weight:700; color:var(--accent-text); text-transform:uppercase; letter-spacing:0.08em;">
                Slide {idx + 1} of {len(slides)} · {html.escape(str(data.get('deck_title', 'Presentation')))}
            </div>
            <h3 style="margin:0.35rem 0 0.72rem 0; color:var(--heading); font-size:1.25rem;">
                {html.escape(str(slide.get('title', '')))}
            </h3>
            <ul style="margin:0; padding-left:1.2rem; font-size:0.95rem; color:var(--body); line-height:1.58;">
                {bullets_html}
            </ul>
            <div style="margin-top:0.95rem; font-size:0.83rem; color:var(--secondary-text); background:var(--secondary-soft); border:1px solid var(--border); padding:0.55rem 0.8rem; border-radius:8px;">
                <strong>Visual cue:</strong> {html.escape(str(slide.get('visual_idea', '')))}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if slide.get("speaker_notes"):
        with st.expander("Speaker notes", expanded=True):
            st.write(slide["speaker_notes"])

    sc1, sc2 = st.columns(2)
    with sc1:
        if st.button("← Previous Slide", key=f"sl_prev_{art_id}", use_container_width=True):
            st.session_state[sidx_key] = (idx - 1) % len(slides)
            st.rerun()
    with sc2:
        if st.button("Next Slide →", key=f"sl_next_{art_id}", type="primary", use_container_width=True):
            st.session_state[sidx_key] = (idx + 1) % len(slides)
            st.rerun()

    d1, d2 = st.columns(2)
    with d1:
        st.download_button(
            "Download Slides (.html)",
            data=build_presentation_html(data, theme=theme).encode("utf-8"),
            file_name="presentation_slides.html",
            mime="text/html",
            use_container_width=True,
            key=f"dl_sl_html_{art_id}",
        )
    with d2:
        st.download_button(
            "Download Outline (.md)",
            data=build_presentation_markdown(data).encode("utf-8"),
            file_name="presentation_outline.md",
            mime="text/markdown",
            use_container_width=True,
            key=f"dl_sl_md_{art_id}",
        )


def _render_artifact_workspace(
    db: Database, artifact: Dict[str, Any], user_id: int, theme: str
) -> None:
    atype = artifact["artifact_type"]
    provider_label = {
        "openrouter_ai": "OpenRouter",
        "gemini_ai": "Gemini AI",
        "local_ai": "Local AI",
    }.get(str(artifact.get("source_provider") or ""), "AI")
    cached_note = " · Cached" if artifact.get("cached") else ""
    fallback_note = " · Fallback used" if artifact.get("fallback_used") else ""

    top_l, top_r = st.columns([3.0, 1.3])
    with top_l:
        st.markdown(
            f"<h2 style='margin:0;color:var(--heading);font-size:1.38rem;'>{html.escape(artifact['title'])}</h2>"
            f"<div style='font-size:0.79rem;color:var(--muted);margin-top:0.18rem;'>"
            f"{provider_label}{' · ' + html.escape(str(artifact.get('model_name') or '')) if artifact.get('model_name') else ''}{cached_note}{fallback_note}</div>",
            unsafe_allow_html=True,
        )
    with top_r:
        if st.button("← Back to AI Chat", key="btn_back_to_chat", type="primary", use_container_width=True):
            st.session_state.pop("active_studio_artifact", None)
            st.session_state["page"] = "workspace"
            st.rerun()

    st.markdown("<div style='height:0.55rem;'></div>", unsafe_allow_html=True)

    if atype == "flashcards":
        _render_flashcards_workspace(db, artifact, user_id, theme)
    elif atype == "mindmap":
        _render_mindmap_workspace(artifact, theme)
    elif atype == "study_guide":
        _render_study_guide_workspace(artifact)
    elif atype == "infographic":
        _render_infographic_workspace(artifact, theme)
    elif atype == "presentation":
        _render_presentation_workspace(artifact, theme)
    elif isinstance(artifact.get("content"), dict) and artifact["content"].get("markdown"):
        st.markdown(str(artifact["content"]["markdown"]))


def _stream_and_save_chat(
    db: Database,
    user: dict,
    scope_id: int,
    question: str,
    selected_docs: List[Dict[str, Any]],
    history: List[Dict[str, Any]],
) -> None:
    """Save user prompt, stream live AI reply via centralized provider manager, and persist."""
    clean_q = (question or "").strip()
    if not clean_q:
        return
    if not selected_docs:
        st.warning("Select at least one document in **Sources** on the left first.")
        return

    db.add_chat_message(user["id"], scope_id, "user", clean_q)
    with st.chat_message("user"):
        st.markdown(clean_q)

    active_mode = get_effective_provider_mode(st.session_state.get("ai_provider_mode"))
    with st.chat_message("assistant"):
        try:
            stream_iter, meta, refs = stream_chat_with_fallback(
                question=clean_q,
                selected_docs=selected_docs,
                chat_history=history,
                provider=active_mode,
                user_id=user["id"],
            )
            answer_text = ""
            try:
                answer_text = str(st.write_stream(stream_iter)).strip()
            except (
                TransientAPIError,
                QuotaExceededError,
                RateLimitExceededError,
                ConcurrencyLimitError,
                DuplicateRequestError,
                QuizGenerationError,
            ):
                raise
            except Exception:
                answer_text = ""

            source_key = meta["source_provider"]
            model_name = meta["model_name"]
            if not answer_text:
                with st.spinner("Generating grounded answer…"):
                    res = answer_document_question(
                        question=clean_q,
                        selected_docs=selected_docs,
                        chat_history=history,
                        provider=active_mode,
                        user_id=user["id"],
                    )
                    answer_text = res["answer"]
                    refs = res["references"]
                    source_key = res["source_provider"]
                    model_name = res["model_name"]
                    meta["fallback_used"] = res.get("fallback_used", False)
                st.markdown(answer_text)

            if meta.get("fallback_used"):
                st.caption(
                    f"Switched automatically to **{source_key}** (`{model_name}`) after primary provider error."
                )

            _render_references(refs)
            db.add_chat_message(
                user["id"],
                scope_id,
                "assistant",
                answer_text,
                references=refs,
                source_provider=source_key,
                model_name=model_name,
            )
        except (
            QuotaExceededError,
            RateLimitExceededError,
            TransientAPIError,
            ConcurrencyLimitError,
            DuplicateRequestError,
            QuizGenerationError,
        ) as exc:
            st.session_state["chat_error"] = str(exc)
        except Exception as exc:
            st.session_state["chat_error"] = f"Could not generate answer: {exc}"


def _render_studio_hub(selected_docs: List[Dict[str, Any]], theme: str) -> None:
    """Centered Learning Studio tool grid when user opens 'Learning Studio' from sidebar."""
    t = get_theme_tokens(theme)
    st.markdown(
        f"""
        <div class="hero-banner">
            <h1>Learning Studio</h1>
            <p>Transform your {len(selected_docs)} selected source document(s) into interactive study materials powered by Gemini &amp; OpenRouter.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    cols = st.columns(2, gap="medium")
    for idx, (tool_key, title, desc, icon_name) in enumerate(STUDIO_TOOLS):
        accent_hex, soft_bg = get_tool_accent(tool_key, theme)
        with cols[idx % 2]:
            st.markdown(
                f"""
                <div class="studio-card-hub" style="border-color:{accent_hex}55; border-left:3.5px solid {accent_hex}; background:linear-gradient(135deg, {soft_bg}, var(--bg-card) 58%);">
                    <div class="studio-card-head">
                        <div class="studio-icon-box" style="background:{soft_bg}; color:{accent_hex};">{svg_icon(icon_name, size=16, color=accent_hex)}</div>
                        <div>
                            <div class="studio-card-title" style="font-size:0.94rem;">{title}</div>
                            <div class="studio-card-sub" style="font-size:0.79rem;">{desc}</div>
                        </div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if tool_key == "quiz":
                if st.button("Open Practice Quizzes", key=f"hub_{tool_key}", type="primary", use_container_width=True):
                    if selected_docs:
                        st.session_state["selected_doc_id"] = selected_docs[0]["id"]
                    st.session_state["page"] = "generate"
                    st.rerun()
            else:
                if st.button(f"Generate / Open {title}", key=f"hub_{tool_key}", type="primary", use_container_width=True):
                    st.session_state["run_studio_tool"] = tool_key
                    st.rerun()
            st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)


def render_workspace_page(
    db: Database,
    user: dict,
    selected_doc_ids: List[int],
    studio_landing: bool = False,
) -> None:
    """Render AI Chat / Learning Studio center workspace + right Studio panel."""
    theme = get_active_theme()
    t = get_theme_tokens(theme)
    internal_scope = db.get_or_create_default_notebook(user["id"])
    scope_id = int(internal_scope["id"])
    selected_docs = db.get_documents_by_ids(user["id"], selected_doc_ids) if selected_doc_ids else []
    total_words = sum(int(d.get("word_count", 0)) for d in selected_docs)
    summary = get_providers_summary(timeout=0.5)
    active_mode = get_effective_provider_mode(st.session_state.get("ai_provider_mode"))

    # Handle studio generation trigger first
    requested_tool = st.session_state.pop("run_studio_tool", None)
    if requested_tool:
        if not selected_docs:
            st.session_state["studio_error"] = "Select at least one document in **Sources** on the left first."
        else:
            try:
                with st.spinner(f"Building {requested_tool.replace('_', ' ')} from your selected documents…"):
                    art = generate_studio_artifact(
                        artifact_type=requested_tool,
                        selected_docs=selected_docs,
                        notebook_id=scope_id,
                        user_id=user["id"],
                        db=db,
                        provider=active_mode,
                    )
                st.session_state["active_studio_artifact"] = art
            except (
                QuotaExceededError,
                RateLimitExceededError,
                TransientAPIError,
                ConcurrencyLimitError,
                DuplicateRequestError,
                QuizGenerationError,
            ) as exc:
                st.session_state["studio_error"] = str(exc)
            except Exception as exc:
                st.session_state["studio_error"] = f"Could not generate {requested_tool}: {exc}"

    col_main, col_studio = st.columns([1.86, 1.0], gap="large")

    # ------------------------------------------------------------------
    # CENTER PANEL — Studio Hub, Active Tool Workspace, or AI Chat
    # ------------------------------------------------------------------
    with col_main:
        studio_err = st.session_state.pop("studio_error", None)
        if studio_err:
            st.error(studio_err)

        active_art = st.session_state.get("active_studio_artifact")
        if active_art:
            _render_artifact_workspace(db, active_art, user["id"], theme)
        elif studio_landing:
            _render_studio_hub(selected_docs, theme)
        else:
            src_summary = (
                f"{len(selected_docs)} source(s) selected · {total_words:,} words · {summary['active_label']}"
                if selected_docs
                else "Select a PDF or TXT document in Sources on the left to start chatting"
            )
            st.markdown(
                f"""
                <div class="nb-welcome">
                    <span class="badge badge-medium">AI Chat</span>
                    <h2>Ask anything about your documents</h2>
                    <p>{html.escape(src_summary)}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )

            chat_err = st.session_state.pop("chat_error", None)
            if chat_err:
                st.error(chat_err)

            messages = db.get_notebook_messages(user["id"], scope_id, limit=60)

            if messages:
                ch_l, ch_r = st.columns([3.0, 1.1])
                with ch_l:
                    st.caption(f"Conversation · {len(messages)} message(s)")
                with ch_r:
                    if st.button("Clear Chat", key="btn_clear_chat", use_container_width=True):
                        db.clear_notebook_messages(user["id"], scope_id)
                        st.rerun()

            if not messages:
                if selected_docs:
                    suggestions = get_suggested_questions(selected_docs, max_items=4)
                    st.markdown("<div class='saas-section-label'>Suggested questions</div>", unsafe_allow_html=True)
                    sq_cols = st.columns(2, gap="small")
                    for i, sq in enumerate(suggestions):
                        with sq_cols[i % 2]:
                            if st.button(sq, key=f"sq_{scope_id}_{i}", use_container_width=True):
                                st.session_state["pending_chat_prompt"] = sq
                                st.rerun()
                else:
                    render_empty_state(
                        "chat",
                        "No source document selected",
                        "Upload a PDF or TXT file in the Sources sidebar (or load Sample Notes) to unlock grounded AI chat.",
                    )

            for msg in messages:
                role = "user" if msg["role"] == "user" else "assistant"
                with st.chat_message(role):
                    st.markdown(msg["content"])
                    if role == "assistant":
                        _render_references(msg.get("references", []))
                        meta_l, meta_r = st.columns([3.2, 1.0])
                        with meta_l:
                            if msg.get("model_name"):
                                prov = {
                                    "openrouter_ai": "OpenRouter",
                                    "gemini_ai": "Gemini AI",
                                    "local_ai": "Local AI",
                                }.get(str(msg.get("source_provider") or ""), "AI")
                                st.caption(f"{prov} · {msg['model_name']}")
                        with meta_r:
                            with st.popover("Copy", use_container_width=True):
                                st.code(msg["content"], language="markdown")

            if messages and selected_docs:
                suggestions = get_suggested_questions(selected_docs, max_items=2)
                st.markdown("<div class='saas-section-label'>Follow-up prompts</div>", unsafe_allow_html=True)
                sc1, sc2 = st.columns(2, gap="small")
                for idx, sq in enumerate(suggestions):
                    with (sc1 if idx == 0 else sc2):
                        if st.button(sq, key=f"fq_{scope_id}_{idx}_{len(messages)}", use_container_width=True):
                            st.session_state["pending_chat_prompt"] = sq
                            st.rerun()

            pending_q = st.session_state.pop("pending_chat_prompt", None)
            if pending_q:
                _stream_and_save_chat(db, user, scope_id, pending_q, selected_docs, messages)
                st.rerun()

            prompt_text = st.chat_input(
                "Ask a question about your uploaded documents…"
                if selected_docs
                else "Upload & select a source document to chat…",
                disabled=not (selected_docs and summary["any_ai_available"]),
                key=f"chat_input_{scope_id}",
            )
            if not summary["any_ai_available"]:
                st.caption(
                    "No live AI provider detected. Configure API keys in `.env` or open Settings."
                )
            if prompt_text:
                _stream_and_save_chat(db, user, scope_id, prompt_text, selected_docs, messages)
                st.rerun()

    # ------------------------------------------------------------------
    # RIGHT PANEL — Learning Studio, Doc Context & Saved Materials
    # ------------------------------------------------------------------
    with col_studio:
        st.markdown(
            f"""
            <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:0.5rem;">
                <span style="font-size:0.98rem; font-weight:700; color:var(--heading);">Learning Studio</span>
                <span class="badge badge-medium">{html.escape(active_mode.title())} Mode</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Compact selected document context card
        doc_line = (
            f"{len(selected_docs)} selected · {total_words:,} words"
            if selected_docs
            else "No sources selected"
        )
        st.markdown(
            f"""
            <div class="info-card" style="padding:0.65rem 0.85rem; margin-bottom:0.55rem;">
                <div style="display:flex; align-items:center; gap:0.45rem; font-size:0.8rem; font-weight:600; color:var(--heading);">
                    {svg_icon("doc", size=14, color=t["accent"])}
                    <span>Active Context</span>
                </div>
                <div style="font-size:0.74rem; color:var(--muted); margin-top:0.16rem;">
                    {html.escape(doc_line)} · {html.escape(summary["active_label"])}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        for idx, (tool_key, title, desc, icon_name) in enumerate(STUDIO_TOOLS):
            is_open = bool(active_art and active_art.get("artifact_type") == tool_key)
            accent_hex, soft_bg = get_tool_accent(tool_key, theme)
            active_cls = "studio-card active" if is_open else "studio-card"
            st.markdown(
                f"""
                <div class="{active_cls}" style="border-left:3px solid {accent_hex}; background:{soft_bg if is_open else 'var(--bg-card)'};">
                    <div class="studio-card-head">
                        <div class="studio-icon-box" style="background:{soft_bg}; color:{accent_hex};">{svg_icon(icon_name, size=14, color=accent_hex)}</div>
                        <div>
                            <div class="studio-card-title">{title}</div>
                            <div class="studio-card-sub">{desc}</div>
                        </div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if tool_key == "quiz":
                if st.button("Open Quizzes", key="studio_quiz", type="primary", use_container_width=True):
                    if selected_docs:
                        st.session_state["selected_doc_id"] = selected_docs[0]["id"]
                    st.session_state["page"] = "generate"
                    st.rerun()
            else:
                if st.button(
                    f"Viewing {title}" if is_open else f"Open {title}",
                    key=f"studio_{tool_key}",
                    type="primary",
                    use_container_width=True,
                ):
                    st.session_state["run_studio_tool"] = tool_key
                    st.rerun()

        saved_items = db.get_user_studio_artifacts(user["id"], limit=8)
        if saved_items:
            st.markdown("<div class='saas-section-label'>Saved Materials</div>", unsafe_allow_html=True)
            for item in saved_items:
                lbl = f"{item['title']} · {item['created_at'][:10]}"
                if st.button(lbl, key=f"open_art_{item['id']}", use_container_width=True):
                    st.session_state["active_studio_artifact"] = {**item, "cached": True}
                    st.rerun()

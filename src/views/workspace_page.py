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
    build_presentation_pdf,
    build_presentation_pptx,
    get_presentation_template,
    PRESENTATION_TEMPLATES,
    build_study_guide_docx,
    build_study_guide_markdown,
    build_study_guide_pdf,
)
from src.styles import (
    get_active_theme,
    get_theme_tokens,
    get_tool_accent,
    render_empty_state,
    svg_icon,
)

STUDIO_TOOLS = [
    ("spark", "Spark Study", "Low-effort interactive micro-lessons", "flashcards"),
    ("trivia", "Trivia Time", "Fast, playful knowledge challenges", "quiz"),
    ("quiz", "Practice Quizzes", "Timed MCQs with automatic scoring", "quiz"),
    ("flashcards", "Flashcards", "Flip cards with revision tracking", "flashcards"),
    ("mindmap", "Mind Maps", "Interactive zoom, pan & expandable tree", "mindmap"),
    ("study_guide", "Study Guide", "Summary, definitions & exam questions", "guide"),
    ("presentation", "Presentations", "Structured slide deck & HTML export", "presentation"),
    ("summary", "Summaries", "Structured overview & key takeaways", "guide"),
    ("infographic", "Infographics", "Visual process flows & comparisons", "infographic"),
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


def _persist_flashcard_activity(
    db: Database,
    user_id: int,
    artifact: Dict[str, Any],
    cards: List[Dict[str, Any]],
    current_idx: int,
    view_mode: str,
) -> None:
    """Create or update the persistent Continue Learning record for a flashcard set."""
    art_id = artifact.get("id")
    if not art_id or not cards:
        return
    total = len(cards)
    reviewed_indices = [i for i, c in enumerate(cards) if c.get("status") in ("know", "revise")]
    know_count = sum(1 for c in cards if c.get("status") == "know")
    rev_count = sum(1 for c in cards if c.get("status") == "revise")
    reviewed_count = len(reviewed_indices)
    pct = round((reviewed_count / total) * 100.0, 1) if total else 0.0
    # Mark completed only when every card has been explicitly mastered ("know").
    is_completed = know_count == total and total > 0
    status = "completed" if is_completed else "in_progress"
    progress_label = f"{reviewed_count} of {total} reviewed"
    doc_ids = artifact.get("source_doc_ids") or st.session_state.get("selected_source_ids") or []
    doc_id = int(doc_ids[0]) if doc_ids and str(doc_ids[0]).isdigit() else st.session_state.get("selected_doc_id")
    title = str(artifact.get("title") or "Flashcards").strip() or "Flashcards"
    state = {
        "artifact_id": int(art_id),
        "current_idx": max(0, min(total - 1, int(current_idx))),
        "view_mode": view_mode,
        "reviewed_indices": reviewed_indices,
        "know_count": know_count,
        "rev_count": rev_count,
        "total_cards": total,
        "document_id": doc_id,
        "selected_source_ids": [int(x) for x in doc_ids if str(x).isdigit()],
    }
    db.upsert_learning_activity(
        user_id=user_id,
        activity_type="flashcards",
        resource_key=f"flashcards:{art_id}",
        title=title,
        status=status,
        progress_pct=pct,
        progress_label=progress_label,
        state=state,
        document_id=doc_id,
    )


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

    # Ensure an initial persistent activity record exists once per opened set (no duplicate writes on rerun).
    init_flag = f"_fc_act_init_{art_id}"
    if art_id and not st.session_state.get(init_flag):
        _persist_flashcard_activity(db, user_id, artifact, cards, real_idx, view_mode)
        st.session_state[init_flag] = True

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
            new_pos = (pos - 1) % len(visible_indices)
            st.session_state[idx_key] = new_pos
            _persist_flashcard_activity(db, user_id, artifact, cards, visible_indices[new_pos], view_mode)
            st.rerun()
    with c2:
        if st.button("Know", key=f"fc_know_{art_id}_{real_idx}", type="primary", use_container_width=True):
            cards[real_idx]["status"] = "know"
            if art_id:
                db.update_studio_artifact_content(user_id, int(art_id), cards)
            artifact["content"] = cards
            st.session_state["active_studio_artifact"] = artifact
            new_pos = (pos + 1) % len(visible_indices)
            st.session_state[idx_key] = new_pos
            _persist_flashcard_activity(db, user_id, artifact, cards, visible_indices[new_pos], view_mode)
            st.rerun()
    with c3:
        if st.button("Need Revision", key=f"fc_rev_{art_id}_{real_idx}", use_container_width=True):
            cards[real_idx]["status"] = "revise"
            if art_id:
                db.update_studio_artifact_content(user_id, int(art_id), cards)
            artifact["content"] = cards
            st.session_state["active_studio_artifact"] = artifact
            new_pos = (pos + 1) % len(visible_indices)
            st.session_state[idx_key] = new_pos
            _persist_flashcard_activity(db, user_id, artifact, cards, visible_indices[new_pos], view_mode)
            st.rerun()
    with c4:
        if st.button("Next →", key=f"fc_next_{art_id}", use_container_width=True):
            new_pos = (pos + 1) % len(visible_indices)
            st.session_state[idx_key] = new_pos
            _persist_flashcard_activity(db, user_id, artifact, cards, visible_indices[new_pos], view_mode)
            st.rerun()


def _render_mindmap_workspace(artifact: Dict[str, Any], theme: str) -> None:
    data = artifact.get("content") or {}
    if not isinstance(data, dict) or not data.get("branches"):
        render_empty_state("mindmap", "No mind map available", "Generate a mind map from a selected document.")
        return

    components.html(build_interactive_mindmap_html(data, theme=theme), height=560, scrolling=False)

    mm_key = f"mm_expand_all_{artifact.get('id') or 'tmp'}"
    if mm_key not in st.session_state:
        st.session_state[mm_key] = False
    ctrl1, ctrl2, _ = st.columns([1.0, 1.0, 2.2])
    with ctrl1:
        if st.button("Expand All", key=f"mm_exp_btn_{artifact.get('id') or 'tmp'}", use_container_width=True):
            st.session_state[mm_key] = True
    with ctrl2:
        if st.button("Collapse All", key=f"mm_col_btn_{artifact.get('id') or 'tmp'}", use_container_width=True):
            st.session_state[mm_key] = False

    st.caption("Click branches to explore subtopics:")
    for br in data.get("branches", []):
        with st.expander(str(br.get("title", "Branch")), expanded=bool(st.session_state[mm_key])):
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

    art_id = artifact.get("id") or "tmp"
    safe_name = str(data.get("title") or "revision_notes").strip().lower().replace(" ", "_")[:48] or "revision_notes"
    e1, e2, e3 = st.columns(3, gap="small")
    with e1:
        st.download_button(
            "Download PDF",
            data=build_study_guide_pdf(data),
            file_name=f"{safe_name}.pdf",
            mime="application/pdf",
            use_container_width=True,
            key=f"dl_sg_pdf_{art_id}",
        )
    with e2:
        st.download_button(
            "Download Word (.docx)",
            data=build_study_guide_docx(data),
            file_name=f"{safe_name}.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            use_container_width=True,
            key=f"dl_sg_docx_{art_id}",
        )
    with e3:
        st.download_button(
            "Download Markdown (.md)",
            data=build_study_guide_markdown(data).encode("utf-8"),
            file_name=f"{safe_name}.md",
            mime="text/markdown",
            use_container_width=True,
            key=f"dl_sg_md_{art_id}",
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


def _render_presentation_workspace(
    db: Database, user_id: int, artifact: Dict[str, Any], theme: str
) -> None:
    """Interactive Presentation Studio: viewer, keyboard/fullscreen HTML deck, learning checks, exports & library."""
    import streamlit.components.v1 as components

    data = artifact.get("content") or {}
    slides = list(data.get("slides") or []) if isinstance(data, dict) else []
    if not slides:
        render_empty_state("presentation", "No slides available", "Generate a presentation from a selected document.")
        return

    art_id = artifact.get("id") or "tmp"
    sidx_key = f"slide_idx_{art_id}"
    idx = int(st.session_state.get(sidx_key, 0)) % len(slides)
    slide = slides[idx]

    # Learn Mode vs Present Mode toggle
    pm_mode = st.radio(
        "Viewer Mode",
        options=["Learn Mode", "Present Mode"],
        horizontal=True,
        key=f"pres_vmode_{art_id}",
    )
    tpl = get_presentation_template(str(data.get("style") or ""))
    is_playful = str(data.get("style") or "").strip().lower().startswith("playful")
    card_bg = tpl["card"] if (theme == "light" or is_playful) else "var(--bg-card)"
    card_ink = tpl["ink"] if (theme == "light" or is_playful) else "var(--heading)"
    card_body = tpl["ink"] if (theme == "light" or is_playful) else "var(--body)"
    card_border = tpl["border"] if (theme == "light" or is_playful) else "var(--border)"
    card_top = tpl["primary"]
    card_soft = tpl["highlight"] if (theme == "light" or is_playful) else "var(--accent-soft)"

    # Progress indicator + metadata
    pct = (idx + 1) / max(1, len(slides))
    st.progress(pct, text=f"Slide {idx + 1} of {len(slides)} · {data.get('deck_title', 'Presentation')}")

    # Current interactive slide card (template-themed, varied layout badge, source ref)
    layout_label = str(slide.get("layout") or "concepts").replace("_", " ").title()
    src_ref = str(slide.get("source_ref") or "").strip()
    ref_badge = f" · Source: {html.escape(src_ref)}" if src_ref else ""
    bullets_html = "".join(
        f"<li style='margin:0.38rem 0;'>{html.escape(str(b))}</li>"
        for b in slide.get("bullets", [])
    )
    takeaway_html = (
        f"<div style='margin-top:0.85rem; font-size:0.86rem; color:{card_ink}; background:{card_soft}; "
        f"border-left:4px solid {tpl['accent']}; padding:0.6rem 0.85rem; border-radius:10px;'>"
        f"<strong>Key Takeaway:</strong> {html.escape(str(slide['key_takeaway']))}</div>"
        if slide.get("key_takeaway")
        else ""
    )
    visual_html = (
        f"<div style='margin-top:0.75rem; font-size:0.83rem; color:{card_ink}; background:{tpl['soft'] if (theme == 'light' or is_playful) else 'var(--secondary-soft)'}; "
        f"border:1px solid {card_border}; padding:0.55rem 0.8rem; border-radius:10px;'>"
        f"<strong>Visual cue:</strong> {html.escape(str(slide.get('visual_idea', '')))}</div>"
        if slide.get("visual_idea") and pm_mode == "Learn Mode"
        else ""
    )
    st.markdown(
        f"""
        <div class="q-card" style="background:{card_bg}; border:2px solid {card_border}; border-top:6px solid {card_top}; border-radius:{'18px' if is_playful else '12px'}; padding:1.5rem 1.7rem;">
            <div style="font-size:0.72rem; font-weight:800; color:{card_top}; text-transform:uppercase; letter-spacing:0.08em;">
                Slide {idx + 1} of {len(slides)} · {html.escape(layout_label)}{ref_badge}
            </div>
            <h3 style="margin:0.35rem 0 0.72rem 0; color:{card_ink}; font-size:1.32rem; font-weight:800;">
                {html.escape(str(slide.get('title', '')))}
            </h3>
            <ul style="margin:0; padding-left:1.2rem; font-size:0.96rem; color:{card_body}; line-height:1.62;">
                {bullets_html}
            </ul>
            {takeaway_html}
            {visual_html}
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Navigation controls
    sc1, sc2, sc3 = st.columns([1.15, 1.3, 1.15])
    with sc1:
        if st.button("← Previous Slide", key=f"sl_prev_{art_id}", use_container_width=True):
            st.session_state[sidx_key] = (idx - 1) % len(slides)
            st.rerun()
    with sc2:
        jump = st.selectbox(
            "Jump to slide",
            options=list(range(len(slides))),
            index=idx,
            format_func=lambda i: f"{i + 1}. {str(slides[i].get('title', ''))[:28]}",
            label_visibility="collapsed",
            key=f"sl_jump_{art_id}_{idx}",
        )
        if jump != idx:
            st.session_state[sidx_key] = jump
            st.rerun()
    with sc3:
        if st.button("Next Slide →", key=f"sl_next_{art_id}", type="primary", use_container_width=True):
            st.session_state[sidx_key] = (idx + 1) % len(slides)
            st.rerun()

    # Interactive learning features (click-to-reveal knowledge check, expandable concept details, speaker notes)
    if slide.get("quiz_question"):
        with st.container(border=True):
            st.markdown(f"**Knowledge Check:** {slide['quiz_question']}")
            if st.toggle("Reveal Answer & Explanation", key=f"sl_qc_{art_id}_{idx}"):
                st.success(slide.get("quiz_answer") or "Review the key points above.")

    qc_slides = [
        {
            "slide_number": s.get("slide_number", i + 1),
            "title": s.get("title", ""),
            "question": s["quiz_question"],
            "answer": s.get("quiz_answer") or "Review this slide's key points.",
            "source_ref": s.get("source_ref") or data.get("deck_title", "Presentation"),
        }
        for i, s in enumerate(slides)
        if str(s.get("quiz_question") or "").strip()
    ]
    if qc_slides and pm_mode == "Learn Mode":
        if st.button(
            f"Play Presentation Trivia ({len(qc_slides)} checks) →",
            key=f"pres_to_trivia_{art_id}",
            use_container_width=True,
        ):
            st.session_state["trivia_session"] = {
                "mode": "presentation",
                "title": f"Presentation Trivia · {data.get('deck_title', 'Presentation')}",
                "kind": "flash",
                "items": qc_slides,
                "idx": 0,
                "correct": 0,
                "answered": 0,
                "revealed": False,
                "return_to_presentation": True,
                "timer_seconds": 0,
            }
            st.session_state["page"] = "trivia"
            st.rerun()

    if slide.get("concept_details"):
        with st.expander("Expandable Concept Details", expanded=False):
            st.write(slide["concept_details"])

    if slide.get("speaker_notes"):
        with st.expander("Speaker Notes", expanded=False):
            st.write(slide["speaker_notes"])

    # Slide Thumbnails / Overview
    with st.expander(f"Slide Overview ({len(slides)} slides)", expanded=False):
        ov_cols = st.columns(min(4, len(slides)), gap="small")
        for i, s in enumerate(slides):
            with ov_cols[i % len(ov_cols)]:
                if st.button(
                    f"{i + 1}. {str(s.get('title', ''))[:26]}",
                    key=f"sl_ov_{art_id}_{i}",
                    type="primary" if i == idx else "secondary",
                    use_container_width=True,
                ):
                    st.session_state[sidx_key] = i
                    st.rerun()

    # Embedded interactive viewer with real keyboard navigation (←/→/Space/Home/End/F) & Fullscreen mode
    with st.expander("Fullscreen & Keyboard Presentation Mode", expanded=False):
        st.caption("Use **← / → / Space** to change slides, **Home / End** to jump, and **F** or the button for fullscreen.")
        components.html(build_presentation_html(data, theme=theme), height=540, scrolling=True)

    # Exports
    st.markdown("<div class='saas-section-label'>Export Presentation</div>", unsafe_allow_html=True)
    d1, d2, d3, d4 = st.columns(4, gap="small")
    safe_slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(data.get("deck_title", "lumina_presentation")))[:40].strip("_") or "lumina_presentation"
    with d1:
        st.download_button(
            "PowerPoint (.pptx)",
            data=build_presentation_pptx(data),
            file_name=f"{safe_slug}.pptx",
            mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            type="primary",
            use_container_width=True,
            key=f"dl_sl_pptx_{art_id}",
        )
    with d2:
        st.download_button(
            "PDF (.pdf)",
            data=build_presentation_pdf(data),
            file_name=f"{safe_slug}.pdf",
            mime="application/pdf",
            use_container_width=True,
            key=f"dl_sl_pdf_{art_id}",
        )
    with d3:
        st.download_button(
            "Interactive HTML",
            data=build_presentation_html(data, theme=theme).encode("utf-8"),
            file_name=f"{safe_slug}.html",
            mime="text/html",
            use_container_width=True,
            key=f"dl_sl_html_{art_id}",
        )
    with d4:
        st.download_button(
            "Outline (.md)",
            data=build_presentation_markdown(data).encode("utf-8"),
            file_name=f"{safe_slug}.md",
            mime="text/markdown",
            use_container_width=True,
            key=f"dl_sl_md_{art_id}",
        )
    st.caption("Note: Interactive reveal toggles work inside Lumina Learn and the Interactive HTML export; PPTX and PDF include static equivalents.")

    # Presentation Library (Rename, Delete with confirmation, Reopen saved decks)
    saved_decks = db.get_user_presentations(user_id, limit=20)
    with st.expander(f"Presentation Library ({len(saved_decks)} saved)", expanded=False):
        if isinstance(art_id, int):
            rc1, rc2 = st.columns([2.2, 1.0], gap="small")
            with rc1:
                new_deck_name = st.text_input(
                    "Rename current presentation",
                    value=str(artifact.get("title") or data.get("deck_title") or ""),
                    label_visibility="collapsed",
                    key=f"pres_ren_in_{art_id}",
                )
            with rc2:
                if st.button("Rename", key=f"pres_ren_btn_{art_id}", use_container_width=True):
                    if db.rename_studio_artifact(user_id, art_id, new_deck_name):
                        updated = dict(artifact)
                        updated["title"] = new_deck_name.strip()
                        if isinstance(updated.get("content"), dict):
                            updated["content"] = {**updated["content"], "deck_title": new_deck_name.strip()}
                        st.session_state["active_studio_artifact"] = updated
                        st.toast("Presentation renamed.")
                        st.rerun()
        for deck in saved_decks:
            dc1, dc2, dc3 = st.columns([2.6, 0.9, 1.0], gap="small", vertical_alignment="center")
            with dc1:
                st.caption(f"**{deck['title']}** · {str(deck['created_at'])[:10]}")
            with dc2:
                if st.button("Open", key=f"plib_open_{deck['id']}", use_container_width=True):
                    st.session_state["active_studio_artifact"] = {**deck, "cached": True}
                    st.session_state[f"slide_idx_{deck['id']}"] = 0
                    st.rerun()
            with dc3:
                with st.popover("Delete", use_container_width=True):
                    st.caption(f"Delete **{deck['title']}** permanently?")
                    if st.button("Confirm Delete", key=f"plib_del_{deck['id']}", type="primary", use_container_width=True):
                        db.delete_studio_artifact(user_id, deck["id"])
                        if artifact.get("id") == deck["id"]:
                            st.session_state.pop("active_studio_artifact", None)
                        st.toast("Presentation deleted.")
                        st.rerun()


def _render_artifact_workspace(
    db: Database, artifact: Dict[str, Any], user_id: int, theme: str
) -> None:
    atype = artifact["artifact_type"]
    type_label = {
        "flashcards": "Flashcards",
        "mindmap": "Mind Map",
        "study_guide": "Study Guide",
        "infographic": "Infographic",
        "presentation": "Presentation",
    }.get(atype, "Study Material")

    top_l, top_r = st.columns([3.0, 1.3])
    with top_l:
        st.markdown(
            f"<h2 style='margin:0;color:var(--heading);font-size:1.38rem;'>{html.escape(artifact['title'])}</h2>"
            f"<div style='font-size:0.79rem;color:var(--muted);margin-top:0.18rem;'>"
            f"{type_label} · Saved to Learning Studio</div>",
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
        _render_presentation_workspace(db, user_id, artifact, theme)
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
            <p>Transform your {len(selected_docs)} selected source document(s) into structured study materials.</p>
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
            if tool_key == "spark":
                if st.button("Open Spark Study", key="hub_spark", type="primary", use_container_width=True):
                    st.session_state.pop("spark_active_lesson", None)
                    st.session_state["spark_mode"] = "quick_spark"
                    st.session_state["page"] = "spark"
                    st.rerun()
            elif tool_key == "trivia":
                if st.button("Open Trivia Time", key="hub_trivia", type="primary", use_container_width=True):
                    st.session_state.pop("trivia_session", None)
                    st.session_state["trivia_mode"] = "quick"
                    st.session_state["page"] = "trivia"
                    st.rerun()
            elif tool_key == "quiz":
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
    all_docs_meta = db.get_user_documents(user["id"], include_text=False)
    valid_ids = [d["id"] for d in all_docs_meta]
    # Preserve explicit user selection; never auto-select unrelated documents
    selected_doc_ids = [i for i in selected_doc_ids if i in valid_ids]
    st.session_state["selected_source_ids"] = list(selected_doc_ids)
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
                    pres_opts = st.session_state.pop("pending_presentation_options", None) if requested_tool == "presentation" else None
                    art = generate_studio_artifact(
                        artifact_type=requested_tool,
                        selected_docs=selected_docs,
                        notebook_id=scope_id,
                        user_id=user["id"],
                        db=db,
                        provider=active_mode,
                        bypass_cache=bool(pres_opts),
                        presentation_options=pres_opts,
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

    col_sources, col_main, col_studio = st.columns([0.92, 1.95, 1.05], gap="medium")

    # ------------------------------------------------------------------
    # LEFT PANEL — Sources (ONLY explicitly attached sources in active session)
    # ------------------------------------------------------------------
    with col_sources:
        active_count = len(selected_docs)
        src_badge = "0 Sources Selected" if active_count == 0 else ("1 Source Selected" if active_count == 1 else f"{active_count} Sources Selected")
        st.markdown(
            f"""
            <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:0.45rem;">
                <span style="font-size:0.98rem; font-weight:700; color:var(--heading);">Sources</span>
                <span class="badge badge-medium">{html.escape(src_badge)}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.container(border=True):
            ws_up = st.file_uploader(
                "Add PDF or TXT",
                type=["pdf", "txt"],
                key="ws_source_uploader",
                label_visibility="collapsed",
            )
            if ws_up is not None:
                if st.button("Add Source", key="ws_btn_add_source", type="primary", use_container_width=True):
                    from src.document_processor import DocumentProcessingError, process_uploaded_bytes

                    try:
                        extracted = process_uploaded_bytes(ws_up.name, ws_up.getvalue())
                        new_doc_id = db.save_document(
                            user_id=user["id"],
                            filename=extracted.filename,
                            file_type=extracted.file_type,
                            file_size_bytes=extracted.file_size_bytes,
                            page_count=extracted.page_count,
                            extracted_text=extracted.text,
                            sha256_hash=extracted.sha256_hash,
                        )
                        cur_ids = list(st.session_state.get("selected_source_ids") or [])
                        if new_doc_id not in cur_ids:
                            cur_ids.append(new_doc_id)
                        st.session_state["selected_source_ids"] = cur_ids
                        st.session_state["selected_doc_id"] = new_doc_id
                        st.session_state[f"ws_src_chk_{new_doc_id}"] = True
                        st.toast(f"Added {extracted.filename}.")
                        st.rerun()
                    except DocumentProcessingError as exc:
                        st.error(str(exc))
                    except Exception as exc:
                        st.error(f"Upload failed: {exc}")

            if not selected_docs:
                st.caption("0 Sources Selected. Upload a document above or choose a saved file from My Library.")
                if st.button("Browse My Library", key="ws_go_library", use_container_width=True):
                    st.session_state["page"] = "upload"
                    st.rerun()
            else:
                new_selected: List[int] = []
                for doc in selected_docs:
                    d_id = doc["id"]
                    chk_key = f"ws_src_chk_{d_id}"
                    if chk_key not in st.session_state:
                        st.session_state[chk_key] = True
                    checked = st.checkbox(
                        f"{doc['filename']} ({doc['word_count']:,}w)",
                        key=chk_key,
                    )
                    if checked:
                        new_selected.append(d_id)
                    rp, rd = st.columns([1.1, 1.0], gap="small")
                    with rp:
                        with st.popover("Preview", use_container_width=True):
                            full_d = db.get_document(user["id"], d_id)
                            if full_d:
                                st.markdown(f"**{full_d['filename']}**")
                                st.caption(f"{full_d['file_type'].upper()} · {full_d['word_count']:,} words")
                                st.text_area(
                                    "Excerpt",
                                    value=full_d["extracted_text"][:1600],
                                    height=180,
                                    disabled=True,
                                    label_visibility="collapsed",
                                    key=f"ws_prev_txt_{d_id}",
                                )
                    with rd:
                        with st.popover("Remove", use_container_width=True):
                            st.caption(f"Remove **{doc['filename']}** from this workspace? (It stays safely in My Library.)")
                            if st.button("Confirm Remove", key=f"ws_del_{d_id}", type="primary", use_container_width=True):
                                st.session_state.pop(chk_key, None)
                                st.session_state["selected_source_ids"] = [
                                    x for x in st.session_state.get("selected_source_ids", []) if x != d_id
                                ]
                                if st.session_state.get("selected_doc_id") == d_id:
                                    rem = st.session_state["selected_source_ids"]
                                    if rem:
                                        st.session_state["selected_doc_id"] = rem[0]
                                    else:
                                        st.session_state.pop("selected_doc_id", None)
                                st.toast("Removed from workspace. Still saved in My Library.")
                                st.rerun()
                st.session_state["selected_source_ids"] = new_selected
                if all_docs_meta and st.button("Browse My Library", key="ws_browse_more", use_container_width=True):
                    st.session_state["page"] = "upload"
                    st.rerun()

    # ------------------------------------------------------------------
    # CENTER PANEL — Explore (AI Chat) or Active Studio Tool Workspace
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
                f"{len(selected_docs)} source(s) selected · {total_words:,} words"
                if selected_docs
                else "Select a PDF or TXT document in Sources on the left to start exploring"
            )
            st.markdown(
                f"""
                <div class="nb-welcome">
                    <span class="badge badge-medium">Learning Workspace</span>
                    <h2>Understand. Explore. Create.</h2>
                    <p>{html.escape(src_summary)}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )

            chat_err = st.session_state.pop("chat_error", None)
            if chat_err:
                st.error(chat_err)

            if not selected_docs:
                st.markdown(
                    """
                    <div class="info-card" style="padding:1.45rem 1.3rem; text-align:center; margin-top:0.5rem;">
                        <h3 style="margin:0 0 0.35rem 0; color:var(--heading); font-size:1.18rem;">Start a New Learning Session</h3>
                        <p style="margin:0; font-size:0.88rem; color:var(--text-secondary);">
                            Upload a document or choose a saved file from My Library to begin.
                        </p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                eb1, eb2 = st.columns(2, gap="small")
                with eb1:
                    if st.button("Upload Document", key="ws_empty_upload", type="primary", use_container_width=True):
                        st.session_state["page"] = "upload"
                        st.rerun()
                with eb2:
                    if st.button("Browse My Library", key="ws_empty_library", use_container_width=True):
                        st.session_state["page"] = "upload"
                        st.rerun()
                messages = []
            else:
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
                    suggestions = get_suggested_questions(selected_docs, max_items=4)
                    st.markdown("<div class='saas-section-label'>Suggested questions</div>", unsafe_allow_html=True)
                    sq_cols = st.columns(2, gap="small")
                    for i, sq in enumerate(suggestions):
                        with sq_cols[i % 2]:
                            if st.button(sq, key=f"sq_{scope_id}_{i}", use_container_width=True):
                                st.session_state["pending_chat_prompt"] = sq
                                st.rerun()

            for msg in messages:
                role = "user" if msg["role"] == "user" else "assistant"
                with st.chat_message(role):
                    st.markdown(msg["content"])
                    if role == "assistant":
                        _render_references(msg.get("references", []))
                        meta_l, meta_r = st.columns([3.2, 1.0])
                        with meta_l:
                            if msg.get("references"):
                                st.caption("Grounded in selected sources")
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
                    "Workspace chat is temporarily unavailable. Please try again shortly."
                )
            if prompt_text:
                _stream_and_save_chat(db, user, scope_id, prompt_text, selected_docs, messages)
                st.rerun()

    # ------------------------------------------------------------------
    # RIGHT PANEL — Create (Quizzes, Flashcards, Mind Maps, Guides, Slides, Summaries)
    # ------------------------------------------------------------------
    with col_studio:
        st.markdown(
            f"""
            <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:0.45rem;">
                <span style="font-size:0.98rem; font-weight:700; color:var(--heading);">Learning Studio</span>
                <span class="badge badge-medium">Create</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        doc_line = (
            f"{len(selected_docs)} selected · {total_words:,} words"
            if selected_docs
            else "No sources selected"
        )
        st.markdown(
            f"""
            <div class="info-card" style="padding:0.62rem 0.82rem; margin-bottom:0.5rem;">
                <div style="display:flex; align-items:center; gap:0.45rem; font-size:0.8rem; font-weight:600; color:var(--heading);">
                    {svg_icon("doc", size=14, color=t["accent"])}
                    <span>Active Context</span>
                </div>
                <div style="font-size:0.74rem; color:var(--muted); margin-top:0.16rem;">
                    {html.escape(doc_line)}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        for idx, (tool_key, title, desc, icon_name) in enumerate(STUDIO_TOOLS):
            is_open = bool(active_art and active_art.get("artifact_type") == tool_key)
            accent_hex, soft_bg = get_tool_accent(tool_key, theme)
            active_cls = "studio-card active" if is_open else "studio-card"
            row_l, row_r = st.columns([2.15, 1.0], gap="small")
            with row_l:
                st.markdown(
                    f"""
                    <div class="{active_cls}" style="border-left:3px solid {accent_hex}; background:{soft_bg if is_open else 'var(--bg-card)'}; padding:0.56rem 0.68rem; margin-bottom:0.32rem;">
                        <div class="studio-card-head">
                            <div class="studio-icon-box" style="width:24px; height:24px; background:{soft_bg}; color:{accent_hex};">{svg_icon(icon_name, size=13, color=accent_hex)}</div>
                            <div style="min-width:0;">
                                <div class="studio-card-title" style="font-size:0.81rem;">{title}</div>
                                <div class="studio-card-sub" style="font-size:0.68rem;">{desc}</div>
                            </div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with row_r:
                st.markdown("<div style='height:0.38rem;'></div>", unsafe_allow_html=True)
                if tool_key == "spark":
                    if st.button(
                        "Open",
                        key="studio_spark",
                        type="secondary",
                        use_container_width=True,
                    ):
                        st.session_state.pop("spark_active_lesson", None)
                        st.session_state["spark_mode"] = "quick_spark"
                        st.session_state["page"] = "spark"
                        st.rerun()
                elif tool_key == "trivia":
                    if st.button(
                        "Open",
                        key="studio_trivia",
                        type="secondary",
                        use_container_width=True,
                    ):
                        st.session_state.pop("trivia_session", None)
                        st.session_state["trivia_mode"] = "quick"
                        st.session_state["page"] = "trivia"
                        st.rerun()
                elif tool_key == "quiz":
                    if st.button(
                        "Open",
                        key="studio_quiz",
                        type="secondary",
                        disabled=not bool(selected_docs),
                        use_container_width=True,
                    ):
                        if selected_docs:
                            st.session_state["selected_doc_id"] = selected_docs[0]["id"]
                        st.session_state["page"] = "generate"
                        st.rerun()
                else:
                    if st.button(
                        "View" if is_open else "Open",
                        key=f"studio_{tool_key}",
                        type="primary" if is_open else "secondary",
                        disabled=not bool(selected_docs),
                        use_container_width=True,
                    ):
                        st.session_state["run_studio_tool"] = tool_key
                        st.rerun()

        if selected_docs:
            with st.expander("Customize Presentation", expanded=False):
                p_title = st.text_input("Title (optional)", placeholder="Auto-generated from sources", key="pres_opt_title")
                p_slides = st.slider("Number of slides", min_value=4, max_value=12, value=7, key="pres_opt_slides")
                p_aud = st.selectbox("Audience level", ["Beginner", "Undergraduate", "Graduate", "Professional"], index=1, key="pres_opt_aud")
                p_style = st.selectbox("Template / Style", list(PRESENTATION_TEMPLATES.keys()), index=0, key="pres_opt_style")
                _prev_tpl = PRESENTATION_TEMPLATES[p_style]
                st.markdown(
                    f"<div style='padding:0.45rem 0.6rem;border-radius:8px;background:{_prev_tpl['bg']};border:1.5px solid {_prev_tpl['border']};font-size:0.74rem;color:{_prev_tpl['ink']};margin-bottom:0.4rem;'>"
                    f"<span style='display:inline-block;width:10px;height:10px;border-radius:50%;background:{_prev_tpl['primary']};margin-right:4px;'></span>"
                    f"<span style='display:inline-block;width:10px;height:10px;border-radius:50%;background:{_prev_tpl['accent']};margin-right:4px;'></span>"
                    f"<span style='display:inline-block;width:10px;height:10px;border-radius:50%;background:{_prev_tpl['highlight']};border:1px solid #94a3b8;margin-right:6px;'></span>"
                    f"<strong>{html.escape(p_style)}:</strong> {html.escape(_prev_tpl['desc'])}</div>",
                    unsafe_allow_html=True,
                )
                p_depth = st.selectbox("Content depth", ["Overview", "Balanced", "In-Depth"], index=1, key="pres_opt_depth")
                p_lang = st.selectbox("Language", ["English", "Spanish", "French", "German", "Hindi", "Tamil"], index=0, key="pres_opt_lang")
                if st.button("Generate Custom Presentation", key="btn_gen_custom_pres", type="primary", use_container_width=True):
                    st.session_state["pending_presentation_options"] = {
                        "title": p_title,
                        "num_slides": int(p_slides),
                        "audience": p_aud,
                        "style": p_style,
                        "depth": p_depth,
                        "language": p_lang,
                    }
                    st.session_state["run_studio_tool"] = "presentation"
                    st.rerun()

            saved_items = db.get_user_studio_artifacts(user["id"], limit=8)
            if saved_items:
                st.markdown("<div class='saas-section-label'>Saved Resources</div>", unsafe_allow_html=True)
                for item in saved_items:
                    lbl = f"{item['title']} · {item['created_at'][:10]}"
                    if st.button(lbl, key=f"open_art_{item['id']}", use_container_width=True):
                        st.session_state["active_studio_artifact"] = {**item, "cached": True}
                        st.rerun()
        else:
            st.caption("Select a document in Sources to enable Learning Studio tools.")

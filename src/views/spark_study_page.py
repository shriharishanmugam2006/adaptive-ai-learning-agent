"""Spark Study — Interactive, low-friction study experience (Quick Spark, Study Quest, Deep Focus)."""

from __future__ import annotations

import html
import json
import random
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
from src.document_processor import DocumentProcessingError, extract_spark_source_bytes
from src.provider_manager import get_effective_provider_mode
from src.spark_study_ai import SPARK_MODES, generate_spark_lesson
from src.styles import get_active_theme, get_theme_tokens


def _tts_button_html(text: str, accent: str) -> str:
    """Lightweight optional browser Web Speech API Read Aloud control (zero external deps)."""
    safe_json = json.dumps(text[:1200], ensure_ascii=False).replace("</", "<\\/")
    return f"""
    <div style="font-family:Inter,system-ui,sans-serif;display:flex;gap:8px;align-items:center;">
      <button onclick="const u=new SpeechSynthesisUtterance({safe_json});window.speechSynthesis.cancel();window.speechSynthesis.speak(u);"
              style="cursor:pointer;border:1px solid {accent};background:{accent};color:#fff;border-radius:8px;padding:6px 12px;font-size:13px;font-weight:600;">
        Read Aloud
      </button>
      <button onclick="window.speechSynthesis.cancel();"
              style="cursor:pointer;border:1px solid #cbd5e1;background:transparent;color:#475569;border-radius:8px;padding:6px 12px;font-size:13px;font-weight:600;">
        Stop
      </button>
    </div>
    """


def _save_spark_progress(
    db: Database,
    user_id: int,
    lesson: Dict[str, Any],
    idx: int,
    completed: List[int],
    resource_key: str,
) -> None:
    concepts = lesson.get("concepts") or []
    total = max(1, len(concepts))
    pct = (len(set(completed)) / total) * 100.0
    status = "completed" if len(set(completed)) >= len(concepts) and concepts else "in_progress"
    db.upsert_learning_activity(
        user_id=user_id,
        activity_type="spark_study",
        resource_key=resource_key,
        title=str(lesson.get("lesson_title") or "Spark Study Lesson"),
        status=status,
        progress_pct=pct,
        progress_label=f"{len(set(completed))}/{len(concepts)} concepts",
        state={
            "lesson": lesson,
            "idx": int(idx),
            "completed": sorted(set(completed)),
            "resource_key": resource_key,
        },
        allow_reopen=True,
    )


def render_spark_study_page(db: Database, user: dict) -> None:
    """Render Spark Study with Quick Spark, Study Quest, Deep Focus, and Low-Energy Mode."""
    theme = get_active_theme()
    t = get_theme_tokens(theme)

    st.markdown(
        f"""
        <div class="hero-banner" style="padding:1.05rem 1.35rem; margin-bottom:0.85rem;">
            <span class="badge badge-medium">Spark Study</span>
            <h1 style="font-size:1.75rem !important; margin-top:0.3rem;">Understand more, with less effort.</h1>
            <p>Turn notes, PDFs, Word docs, or PowerPoint decks into calm, interactive micro-lessons.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Top controls: Mode selector + Low-Energy toggle
    mc1, mc2 = st.columns([2.6, 1.0], gap="medium", vertical_alignment="center")
    with mc1:
        mode_keys = list(SPARK_MODES.keys())
        cur_mode = st.session_state.get("spark_mode", "quick_spark")
        if cur_mode not in mode_keys:
            cur_mode = "quick_spark"
        chosen_mode = st.radio(
            "Study Mode",
            options=mode_keys,
            index=mode_keys.index(cur_mode),
            format_func=lambda k: SPARK_MODES[k]["label"],
            horizontal=True,
            key="spark_mode_radio",
        )
        st.session_state["spark_mode"] = chosen_mode
        st.caption(SPARK_MODES[chosen_mode]["tagline"])
    with mc2:
        low_energy = st.toggle(
            "Low-Energy Mode",
            value=bool(st.session_state.get("spark_low_energy", False)),
            key="spark_low_energy",
            help="Larger typography, minimal clutter, gentle pacing, and optional Read Aloud.",
        )

    active_lesson = st.session_state.get("spark_active_lesson")

    # Saved / Resumable Spark Study sessions (never auto-attaches old workspace documents)
    resumable_all = db.get_resumable_activities(user["id"], limit=10)
    spark_saved = [a for a in resumable_all if a.get("activity_type") == "spark_study" and a.get("state")]
    if spark_saved and not active_lesson:
        with st.expander(f"Resume Saved Spark Sessions ({len(spark_saved)})", expanded=False):
            for act in spark_saved:
                rc1, rc2 = st.columns([3.0, 1.0], vertical_alignment="center")
                with rc1:
                    st.caption(f"**{act['title']}** · {act.get('progress_label', '')} ({act.get('progress_pct', 0):.0f}%)")
                with rc2:
                    if st.button("Resume", key=f"spark_res_{act['id']}", type="primary", use_container_width=True):
                        stt = act["state"]
                        st.session_state["spark_active_lesson"] = stt["lesson"]
                        st.session_state["spark_idx"] = int(stt.get("idx", 0))
                        st.session_state["spark_completed"] = list(stt.get("completed") or [])
                        st.session_state["spark_res_key"] = stt.get("resource_key") or act["resource_key"]
                        st.rerun()

    # Input selector when no lesson is active (or inside collapsible changer)
    if not active_lesson:
        with st.container(border=True):
            st.markdown("#### Choose Your Study Material")
            src_tab_paste, src_tab_upload, src_tab_lib = st.tabs(
                ["Paste Text", "Upload File (PDF / TXT / PPTX / DOCX)", "My Library"]
            )
            chosen_text = ""
            chosen_label = ""

            with src_tab_paste:
                pasted = st.text_area(
                    "Paste your notes or concept text",
                    height=150,
                    placeholder="Paste lecture notes, definitions, or a short chapter excerpt here...",
                    key="spark_paste_text",
                )
                if pasted.strip():
                    chosen_text = pasted.strip()
                    chosen_label = "Pasted Notes"

            with src_tab_upload:
                up_file = st.file_uploader(
                    "Upload PDF, TXT, PPTX, or DOCX",
                    type=["pdf", "txt", "pptx", "docx"],
                    key="spark_file_uploader",
                )
                if up_file is not None:
                    file_key = f"{up_file.name}:{up_file.size}"
                    cache_map = st.session_state.setdefault("spark_extracted_cache", {})
                    if file_key not in cache_map:
                        try:
                            ext_doc = extract_spark_source_bytes(up_file.name, up_file.getvalue())
                            cache_map[file_key] = ext_doc
                            # Keep session extraction cache bounded (5 most recent files)
                            while len(cache_map) > 5:
                                oldest = next(iter(cache_map))
                                cache_map.pop(oldest, None)
                        except DocumentProcessingError as exc:
                            st.error(str(exc))
                    ext_doc = cache_map.get(file_key)
                    if ext_doc:
                        st.success(f"Ready: **{ext_doc.filename}** ({ext_doc.word_count:,} words · {ext_doc.file_type.upper()})")
                        chosen_text = ext_doc.text
                        chosen_label = ext_doc.filename

            with src_tab_lib:
                lib_docs = db.get_user_documents(user["id"], include_text=False)
                if not lib_docs:
                    st.caption("No saved documents in My Library yet.")
                else:
                    doc_map = {d["id"]: f"{d['filename']} ({d['word_count']:,} words)" for d in lib_docs}
                    picked_id = st.selectbox(
                        "Explicitly select a saved document",
                        options=[None] + list(doc_map.keys()),
                        format_func=lambda i: "— Choose a document —" if i is None else doc_map[i],
                        key="spark_lib_pick",
                    )
                    if picked_id is not None:
                        full_d = db.get_document(user["id"], int(picked_id))
                        if full_d:
                            chosen_text = full_d["extracted_text"]
                            chosen_label = full_d["filename"]

            if st.button(
                f"Start {SPARK_MODES[chosen_mode]['label']} Lesson",
                type="primary",
                disabled=len(chosen_text) < 80,
                use_container_width=True,
                key="btn_start_spark",
            ):
                try:
                    with st.spinner(f"Building your {SPARK_MODES[chosen_mode]['label']} lesson..."):
                        res = generate_spark_lesson(
                            source_text=chosen_text,
                            source_label=chosen_label,
                            mode=chosen_mode,
                            provider=get_effective_provider_mode(st.session_state.get("ai_provider_mode")),
                            user_id=user["id"],
                        )
                    lesson = res["lesson"]
                    res_key = f"spark_{abs(hash((chosen_label, lesson.get('lesson_title', ''))))}"
                    st.session_state["spark_active_lesson"] = lesson
                    st.session_state["spark_idx"] = 0
                    st.session_state["spark_completed"] = []
                    st.session_state["spark_res_key"] = res_key
                    _save_spark_progress(db, user["id"], lesson, 0, [], res_key)
                    st.rerun()
                except (
                    QuotaExceededError,
                    RateLimitExceededError,
                    TransientAPIError,
                    ConcurrencyLimitError,
                    DuplicateRequestError,
                    QuizGenerationError,
                ) as exc:
                    st.error(str(exc))
                except Exception as exc:
                    st.error(f"Could not generate Spark Study lesson: {exc}")
            if 0 < len(chosen_text) < 80:
                st.caption("Please provide at least 80 characters of study content.")
        return

    # ------------------------------------------------------------------
    # INTERACTIVE LESSON VIEWER (One concept per screen)
    # ------------------------------------------------------------------
    lesson = active_lesson
    concepts: List[Dict[str, Any]] = list(lesson.get("concepts") or [])
    if not concepts:
        st.warning("This lesson has no concepts. Start a new lesson.")
        if st.button("New Spark Lesson", key="spark_reset_empty"):
            st.session_state.pop("spark_active_lesson", None)
            st.rerun()
        return

    idx = int(st.session_state.get("spark_idx", 0)) % len(concepts)
    completed: List[int] = list(st.session_state.get("spark_completed") or [])
    res_key = str(st.session_state.get("spark_res_key") or "spark_session")
    concept = concepts[idx]

    font_body = "1.12rem" if low_energy else "0.98rem"
    font_h = "1.62rem" if low_energy else "1.35rem"
    pad_card = "2rem 2.1rem" if low_energy else "1.45rem 1.65rem"

    top_l, top_r = st.columns([3.0, 1.0], vertical_alignment="center")
    with top_l:
        st.progress(
            (len(set(completed)) / max(1, len(concepts))),
            text=f"{lesson.get('lesson_title', 'Spark Lesson')} · Concept {idx + 1} of {len(concepts)} · {len(set(completed))} completed",
        )
    with top_r:
        if st.button("New Lesson", key="spark_new_btn", use_container_width=True):
            _save_spark_progress(db, user["id"], lesson, idx, completed, res_key)
            st.session_state.pop("spark_active_lesson", None)
            st.session_state["spark_mode"] = "quick_spark"
            st.rerun()

    ref_txt = str(concept.get("source_ref") or "").strip()
    ref_line = f" · Source: {html.escape(ref_txt)}" if ref_txt else ""
    done_badge = " · ✓ Completed" if idx in completed else ""

    st.markdown(
        f"""
        <div class="q-card" style="padding:{pad_card}; border-top:4px solid var(--accent-color); max-width:860px;">
            <div style="font-size:0.73rem; font-weight:700; color:var(--accent-text); text-transform:uppercase; letter-spacing:0.08em;">
                {html.escape(SPARK_MODES[chosen_mode]['label'])} · {idx + 1}/{len(concepts)}{ref_line}{done_badge}
            </div>
            <h2 style="margin:0.4rem 0 0.75rem 0; color:var(--heading); font-size:{font_h};">
                {html.escape(str(concept.get('title', '')))}
            </h2>
            <p style="margin:0; font-size:{font_body}; line-height:1.72; color:var(--body);">
                {html.escape(str(concept.get('simple_explanation', '')))}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if low_energy:
        components.html(
            _tts_button_html(f"{concept.get('title', '')}. {concept.get('simple_explanation', '')}", t["accent"]),
            height=46,
        )
        if idx > 0 and idx % 2 == 0:
            st.caption("Gentle reminder: take a quick breath or sip water whenever you need a break.")

    # Interactive Example / Deep Explanation / Flashcard / Check
    if concept.get("example") and not low_energy:
        with st.expander("Example / Analogy", expanded=(chosen_mode == "deep_focus")):
            st.write(concept["example"])
    elif concept.get("example") and low_energy:
        with st.expander("Show short example", expanded=False):
            st.write(concept["example"])

    if concept.get("deep_explanation") and not low_energy:
        with st.expander("Dig Deeper (Detailed Explanation)", expanded=(chosen_mode == "deep_focus")):
            st.write(concept["deep_explanation"])

    if concept.get("flashcard_front"):
        with st.container(border=True):
            st.markdown(f"**Flashcard:** {concept['flashcard_front']}")
            if st.toggle("Flip Card", key=f"spark_flip_{res_key}_{idx}"):
                st.info(concept.get("flashcard_back") or "Review the explanation above.")

    if concept.get("check_question"):
        with st.container(border=True):
            st.markdown(f"**Quick Check:** {concept['check_question']}")
            if st.toggle("Reveal Answer", key=f"spark_chk_{res_key}_{idx}"):
                st.success(concept.get("check_answer") or "Good job thinking it through!")

    # Navigation + Completion
    n1, n2, n3 = st.columns([1.0, 1.2, 1.0], gap="small")
    with n1:
        if st.button("← Previous", key="spark_prev", use_container_width=True):
            new_i = (idx - 1) % len(concepts)
            st.session_state["spark_idx"] = new_i
            _save_spark_progress(db, user["id"], lesson, new_i, completed, res_key)
            st.rerun()
    with n2:
        is_done = idx in completed
        if st.button(
            "✓ Marked Complete" if is_done else "Mark Concept Complete",
            key="spark_done",
            type="secondary" if is_done else "primary",
            use_container_width=True,
        ):
            if not is_done:
                completed.append(idx)
                st.session_state["spark_completed"] = completed
            _save_spark_progress(db, user["id"], lesson, idx, completed, res_key)
            st.toast("Progress saved.")
            st.rerun()
    with n3:
        if st.button("Next →", key="spark_next", type="primary", use_container_width=True):
            if idx not in completed:
                completed.append(idx)
                st.session_state["spark_completed"] = completed
            new_i = (idx + 1) % len(concepts)
            st.session_state["spark_idx"] = new_i
            _save_spark_progress(db, user["id"], lesson, new_i, completed, res_key)
            st.rerun()

    # Study Quest matching challenge
    pairs = list(lesson.get("matching_pairs") or [])
    if pairs and (chosen_mode == "study_quest" or not low_energy):
        with st.expander(f"Matching Activity ({len(pairs)} terms)", expanded=(chosen_mode == "study_quest")):
            defs = [str(p.get("match", "")) for p in pairs]
            rng = random.Random(res_key)
            shuffled_defs = list(defs)
            rng.shuffle(shuffled_defs)
            score = 0
            for pi, pair in enumerate(pairs):
                pick = st.selectbox(
                    f"**{pair.get('term', '')}**",
                    options=["— Select match —"] + shuffled_defs,
                    key=f"spark_match_{res_key}_{pi}",
                )
                if pick == pair.get("match"):
                    score += 1
            if st.button("Check Matches", key=f"spark_match_check_{res_key}"):
                if score == len(pairs):
                    st.success(f"All {score}/{len(pairs)} matched accurately!")
                else:
                    st.info(f"{score}/{len(pairs)} matched so far. Adjust your selections and try again.")

    # Optional Concept Map overview & Revision Summary
    if not low_energy:
        with st.expander("Concept Map Overview", expanded=False):
            for ci, c in enumerate(concepts):
                mark = "✓" if ci in completed else "○"
                st.markdown(f"- {mark} **{ci + 1}. {c.get('title', '')}**")
        if lesson.get("revision_summary"):
            with st.expander("Revision Summary", expanded=(len(set(completed)) >= len(concepts))):
                st.write(lesson["revision_summary"])
    if st.button("Launch Trivia Time →", key="spark_to_trivia", use_container_width=True):
        _save_spark_progress(db, user["id"], lesson, idx, completed, res_key)
        st.session_state.pop("trivia_session", None)
        st.session_state["trivia_mode"] = "quick"
        st.session_state["page"] = "trivia"
        st.rerun()

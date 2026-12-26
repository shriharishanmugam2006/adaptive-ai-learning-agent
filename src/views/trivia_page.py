"""Trivia Time — Fast, playful knowledge challenges reusing existing quiz generation & DB history."""

from __future__ import annotations

import html
import time
from typing import Any, Dict, List

import streamlit as st

from src.api_manager import (
    ConcurrencyLimitError,
    DuplicateRequestError,
    QuotaExceededError,
    QuizGenerationError,
    RateLimitExceededError,
    TransientAPIError,
)
from src.database import Database
from src.provider_manager import generate_quiz, get_effective_provider_mode
from src.studio_renderers import PRESENTATION_TEMPLATES
from src.styles import get_active_theme

TRIVIA_MODES = {
    "quick": {
        "label": "Quick Trivia",
        "desc": "3–5 bite-sized questions with instant feedback and clear explanations.",
    },
    "challenge": {
        "label": "Challenge Mode",
        "desc": "10–15 questions with optional timer, difficulty progression, and live score tracking.",
    },
    "presentation": {
        "label": "Presentation Trivia",
        "desc": "Play interactive knowledge checks extracted from your saved presentations (0 API calls).",
    },
    "revision": {
        "label": "Revision Trivia",
        "desc": "Re-practice concepts you previously missed in quizzes (0 API calls).",
    },
}


def _collect_revision_questions(db: Database, user_id: int, limit: int = 10) -> List[Dict[str, Any]]:
    """Collect real missed/unanswered MCQs from the student's saved quiz attempts."""
    attempts = db.get_user_attempts(user_id)
    seen: set[str] = set()
    missed: List[Dict[str, Any]] = []
    for att in attempts[:10]:
        detail = db.get_attempt_details(user_id, int(att["id"]))
        if not detail:
            continue
        for item in detail.get("items") or []:
            if item.get("is_correct"):
                continue
            stem = str(item.get("question") or "").strip()
            norm = stem.lower()
            if not stem or norm in seen:
                continue
            opts = list(item.get("options") or [])
            if len(opts) != 4:
                continue
            seen.add(norm)
            missed.append(
                {
                    "question": stem,
                    "options": opts,
                    "correct_index": int(item.get("correct_index", 0)),
                    "explanation": str(item.get("explanation") or "Review this concept in your study notes."),
                    "topic": str(item.get("topic") or "Revision"),
                    "difficulty": str(item.get("difficulty") or "medium"),
                }
            )
            if len(missed) >= limit:
                return missed
    return missed


def _save_trivia_progress(
    db: Database,
    user_id: int,
    title: str,
    mode: str,
    idx: int,
    total: int,
    correct: int,
    answered: int,
) -> None:
    pct = (answered / max(1, total)) * 100.0
    status = "completed" if answered >= total and total > 0 else "in_progress"
    db.upsert_learning_activity(
        user_id=user_id,
        activity_type="trivia_time",
        resource_key=f"trivia_{mode}_{abs(hash(title))}",
        title=title,
        status=status,
        progress_pct=pct,
        progress_label=f"{correct}/{answered} correct ({answered}/{total})",
        state={"mode": mode, "idx": idx, "correct": correct, "answered": answered},
        allow_reopen=True,
    )


def render_trivia_page(db: Database, user: dict) -> None:
    """Render Trivia Time styled with the Playful Education palette."""
    theme = get_active_theme()
    tpl = PRESENTATION_TEMPLATES["Playful Education"]
    hero_bg = tpl["bg"] if theme == "light" else "#0F2A33"
    hero_ink = tpl["ink"] if theme == "light" else "#F8FAFC"
    card_bg = tpl["card"] if theme == "light" else "#1E293B"
    card_ink = tpl["ink"] if theme == "light" else "#F8FAFC"
    card_border = tpl["border"] if theme == "light" else "#0891B2"

    st.markdown(
        f"""
        <div style="background:{hero_bg}; border:2px solid {tpl['border']}; border-left:6px solid {tpl['accent']};
                    border-radius:18px; padding:1.05rem 1.35rem; margin-bottom:0.85rem;">
            <span style="display:inline-block; background:{tpl['highlight']}; color:{tpl['ink']};
                         font-size:0.72rem; font-weight:800; padding:0.18rem 0.65rem; border-radius:999px;
                         text-transform:uppercase; letter-spacing:0.06em;">
                Playful Education · Trivia Time
            </span>
            <h1 style="margin:0.35rem 0 0.25rem 0; font-size:1.75rem; font-weight:800; color:{hero_ink};">
                Trivia Time
            </h1>
            <p style="margin:0; font-size:0.92rem; color:{tpl['muted'] if theme == 'light' else '#CBD5E1'};">
                Short, energizing knowledge checks that help you remember more without overwhelm.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    session = st.session_state.get("trivia_session")

    # ------------------------------------------------------------------
    # SETUP SCREEN
    # ------------------------------------------------------------------
    if not session:
        mode_keys = list(TRIVIA_MODES.keys())
        preset_mode = st.session_state.get("trivia_mode", "quick")
        if preset_mode not in mode_keys:
            preset_mode = "quick"

        chosen_mode = st.radio(
            "Choose Trivia Mode",
            options=mode_keys,
            index=mode_keys.index(preset_mode),
            format_func=lambda k: TRIVIA_MODES[k]["label"],
            horizontal=True,
            key="trivia_mode_radio",
        )
        st.session_state["trivia_mode"] = chosen_mode
        st.caption(TRIVIA_MODES[chosen_mode]["desc"])

        with st.container(border=True):
            if chosen_mode in ("quick", "challenge"):
                q_min, q_max, q_def = (3, 5, 4) if chosen_mode == "quick" else (10, 15, 10)
                c1, c2 = st.columns(2, gap="medium")
                with c1:
                    num_q = st.slider("Number of questions", min_value=q_min, max_value=q_max, value=q_def, key=f"tr_nq_{chosen_mode}")
                with c2:
                    use_timer = (
                        st.toggle("Enable optional timer (60s/question)", value=False, key="tr_use_timer")
                        if chosen_mode == "challenge"
                        else False
                    )
                    difficulty = st.selectbox(
                        "Starting difficulty",
                        options=["easy", "medium", "hard"],
                        index=0 if chosen_mode == "quick" else 1,
                        format_func=str.title,
                        key=f"tr_diff_{chosen_mode}",
                    )

                lib_docs = db.get_user_documents(user["id"], include_text=False)
                source_text = ""
                source_label = ""
                src_choice = st.radio(
                    "Study Material",
                    options=["Saved Library Document", "Paste Text"],
                    horizontal=True,
                    key="tr_src_kind",
                )
                if src_choice == "Saved Library Document":
                    if not lib_docs:
                        st.caption("No saved documents in My Library yet. Switch to Paste Text or upload a file.")
                    else:
                        doc_map = {d["id"]: f"{d['filename']} ({d['word_count']:,} words)" for d in lib_docs}
                        picked_id = st.selectbox(
                            "Explicitly select a document",
                            options=[None] + list(doc_map.keys()),
                            format_func=lambda i: "— Choose a document —" if i is None else doc_map[i],
                            key="tr_doc_pick",
                        )
                        if picked_id is not None:
                            full_d = db.get_document(user["id"], int(picked_id))
                            if full_d:
                                source_text = full_d["extracted_text"]
                                source_label = full_d["filename"]
                else:
                    pasted = st.text_area(
                        "Paste study text",
                        height=120,
                        placeholder="Paste notes or concepts (at least 80 characters)...",
                        key="tr_paste",
                    )
                    if pasted.strip():
                        source_text = pasted.strip()
                        source_label = "Pasted Notes"

                if st.button(
                    f"Start {TRIVIA_MODES[chosen_mode]['label']}",
                    type="primary",
                    disabled=len(source_text) < 80,
                    use_container_width=True,
                    key="btn_start_trivia_ai",
                ):
                    try:
                        with st.spinner("Generating validated Trivia Time questions..."):
                            res = generate_quiz(
                                document_text=source_text,
                                difficulty=difficulty,
                                num_questions=int(num_q),
                                provider=get_effective_provider_mode(st.session_state.get("ai_provider_mode")),
                                user_id=user["id"],
                                db=db,
                            )
                        st.session_state["trivia_session"] = {
                            "mode": chosen_mode,
                            "title": f"{TRIVIA_MODES[chosen_mode]['label']} · {source_label}",
                            "kind": "mcq",
                            "items": res["questions"],
                            "idx": 0,
                            "correct": 0,
                            "answered": 0,
                            "feedback": None,
                            "started_at": time.time(),
                            "timer_seconds": int(num_q) * 60 if use_timer else 0,
                        }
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
                        st.error(f"Could not start Trivia Time: {exc}")

            elif chosen_mode == "presentation":
                decks = db.get_user_presentations(user["id"], limit=20)
                if not decks:
                    st.info("No saved presentations yet. Create a presentation in AI Workspace first.")
                else:
                    deck_map = {d["id"]: d["title"] for d in decks}
                    pick_deck = st.selectbox(
                        "Choose a saved presentation",
                        options=list(deck_map.keys()),
                        format_func=lambda i: deck_map[i],
                        key="tr_deck_pick",
                    )
                    if st.button("Start Presentation Trivia", type="primary", use_container_width=True, key="btn_start_trivia_pres"):
                        deck = next(d for d in decks if d["id"] == pick_deck)
                        slides = (deck.get("content") or {}).get("slides") or []
                        items = [
                            {
                                "slide_number": s.get("slide_number", i + 1),
                                "title": s.get("title", ""),
                                "question": s["quiz_question"],
                                "answer": s.get("quiz_answer") or "Review this slide's key points.",
                                "source_ref": s.get("source_ref") or deck["title"],
                            }
                            for i, s in enumerate(slides)
                            if str(s.get("quiz_question") or "").strip()
                        ]
                        if not items:
                            st.warning("This presentation does not include Knowledge Check questions yet.")
                        else:
                            st.session_state["trivia_session"] = {
                                "mode": "presentation",
                                "title": f"Presentation Trivia · {deck['title']}",
                                "kind": "flash",
                                "items": items,
                                "idx": 0,
                                "correct": 0,
                                "answered": 0,
                                "revealed": False,
                                "started_at": time.time(),
                                "timer_seconds": 0,
                            }
                            st.rerun()

            else:  # revision
                missed = _collect_revision_questions(db, user["id"], limit=10)
                if not missed:
                    st.success("No missed quiz questions found yet — great job! Try Quick Trivia or Challenge Mode.")
                else:
                    st.caption(f"Found **{len(missed)}** missed question(s) from your saved quiz history.")
                    if st.button("Start Revision Trivia", type="primary", use_container_width=True, key="btn_start_trivia_rev"):
                        st.session_state["trivia_session"] = {
                            "mode": "revision",
                            "title": "Revision Trivia",
                            "kind": "mcq",
                            "items": missed,
                            "idx": 0,
                            "correct": 0,
                            "answered": 0,
                            "feedback": None,
                            "started_at": time.time(),
                            "timer_seconds": 0,
                        }
                        st.rerun()

        # User-specific saved Trivia Time session history (from SQLite learning_activities)
        with db.connect(write=False) as _conn:
            _rows = _conn.execute(
                """
                SELECT title, status, progress_pct, progress_label, last_accessed_at
                FROM learning_activities
                WHERE user_id = ? AND activity_type = 'trivia_time'
                ORDER BY last_accessed_at DESC, id DESC
                LIMIT 5
                """,
                (user["id"],),
            ).fetchall()
        if _rows:
            with st.expander(f"Recent Trivia History ({len(_rows)})", expanded=False):
                for _r in _rows:
                    st.caption(
                        f"**{_r['title']}** · {_r['progress_label']} "
                        f"· `{_r['status']}` · {str(_r['last_accessed_at'])[:16]}"
                    )
        return

    # ------------------------------------------------------------------
    # ACTIVE TRIVIA SESSION
    # ------------------------------------------------------------------
    items: List[Dict[str, Any]] = list(session.get("items") or [])
    idx = int(session.get("idx", 0))
    total = len(items)
    if total == 0 or idx >= total:
        score = int(session.get("correct", 0))
        pct_score = (score / max(1, total)) * 100.0
        st.balloons() if pct_score >= 80 else None
        st.markdown(
            f"""
            <div style="background:{card_bg}; border:2px solid {card_border}; border-top:6px solid {tpl['primary']};
                        border-radius:18px; padding:1.6rem; text-align:center;">
                <h2 style="margin:0; color:{card_ink};">Trivia Complete!</h2>
                <p style="font-size:1.25rem; font-weight:800; color:{tpl['primary']}; margin:0.5rem 0;">
                    Score: {score} / {total} ({pct_score:.0f}%)
                </p>
                <p style="color:{tpl['muted'] if theme == 'light' else '#CBD5E1'}; margin:0;">
                    Your progress has been saved to Learning History.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if session.get("return_to_presentation"):
            if st.button("← Continue Presentation", key="tr_back_pres", use_container_width=True):
                st.session_state.pop("trivia_session", None)
                st.session_state["page"] = "workspace"
                st.rerun()
        if st.button("Play Another Round", type="primary", key="tr_play_again", use_container_width=True):
            st.session_state.pop("trivia_session", None)
            st.rerun()
        return

    item = items[idx]
    st.progress((idx + 1) / total, text=f"{session['title']} · Question {idx + 1} of {total} · Score: {session['correct']}")
    if session.get("timer_seconds"):
        elapsed = int(time.time() - session.get("started_at", time.time()))
        rem = max(0, int(session["timer_seconds"]) - elapsed)
        st.caption(f"Optional Timer Remaining: **{rem // 60}:{rem % 60:02d}**")

    if session["kind"] == "flash":
        st.markdown(
            f"""
            <div style="background:{card_bg}; border:2px solid {card_border}; border-top:5px solid {tpl['accent']};
                        border-radius:16px; padding:1.35rem 1.5rem;">
                <div style="font-size:0.72rem; font-weight:800; color:{tpl['primary']}; text-transform:uppercase;">
                    Slide {html.escape(str(item.get('slide_number', idx + 1)))} · {html.escape(str(item.get('title', '')))}
                </div>
                <h3 style="margin:0.45rem 0 0 0; color:{card_ink};">{html.escape(str(item['question']))}</h3>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.toggle("Reveal Explanation", value=bool(session.get("revealed")), key=f"tr_fl_rev_{idx}"):
            st.success(item["answer"])
        c1, c2, c3 = st.columns(3)
        with c1:
            if st.button("Got It ✓", type="primary", use_container_width=True, key=f"tr_fl_ok_{idx}"):
                session["correct"] += 1
                session["answered"] += 1
                session["idx"] += 1
                _save_trivia_progress(db, user["id"], session["title"], session["mode"], session["idx"], total, session["correct"], session["answered"])
                st.rerun()
        with c2:
            if st.button("Retry / Skip", use_container_width=True, key=f"tr_fl_skip_{idx}"):
                session["answered"] += 1
                session["idx"] += 1
                _save_trivia_progress(db, user["id"], session["title"], session["mode"], session["idx"], total, session["correct"], session["answered"])
                st.rerun()
        with c3:
            if st.button("Exit Trivia", use_container_width=True, key="tr_exit_fl"):
                st.session_state.pop("trivia_session", None)
                st.rerun()
    else:
        st.markdown(
            f"""
            <div style="background:{card_bg}; border:2px solid {card_border}; border-top:5px solid {tpl['primary']};
                        border-radius:16px; padding:1.35rem 1.5rem; margin-bottom:0.65rem;">
                <div style="font-size:0.72rem; font-weight:800; color:{tpl['primary']}; text-transform:uppercase;">
                    {html.escape(str(item.get('topic', 'General')))} · {html.escape(str(item.get('difficulty', 'medium')).title())}
                </div>
                <h3 style="margin:0.45rem 0 0 0; color:{card_ink};">{html.escape(str(item['question']))}</h3>
            </div>
            """,
            unsafe_allow_html=True,
        )
        fb = session.get("feedback")
        if fb is None:
            opts = list(item.get("options") or [])
            pick = st.radio(
                "Select your answer:",
                options=list(range(len(opts))),
                format_func=lambda i: opts[i],
                key=f"tr_ans_{idx}",
            )
            a1, a2, a3 = st.columns(3)
            with a1:
                if st.button("Submit Answer", type="primary", use_container_width=True, key=f"tr_sub_{idx}"):
                    is_ok = int(pick) == int(item.get("correct_index", 0))
                    if is_ok:
                        session["correct"] += 1
                    session["answered"] += 1
                    session["feedback"] = {
                        "ok": is_ok,
                        "correct_text": opts[int(item.get("correct_index", 0))],
                        "explanation": str(item.get("explanation") or ""),
                    }
                    _save_trivia_progress(db, user["id"], session["title"], session["mode"], idx, total, session["correct"], session["answered"])
                    st.rerun()
            with a2:
                if st.button("Skip", use_container_width=True, key=f"tr_skip_{idx}"):
                    session["answered"] += 1
                    session["idx"] += 1
                    _save_trivia_progress(db, user["id"], session["title"], session["mode"], session["idx"], total, session["correct"], session["answered"])
                    st.rerun()
            with a3:
                if st.button("Exit Trivia", use_container_width=True, key="tr_exit"):
                    st.session_state.pop("trivia_session", None)
                    st.rerun()
        else:
            if fb["ok"]:
                st.success(f"Correct! {fb['explanation']}")
            else:
                st.error(f"Not quite. Correct answer: **{fb['correct_text']}**. {fb['explanation']}")
            if st.button("Next Question →", type="primary", use_container_width=True, key=f"tr_next_{idx}"):
                session["idx"] += 1
                session["feedback"] = None
                st.rerun()

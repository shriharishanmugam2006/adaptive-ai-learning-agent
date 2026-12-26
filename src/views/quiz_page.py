"""Interactive one-question-at-a-time quiz taker with live countdown timer."""

from __future__ import annotations

import html
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

import streamlit as st

from src.config import SOURCE_SAMPLE
from src.database import Database
from src.styles import (
    difficulty_badge_html,
    format_duration,
    render_hero,
    render_preview_banner,
    source_badge_html,
)

OPTION_LABELS = ("A", "B", "C", "D")


def _finalize_and_submit(
    db: Database, user_id: int, state: dict, auto_submitted: bool = False
) -> tuple[bool, str]:
    """Persist attempt idempotently to SQLite and transition to Results page.

    Returns ``(ok, error_message)``. On failure, preserves ``active_quiz`` and
    answers in session state so the student can retry safely without data loss.
    """
    if state.get("submitting"):
        return False, ""
    state["submitting"] = True

    elapsed = int(round(time.time() - state["start_ts"]))
    duration_limit = int(state["duration_seconds"])
    if auto_submitted:
        elapsed = min(elapsed, duration_limit)

    token = state.get("submission_token")
    try:
        attempt_id = db.save_attempt(
            user_id=user_id,
            quiz_id=state["quiz_id"],
            answers=state["answers"],
            time_taken_seconds=elapsed,
            started_at=state["started_at_iso"],
            auto_submitted=auto_submitted,
            submission_token=token,
        )
    except Exception as exc:
        state["submitting"] = False
        return (
            False,
            f"Could not save your quiz submission right now ({exc}). "
            "Your answers are still safely preserved on this page — please click Submit again.",
        )

    st.session_state["last_attempt_id"] = attempt_id
    try:
        db.upsert_learning_activity(
            user_id=user_id,
            activity_type="quiz",
            resource_key=f"quiz:{state['quiz_id']}",
            title=state["title"],
            status="completed",
            progress_pct=100.0,
            progress_label=f"Completed ({len(state['answers'])}/{len(state['answers'])})",
            state=None,
            allow_reopen=True,
        )
    except Exception:
        pass
    st.session_state["flash_info"] = (
        "Time expired — your quiz was automatically submitted and saved."
        if auto_submitted
        else "Quiz submitted and saved successfully!"
    )
    st.session_state.pop("active_quiz", None)
    st.session_state.pop("confirm_submit_quiz", None)
    st.session_state["page"] = "results"
    return True, ""


def _persist_quiz_progress(db: Database, user_id: int, state: dict, total: int) -> None:
    """Persist unfinished quiz state to SQLite for Continue Learning & restart recovery."""
    answered = sum(1 for v in state.get("answers", {}).values() if v is not None)
    pct = round((answered / max(1, total)) * 100.0, 1)
    try:
        db.upsert_learning_activity(
            user_id=user_id,
            activity_type="quiz",
            resource_key=f"quiz:{state['quiz_id']}",
            title=state["title"],
            status="in_progress",
            progress_pct=pct,
            progress_label=f"{answered} of {total} questions answered",
            state={
                "nonce": state["nonce"],
                "submission_token": state["submission_token"],
                "quiz_id": state["quiz_id"],
                "title": state["title"],
                "difficulty": state["difficulty"],
                "source": state["source"],
                "duration_seconds": state["duration_seconds"],
                "start_ts": state["start_ts"],
                "started_at_iso": state["started_at_iso"],
                "current_idx": state["current_idx"],
                "answers": {str(k): v for k, v in state["answers"].items()},
            },
            allow_reopen=True,
        )
    except Exception:
        pass


def _init_quiz_session(quiz: dict) -> dict:
    """Create a fresh in-progress quiz attempt state with idempotency token."""
    return {
        "nonce": uuid.uuid4().hex[:8],
        "submission_token": uuid.uuid4().hex,
        "submitting": False,
        "quiz_id": quiz["id"],
        "title": quiz["title"],
        "difficulty": quiz["difficulty"],
        "source": quiz["source"],
        "duration_seconds": int(quiz["time_limit_minutes"]) * 60,
        "start_ts": time.time(),
        "started_at_iso": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "current_idx": 0,
        "answers": {q["id"]: None for q in quiz["questions"]},
    }


def render_quiz_page(db: Database, user: dict) -> None:
    """Render quiz selector (if none active) or the live timed quiz experience."""
    quizzes = db.get_user_quizzes(user["id"])

    if not quizzes:
        render_hero("Take Quiz", "Select a saved quiz to begin a timed assessment.")
        st.info("You don't have any saved quizzes yet. Generate one first!")
        if st.button("Go to AI Quiz Generator", type="primary"):
            st.session_state["page"] = "generate"
            st.rerun()
        return

    active = st.session_state.get("active_quiz")
    selected_quiz_id = st.session_state.get("selected_quiz_id")

    # If user navigated here specifically to launch a different quiz, show confirmation or start
    if active and selected_quiz_id and active["quiz_id"] != selected_quiz_id:
        active = None
        st.session_state.pop("active_quiz", None)

    if not active:
        render_hero("Take Quiz", "Choose any saved quiz below and start when you are ready.")
        quiz_map = {
            q["id"]: f"{q['title']} ({q['question_count']} Qs · {q['difficulty'].title()} · {q['time_limit_minutes']} min)"
            for q in quizzes
        }
        default_id = selected_quiz_id if selected_quiz_id in quiz_map else quizzes[0]["id"]
        chosen_id = st.selectbox(
            "Select a quiz",
            options=list(quiz_map.keys()),
            index=list(quiz_map.keys()).index(default_id),
            format_func=lambda i: quiz_map[i],
            key="quiz_picker_select",
        )
        chosen = db.get_quiz_with_questions(user["id"], chosen_id)
        if not chosen:
            st.error("Unable to load the selected quiz.")
            return

        if chosen["source"] == SOURCE_SAMPLE:
            render_preview_banner(
                "This quiz uses built-in Sample Preview questions for demonstration (not AI-generated)."
            )

        st.markdown(
            f"""
            <div class="q-card">
                <div>
                    {difficulty_badge_html(chosen['difficulty'])}
                    {source_badge_html(chosen['source'])}
                </div>
                <h3>{html.escape(chosen['title'])}</h3>
                <p style="color:var(--body); margin:0.5rem 0 0 0; font-size:0.93rem;">
                    <strong>{len(chosen['questions'])}</strong> multiple-choice questions &nbsp;·&nbsp;
                    <strong>{chosen['time_limit_minutes']} minute(s)</strong> time limit &nbsp;·&nbsp;
                    Auto-submits when the timer reaches 00:00.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        col_s, col_b = st.columns([1.3, 1.0])
        with col_s:
            if st.button("Start Quiz Now", type="primary", use_container_width=True, key="btn_start_quiz"):
                st.session_state["selected_quiz_id"] = chosen["id"]
                new_state = _init_quiz_session(chosen)
                st.session_state["active_quiz"] = new_state
                _persist_quiz_progress(db, user["id"], new_state, len(chosen["questions"]))
                st.session_state.pop("confirm_submit_quiz", None)
                st.rerun()
        with col_b:
            if st.button("Back to Dashboard", use_container_width=True, key="btn_quiz_back_dash"):
                st.session_state["page"] = "dashboard"
                st.rerun()
        return

    # Active quiz in progress
    quiz = db.get_quiz_with_questions(user["id"], active["quiz_id"])
    if not quiz or not quiz["questions"]:
        st.session_state.pop("active_quiz", None)
        st.error("This quiz is no longer available.")
        return

    questions = quiz["questions"]
    total = len(questions)
    current_idx = max(0, min(active["current_idx"], total - 1))
    active["current_idx"] = current_idx
    current_q = questions[current_idx]
    answered_count = sum(1 for v in active["answers"].values() if v is not None)

    # Top header with live timer fragment
    top_left, top_timer = st.columns([3.0, 1.1])
    with top_left:
        st.markdown(
            f"""
            <div style="margin-bottom:0.35rem;">
                {difficulty_badge_html(quiz['difficulty'])}
                {source_badge_html(quiz['source'])}
                <span class="badge badge-topic">{html.escape(current_q['topic'])}</span>
            </div>
            <h2 style="margin:0; color:var(--heading); font-size:1.4rem;">{html.escape(quiz['title'])}</h2>
            """,
            unsafe_allow_html=True,
        )

    with top_timer:
        @st.fragment(run_every=1)
        def _live_timer() -> None:
            state = st.session_state.get("active_quiz")
            if not state:
                return
            remaining = max(0, int(round(state["duration_seconds"] - (time.time() - state["start_ts"]))))
            urgent_cls = "urgent" if remaining <= 30 else ""
            st.markdown(
                f"""
                <div class="timer-box {urgent_cls}">
                    <div class="timer-label">Time Remaining</div>
                    <div class="timer-value">{format_duration(remaining)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if remaining <= 0 and not state.get("submitting"):
                ok, err = _finalize_and_submit(db, user["id"], state, auto_submitted=True)
                if ok:
                    st.rerun(scope="app")
                elif err:
                    st.error(err)

        _live_timer()

    # Progress indicator
    progress_val = (current_idx + 1) / total
    st.progress(progress_val)
    p1, p2 = st.columns(2)
    with p1:
        st.caption(f"**Question {current_idx + 1} of {total}**")
    with p2:
        st.markdown(
            f"<div style='text-align:right; font-size:0.84rem; color:var(--body);'>"
            f"Answered: <strong>{answered_count}/{total}</strong></div>",
            unsafe_allow_html=True,
        )

    # Question card
    st.markdown(
        f"""
        <div class="q-card">
            <div style="font-size:0.76rem; font-weight:700; color:var(--accent-text); text-transform:uppercase; letter-spacing:0.06em;">
                Question {current_idx + 1}
            </div>
            <h3>{html.escape(current_q['question'])}</h3>
        </div>
        """,
        unsafe_allow_html=True,
    )

    qid = current_q["id"]
    radio_key = f"q_radio_{active['nonce']}_{qid}"
    stored_val: Optional[int] = active["answers"].get(qid)
    options = current_q["options"]

    def _sync_answer() -> None:
        val = st.session_state.get(radio_key)
        if "active_quiz" in st.session_state:
            st.session_state["active_quiz"]["answers"][qid] = val
            _persist_quiz_progress(db, user["id"], st.session_state["active_quiz"], total)

    st.radio(
        "Select your answer:",
        options=list(range(len(options))),
        index=stored_val if stored_val in range(len(options)) else None,
        format_func=lambda i: f"{OPTION_LABELS[i]}.  {options[i]}",
        key=radio_key,
        on_change=_sync_answer,
        label_visibility="collapsed",
    )

    # Keep dict synchronized even on first interaction
    active["answers"][qid] = st.session_state.get(radio_key, stored_val)

    st.markdown("<div style='height:0.55rem;'></div>", unsafe_allow_html=True)

    # Navigation controls
    nav_prev, nav_clear, nav_next, nav_submit = st.columns([1.05, 1.15, 0.95, 1.15])
    with nav_prev:
        if st.button("← Previous", disabled=(current_idx == 0), use_container_width=True, key="btn_q_prev"):
            active["current_idx"] = current_idx - 1
            st.session_state.pop("confirm_submit_quiz", None)
            st.rerun()
    with nav_clear:
        if st.button(
            "Clear Choice",
            disabled=(active["answers"].get(qid) is None),
            use_container_width=True,
            key="btn_q_clear",
        ):
            active["answers"][qid] = None
            st.session_state.pop(radio_key, None)
            st.rerun()
    with nav_next:
        if st.button(
            "Next →",
            disabled=(current_idx >= total - 1),
            type="primary" if current_idx < total - 1 else "secondary",
            use_container_width=True,
            key="btn_q_next",
        ):
            active["current_idx"] = current_idx + 1
            st.session_state.pop("confirm_submit_quiz", None)
            st.rerun()
    with nav_submit:
        if st.button(
            "Submit Quiz",
            type="primary" if current_idx == total - 1 else "secondary",
            use_container_width=True,
            key="btn_q_submit",
        ):
            unanswered = total - sum(1 for v in active["answers"].values() if v is not None)
            if unanswered > 0:
                st.session_state["confirm_submit_quiz"] = True
            else:
                ok, err = _finalize_and_submit(db, user["id"], active, auto_submitted=False)
                if ok:
                    st.rerun()
                elif err:
                    st.error(err)

    # Confirmation prompt if unanswered questions remain
    if st.session_state.get("confirm_submit_quiz"):
        unanswered = total - sum(1 for v in active["answers"].values() if v is not None)
        st.warning(
            f"You still have **{unanswered}** unanswered question(s). Do you want to submit anyway?"
        )
        cc1, cc2 = st.columns(2)
        with cc1:
            if st.button("Confirm & Submit Quiz", type="primary", use_container_width=True, key="btn_confirm_submit"):
                ok, err = _finalize_and_submit(db, user["id"], active, auto_submitted=False)
                if ok:
                    st.rerun()
                elif err:
                    st.error(err)
        with cc2:
            if st.button("Continue Answering", use_container_width=True, key="btn_cancel_submit"):
                st.session_state.pop("confirm_submit_quiz", None)
                st.rerun()

    # Question navigator strip
    st.markdown("<div style='height:0.9rem;'></div>", unsafe_allow_html=True)
    st.caption("Jump to Question:")
    cols_per_row = min(total, 10)
    jump_cols = st.columns(cols_per_row)
    for idx, q in enumerate(questions):
        col = jump_cols[idx % cols_per_row]
        is_current = idx == current_idx
        is_answered = active["answers"].get(q["id"]) is not None
        marker = "✓" if is_answered else ""
        label = f"{idx + 1} {marker}".strip()
        with col:
            if st.button(
                label,
                key=f"jump_q_{idx}",
                type="primary" if is_current else "secondary",
                use_container_width=True,
            ):
                active["current_idx"] = idx
                st.session_state.pop("confirm_submit_quiz", None)
                st.rerun()

    with st.expander("Quit Attempt"):
        st.caption("Leaving now will discard this unfinished attempt without saving.")
        if st.button("Discard & Return to Dashboard", key="btn_abort_quiz"):
            st.session_state.pop("active_quiz", None)
            st.session_state.pop("confirm_submit_quiz", None)
            st.session_state["page"] = "dashboard"
            st.rerun()

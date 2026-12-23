"""AI Quiz Generation page supporting Google Gemini AI, free Local AI (Ollama), and Sample Preview."""

from __future__ import annotations

import streamlit as st

from src.api_manager import (
    ConcurrencyLimitError,
    DuplicateRequestError,
    QuotaExceededError,
    QuizGenerationError,
    RateLimitExceededError,
    TransientAPIError,
    get_api_status_snapshot,
)
from src.config import (
    DEFAULT_QUESTIONS,
    DIFFICULTY_LEVELS,
    MAX_QUESTIONS,
    MIN_QUESTIONS,
    SOURCE_SAMPLE,
)
from src.database import Database
from src.local_ai import LocalAIUnavailableError, local_concurrency
from src.provider_manager import (
    PROVIDER_AUTO,
    PROVIDER_GEMINI,
    PROVIDER_LOCAL,
    PROVIDER_OPENROUTER,
    generate_quiz,
    get_effective_provider_mode,
    get_providers_summary,
    get_recent_ai_logs,
)
from src.job_queue import quiz_job_queue
from src.sample_data import get_sample_preview_questions
from src.styles import render_hero, render_preview_banner


def _render_active_job_banner(db: Database, user: dict, local_ready: bool) -> None:
    """Live non-blocking status card for the student's background generation job."""
    latest = quiz_job_queue.get_user_latest_job(user["id"])
    if not latest:
        return

    status = latest["status"]
    if status in ("queued", "running"):
        @st.fragment(run_every=2)
        def _poll_job() -> None:
            snap = quiz_job_queue.get_job(latest["job_id"], user["id"])
            if not snap:
                return
            if snap["status"] == "queued":
                st.info(
                    f"Queued: **{snap['title']}** — Position **#{snap['queue_position']}** of {snap['total_queued']} "
                    f"in fair queue ({snap['elapsed_seconds']:.0f}s elapsed). "
                    "You can freely use Dashboard, Take Quiz, or History while waiting!"
                )
            elif snap["status"] == "running":
                st.info(
                    f"Generating: **{snap['title']}** ({snap['num_questions']} {snap['difficulty']} Qs) "
                    f"via `{snap['provider']}` ({snap['elapsed_seconds']:.0f}s elapsed). "
                    "Feel free to browse other pages — it will be saved automatically to SQLite."
                )
            else:
                st.rerun(scope="app")

        _poll_job()
        return

    if status == "completed" and latest.get("quiz_id"):
        provider_tag = {
            "openrouter_ai": "OpenRouter AI",
            "gemini_ai": "Gemini AI",
            "local_ai": "Local AI",
        }.get(str(latest.get("source") or ""), "AI")
        if latest.get("cached"):
            detail = f"reused from shared cache (**0 API calls consumed**)"
        elif latest.get("partial_reused", 0) > 0:
            detail = f"reused {latest['partial_reused']} cached MCQ(s) and generated only the missing ones"
        else:
            detail = f"generated fresh via `{latest['model_name']}`"
        st.success(f"Ready! **{latest['title']}** ({provider_tag}) — {detail}.")
        if latest.get("fallback_used"):
            st.info(
                f"Gemini hit a limit/error, so your job transparently switched to free **Local AI** (`{latest['model_name']}`)."
            )
        c_go, c_dis = st.columns([2.2, 1.0])
        with c_go:
            if st.button(
                f"Start '{latest['title']}' Now →",
                type="primary",
                use_container_width=True,
                key=f"job_start_{latest['job_id']}",
            ):
                st.session_state["selected_quiz_id"] = latest["quiz_id"]
                st.session_state["last_gen_trace"] = latest["trace"]
                st.session_state["last_gen_quiz_title"] = latest["title"]
                quiz_job_queue.dismiss_user_job(user["id"])
                st.session_state["page"] = "quiz"
                st.rerun()
        with c_dis:
            if st.button("Dismiss", use_container_width=True, key=f"job_dismiss_{latest['job_id']}"):
                st.session_state["last_gen_trace"] = latest["trace"]
                quiz_job_queue.dismiss_user_job(user["id"])
                st.rerun()
        return

    if status == "failed":
        st.error(f"Quiz generation failed for **{latest['title']}**: {latest['error_message']}")
        f1, f2 = st.columns(2)
        with f1:
            if local_ready and latest["provider"] != PROVIDER_LOCAL:
                if st.button(
                    "Switch to Free Local AI (Ollama) →",
                    key=f"job_switch_local_{latest['job_id']}",
                    use_container_width=True,
                ):
                    st.session_state["switch_ai_provider_to"] = PROVIDER_LOCAL
                    quiz_job_queue.dismiss_user_job(user["id"])
                    st.rerun()
        with f2:
            if st.button("Clear Error & Retry", key=f"job_clear_err_{latest['job_id']}", use_container_width=True):
                quiz_job_queue.dismiss_user_job(user["id"])
                st.rerun()


def render_generate_page(db: Database, user: dict) -> None:
    """Configure and generate quizzes via Gemini AI, free Local AI (Ollama), or Sample Preview."""
    render_hero(
        "AI Quiz Generator",
        "Centralized AI Provider Manager: Google Gemini (primary) with automatic OpenRouter fallback through LangGraph.",
    )

    summary = get_providers_summary(timeout=1.0)
    or_ready = summary["openrouter"]["available"]
    or_model = summary["openrouter"]["model"]
    gemini_ready = summary["gemini"]["available"]
    gemini_model = summary["gemini"]["model"]
    local_info = summary["local"]
    local_ready = local_info["available"]

    if gemini_ready and or_ready:
        st.success(
            f"**Gemini AI** (`{gemini_model}`) is active as **primary**, with automatic fallback to "
            f"**OpenRouter** (`{or_model}`) on rate limit, quota, or temporary errors."
        )
    elif gemini_ready:
        st.success(
            f"**Gemini AI** is active as primary (model: `{gemini_model}`). "
            "Configure `OPENROUTER_API_KEY` in `.env` to enable automatic OpenRouter fallback."
        )
    elif or_ready:
        st.info(
            f"**OpenRouter** (`{or_model}`) is currently serving requests because `GEMINI_API_KEY` is not configured in `.env`. "
            "Add `GEMINI_API_KEY` to activate Gemini as primary with OpenRouter as automatic fallback."
        )
    elif local_ready:
        st.success(
            f"Free **Local AI (Ollama)** is connected (model: `{local_info['selected_model']}`) — no API key needed."
        )
    else:
        render_preview_banner(
            "No live AI provider is currently available. Add `GEMINI_API_KEY` (primary) and/or `OPENROUTER_API_KEY` (fallback) to `.env`, "
            "or start Ollama locally (`ollama pull qwen2.5:3b`). "
            "You can still explore the complete quiz workflow using the explicitly labeled Sample Preview button below."
        )

    docs = db.get_user_documents(user["id"], include_text=False)

    # Show active/completed/failed background generation job right at the top
    _render_active_job_banner(db, user, local_ready)

    col_cfg, col_info = st.columns([1.65, 1.0], gap="medium")

    with col_cfg:
        st.markdown("#### Quiz Configuration")

        selected_doc = None
        if docs:
            doc_map = {
                d["id"]: f"{d['filename']} ({d['word_count']:,} words)" for d in docs
            }
            default_id = st.session_state.get("selected_doc_id")
            if default_id not in doc_map:
                default_id = docs[0]["id"]
            chosen_doc_id = st.selectbox(
                "Source Study Document",
                options=list(doc_map.keys()),
                index=list(doc_map.keys()).index(default_id),
                format_func=lambda i: doc_map[i],
                key="gen_doc_select",
            )
            selected_doc = next(d for d in docs if d["id"] == chosen_doc_id)
            st.session_state["selected_doc_id"] = chosen_doc_id
        else:
            st.warning(
                "You haven't uploaded a document yet. Upload a PDF or TXT file to generate a real AI quiz from your notes."
            )
            if st.button("Go to Document Upload", key="gen_go_upload"):
                st.session_state["page"] = "upload"
                st.rerun()

        # Provider selector (Gemini primary -> OpenRouter automatic fallback)
        preferred_provider = st.session_state.pop("switch_ai_provider_to", None)
        if preferred_provider in (PROVIDER_AUTO, PROVIDER_GEMINI, PROVIDER_OPENROUTER, PROVIDER_LOCAL):
            st.session_state["gen_provider"] = preferred_provider
            st.session_state["ai_provider_mode"] = preferred_provider
        elif "gen_provider" not in st.session_state:
            st.session_state["gen_provider"] = get_effective_provider_mode(
                st.session_state.get("ai_provider_mode")
            )

        provider_labels = {
            PROVIDER_AUTO: "Auto (Gemini Primary → OpenRouter Fallback)",
            PROVIDER_GEMINI: "Google Gemini AI (Primary)",
            PROVIDER_OPENROUTER: "OpenRouter AI (Fallback)",
            PROVIDER_LOCAL: "Local AI — Ollama (Free, Offline)",
        }
        provider_choice = st.selectbox(
            "AI Provider Mode",
            options=[PROVIDER_AUTO, PROVIDER_GEMINI, PROVIDER_OPENROUTER, PROVIDER_LOCAL],
            format_func=lambda p: provider_labels[p],
            key="gen_provider",
        )
        st.session_state["ai_provider_mode"] = provider_choice

        selected_local_model = None
        allow_fallback = True
        if provider_choice == PROVIDER_LOCAL or (provider_choice == PROVIDER_AUTO and local_ready):
            if local_ready:
                selected_local_model = st.selectbox(
                    "Local AI Model (Ollama)",
                    options=local_info["models"],
                    index=(
                        local_info["models"].index(local_info["selected_model"])
                        if local_info["selected_model"] in local_info["models"]
                        else 0
                    ),
                    key="gen_local_model",
                )
            elif provider_choice == PROVIDER_LOCAL:
                st.info(local_info["reason"])

        if provider_choice == PROVIDER_AUTO and gemini_ready:
            allow_fallback = st.checkbox(
                "Automatically switch to free Local AI if Gemini hits quota/rate limits",
                value=True,
                key="gen_allow_fallback",
                disabled=not local_ready,
                help=(
                    "Falls back transparently to your running Ollama model if Gemini returns quota or temporary errors."
                    if local_ready
                    else "Start Ollama locally to enable automatic free fallback."
                ),
            )

        default_title = (
            f"{selected_doc['filename'].rsplit('.', 1)[0].replace('_', ' ').title()} Quiz"
            if selected_doc
            else "Sample Demo Quiz"
        )
        quiz_title = st.text_input(
            "Quiz Title",
            value=default_title,
            max_chars=100,
            key="gen_quiz_title",
        )

        c1, c2, c3 = st.columns(3)
        with c1:
            difficulty = st.selectbox(
                "Difficulty Level",
                options=list(DIFFICULTY_LEVELS),
                index=1,
                format_func=lambda x: x.title(),
                key="gen_difficulty",
            )
        with c2:
            num_questions = st.slider(
                "Questions",
                min_value=MIN_QUESTIONS,
                max_value=MAX_QUESTIONS,
                value=DEFAULT_QUESTIONS,
                key="gen_num_q",
            )
        with c3:
            time_limit_minutes = st.number_input(
                "Time Limit (min)",
                min_value=1,
                max_value=60,
                value=max(2, num_questions),
                step=1,
                key="gen_time_limit",
            )

        topic_focus = st.text_input(
            "Topic Focus (optional)",
            placeholder="e.g., Overfitting, Evaluation Metrics, SQLite Constraints",
            key="gen_topic_focus",
        )

        bypass_cache = st.checkbox(
            "Force fresh AI generation (bypass recent quiz cache)",
            value=False,
            key="gen_bypass_cache",
            help="Reusing identical recent requests from cache saves API quota and speeds up response time.",
        )

        provider_can_run = (
            (provider_choice == PROVIDER_OPENROUTER and or_ready)
            or (provider_choice == PROVIDER_GEMINI and gemini_ready)
            or (provider_choice == PROVIDER_LOCAL and local_ready)
            or (provider_choice == PROVIDER_AUTO and (or_ready or gemini_ready or local_ready))
        )

        st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)

        btn_col1, btn_col2 = st.columns(2)
        with btn_col1:
            run_label = (
                "Generate with Local AI"
                if provider_choice == PROVIDER_LOCAL or (provider_choice == PROVIDER_AUTO and not gemini_ready and local_ready)
                else "Generate with AI"
            )
            run_ai = st.button(
                run_label,
                type="primary",
                disabled=not (provider_can_run and selected_doc is not None),
                use_container_width=True,
                key="btn_generate_ai",
                help=(
                    "Runs the LangGraph pipeline using your selected AI provider."
                    if provider_can_run and selected_doc
                    else "Requires an uploaded document and either GEMINI_API_KEY or a running local Ollama server."
                ),
            )
        with btn_col2:
            run_sample = st.button(
                "Load Sample Preview Quiz",
                use_container_width=True,
                key="btn_load_sample_quiz",
                help="Creates a clearly labeled demo quiz from built-in curated questions (NOT AI-generated).",
            )

        if run_ai and selected_doc:
            clean_title = quiz_title.strip() or default_title
            full_doc = db.get_document(user["id"], selected_doc["id"])
            if not full_doc:
                st.error("The selected document could not be loaded. Please refresh and try again.")
            else:
                try:
                    queued = quiz_job_queue.enqueue(
                        db=db,
                        user_id=user["id"],
                        document_id=full_doc["id"],
                        document_text=full_doc["extracted_text"],
                        title=clean_title,
                        difficulty=difficulty,
                        num_questions=int(num_questions),
                        topic_focus=topic_focus,
                        time_limit_minutes=int(time_limit_minutes),
                        provider=provider_choice,
                        local_model_name=selected_local_model,
                        bypass_cache=bypass_cache,
                        allow_local_fallback=allow_fallback,
                    )
                    st.session_state["last_gen_quiz_title"] = clean_title
                    st.toast(
                        f"Queued '{clean_title}' (position #{queued['queue_position']}). You can keep using the app!"
                    )
                    st.rerun()
                except DuplicateRequestError as exc:
                    st.info(str(exc))
                except Exception as exc:
                    st.error(f"Could not queue AI quiz generation: {exc}")

        if st.session_state.get("offer_switch_to_local") and provider_choice != PROVIDER_LOCAL:
            if local_ready:
                if st.button(
                    "Switch to Free Local AI (Ollama) →",
                    key="btn_switch_to_local",
                    use_container_width=True,
                ):
                    st.session_state["switch_ai_provider_to"] = PROVIDER_LOCAL
                    st.session_state.pop("offer_switch_to_local", None)
                    st.rerun()
            else:
                st.caption(
                    f"Tip: To generate quizzes for free without API quotas on your laptop, install Ollama and run `ollama pull {local_info['selected_model']}`."
                )

        if run_sample:
            sample_title = quiz_title.strip() or f"Sample Preview ({difficulty.title()})"
            if "[Sample Preview]" not in sample_title:
                sample_title = f"{sample_title} [Sample Preview]"
            sample_qs = get_sample_preview_questions(difficulty=difficulty, count=int(num_questions))
            quiz_id = db.create_quiz(
                user_id=user["id"],
                document_id=selected_doc["id"] if selected_doc else None,
                title=sample_title,
                topic_focus=topic_focus or "Built-in Sample Preview",
                difficulty=difficulty,
                time_limit_minutes=int(time_limit_minutes),
                source=SOURCE_SAMPLE,
                questions=sample_qs,
                model_name=None,
            )
            st.session_state["selected_quiz_id"] = quiz_id
            st.session_state["last_gen_trace"] = [
                "sample_preview: loaded curated built-in demo questions (no AI provider called)"
            ]
            st.session_state["last_gen_quiz_title"] = sample_title
            st.warning(
                f"Created **{sample_title}** with {len(sample_qs)} built-in **Sample Preview** questions (not AI-generated)."
            )

        # If a quiz was just created, offer an immediate Launch button
        if st.session_state.get("selected_quiz_id") and st.session_state.get("last_gen_quiz_title"):
            st.markdown("<div style='height:0.35rem;'></div>", unsafe_allow_html=True)
            if st.button(
                f"Start '{st.session_state['last_gen_quiz_title']}' Now →",
                type="primary",
                use_container_width=True,
                key="btn_start_created_quiz",
            ):
                st.session_state["page"] = "quiz"
                st.rerun()

        snap = get_api_status_snapshot(user["id"])
        usage = snap["usage"]
        conc = snap["concurrency"]
        tel = snap["telemetry"]
        loc_conc = local_concurrency.status()
        q_stats = quiz_job_queue.queue_stats()
        pool_stats = db.get_question_cache_stats()
        st.caption(
            f"Gemini guard — You: **{usage['user_minute_used']}/{usage['user_minute_limit']}** req/min, "
            f"**{usage['user_day_used']}/{usage['user_day_limit']}** req/24h · "
            f"Queue: **{q_stats['queued']} waiting, {q_stats['running']} running** · "
            f"Pool: **{pool_stats['total_cached_questions']} Qs** ({pool_stats['total_reuses']} reuses)"
        )
        with st.expander("API Quota, Cache Savings & Queue Monitor"):
            sc1, sc2, sc3, sc4 = st.columns(4)
            sc1.metric("Calls Saved", str(tel["estimated_api_calls_saved"]))
            sc2.metric("Tokens Saved", f"~{tel['estimated_tokens_saved']:,}")
            sc3.metric("Shared Pool Qs", str(pool_stats["total_cached_questions"]))
            sc4.metric("Pool Reuses", str(pool_stats["total_reuses"]))
            sc5, sc6, sc7, sc8 = st.columns(4)
            sc5.metric("Gemini OK", str(tel["succeeded"]))
            sc6.metric("Cache Hits", str(tel["cache_hits"] + tel["persistent_cache_hits"]))
            sc7.metric("Queue Depth", str(q_stats["queued"]))
            sc8.metric(
                "Errors/Limits",
                str(tel["rate_limited"] + tel["quota_errors"] + tel["transient_errors"] + tel["concurrency_timeouts"]),
            )
            st.caption(
                f"Gemini/OpenRouter peak concurrency: {tel['peak_in_flight']}/{conc['max_concurrent']} · "
                f"Local AI peak concurrency: {loc_conc['peak_in_flight']}/{loc_conc['max_concurrent']} · "
                f"Documents cached: {pool_stats['unique_documents']} · "
                "Evaluation uses 0 AI API calls (100% local Python + SQLite)."
            )
            recent_logs = get_recent_ai_logs(limit=10)
            if recent_logs:
                st.markdown("**Recent AI Request Logs (no secrets logged)**")
                for entry in recent_logs:
                    fb = " [FALLBACK]" if entry["fallback_used"] else ""
                    st.caption(
                        f"`{entry['timestamp']}` · **{entry['feature']}** · `{entry['provider']}` "
                        f"(`{entry['model']}`) · {entry['status']}{fb} · {entry['latency_ms']}ms"
                    )

    with col_info:
        st.markdown(
            """
            <div class="info-card">
                <h4 style="margin:0 0 0.5rem 0; color:var(--heading);">LangGraph Workflow</h4>
                <ol style="margin:0; padding-left:1.2rem; color:var(--body); font-size:0.86rem; line-height:1.65;">
                    <li><strong>prepare_document</strong> — selects &amp; trims key excerpts.</li>
                    <li><strong>generate_questions</strong> — calls Gemini AI <em>or</em> free Local AI (Ollama) with structured JSON.</li>
                    <li><strong>validate_questions</strong> — checks 4 unique options, valid index, and deduplicates stems.</li>
                    <li><strong>Conditional Retry</strong> — re-prompts with error feedback if questions fail checks.</li>
                    <li><strong>finalize_quiz</strong> — shuffles options and persists to SQLite.</li>
                </ol>
            </div>
            """,
            unsafe_allow_html=True,
        )

        trace = st.session_state.get("last_gen_trace")
        if trace:
            with st.expander("Last Pipeline Execution Trace", expanded=True):
                for step in trace:
                    st.code(step, language=None)
        else:
            st.markdown(
                """
                <div class="info-card">
                    <h4 style="margin:0 0 0.35rem 0; color:var(--heading);">Free Local AI Setup (Optional)</h4>
                    <p style="font-size:0.84rem; color:var(--body); margin:0; line-height:1.55;">
                        On your laptop (16 GB RAM / RTX 3060), run Ollama locally for zero-cost quiz generation:<br/>
                        <code>ollama pull qwen2.5:3b</code><br/>
                        <span style="font-size:0.79rem; color:var(--muted);">
                        Note: Streamlit Community Cloud free tier (~1 GB RAM, no GPU) cannot host Ollama inside the app container.
                        </span>
                    </p>
                </div>
                """,
                unsafe_allow_html=True,
            )

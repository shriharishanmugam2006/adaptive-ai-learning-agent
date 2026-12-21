"""AI Quiz Generation page powered by Gemini + LangChain + LangGraph."""

from __future__ import annotations

import streamlit as st

from src.ai_generator import QuizGenerationError, generate_quiz_with_gemini
from src.config import (
    DEFAULT_QUESTIONS,
    DIFFICULTY_LEVELS,
    MAX_QUESTIONS,
    MIN_QUESTIONS,
    SOURCE_GEMINI,
    SOURCE_SAMPLE,
    get_gemini_model,
    is_gemini_configured,
)
from src.database import Database
from src.sample_data import get_sample_preview_questions
from src.styles import render_hero, render_preview_banner


def render_generate_page(db: Database, user: dict) -> None:
    """Configure and generate quizzes via real Gemini AI (LangGraph) or labeled Sample Preview."""
    render_hero(
        "AI Quiz Generator",
        "Create validated multiple-choice quizzes using Gemini AI, LangChain, and a stateful LangGraph pipeline.",
    )

    api_ready = is_gemini_configured()
    active_model = get_gemini_model()

    if api_ready:
        st.success(
            f"Gemini AI is connected (model: **{active_model}**). Quizzes generated below use real AI calls via LangGraph."
        )
    else:
        render_preview_banner(
            "No real GEMINI_API_KEY was detected in `.env`. Live AI generation is disabled until you configure a real API key. "
            "You can still explore the complete quiz workflow using the explicitly labeled Sample Preview button below."
        )

    docs = db.get_user_documents(user["id"])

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

        st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)

        btn_col1, btn_col2 = st.columns(2)
        with btn_col1:
            run_ai = st.button(
                "Generate with Gemini AI",
                type="primary",
                disabled=not (api_ready and selected_doc is not None),
                use_container_width=True,
                key="btn_generate_ai",
                help=(
                    "Runs the LangGraph + Gemini pipeline on your selected document."
                    if api_ready and selected_doc
                    else "Requires both a configured GEMINI_API_KEY and an uploaded document."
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
            try:
                with st.spinner("Running LangGraph pipeline with Gemini AI…"):
                    result = generate_quiz_with_gemini(
                        document_text=selected_doc["extracted_text"],
                        difficulty=difficulty,
                        num_questions=int(num_questions),
                        topic_focus=topic_focus,
                    )
                quiz_id = db.create_quiz(
                    user_id=user["id"],
                    document_id=selected_doc["id"],
                    title=clean_title,
                    topic_focus=topic_focus,
                    difficulty=difficulty,
                    time_limit_minutes=int(time_limit_minutes),
                    source=SOURCE_GEMINI,
                    questions=result["questions"],
                    model_name=result["model_name"],
                )
                st.session_state["selected_quiz_id"] = quiz_id
                st.session_state["last_gen_trace"] = result["trace"]
                st.session_state["last_gen_quiz_title"] = clean_title
                st.success(
                    f"Generated **{len(result['questions'])}** validated AI questions using **{result['model_name']}**!"
                )
            except QuizGenerationError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Unexpected error during AI quiz generation: {exc}")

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
                "sample_preview: loaded curated built-in demo questions (Gemini API NOT called)"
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

    with col_info:
        st.markdown(
            """
            <div class="info-card">
                <h4 style="margin:0 0 0.5rem 0; color:#0F2942;">LangGraph Workflow</h4>
                <ol style="margin:0; padding-left:1.2rem; color:#334155; font-size:0.88rem; line-height:1.65;">
                    <li><strong>prepare_document</strong> — selects &amp; trims key excerpts.</li>
                    <li><strong>generate_questions</strong> — calls Google Gemini via LangChain structured output.</li>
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
                    <h4 style="margin:0 0 0.35rem 0; color:#0F2942;">Enable Live Gemini AI</h4>
                    <p style="font-size:0.85rem; color:#475569; margin:0;">
                        Copy <code>.env.example</code> to <code>.env</code> and set:<br/>
                        <code>GEMINI_API_KEY=your_real_key</code><br/>
                        then click <strong>Generate with Gemini AI</strong>.
                    </p>
                </div>
                """,
                unsafe_allow_html=True,
            )

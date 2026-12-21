"""LangChain + LangGraph + Google Gemini quiz generation pipeline."""

from __future__ import annotations

import json
import random
import re
from typing import Any, Dict, List, Literal, Optional, TypedDict

from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from src.config import (
    DIFFICULTY_LEVELS,
    MAX_AI_CONTEXT_CHARS,
    MIN_DOCUMENT_CHARS,
    get_gemini_api_key,
    get_gemini_model,
)
from src.document_processor import truncate_for_context


class QuizGenerationError(RuntimeError):
    """Raised when live Gemini AI quiz generation cannot complete."""


class GeneratedMCQ(BaseModel):
    """Structured schema for a single generated multiple-choice question."""

    question: str = Field(description="Clear, unambiguous question grounded in the document.")
    options: List[str] = Field(
        description="Exactly 4 distinct, plausible answer options (no A./B./C./D. prefixes)."
    )
    correct_index: int = Field(
        ge=0,
        le=3,
        description="Zero-based index (0, 1, 2, or 3) of the single correct option.",
    )
    explanation: str = Field(
        description="Concise explanation referencing the concept or fact from the document."
    )
    topic: str = Field(description="Short 2–4 word topic label for this question.")
    difficulty: Literal["easy", "medium", "hard"] = Field(
        description="Difficulty level matching the requested level."
    )


class QuizPayload(BaseModel):
    """Container schema for structured Gemini output."""

    questions: List[GeneratedMCQ] = Field(description="List of generated MCQs.")


class QuizGraphState(TypedDict, total=False):
    source_text: str
    prepared_text: str
    difficulty: str
    num_questions: int
    topic_focus: str
    attempt: int
    max_retries: int
    raw_candidates: List[Dict[str, Any]]
    valid_questions: List[Dict[str, Any]]
    validation_errors: List[str]
    final_questions: List[Dict[str, Any]]
    trace: List[str]
    error_message: str


_OPTION_PREFIX_RE = re.compile(r"^\s*[A-Da-d][\)\].:\-]\s+")

_SYSTEM_PROMPT = """You are an expert university educator and assessment designer.
Generate high-quality multiple-choice questions (MCQs) strictly grounded in the provided study document.

Rules:
1. Every question MUST be directly answerable from the study material provided.
2. Provide EXACTLY 4 distinct, plausible options per question. Do NOT prefix options with 'A.', 'B.', 'C.', 'D.'.
3. Only ONE option may be correct. Set `correct_index` (0, 1, 2, or 3) accurately.
4. Match the requested difficulty level:
   - easy: direct recall, definitions, and core facts explicitly stated in the text.
   - medium: comprehension, comparisons, and applying concepts from the text.
   - hard: analysis, subtle distinctions, multi-step reasoning, or edge cases grounded in the text.
5. Avoid trick wording, "All of the above", or "None of the above" unless strictly necessary.
6. Write a concise, educational `explanation` for why the correct answer is right.
7. Never duplicate questions already listed under "Questions to avoid"."""

_USER_PROMPT = """Study Material:
\"\"\"
{document_text}
\"\"\"

Requirements:
- Number of NEW questions to generate: {requested_count}
- Target difficulty: {difficulty}
- Optional topic focus: {topic_focus}
- Validation feedback from previous attempt (if any): {feedback}
- Existing question stems to avoid repeating:
{existing_stems}

Return exactly {requested_count} well-crafted MCQs matching the schema."""


def _strip_option_prefix(text: str) -> str:
    return _OPTION_PREFIX_RE.sub("", str(text or "")).strip()


def _normalize_stem(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", "", text.lower())).strip()


def _extract_json_questions(raw_content: str) -> List[Dict[str, Any]]:
    """Fallback JSON extractor when a provider responds with raw text JSON."""
    text = (raw_content or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    parsed = json.loads(text)
    if isinstance(parsed, dict) and isinstance(parsed.get("questions"), list):
        return parsed["questions"]
    if isinstance(parsed, list):
        return parsed
    raise ValueError("JSON output did not contain a 'questions' list.")


def _validate_single_question(
    raw: Dict[str, Any], target_difficulty: str, seen_stems: set[str]
) -> tuple[Optional[Dict[str, Any]], Optional[str]]:
    stem = str(raw.get("question", "")).strip()
    if len(stem) < 10:
        return None, "Skipped question with overly short or empty stem."

    norm_stem = _normalize_stem(stem)
    if norm_stem in seen_stems:
        return None, f"Skipped duplicate question: '{stem[:50]}...'"

    options_raw = raw.get("options")
    if not isinstance(options_raw, list) or len(options_raw) != 4:
        return None, f"Question '{stem[:40]}...' did not have exactly 4 options."

    options = [_strip_option_prefix(opt) for opt in options_raw]
    if any(not opt for opt in options):
        return None, f"Question '{stem[:40]}...' contained an empty option."

    if len({opt.lower() for opt in options}) < 4:
        return None, f"Question '{stem[:40]}...' contained duplicate options."

    try:
        correct_index = int(raw.get("correct_index"))
    except (TypeError, ValueError):
        return None, f"Question '{stem[:40]}...' had an invalid correct_index."
    if correct_index not in (0, 1, 2, 3):
        return None, f"Question '{stem[:40]}...' had out-of-range correct_index ({correct_index})."

    explanation = str(raw.get("explanation", "")).strip()
    if not explanation:
        explanation = "Review the corresponding section in the uploaded study document."

    topic = str(raw.get("topic", "General")).strip()[:50] or "General"
    diff = str(raw.get("difficulty", target_difficulty)).strip().lower()
    if diff not in DIFFICULTY_LEVELS:
        diff = target_difficulty

    seen_stems.add(norm_stem)
    return (
        {
            "question": stem,
            "options": options,
            "correct_index": correct_index,
            "explanation": explanation,
            "topic": topic,
            "difficulty": diff,
        },
        None,
    )


def build_quiz_graph(llm: Any) -> Any:
    """Compile the LangGraph StateGraph for quiz generation and validation."""
    prompt = ChatPromptTemplate.from_messages(
        [("system", _SYSTEM_PROMPT), ("human", _USER_PROMPT)]
    )

    def prepare_document(state: QuizGraphState) -> Dict[str, Any]:
        trace = list(state.get("trace", []))
        raw_text = (state.get("source_text") or "").strip()
        if len(raw_text) < MIN_DOCUMENT_CHARS:
            return {
                "error_message": f"Document text must be at least {MIN_DOCUMENT_CHARS} characters.",
                "trace": trace + ["prepare_document: failed (content too short)"],
            }
        prepared = truncate_for_context(raw_text, max_chars=MAX_AI_CONTEXT_CHARS)
        was_trimmed = len(raw_text) > len(prepared)
        note = (
            f"prepare_document: selected {len(prepared):,} chars from {len(raw_text):,} chars"
            if was_trimmed
            else f"prepare_document: ready ({len(prepared):,} chars)"
        )
        return {
            "prepared_text": prepared,
            "valid_questions": [],
            "validation_errors": [],
            "attempt": 0,
            "trace": trace + [note],
        }

    def generate_questions(state: QuizGraphState) -> Dict[str, Any]:
        trace = list(state.get("trace", []))
        if state.get("error_message"):
            return {"raw_candidates": [], "trace": trace}

        attempt = int(state.get("attempt", 0)) + 1
        target_count = int(state.get("num_questions", 5))
        existing = list(state.get("valid_questions", []))
        missing = max(1, target_count - len(existing))
        # Request exact missing count (plus small buffer on retry for safety)
        requested_count = missing

        existing_stems = (
            "\n".join(f"- {q['question']}" for q in existing)
            if existing
            else "None yet."
        )
        feedback = (
            "; ".join(state.get("validation_errors", [])[-4:])
            if state.get("validation_errors")
            else "None."
        )
        topic_focus = (state.get("topic_focus") or "").strip() or "All key concepts in the document"

        messages = prompt.format_messages(
            document_text=state.get("prepared_text", ""),
            requested_count=requested_count,
            difficulty=state.get("difficulty", "medium"),
            topic_focus=topic_focus,
            feedback=feedback,
            existing_stems=existing_stems,
        )

        candidates: List[Dict[str, Any]] = []
        try:
            structured_llm = llm.with_structured_output(QuizPayload)
            result = structured_llm.invoke(messages)
            if isinstance(result, QuizPayload):
                candidates = [q.model_dump() for q in result.questions]
            elif isinstance(result, dict) and isinstance(result.get("questions"), list):
                candidates = list(result["questions"])
            else:
                raise ValueError("Unexpected structured output type from Gemini.")
        except Exception as structured_exc:
            # Attempt a clean JSON fallback only if the underlying model returned text
            try:
                raw_resp = llm.invoke(messages)
                content = raw_resp.content if hasattr(raw_resp, "content") else str(raw_resp)
                if isinstance(content, list):
                    content = " ".join(
                        part.get("text", "") if isinstance(part, dict) else str(part)
                        for part in content
                    )
                candidates = _extract_json_questions(str(content))
            except Exception as fallback_exc:
                msg = f"{structured_exc}"
                if "api" in msg.lower() and "key" in msg.lower():
                    friendly = (
                        "Gemini API authentication failed. Please verify GEMINI_API_KEY in your .env file."
                    )
                elif "quota" in msg.lower() or "429" in msg:
                    friendly = (
                        "Gemini API rate limit or quota exceeded. Please wait a moment and try again."
                    )
                else:
                    friendly = f"Gemini generation failed: {structured_exc} (fallback: {fallback_exc})"
                return {
                    "attempt": attempt,
                    "raw_candidates": [],
                    "error_message": friendly,
                    "trace": trace + [f"generate_questions (attempt {attempt}): error"],
                }

        return {
            "attempt": attempt,
            "raw_candidates": candidates,
            "trace": trace
            + [f"generate_questions (attempt {attempt}): received {len(candidates)} candidate(s)"],
        }

    def validate_questions(state: QuizGraphState) -> Dict[str, Any]:
        trace = list(state.get("trace", []))
        if state.get("error_message"):
            return {"trace": trace}

        target_difficulty = state.get("difficulty", "medium")
        valid = list(state.get("valid_questions", []))
        seen_stems = {_normalize_stem(q["question"]) for q in valid}
        errors: List[str] = []

        for raw in state.get("raw_candidates", []):
            if not isinstance(raw, dict):
                errors.append("Skipped non-object question entry.")
                continue
            cleaned, err = _validate_single_question(raw, target_difficulty, seen_stems)
            if cleaned:
                valid.append(cleaned)
            elif err:
                errors.append(err)

        return {
            "valid_questions": valid,
            "validation_errors": errors,
            "trace": trace
            + [
                f"validate_questions: {len(valid)}/{state.get('num_questions', 5)} valid"
                + (f" ({len(errors)} rejected)" if errors else "")
            ],
        }

    def should_retry(state: QuizGraphState) -> str:
        if state.get("error_message"):
            return "finalize_quiz"
        valid_count = len(state.get("valid_questions", []))
        target_count = int(state.get("num_questions", 5))
        attempt = int(state.get("attempt", 0))
        max_retries = int(state.get("max_retries", 2))
        if valid_count < target_count and attempt <= max_retries:
            return "generate_questions"
        return "finalize_quiz"

    def finalize_quiz(state: QuizGraphState) -> Dict[str, Any]:
        trace = list(state.get("trace", []))
        if state.get("error_message"):
            return {
                "final_questions": [],
                "trace": trace + ["finalize_quiz: aborted due to error"],
            }

        target_count = int(state.get("num_questions", 5))
        selected = list(state.get("valid_questions", []))[:target_count]
        shuffled: List[Dict[str, Any]] = []
        for q in selected:
            opts = list(q["options"])
            correct_text = opts[q["correct_index"]]
            random.shuffle(opts)
            shuffled.append(
                {
                    **q,
                    "options": opts,
                    "correct_index": opts.index(correct_text),
                }
            )
        return {
            "final_questions": shuffled,
            "trace": trace + [f"finalize_quiz: finalized {len(shuffled)} question(s)"],
        }

    graph = StateGraph(QuizGraphState)
    graph.add_node("prepare_document", prepare_document)
    graph.add_node("generate_questions", generate_questions)
    graph.add_node("validate_questions", validate_questions)
    graph.add_node("finalize_quiz", finalize_quiz)

    graph.add_edge(START, "prepare_document")
    graph.add_edge("prepare_document", "generate_questions")
    graph.add_edge("generate_questions", "validate_questions")
    graph.add_conditional_edges(
        "validate_questions",
        should_retry,
        {
            "generate_questions": "generate_questions",
            "finalize_quiz": "finalize_quiz",
        },
    )
    graph.add_edge("finalize_quiz", END)

    return graph.compile()


def generate_quiz_with_gemini(
    document_text: str,
    difficulty: str = "medium",
    num_questions: int = 5,
    topic_focus: str = "",
    max_retries: int = 2,
    model_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate validated MCQs from document text using Gemini + LangChain + LangGraph.

    Raises ``QuizGenerationError`` if GEMINI_API_KEY is missing or generation fails.
    Never returns fake or hardcoded fallback questions.
    """
    api_key = get_gemini_api_key()
    if not api_key:
        raise QuizGenerationError(
            "GEMINI_API_KEY is not configured. Add your real key to the `.env` file "
            "or use the clearly labeled Sample Preview Mode to demo the interface."
        )

    diff = difficulty.strip().lower()
    if diff not in DIFFICULTY_LEVELS:
        raise QuizGenerationError(f"Unsupported difficulty '{difficulty}'. Use easy, medium, or hard.")

    active_model = model_name or get_gemini_model()
    llm = ChatGoogleGenerativeAI(
        model=active_model,
        google_api_key=api_key,
        timeout=45,
        max_retries=2,
    )

    compiled = build_quiz_graph(llm)
    final_state = compiled.invoke(
        {
            "source_text": document_text,
            "difficulty": diff,
            "num_questions": int(num_questions),
            "topic_focus": topic_focus.strip(),
            "max_retries": int(max_retries),
        }
    )

    if final_state.get("error_message"):
        raise QuizGenerationError(final_state["error_message"])

    questions = final_state.get("final_questions", [])
    if not questions:
        raise QuizGenerationError(
            "Gemini did not return any valid multiple-choice questions. "
            "Try providing a richer document or lowering the requested question count."
        )

    return {
        "questions": questions,
        "model_name": active_model,
        "trace": final_state.get("trace", []),
        "attempts": int(final_state.get("attempt", 1)),
    }

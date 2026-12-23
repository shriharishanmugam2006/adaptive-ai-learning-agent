"""LangChain + LangGraph + Google Gemini quiz generation pipeline."""

from __future__ import annotations

import json
import random
import re
from typing import Any, Dict, List, Literal, Optional, TypedDict

import httpx
from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from src.api_manager import (
    ConcurrencyLimitError,
    DuplicateRequestError,
    QuotaExceededError,
    QuizGenerationError,
    RateLimitExceededError,
    TransientAPIError,
    api_monitor,
    classify_gemini_error,
    concurrency_coordinator,
    invoke_with_backoff,
    quiz_cache,
    rate_limiter,
    validate_generation_request,
)
from src.config import (
    DIFFICULTY_LEVELS,
    MAX_AI_CONTEXT_CHARS,
    MIN_DOCUMENT_CHARS,
    get_gemini_api_key,
    get_gemini_model,
    get_rate_limit_config,
)
from src.document_processor import compress_document_for_prompt, compute_content_hash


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
    error_type: str


_OPTION_PREFIX_RE = re.compile(r"^\s*[A-Da-d][\)\].:\-]\s+")

_SYSTEM_PROMPT = """Create university-level MCQs strictly from the provided study text.
Rules: 4 unique plausible options (no A./B./C./D. prefixes); exactly 1 correct answer (correct_index 0-3); concise explanation; 2-4 word topic; match requested difficulty (easy=recall, medium=comprehension/apply, hard=analysis). Avoid repeating avoided stems."""

_USER_PROMPT = """Text:
\"\"\"
{document_text}
\"\"\"
Generate {requested_count} NEW {difficulty} MCQs. Focus: {topic_focus}.
Feedback: {feedback}
Avoid stems: {existing_stems}"""


def _strip_option_prefix(text: str) -> str:
    return _OPTION_PREFIX_RE.sub("", str(text or "")).strip()


def _normalize_stem(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", "", text.lower())).strip()


def _shuffle_questions(questions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    shuffled: List[Dict[str, Any]] = []
    for q in questions:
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
    return shuffled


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
                "error_type": "validation",
                "trace": trace + ["prepare_document: failed (content too short)"],
            }
        max_chars = get_rate_limit_config()["max_context_chars"]
        prepared = compress_document_for_prompt(
            raw_text,
            topic_focus=state.get("topic_focus", ""),
            max_chars=max_chars,
        )
        saved_chars = max(0, len(raw_text) - len(prepared))
        note = (
            f"prepare_document: compressed {len(raw_text):,} -> {len(prepared):,} chars (saved ~{saved_chars // 4:,} input tokens)"
            if saved_chars > 0
            else f"prepare_document: ready ({len(prepared):,} chars)"
        )
        return {
            "prepared_text": prepared,
            "valid_questions": list(state.get("valid_questions", [])),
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
        requested_count = max(1, target_count - len(existing))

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
            def _call_structured() -> Any:
                return llm.with_structured_output(QuizPayload).invoke(messages)

            result = invoke_with_backoff(_call_structured, max_attempts=3, base_delay=1.0)
            if isinstance(result, QuizPayload):
                candidates = [q.model_dump() for q in result.questions]
            elif isinstance(result, dict) and isinstance(result.get("questions"), list):
                candidates = list(result["questions"])
            else:
                raise ValueError("Unexpected structured output type from Gemini.")
        except (QuotaExceededError, TransientAPIError, QuizGenerationError) as typed_exc:
            err_type = (
                "quota_exhausted"
                if isinstance(typed_exc, QuotaExceededError)
                else ("transient" if isinstance(typed_exc, TransientAPIError) else "other")
            )
            return {
                "attempt": attempt,
                "raw_candidates": [],
                "error_message": str(typed_exc),
                "error_type": err_type,
                "trace": trace + [f"generate_questions (attempt {attempt}): {err_type}"],
            }
        except Exception as structured_exc:
            kind, friendly = classify_gemini_error(structured_exc)
            if kind in ("auth", "quota_exhausted", "model_not_found"):
                return {
                    "attempt": attempt,
                    "raw_candidates": [],
                    "error_message": friendly,
                    "error_type": kind,
                    "trace": trace + [f"generate_questions (attempt {attempt}): {kind}"],
                }
            # Fallback JSON parse only for output-formatting errors (not quota/auth errors)
            try:
                raw_resp = invoke_with_backoff(
                    lambda: llm.invoke(messages), max_attempts=2, base_delay=1.0
                )
                content = raw_resp.content if hasattr(raw_resp, "content") else str(raw_resp)
                if isinstance(content, list):
                    content = " ".join(
                        part.get("text", "") if isinstance(part, dict) else str(part)
                        for part in content
                    )
                candidates = _extract_json_questions(str(content))
            except Exception as fallback_exc:
                fb_kind, fb_msg = classify_gemini_error(fallback_exc)
                error_text = fb_msg if fb_kind != "other" else f"{friendly} (fallback: {fallback_exc})"
                return {
                    "attempt": attempt,
                    "raw_candidates": [],
                    "error_message": error_text,
                    "error_type": fb_kind,
                    "trace": trace + [f"generate_questions (attempt {attempt}): error ({fb_kind})"],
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
        shuffled = _shuffle_questions(selected)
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
    user_id: Optional[int | str] = None,
    bypass_cache: bool = False,
    db: Any = None,
    _skip_rate_limit: bool = False,
) -> Dict[str, Any]:
    """Generate validated MCQs using Gemini + LangChain + LangGraph with full quota optimization.

    Minimizes API calls via:
    1. In-memory TTL+LRU exact cache (0 API calls)
    2. Persistent SQLite cross-student question pool (0 API calls on full hit,
       or generates ONLY missing questions on partial hit)
    3. Prompt token compression (removes boilerplate & focuses relevant paragraphs)
    4. Single-batch generation for all missing questions
    5. Rate limiting, concurrency cap, per-user deduplication, and exponential backoff
    Never returns fake or hardcoded fallback questions.
    """
    clean_text, diff, count, clean_topic = validate_generation_request(
        document_text=document_text,
        difficulty=difficulty,
        num_questions=num_questions,
        topic_focus=topic_focus,
    )

    active_model = model_name or get_gemini_model()
    rl_cfg = get_rate_limit_config()
    topic_norm = clean_topic.lower()
    content_hash = compute_content_hash(clean_text)
    est_tokens_per_call = max(250, min(len(clean_text), rl_cfg["max_context_chars"]) // 4 + count * 110)

    api_monitor.inc("total_requests")

    # Layer 1: In-memory exact cache (zero API calls, zero DB reads)
    cache_key = quiz_cache.build_key(
        document_text=clean_text,
        difficulty=diff,
        num_questions=count,
        topic_focus=clean_topic,
        model_name=active_model,
    )
    if not bypass_cache:
        cached = quiz_cache.get(cache_key)
        if cached is not None:
            api_monitor.inc("cache_hits")
            api_monitor.inc("estimated_api_calls_saved")
            api_monitor.inc("estimated_tokens_saved", est_tokens_per_call)
            return {
                "questions": _shuffle_questions(cached["questions"]),
                "model_name": cached["model_name"],
                "trace": [
                    f"memory_cache_hit: saved 1 Gemini API call (~{est_tokens_per_call:,} tokens)"
                ]
                + list(cached.get("trace", [])),
                "attempts": 0,
                "cached": True,
                "partial_reused": count,
                "queue_wait_seconds": 0.0,
            }

    # Layer 2: Persistent cross-student SQLite question pool (survives restarts & renamed uploads)
    pooled_questions: List[Dict[str, Any]] = []
    if not bypass_cache and db is not None and rl_cfg["persistent_cache_enabled"]:
        pooled_questions = db.get_cached_questions(
            content_hash=content_hash,
            difficulty=diff,
            topic_focus_norm=topic_norm,
            limit=count,
            source="gemini_ai",
        )
        if len(pooled_questions) >= count:
            api_monitor.inc("persistent_cache_hits")
            api_monitor.inc("estimated_api_calls_saved")
            api_monitor.inc("estimated_tokens_saved", est_tokens_per_call)
            pool_model = pooled_questions[0].get("model_name") or active_model
            result_payload = {
                "questions": _shuffle_questions(pooled_questions[:count]),
                "model_name": pool_model,
                "trace": [
                    f"persistent_pool_hit: reused {count}/{count} validated MCQs from SQLite pool "
                    f"(0 Gemini API calls, saved ~{est_tokens_per_call:,} tokens)"
                ],
                "attempts": 0,
                "cached": True,
                "partial_reused": count,
                "queue_wait_seconds": 0.0,
            }
            quiz_cache.set(cache_key, result_payload)
            return result_payload

    api_key = get_gemini_api_key()
    if not api_key:
        raise QuizGenerationError(
            "GEMINI_API_KEY is not configured. Add your real key to `.env` or `.streamlit/secrets.toml`, "
            "switch to free Local AI (Ollama), or use the clearly labeled Sample Preview Mode."
        )

    # Acquire per-user in-flight guard + bounded global concurrency slot
    with concurrency_coordinator.acquire(
        user_id=user_id, queue_timeout_seconds=rl_cfg["queue_timeout_seconds"]
    ) as waited_seconds:
        if not _skip_rate_limit:
            allowed, retry_after, reason = rate_limiter.check_and_consume(user_id=user_id)
            if not allowed:
                api_monitor.inc("rate_limited")
                raise RateLimitExceededError(reason, retry_after_seconds=retry_after)

        llm_kwargs: Dict[str, Any] = {
            "model": active_model,
            "google_api_key": api_key,
            "timeout": rl_cfg["request_timeout_seconds"],
            "max_retries": 0,
        }
        if rl_cfg.get("force_ipv4"):
            llm_kwargs["client_args"] = {
                "transport": httpx.HTTPTransport(local_address="0.0.0.0")
            }
        llm = ChatGoogleGenerativeAI(**llm_kwargs)

        # Pre-seed LangGraph state with pooled questions so Gemini only generates the missing delta!
        seeded_valid = [
            {
                "question": q["question"],
                "options": list(q["options"]),
                "correct_index": int(q["correct_index"]),
                "explanation": q["explanation"],
                "topic": q["topic"],
                "difficulty": q["difficulty"],
            }
            for q in pooled_questions
        ]
        compiled = build_quiz_graph(llm)
        final_state = compiled.invoke(
            {
                "source_text": clean_text,
                "difficulty": diff,
                "num_questions": count,
                "topic_focus": clean_topic,
                "valid_questions": seeded_valid,
                "max_retries": int(max_retries),
            }
        )

    if final_state.get("error_message"):
        err_type = final_state.get("error_type", "other")
        if err_type == "quota_exhausted":
            api_monitor.inc("quota_errors")
            raise QuotaExceededError(final_state["error_message"])
        if err_type == "transient":
            api_monitor.inc("transient_errors")
            raise TransientAPIError(final_state["error_message"])
        if err_type == "auth":
            api_monitor.inc("auth_errors")
        else:
            api_monitor.inc("other_errors")
        raise QuizGenerationError(final_state["error_message"])

    questions = final_state.get("final_questions", [])
    if not questions:
        api_monitor.inc("other_errors")
        raise QuizGenerationError(
            "Gemini did not return any valid multiple-choice questions. "
            "Try providing a richer document or lowering the requested question count."
        )

    reused_count = len(seeded_valid)
    trace = list(final_state.get("trace", []))
    if reused_count > 0:
        api_monitor.inc("partial_cache_reused", reused_count)
        api_monitor.inc("estimated_tokens_saved", reused_count * 110)
        trace.insert(
            0,
            f"partial_pool_reuse: reused {reused_count} cached MCQ(s); requested only {count - reused_count} new MCQ(s)",
        )
    if waited_seconds >= 0.05:
        trace.insert(0, f"concurrency_queue: waited {waited_seconds:.2f}s for API slot")

    # Store newly validated questions into shared persistent pool
    if db is not None and rl_cfg["persistent_cache_enabled"]:
        db.store_cached_questions(
            content_hash=content_hash,
            difficulty=diff,
            topic_focus_norm=topic_norm,
            source="gemini_ai",
            model_name=active_model,
            questions=questions,
        )

    api_monitor.inc("succeeded")
    payload = {
        "questions": questions,
        "model_name": active_model,
        "trace": trace,
        "attempts": int(final_state.get("attempt", 1)),
        "cached": False,
        "partial_reused": reused_count,
        "queue_wait_seconds": round(waited_seconds, 2),
    }
    quiz_cache.set(cache_key, payload)
    return payload

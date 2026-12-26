"""Smart question bank, bounded cache, deduplication, and API usage tracking for LUMINA AI.

Supports all 5 question types:
- mcq
- true_false
- fill_blank
- short_answer
- descriptive
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple

from backend.app.evaluator import (
    SUPPORTED_QUESTION_TYPES,
    enrich_question_with_answer_key,
    normalize_answer,
    parse_boolean_answer,
)

logger = logging.getLogger(__name__)

_CACHE_MAX_ENTRIES = 128
_CACHE_LOCK = threading.Lock()
_INFLIGHT_LOCK = threading.Lock()
_INFLIGHT_LOCKS: Dict[str, threading.Lock] = {}

_QUESTION_CACHE: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
_USAGE_STATS: Dict[str, Any] = {
    "api_calls": 0,
    "cache_hits": 0,
    "cache_misses": 0,
    "questions_generated": 0,
    "questions_reused": 0,
    "provider_failures": 0,
    "by_type": {t: 0 for t in sorted(SUPPORTED_QUESTION_TYPES)},
}


def _get_key_lock(key: str) -> threading.Lock:
    with _INFLIGHT_LOCK:
        lock = _INFLIGHT_LOCKS.get(key)
        if lock is None:
            if len(_INFLIGHT_LOCKS) > 512:
                _INFLIGHT_LOCKS.clear()
            lock = threading.Lock()
            _INFLIGHT_LOCKS[key] = lock
        return lock


def make_cache_key(
    source_text: str,
    question_type: str,
    difficulty: str,
    topic_focus: str = "",
) -> str:
    content_hash = hashlib.sha256(source_text.strip().encode("utf-8", errors="ignore")).hexdigest()[:20]
    topic_norm = normalize_answer(topic_focus)
    return f"{content_hash}|{question_type}|{difficulty}|{topic_norm}"


def get_usage_snapshot() -> Dict[str, Any]:
    """Return safe API usage and cache statistics (never contains secrets)."""
    with _CACHE_LOCK:
        total_requests = _USAGE_STATS["cache_hits"] + _USAGE_STATS["cache_misses"]
        hit_rate = round((_USAGE_STATS["cache_hits"] / total_requests) * 100.0, 1) if total_requests else 0.0
        return {
            "api_calls": _USAGE_STATS["api_calls"],
            "cache_hits": _USAGE_STATS["cache_hits"],
            "cache_misses": _USAGE_STATS["cache_misses"],
            "cache_hit_rate_pct": hit_rate,
            "questions_generated": _USAGE_STATS["questions_generated"],
            "questions_reused": _USAGE_STATS["questions_reused"],
            "provider_failures": _USAGE_STATS["provider_failures"],
            "cached_sets": len(_QUESTION_CACHE),
            "by_type": dict(_USAGE_STATS["by_type"]),
        }


def _record_usage(*, hit: bool, question_type: str, count: int, failed: bool = False) -> None:
    with _CACHE_LOCK:
        if hit:
            _USAGE_STATS["cache_hits"] += 1
            _USAGE_STATS["questions_reused"] += count
        else:
            _USAGE_STATS["cache_misses"] += 1
            _USAGE_STATS["api_calls"] += 1
            if failed:
                _USAGE_STATS["provider_failures"] += 1
            else:
                _USAGE_STATS["questions_generated"] += count
                _USAGE_STATS["by_type"][question_type] = _USAGE_STATS["by_type"].get(question_type, 0) + count


def _store_cache(key: str, questions: List[Dict[str, Any]], source_provider: str, model_name: str) -> None:
    with _CACHE_LOCK:
        existing = _QUESTION_CACHE.get(key)
        merged: List[Dict[str, Any]] = []
        seen_stems: set[str] = set()
        for q in (existing["questions"] if existing else []) + questions:
            stem_key = normalize_answer(q.get("question"))
            if not stem_key or stem_key in seen_stems:
                continue
            seen_stems.add(stem_key)
            merged.append(q)
        _QUESTION_CACHE[key] = {
            "questions": merged[-40:],
            "source_provider": source_provider,
            "model_name": model_name,
            "updated_at": time.time(),
        }
        _QUESTION_CACHE.move_to_end(key)
        while len(_QUESTION_CACHE) > _CACHE_MAX_ENTRIES:
            _QUESTION_CACHE.popitem(last=False)


def _load_cache(key: str, count: int, exclude_stems: Optional[set[str]] = None) -> Optional[Dict[str, Any]]:
    excl = {normalize_answer(s) for s in (exclude_stems or set()) if normalize_answer(s)}
    with _CACHE_LOCK:
        entry = _QUESTION_CACHE.get(key)
        if not entry:
            return None
        available = [
            q for q in entry["questions"]
            if normalize_answer(q.get("question")) not in excl
        ]
        if len(available) < count:
            return None
        _QUESTION_CACHE.move_to_end(key)
        return {
            "questions": available[:count],
            "source_provider": entry["source_provider"],
            "model_name": entry["model_name"],
            "cached": True,
        }


def _extract_json_array(raw_text: str) -> List[Dict[str, Any]]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end != -1 and end > start:
        parsed = json.loads(text[start : end + 1])
        if isinstance(parsed, list):
            return [x for x in parsed if isinstance(x, dict)]
    obj = json.loads(text)
    if isinstance(obj, dict) and isinstance(obj.get("questions"), list):
        return [x for x in obj["questions"] if isinstance(x, dict)]
    raise ValueError("AI response did not contain a valid JSON question list.")


def _validate_typed_question(raw: Dict[str, Any], question_type: str, difficulty: str) -> Optional[Dict[str, Any]]:
    stem = str(raw.get("question") or "").strip()
    explanation = str(raw.get("explanation") or "").strip()
    topic = str(raw.get("topic") or "General").strip()
    if not stem or len(stem) < 8:
        return None
    if not explanation:
        return None

    if question_type == "mcq":
        try:
            return enrich_question_with_answer_key({**raw, "question_type": "mcq", "difficulty": difficulty})
        except ValueError:
            return None

    if question_type == "true_false":
        val = parse_boolean_answer(raw.get("correct_answer"))
        if val is None:
            return None
        return {
            "question": stem,
            "question_type": "true_false",
            "options": ["True", "False"],
            "correct_index": 0 if val else 1,
            "correct_answer": val,
            "explanation": explanation,
            "topic": topic,
            "difficulty": difficulty,
        }

    # fill_blank, short_answer, descriptive
    expected = str(raw.get("correct_answer") or raw.get("answer") or "").strip()
    if not expected:
        return None
    if question_type == "fill_blank" and "___" not in stem:
        stem = f"{stem} (Answer: ____)"
    return {
        "question": stem,
        "question_type": question_type,
        "correct_answer": expected,
        "accepted_answers": [
            str(a).strip() for a in (raw.get("accepted_answers") or []) if str(a).strip()
        ],
        "explanation": explanation,
        "topic": topic,
        "difficulty": difficulty,
    }


def _build_typed_prompt(
    source_text: str,
    question_type: str,
    difficulty: str,
    num_questions: int,
    topic_focus: str,
) -> Tuple[str, str]:
    focus_line = f"Focus on topic: {topic_focus}." if topic_focus.strip() else "Cover diverse key concepts."
    context = source_text[:9000]
    if question_type == "true_false":
        schema = (
            '[{"question": "Clear factual statement.", "correct_answer": true, '
            '"explanation": "Why this statement is true or false.", "topic": "2-4 words"}]'
        )
        rules = "Include a balanced mix of TRUE and FALSE statements grounded strictly in the source material."
    elif question_type == "fill_blank":
        schema = (
            '[{"question": "Sentence containing ____ for the missing key term.", '
            '"correct_answer": "Exact term", "accepted_answers": ["equivalent wording"], '
            '"explanation": "Simple explanation.", "topic": "2-4 words"}]'
        )
        rules = "Use exactly one ____ blank per question with an unambiguous factual answer."
    elif question_type == "short_answer":
        schema = (
            '[{"question": "Clear short-answer question?", "correct_answer": "Concise verified answer", '
            '"explanation": "Simple explanation.", "topic": "2-4 words"}]'
        )
        rules = "Answers must be concise (2 to 10 words), factual, and verifiable from the source."
    else:
        schema = (
            '[{"question": "Analytical or conceptual question?", '
            '"correct_answer": "Model answer covering core facts in 1-2 sentences.", '
            '"explanation": "Why these points are essential.", "topic": "2-4 words"}]'
        )
        rules = "Provide clear, accurate 1-2 sentence model answers strictly supported by the source."

    system_msg = (
        f"You are an expert academic question generator. Return ONLY a valid JSON array matching: {schema}. "
        f"No markdown fences, no commentary. {rules} Difficulty: {difficulty}. {focus_line}"
    )
    user_msg = f"Generate {num_questions} verified {question_type} questions strictly from:\n\n{context}"
    return system_msg, user_msg


def generate_typed_questions(
    *,
    source_text: str,
    question_type: str = "mcq",
    difficulty: str = "medium",
    num_questions: int = 5,
    topic_focus: str = "",
    provider: Optional[str] = None,
    user_id: Optional[str] = None,
    use_cache: bool = True,
    fresh: bool = False,
    exclude_stems: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Generate validated questions of any supported type with smart caching & deduplication."""
    q_type = question_type.strip().lower()
    if q_type not in SUPPORTED_QUESTION_TYPES:
        raise ValueError(f"Unsupported question type: {question_type}")

    if not source_text or len(source_text.strip()) < 30:
        raise ValueError("Provide at least 30 characters of study material or topic context.")

    cache_key = make_cache_key(source_text, q_type, difficulty, topic_focus)
    excl_set = set(exclude_stems or [])

    if use_cache and not fresh:
        hit = _load_cache(cache_key, num_questions, exclude_stems=excl_set)
        if hit is not None:
            _record_usage(hit=True, question_type=q_type, count=len(hit["questions"]))
            return {
                **hit,
                "question_type": q_type,
                "difficulty": difficulty,
                "total_questions": len(hit["questions"]),
                "untimed_supported": True,
            }

    # Prevent duplicate simultaneous AI calls for identical key
    lock = _get_key_lock(cache_key)
    with lock:
        if use_cache and not fresh:
            hit = _load_cache(cache_key, num_questions, exclude_stems=excl_set)
            if hit is not None:
                _record_usage(hit=True, question_type=q_type, count=len(hit["questions"]))
                return {
                    **hit,
                    "question_type": q_type,
                    "difficulty": difficulty,
                    "total_questions": len(hit["questions"]),
                    "untimed_supported": True,
                }

        # Reuse existing validated MCQ pipeline for mcq
        if q_type == "mcq":
            from backend.app.providers import generate_mcq_quiz

            try:
                res = generate_mcq_quiz(
                    document_text=source_text,
                    difficulty=difficulty,
                    num_questions=num_questions,
                    topic_focus=topic_focus,
                    provider=provider,
                    user_id=user_id,
                )
            except Exception:
                _record_usage(hit=False, question_type="mcq", count=0, failed=True)
                raise
            questions = list(res.get("questions") or [])
            src_provider = str(res.get("source_provider") or "gemini_ai")
            model_name = str(res.get("model_name") or "")
            _store_cache(cache_key, questions, src_provider, model_name)
            _record_usage(hit=False, question_type="mcq", count=len(questions))
            return {
                **res,
                "question_type": "mcq",
                "difficulty": difficulty,
                "total_questions": len(questions),
                "cached": False,
                "untimed_supported": True,
            }

        # Non-MCQ types via centralized provider_manager fallback chain
        from langchain_core.messages import HumanMessage, SystemMessage
        from src.provider_manager import invoke_llm_with_fallback

        sys_msg, usr_msg = _build_typed_prompt(source_text, q_type, difficulty, num_questions, topic_focus)
        try:
            wrapped = invoke_llm_with_fallback(
                feature=f"quiz_{q_type}",
                call_fn=lambda llm, _m: llm.invoke([SystemMessage(content=sys_msg), HumanMessage(content=usr_msg)]),
                provider=provider,
                user_id=user_id,
            )
        except Exception:
            _record_usage(hit=False, question_type=q_type, count=0, failed=True)
            raise

        raw_content = wrapped["result"].content if hasattr(wrapped["result"], "content") else str(wrapped["result"])
        if isinstance(raw_content, list):
            raw_content = "".join(str(p.get("text", p) if isinstance(p, dict) else p) for p in raw_content)
        raw_items = _extract_json_array(str(raw_content))

        validated: List[Dict[str, Any]] = []
        seen_stems: set[str] = {normalize_answer(s) for s in excl_set if normalize_answer(s)}
        for item in raw_items:
            clean = _validate_typed_question(item, q_type, difficulty)
            if not clean:
                continue
            stem_norm = normalize_answer(clean["question"])
            if stem_norm in seen_stems:
                continue
            seen_stems.add(stem_norm)
            validated.append(clean)

        if not validated:
            _record_usage(hit=False, question_type=q_type, count=0, failed=True)
            raise ValueError(f"Could not produce valid {q_type} questions with verified answers.")

        src_provider = str(wrapped.get("source_provider") or "gemini_ai")
        model_name = str(wrapped.get("model_name") or "")
        _store_cache(cache_key, validated, src_provider, model_name)
        _record_usage(hit=False, question_type=q_type, count=len(validated))
        return {
            "questions": validated[:num_questions],
            "question_type": q_type,
            "difficulty": difficulty,
            "total_questions": len(validated[:num_questions]),
            "source_provider": src_provider,
            "model_name": model_name,
            "cached": False,
            "untimed_supported": True,
        }

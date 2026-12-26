"""Centralized authoritative quiz answer evaluator for all LUMINA AI modules.

Supports:
- mcq (evaluates strictly by correct_index option ID 0-3)
- true_false (boolean alias normalization)
- fill_blank (case/space/punctuation-insensitive + synonym equivalence)
- short_answer (equivalent wording, rejects contradictions & bare keyword stuffing)
- descriptive (meaning comparison, rejects contradictions & bare keyword stuffing)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

SUPPORTED_QUESTION_TYPES = frozenset(
    {"mcq", "true_false", "fill_blank", "short_answer", "descriptive"}
)

_OPTION_PREFIX_RE = re.compile(r"^\s*(?:[A-Da-d][\)\.\:]|\d+[\)\.\:])\s*")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_SPACE_RE = re.compile(r"\s+")

_TRUE_VALUES = frozenset({"true", "t", "yes", "y", "1", "correct", "right"})
_FALSE_VALUES = frozenset({"false", "f", "no", "n", "0", "incorrect", "wrong"})

_STOP_WORDS = frozenset(
    {
        "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
        "in", "on", "at", "to", "for", "of", "with", "by", "from", "as",
        "that", "this", "it", "its", "and", "or", "can", "which", "also",
        "very", "used", "type", "kind", "hosted", "it", "there", "their",
    }
)

_NEGATION_WORDS = frozenset(
    {
        "not", "no", "never", "none", "neither", "nor", "without",
        "cannot", "cant", "isnt", "arent", "wasnt", "werent",
        "doesnt", "dont", "didnt", "false", "incorrect",
    }
)

_ANTONYM_PAIRS: Tuple[Tuple[str, str], ...] = (
    ("nosql", "sql"),
    ("nosql", "relational"),
    ("nonrelational", "relational"),
    ("realtime", "batch"),
    ("client", "server"),
    ("read", "write"),
    ("allow", "deny"),
    ("true", "false"),
    ("online", "offline"),
    ("cloud", "local"),
    ("synchronous", "asynchronous"),
    ("public", "private"),
    ("authenticated", "unauthenticated"),
    ("collection", "table"),
    ("json", "xml"),
    ("encrypted", "unencrypted"),
    ("scalable", "unscalable"),
)

_SYNONYMS: Dict[str, str] = {
    "db": "database",
    "dbs": "database",
    "databases": "database",
    "docs": "document",
    "documents": "document",
    "collections": "collection",
    "clients": "client",
    "servers": "server",
    "rules": "rule",
    "queries": "query",
    "real": "realtime",
    "time": "realtime",
    "sync": "synchronize",
    "syncs": "synchronize",
    "synchronizes": "synchronize",
    "synchronized": "synchronize",
    "synchronization": "synchronize",
    "store": "store",
    "stores": "store",
    "storing": "store",
    "stored": "store",
    "auth": "authentication",
    "authenticate": "authentication",
    "authenticated": "authentication",
    "authorizes": "authorization",
    "permissions": "permission",
    "users": "user",
    "objects": "object",
    "keys": "key",
    "values": "value",
    "non-relational": "nosql",
    "nonrelational": "nosql",
    "document-oriented": "document",
    "document-based": "document",
    "cloud-hosted": "cloud",
    "cloud-based": "cloud",
    "serverless": "cloud",
}


def normalize_answer(text: Any) -> str:
    """Lowercase, strip option prefixes/punctuation, and collapse whitespace."""
    raw = str(text or "").strip()
    raw = _OPTION_PREFIX_RE.sub("", raw)
    raw = raw.replace("-", " ")
    raw = _NON_ALNUM_RE.sub(" ", raw.lower())
    return _SPACE_RE.sub(" ", raw).strip()


def _raw_tokens(text: str) -> List[str]:
    norm = normalize_answer(text)
    return norm.split(" ") if norm else []


def _content_tokens(text: str) -> set[str]:
    out: set[str] = set()
    for tok in _raw_tokens(text):
        if tok in _STOP_WORDS or tok in _NEGATION_WORDS:
            continue
        mapped = _SYNONYMS.get(tok, tok)
        if mapped not in _STOP_WORDS:
            out.add(mapped)
    return out


def parse_boolean_answer(value: Any) -> Optional[bool]:
    """Parse Boolean True/False answers including common string aliases."""
    if isinstance(value, bool):
        return value
    norm = normalize_answer(value)
    if norm in _TRUE_VALUES:
        return True
    if norm in _FALSE_VALUES:
        return False
    return None


def detect_question_type(question: Dict[str, Any], explicit_type: Optional[str] = None) -> str:
    """Determine normalized question type from explicit hint or payload structure."""
    candidate = str(explicit_type or question.get("question_type") or question.get("type") or "").strip().lower()
    if candidate in SUPPORTED_QUESTION_TYPES:
        return candidate
    if candidate in ("multiple_choice", "multiple-choice"):
        return "mcq"
    if candidate in ("boolean", "tf", "true-false", "true/false"):
        return "true_false"
    if candidate in ("fill_in_the_blank", "fill-in-the-blank", "blank"):
        return "fill_blank"
    if candidate in ("short", "short-answer"):
        return "short_answer"
    if candidate in ("essay", "open_ended", "long_answer"):
        return "descriptive"

    options = question.get("options")
    if isinstance(options, list) and len(options) >= 2:
        return "mcq"
    expected = question.get("correct_answer") if question.get("correct_answer") is not None else question.get("answer")
    if parse_boolean_answer(expected) is not None and not options:
        return "true_false"
    return "short_answer"


def has_contradiction(user_answer: str, expected_answer: str) -> bool:
    """Return True if the user answer negates or directly contradicts the expected answer."""
    user_raw = set(_raw_tokens(user_answer))
    exp_raw = set(_raw_tokens(expected_answer))

    user_neg = bool(user_raw & _NEGATION_WORDS)
    exp_neg = bool(exp_raw & _NEGATION_WORDS)
    if user_neg != exp_neg:
        return True

    user_c = _content_tokens(user_answer)
    exp_c = _content_tokens(expected_answer)
    for a, b in _ANTONYM_PAIRS:
        if (a in exp_c and b in user_c and a not in user_c) or (
            b in exp_c and a in user_c and b not in user_c
        ):
            return True
    return False


def answers_match_exact(user_answer: Any, expected_answer: Any) -> bool:
    """Case-insensitive, whitespace- and punctuation-normalized exact match."""
    u = normalize_answer(user_answer)
    e = normalize_answer(expected_answer)
    return bool(u and e and u == e)


def answers_match_semantic(user_answer: Any, expected_answer: Any, threshold: float = 0.72) -> bool:
    """Compare equivalent wording safely while rejecting contradictions and keyword stuffing."""
    u_str = str(user_answer or "").strip()
    e_str = str(expected_answer or "").strip()
    if not u_str or not e_str:
        return False

    if answers_match_exact(u_str, e_str):
        return True

    if has_contradiction(u_str, e_str):
        return False

    u_tokens = _content_tokens(u_str)
    e_tokens = _content_tokens(e_str)
    if not u_tokens or not e_tokens:
        return False

    if u_tokens == e_tokens:
        return True

    overlap = len(u_tokens & e_tokens)
    if overlap == 0:
        return False

    recall = overlap / len(e_tokens)
    precision = overlap / len(u_tokens)
    f1 = (2 * precision * recall) / (precision + recall)

    # Guard against bare keyword stuffing (very long unrelated answer containing expected words)
    if len(u_tokens) >= max(4, len(e_tokens) * 3) and precision < 0.45:
        return False

    # Require strong precision even when recall is high so random sentences don't pass
    return (recall >= 0.99 and precision >= 0.55) or (recall >= 0.75 and precision >= 0.65) or f1 >= threshold


def resolve_correct_index(question: Dict[str, Any]) -> Optional[int]:
    """Return validated correct option index (0-3) from question payload, or None."""
    options = question.get("options")
    if not isinstance(options, list) or not options:
        return None

    raw_idx = question.get("correct_index")
    if raw_idx is not None and not isinstance(raw_idx, bool):
        try:
            idx = int(raw_idx)
            if 0 <= idx < len(options):
                return idx
        except (TypeError, ValueError):
            pass

    expected_text = question.get("correct_answer") or question.get("answer")
    if expected_text is not None:
        for i, opt in enumerate(options):
            if answers_match_exact(opt, expected_text):
                return i
    return None


def enrich_question_with_answer_key(question: Dict[str, Any]) -> Dict[str, Any]:
    """Validate and guarantee consistent correct_index + correct_answer on every MCQ."""
    q_type = detect_question_type(question)
    if q_type != "mcq":
        expected = question.get("correct_answer") if question.get("correct_answer") is not None else question.get("answer")
        if expected is None or not str(expected).strip():
            raise ValueError(f"{q_type} question is missing a valid answer key.")
        return {**question, "question_type": q_type, "correct_answer": str(expected).strip()}

    options = question.get("options")
    if not isinstance(options, list) or len(options) != 4:
        raise ValueError("Question must contain exactly 4 options.")

    clean_options = [str(opt).strip() for opt in options]
    if any(not o for o in clean_options):
        raise ValueError("Question options must not be empty.")

    idx = resolve_correct_index({**question, "options": clean_options})
    if idx is None or not (0 <= idx < len(clean_options)):
        raise ValueError("Question is missing a valid correct_index (0-3) or matching correct_answer.")

    correct_text = clean_options[idx]
    return {
        **question,
        "question_type": "mcq",
        "options": clean_options,
        "option_ids": [0, 1, 2, 3],
        "correct_index": idx,
        "correct_answer": correct_text,
    }


def enrich_quiz_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Attach verified answer keys to every question inside a generated quiz payload."""
    questions = payload.get("questions")
    if not isinstance(questions, list):
        return payload
    enriched = [enrich_question_with_answer_key(q) for q in questions]
    return {**payload, "questions": enriched}


def evaluate_answer(
    question: Dict[str, Any],
    *,
    selected_index: Optional[int] = None,
    selected_text: Optional[str] = None,
    question_type: Optional[str] = None,
    allow_semantic: bool = True,
) -> Dict[str, Any]:
    """Authoritative evaluator for MCQ, True/False, Fill-in-the-blank, Short, and Descriptive."""
    q_type = detect_question_type(question, explicit_type=question_type)
    options = question.get("options") if isinstance(question.get("options"), list) else []
    correct_idx = resolve_correct_index(question) if options else None
    raw_expected = (
        str(options[correct_idx]).strip()
        if correct_idx is not None and correct_idx < len(options)
        else str(
            question.get("correct_answer")
            if question.get("correct_answer") is not None
            else question.get("answer") or ""
        ).strip()
    )

    # Detect unanswered submissions cleanly
    is_empty = selected_index is None and (selected_text is None or not str(selected_text).strip())
    if is_empty:
        return {
            "question_type": q_type,
            "is_correct": False,
            "status": "unanswered",
            "match_method": "none",
            "correct_index": correct_idx,
            "correct_answer": raw_expected,
            "explanation": str(question.get("explanation") or "").strip(),
        }

    is_correct = False
    match_method = "none"

    if q_type == "true_false":
        expected_bool = parse_boolean_answer(raw_expected)
        user_bool = parse_boolean_answer(selected_text)
        if expected_bool is not None and user_bool is not None:
            is_correct = user_bool == expected_bool
            match_method = "boolean"
        elif selected_text is not None and answers_match_exact(selected_text, raw_expected):
            is_correct = True
            match_method = "exact_text"
    elif q_type == "mcq" and selected_index is not None and correct_idx is not None:
        # Strict option-ID match (never silently swaps keys)
        if int(selected_index) == int(correct_idx):
            is_correct = True
            match_method = "option_id"
        elif selected_text and answers_match_exact(selected_text, raw_expected):
            is_correct = True
            match_method = "exact_text"
    elif selected_text is not None and answers_match_exact(selected_text, raw_expected):
        is_correct = True
        match_method = "exact_text"
    elif allow_semantic and selected_text is not None and answers_match_semantic(selected_text, raw_expected):
        is_correct = True
        match_method = "semantic"

    return {
        "question_type": q_type,
        "is_correct": is_correct,
        "status": "correct" if is_correct else "incorrect",
        "match_method": match_method,
        "correct_index": correct_idx,
        "correct_answer": raw_expected,
        "explanation": str(question.get("explanation") or "").strip(),
    }


def evaluate_assessment(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Evaluate a complete assessment and return authoritative scores and breakdown."""
    results: List[Dict[str, Any]] = []
    correct_count = 0
    incorrect_count = 0
    unanswered_count = 0

    for item in items:
        question = item.get("question") if isinstance(item.get("question"), dict) else item
        ev = evaluate_answer(
            question,
            selected_index=item.get("selected_index"),
            selected_text=item.get("selected_text"),
            question_type=item.get("question_type"),
        )
        results.append(ev)
        if ev["status"] == "correct":
            correct_count += 1
        elif ev["status"] == "unanswered":
            unanswered_count += 1
        else:
            incorrect_count += 1

    total = len(results)
    percentage = round((correct_count / total) * 100.0, 1) if total > 0 else 0.0
    return {
        "results": results,
        "score": correct_count,
        "total_questions": total,
        "correct_count": correct_count,
        "incorrect_count": incorrect_count,
        "unanswered_count": unanswered_count,
        "percentage": percentage,
    }

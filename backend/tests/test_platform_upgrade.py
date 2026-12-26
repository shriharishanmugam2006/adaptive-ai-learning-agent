"""Tests for typed question bank, smart caching, deduplication, usage tracking, and concurrency."""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.evaluator import evaluate_assessment
from backend.app.question_bank import (
    _QUESTION_CACHE,
    _validate_typed_question,
    generate_typed_questions,
    get_usage_snapshot,
    make_cache_key,
)


def test_validate_all_five_question_types() -> None:
    mcq = _validate_typed_question(
        {
            "question": "What format does Firebase Realtime Database use?",
            "options": ["XML", "JSON", "CSV", "YAML"],
            "correct_index": 1,
            "explanation": "It stores data as a JSON tree.",
        },
        "mcq",
        "easy",
    )
    assert mcq is not None and mcq["correct_answer"] == "JSON" and mcq["option_ids"] == [0, 1, 2, 3]

    tf = _validate_typed_question(
        {
            "question": "Cloud Firestore organizes data into collections and documents.",
            "correct_answer": True,
            "explanation": "Firestore uses collections containing documents.",
        },
        "true_false",
        "easy",
    )
    assert tf is not None and tf["correct_answer"] is True and tf["correct_index"] == 0

    fb = _validate_typed_question(
        {
            "question": "Firebase Security Rules control read and ____ access.",
            "correct_answer": "write",
            "explanation": "Security rules validate read and write operations.",
        },
        "fill_blank",
        "medium",
    )
    assert fb is not None and "___" in fb["question"] and fb["correct_answer"] == "write"

    sa = _validate_typed_question(
        {
            "question": "What type of database is Firebase Realtime Database?",
            "correct_answer": "Cloud-hosted NoSQL database",
            "explanation": "It is a cloud NoSQL JSON database.",
        },
        "short_answer",
        "medium",
    )
    assert sa is not None and sa["question_type"] == "short_answer"

    desc = _validate_typed_question(
        {
            "question": "Explain how Firestore offline persistence helps apps.",
            "correct_answer": "It caches data locally so apps work without internet.",
            "explanation": "Local cache keeps reads and writes responsive offline.",
        },
        "descriptive",
        "hard",
    )
    assert desc is not None and desc["question_type"] == "descriptive"


def test_smart_cache_reuses_questions_and_tracks_usage(monkeypatch) -> None:
    _QUESTION_CACHE.clear()
    calls = {"n": 0}

    def fake_generate_mcq(**_kw):
        calls["n"] += 1
        return {
            "questions": [
                {
                    "question": "What format does Firebase Realtime Database use?",
                    "options": ["XML", "JSON", "CSV", "YAML"],
                    "correct_index": 1,
                    "explanation": "JSON tree.",
                },
                {
                    "question": "How does Firestore organize records?",
                    "options": ["Tables", "Collections and documents", "Folders", "Sheets"],
                    "correct_index": 1,
                    "explanation": "Documents inside collections.",
                },
            ],
            "source_provider": "gemini_ai",
            "model_name": "gemini-test",
        }

    import backend.app.providers as providers_mod

    monkeypatch.setattr(providers_mod, "generate_mcq_quiz", fake_generate_mcq)
    source = "Firebase Realtime Database stores JSON data. Cloud Firestore uses collections and documents."

    before = get_usage_snapshot()
    first = generate_typed_questions(source_text=source, question_type="mcq", difficulty="easy", num_questions=2)
    second = generate_typed_questions(source_text=source, question_type="mcq", difficulty="easy", num_questions=2)
    after = get_usage_snapshot()

    assert calls["n"] == 1, "Second identical call must hit cache and avoid AI call"
    assert first["cached"] is False
    assert second["cached"] is True
    assert after["cache_hits"] == before["cache_hits"] + 1
    assert after["questions_reused"] >= before["questions_reused"] + 2
    assert make_cache_key(source, "mcq", "easy") != make_cache_key(source, "true_false", "easy")


def test_concurrent_user_evaluations_stay_isolated() -> None:
    q = {
        "question": "What type of database is Firebase Realtime Database?",
        "options": ["Cloud-hosted NoSQL database", "SQL table", "CSV file", "PDF"],
        "correct_index": 0,
        "explanation": "Cloud NoSQL database.",
    }

    def run_user(idx: int):
        picked = 0 if idx % 2 == 0 else 1
        return idx, evaluate_assessment([{"question": q, "selected_index": picked, "selected_text": q["options"][picked]}])

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(run_user, range(20)))

    for idx, report in results:
        expected_ok = idx % 2 == 0
        assert report["score"] == (1 if expected_ok else 0)
        assert report["results"][0]["is_correct"] is expected_ok

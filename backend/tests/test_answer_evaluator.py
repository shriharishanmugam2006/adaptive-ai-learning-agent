"""Automated tests for quiz answer evaluation (option-ID, exact, semantic, contradictions, Firebase Q1-Q5)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.evaluator import (
    answers_match_exact,
    answers_match_semantic,
    enrich_question_with_answer_key,
    enrich_quiz_payload,
    evaluate_answer,
    has_contradiction,
)

FIREBASE_QUESTIONS = [
    {
        "question": "What type of database is Firebase Realtime Database?",
        "options": [
            "Cloud-hosted NoSQL database",
            "Relational SQL database",
            "Local desktop spreadsheet",
            "Static HTML file store",
        ],
        "correct_index": 0,
        "explanation": "Firebase Realtime Database is a cloud-hosted NoSQL database storing JSON data.",
    },
    {
        "question": "In what data format does Firebase Realtime Database store data?",
        "options": ["XML", "JSON", "CSV", "Binary PDF"],
        "correct_index": 1,
        "explanation": "All data in Firebase Realtime Database is stored as a JSON tree.",
    },
    {
        "question": "How does Cloud Firestore organize data?",
        "options": [
            "Tables and rows",
            "Collections and documents",
            "Folders and zip archives",
            "Pages and paragraphs",
        ],
        "correct_index": 1,
        "explanation": "Cloud Firestore structures data into documents organized inside collections.",
    },
    {
        "question": "What feature allows Cloud Firestore apps to keep working without an internet connection?",
        "options": [
            "Offline persistence",
            "Manual FTP uploads",
            "Email backups",
            "Browser bookmarks",
        ],
        "correct_index": 0,
        "explanation": "Offline persistence caches data locally so apps remain responsive offline.",
    },
    {
        "question": "What controls read and write access in Firebase databases?",
        "options": [
            "CSS stylesheets",
            "Firebase Security Rules",
            "HTML meta tags",
            "DNS records",
        ],
        "correct_index": 1,
        "explanation": "Firebase Security Rules validate authentication and ownership before reads or writes.",
    },
]


def test_exact_match_ignores_case_spaces_and_prefixes() -> None:
    assert answers_match_exact("  JSON  ", "json") is True
    assert answers_match_exact("B)  Firebase Security Rules.", "firebase security rules") is True
    assert answers_match_exact("A.   Cloud-hosted   NoSQL database", "cloud hosted nosql database") is True


def test_firebase_question_1_accepts_nosql_cloud_database() -> None:
    q1 = FIREBASE_QUESTIONS[0]
    res = evaluate_answer(q1, selected_text="NoSQL cloud database")
    assert res["is_correct"] is True
    assert res["match_method"] == "semantic"
    assert res["correct_index"] == 0
    assert res["correct_answer"] == "Cloud-hosted NoSQL database"
    assert res["explanation"]


def test_all_five_firebase_questions_evaluate_correctly_by_option_id() -> None:
    enriched = enrich_quiz_payload({"questions": FIREBASE_QUESTIONS})["questions"]
    assert len(enriched) == 5

    for q in enriched:
        correct_idx = q["correct_index"]
        assert q["option_ids"] == [0, 1, 2, 3]
        assert q["correct_answer"] == q["options"][correct_idx]

        # Correct option ID must ALWAYS be marked correct
        res_ok = evaluate_answer(q, selected_index=correct_idx, selected_text=q["options"][correct_idx])
        assert res_ok["is_correct"] is True
        assert res_ok["match_method"] == "option_id"
        assert res_ok["correct_answer"] == q["options"][correct_idx]
        assert res_ok["explanation"]

        # Every wrong option ID must be marked incorrect
        for wrong_idx in range(4):
            if wrong_idx == correct_idx:
                continue
            res_bad = evaluate_answer(q, selected_index=wrong_idx, selected_text=q["options"][wrong_idx])
            assert res_bad["is_correct"] is False


def test_semantic_equivalence_accepts_same_meaning_and_rejects_contradictions() -> None:
    assert answers_match_semantic("NoSQL cloud database", "Cloud-hosted NoSQL database") is True
    assert answers_match_semantic("a cloud NoSQL DB", "Cloud-hosted NoSQL database") is True
    assert answers_match_semantic("documents inside collections", "Collections and documents") is True
    assert answers_match_semantic("rules for Firebase security", "Firebase Security Rules") is True

    # Contradictory answers must NEVER be accepted
    assert has_contradiction("not a NoSQL cloud database", "Cloud-hosted NoSQL database") is True
    assert answers_match_semantic("not a NoSQL cloud database", "Cloud-hosted NoSQL database") is False
    assert answers_match_semantic("Relational SQL database", "Cloud-hosted NoSQL database") is False
    assert answers_match_semantic("no offline persistence", "Offline persistence") is False
    assert answers_match_semantic("online only", "Offline persistence") is False


def test_enrich_question_validates_and_fixes_missing_correct_answer() -> None:
    raw = {
        "question": "What format does Realtime Database use?",
        "options": ["XML", "JSON", "CSV", "YAML"],
        "correct_index": 1,
        "explanation": "It stores data as JSON.",
    }
    enriched = enrich_question_with_answer_key(raw)
    assert enriched["correct_index"] == 1
    assert enriched["correct_answer"] == "JSON"
    assert enriched["option_ids"] == [0, 1, 2, 3]

    # Derives correct_index from correct_answer if correct_index was missing
    from_text = enrich_question_with_answer_key(
        {
            "question": "What format?",
            "options": ["XML", "JSON", "CSV", "YAML"],
            "correct_answer": "  json ",
        }
    )
    assert from_text["correct_index"] == 1
    assert from_text["correct_answer"] == "JSON"

    # Rejects invalid answer keys
    with pytest.raises(ValueError):
        enrich_question_with_answer_key(
            {"question": "Bad?", "options": ["A", "B", "C", "D"], "correct_index": 9}
        )
    with pytest.raises(ValueError):
        enrich_question_with_answer_key(
            {"question": "Bad?", "options": ["A", "B"], "correct_index": 0}
        )


def test_true_false_question_type_boolean_aliases() -> None:
    from backend.app.evaluator import evaluate_answer

    q_true = {"question": "Firestore supports offline persistence.", "question_type": "true_false", "correct_answer": "True", "explanation": "Yes, Firestore caches data locally."}
    assert evaluate_answer(q_true, selected_text="true")["is_correct"] is True
    assert evaluate_answer(q_true, selected_text="YES")["is_correct"] is True
    assert evaluate_answer(q_true, selected_text="1")["is_correct"] is True
    assert evaluate_answer(q_true, selected_text="false")["is_correct"] is False
    assert evaluate_answer(q_true, selected_text="no")["is_correct"] is False
    assert evaluate_answer(q_true, selected_text="")["status"] == "unanswered"

    q_false = {"question": "Firebase uses XML tables.", "question_type": "true_false", "correct_answer": False}
    assert evaluate_answer(q_false, selected_text="false")["is_correct"] is True
    assert evaluate_answer(q_false, selected_text="true")["is_correct"] is False


def test_fill_blank_and_short_answer_and_descriptive() -> None:
    from backend.app.evaluator import evaluate_answer

    fill_q = {"question": "Realtime DB stores data as ____.", "question_type": "fill_blank", "correct_answer": "JSON"}
    assert evaluate_answer(fill_q, selected_text="  json. ")["is_correct"] is True
    assert evaluate_answer(fill_q, selected_text="XML")["is_correct"] is False

    short_q = {"question": "What type of database is Firebase?", "question_type": "short_answer", "correct_answer": "Cloud-hosted NoSQL database"}
    assert evaluate_answer(short_q, selected_text="NoSQL cloud database")["is_correct"] is True
    assert evaluate_answer(short_q, selected_text="not a NoSQL cloud database")["is_correct"] is False

    desc_q = {"question": "How does Firestore organize data?", "question_type": "descriptive", "correct_answer": "Collections and documents"}
    assert evaluate_answer(desc_q, selected_text="documents inside collections")["is_correct"] is True
    # Bare keyword stuffing must NOT pass
    stuffed = "alpha beta gamma delta epsilon zeta collections theta iota kappa lambda mu documents nu xi omicron pi"
    assert evaluate_answer(desc_q, selected_text=stuffed)["is_correct"] is False


def test_evaluate_assessment_returns_complete_counts_and_percentage() -> None:
    from backend.app.evaluator import evaluate_assessment

    report = evaluate_assessment(
        [
            {"question": FIREBASE_QUESTIONS[0], "selected_index": 0, "selected_text": FIREBASE_QUESTIONS[0]["options"][0]},
            {"question": FIREBASE_QUESTIONS[1], "selected_index": 2, "selected_text": FIREBASE_QUESTIONS[1]["options"][2]},
            {"question": FIREBASE_QUESTIONS[2], "selected_index": None, "selected_text": None},
            {"question": {"question": "TF?", "question_type": "true_false", "correct_answer": "True"}, "selected_text": "yes"},
        ]
    )
    assert report["total_questions"] == 4
    assert report["score"] == 2
    assert report["correct_count"] == 2
    assert report["incorrect_count"] == 1
    assert report["unanswered_count"] == 1
    assert report["percentage"] == 50.0
    assert [r["status"] for r in report["results"]] == ["correct", "incorrect", "unanswered", "correct"]

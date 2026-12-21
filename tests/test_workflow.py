"""Comprehensive automated tests for QUIZ AI (backend, LangGraph, PDF/TXT, and UI)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, List

import pytest
from streamlit.testing.v1 import AppTest

from src.ai_generator import (
    GeneratedMCQ,
    QuizGenerationError,
    QuizPayload,
    build_quiz_graph,
    generate_quiz_with_gemini,
)
from src.config import SAMPLE_DOCS_DIR, SOURCE_GEMINI, SOURCE_SAMPLE
from src.database import Database
from src.document_processor import DocumentProcessingError, process_uploaded_bytes
from src.sample_data import get_sample_preview_questions
from src.security import (
    hash_password,
    validate_login,
    validate_registration,
    verify_password,
)


# ----------------------------------------------------------------------
# 1. Security & Validation
# ----------------------------------------------------------------------
def test_password_hashing_and_verification() -> None:
    h1 = hash_password("StrongPass123")
    h2 = hash_password("StrongPass123")
    assert h1 != h2  # unique random salt per hash
    assert h1.startswith("pbkdf2_sha256$")
    assert verify_password("StrongPass123", h1)
    assert verify_password("StrongPass123", h2)
    assert not verify_password("WrongPass123", h1)
    assert not verify_password("", h1)


def test_registration_and_login_validation() -> None:
    ok, _ = validate_registration("Priya Sharma", "priya_01", "priya@college.edu", "Study2026", "Study2026")
    assert ok

    bad_pw, msg = validate_registration("Priya", "priya01", "a@b.com", "short1", "short1")
    assert not bad_pw and "8 characters" in msg

    mismatch, msg = validate_registration("Priya", "priya01", "a@b.com", "Study2026", "Study2025")
    assert not mismatch and "do not match" in msg

    bad_email, _ = validate_registration("Priya", "priya01", "not-an-email", "Study2026", "Study2026")
    assert not bad_email

    ok_login, _ = validate_login("priya_01", "Study2026")
    assert ok_login
    bad_login, _ = validate_login("", "Study2026")
    assert not bad_login


# ----------------------------------------------------------------------
# 2. Document Processing (TXT & PDF)
# ----------------------------------------------------------------------
def test_process_sample_txt_document() -> None:
    sample_path = SAMPLE_DOCS_DIR / "machine_learning_notes.txt"
    doc = process_uploaded_bytes(sample_path.name, sample_path.read_bytes())
    assert doc.file_type == "txt"
    assert doc.word_count > 200
    assert doc.page_count is None
    assert "Supervised Learning" in doc.text


def test_process_invalid_documents() -> None:
    with pytest.raises(DocumentProcessingError, match="Unsupported file type"):
        process_uploaded_bytes("notes.docx", b"fake content")

    with pytest.raises(DocumentProcessingError, match="empty"):
        process_uploaded_bytes("empty.txt", b"")

    with pytest.raises(DocumentProcessingError, match="too short"):
        process_uploaded_bytes("tiny.txt", b"Hello world.")

    with pytest.raises(DocumentProcessingError, match="Could not read|Failed to open"):
        process_uploaded_bytes("corrupt.pdf", b"not a real pdf header")


def test_process_minimal_valid_pdf() -> None:
    # Build a tiny valid single-page PDF with real selectable text
    stream_text = (
        "BT /F1 12 Tf 72 720 Td "
        "(Machine learning models learn patterns from labeled and unlabeled datasets to generalize to unseen data.) Tj ET"
    )
    stream_bytes = stream_text.encode("latin-1")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /MediaBox [0 0 612 792] /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("latin-1")
        + stream_bytes
        + b"\nendstream endobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )

    doc = process_uploaded_bytes("lecture.pdf", bytes(pdf))
    assert doc.file_type == "pdf"
    assert doc.page_count == 1
    assert "Machine learning models" in doc.text


# ----------------------------------------------------------------------
# 3. SQLite Database & User Isolation
# ----------------------------------------------------------------------
def test_database_full_lifecycle_and_isolation(tmp_path: Path) -> None:
    db = Database(db_path=tmp_path / "test_quiz_ai.db")

    ok1, _, user1 = db.create_user("Alice Rao", "alice", "alice@example.edu", "Pass1234")
    ok2, _, user2 = db.create_user("Bob Verma", "bob", "bob@example.edu", "Pass5678")
    assert ok1 and ok2 and user1 and user2

    # Duplicate username/email rejected
    dup_u, _, _ = db.create_user("Alice 2", "ALICE", "alice2@example.edu", "Pass1234")
    dup_e, _, _ = db.create_user("Alice 3", "alice3", "alice@example.edu", "Pass1234")
    assert not dup_u and not dup_e

    # Authentication succeeds & fails properly
    auth_ok, _, authed = db.authenticate_user("alice@example.edu", "Pass1234")
    assert auth_ok and authed and authed["username"] == "alice"
    assert "password_hash" not in authed
    auth_bad, _, _ = db.authenticate_user("alice", "WrongPass99")
    assert not auth_bad

    # Save document & quiz for Alice
    doc_id = db.save_document(
        user1["id"], "notes.txt", "txt", 1200, None, "A" * 200, "hash123"
    )
    qs = get_sample_preview_questions("medium", 4)
    quiz_id = db.create_quiz(
        user_id=user1["id"],
        document_id=doc_id,
        title="Midterm Prep",
        difficulty="medium",
        time_limit_minutes=5,
        source=SOURCE_SAMPLE,
        questions=qs,
    )

    # Bob cannot read Alice's doc or quiz
    assert db.get_document(user2["id"], doc_id) is None
    assert db.get_quiz_with_questions(user2["id"], quiz_id) is None

    quiz = db.get_quiz_with_questions(user1["id"], quiz_id)
    assert quiz and len(quiz["questions"]) == 4

    # Score calculation: 2 correct, 1 incorrect, 1 unanswered = 50.0%
    q0, q1, q2, q3 = quiz["questions"]
    answers = {
        q0["id"]: q0["correct_index"],
        q1["id"]: q1["correct_index"],
        q2["id"]: (q2["correct_index"] + 1) % 4,
        q3["id"]: None,
    }
    attempt_id = db.save_attempt(
        user_id=user1["id"],
        quiz_id=quiz_id,
        answers=answers,
        time_taken_seconds=95,
        started_at="2026-12-21 12:00:00",
    )
    details = db.get_attempt_details(user1["id"], attempt_id)
    assert details is not None
    assert details["correct_count"] == 2
    assert details["incorrect_count"] == 1
    assert details["unanswered_count"] == 1
    assert details["percentage"] == 50.0
    assert db.get_attempt_details(user2["id"], attempt_id) is None

    stats = db.get_dashboard_stats(user1["id"])
    assert stats["total_quizzes"] == 1
    assert stats["completed_quizzes"] == 1
    assert stats["average_score"] == 50.0
    assert stats["best_score"] == 50.0


# ----------------------------------------------------------------------
# 4. LangGraph Pipeline & Honest API Key Enforcement
# ----------------------------------------------------------------------
def test_gemini_raises_when_api_key_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    # Also ensure .env isn't silently supplying a key during this test
    import src.config as cfg

    monkeypatch.setattr(cfg, "ENV_PATH", Path("nonexistent_env_file_for_test"))
    with pytest.raises(QuizGenerationError, match="GEMINI_API_KEY"):
        generate_quiz_with_gemini("X" * 200, difficulty="easy", num_questions=3)


class _StubStructuredLLM:
    """Deterministic stub mimicking Gemini structured output to verify LangGraph retry loop."""

    def __init__(self) -> None:
        self.calls = 0

    def with_structured_output(self, schema: Any) -> "_StubStructuredLLM":
        return self

    def invoke(self, messages: List[Any]) -> QuizPayload:
        self.calls += 1
        if self.calls == 1:
            # 1 valid question + 1 invalid (duplicate options) + 1 duplicate stem -> forces retry!
            return QuizPayload(
                questions=[
                    GeneratedMCQ(
                        question="What does supervised learning use during model training?",
                        options=["Labeled input-output pairs", "Only random noise", "No datasets", "Uncompiled binaries"],
                        correct_index=0,
                        explanation="Supervised learning maps labeled inputs to known target outputs.",
                        topic="Paradigms",
                        difficulty="medium",
                    ),
                    GeneratedMCQ(
                        question="Which metric combines precision and recall via harmonic mean?",
                        options=["F1-score", "F1-score", "MSE", "MAE"],
                        correct_index=0,
                        explanation="Duplicate option should be rejected by validate_questions.",
                        topic="Metrics",
                        difficulty="medium",
                    ),
                    GeneratedMCQ(
                        question="What does supervised learning use during model training?",
                        options=["Labeled data", "Raw pixels only", "Audio waves", "SQL logs"],
                        correct_index=0,
                        explanation="Duplicate stem should be rejected.",
                        topic="Paradigms",
                        difficulty="medium",
                    ),
                ]
            )
        # Retry returns 2 clean unique questions to fulfill total target = 3
        return QuizPayload(
            questions=[
                GeneratedMCQ(
                    question="Which metric is the harmonic mean of precision and recall?",
                    options=["F1-score", "R-squared", "Silhouette score", "Log-loss"],
                    correct_index=0,
                    explanation="F1-score balances precision and recall for imbalanced classes.",
                    topic="Metrics",
                    difficulty="medium",
                ),
                GeneratedMCQ(
                    question="What happens when a model overfits the training dataset?",
                    options=[
                        "Low training error but high validation error",
                        "High training error and low validation error",
                        "Identical accuracy on all splits",
                        "Zero variance across datasets",
                    ],
                    correct_index=0,
                    explanation="Overfitting memorizes training noise and generalizes poorly.",
                    topic="Generalization",
                    difficulty="medium",
                ),
            ]
        )


def test_langgraph_validation_and_retry_loop() -> None:
    stub = _StubStructuredLLM()
    compiled = build_quiz_graph(stub)
    state = compiled.invoke(
        {
            "source_text": (SAMPLE_DOCS_DIR / "machine_learning_notes.txt").read_text(encoding="utf-8"),
            "difficulty": "medium",
            "num_questions": 3,
            "topic_focus": "ML Basics",
            "max_retries": 2,
        }
    )
    assert stub.calls == 2  # initial attempt + 1 targeted retry
    assert len(state["final_questions"]) == 3
    # Verify option shuffling preserved the exact correct answer text!
    expected_correct = {
        "What does supervised learning use during model training?": "Labeled input-output pairs",
        "Which metric is the harmonic mean of precision and recall?": "F1-score",
        "What happens when a model overfits the training dataset?": "Low training error but high validation error",
    }
    for q in state["final_questions"]:
        assert len(q["options"]) == 4
        assert q["options"][q["correct_index"]] == expected_correct[q["question"]]
    assert any("validate_questions" in step for step in state["trace"])


# ----------------------------------------------------------------------
# 5. End-to-End Streamlit UI Workflow (Register -> Upload -> Generate -> Quiz -> Results -> History -> Logout)
# ----------------------------------------------------------------------
def test_end_to_end_streamlit_app_workflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import src.config as cfg

    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "e2e_quiz_ai.db"))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setattr(cfg, "ENV_PATH", tmp_path / "no_env_file")

    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=20)
    at.run()
    assert not at.exception

    # 1. Register a new account
    at.text_input(key="reg_name").set_value("Aarav Mehta")
    at.text_input(key="reg_username").set_value("aarav_demo")
    at.text_input(key="reg_email").set_value("aarav@college.edu")
    at.text_input(key="reg_password").set_value("QuizAI2026")
    at.text_input(key="reg_confirm").set_value("QuizAI2026")
    at.button[1].click().run()  # "Create Account" submit button
    assert not at.exception
    assert at.session_state["user"]["username"] == "aarav_demo"
    assert at.session_state["page"] == "dashboard"

    # 2. Navigate to Upload Document and load sample notes
    at.button(key="nav_upload").click().run()
    assert not at.exception
    at.button(key="btn_load_sample_doc").click().run()
    assert not at.exception
    assert at.session_state["selected_doc_id"] is not None

    # 3. Navigate to AI Quiz Generator and verify Sample Preview works cleanly
    at.button(key="nav_generate").click().run()
    assert not at.exception
    at.button(key="btn_generate_ai")  # button exists and is disabled without API key
    assert at.button(key="btn_generate_ai").disabled
    at.button(key="btn_load_sample_quiz").click().run()
    assert not at.exception
    assert at.session_state["selected_quiz_id"] is not None

    # 4. Launch Quiz, answer questions one by one, submit
    at.button(key="btn_start_created_quiz").click().run()
    assert not at.exception
    at.button(key="btn_start_quiz").click().run()
    assert not at.exception
    assert "active_quiz" in at.session_state

    # Answer all questions by selecting option 0 on each
    total_q = len(at.session_state["active_quiz"]["answers"])
    for idx in range(total_q):
        # Find active radio widget
        at.radio[0].set_value(0).run()
        assert not at.exception
        if idx < total_q - 1:
            at.button(key="btn_q_next").click().run()
            assert not at.exception

    # Submit the quiz
    at.button(key="btn_q_submit").click().run()
    assert not at.exception
    assert at.session_state["page"] == "results"
    assert at.session_state["last_attempt_id"] is not None

    # 5. Navigate to Quiz History and confirm saved attempt is displayed
    at.button(key="nav_history").click().run()
    assert not at.exception
    assert any("Matching Attempts" in m.label for m in at.metric)

    # 6. Logout and verify session cleared
    at.button(key="btn_logout").click().run()
    assert not at.exception
    assert "user" not in at.session_state

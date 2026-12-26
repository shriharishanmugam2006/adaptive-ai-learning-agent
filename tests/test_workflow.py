"""Comprehensive automated tests for QUIZ AI (backend, LangGraph, PDF/TXT, and UI)."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, List

import pytest
from streamlit.testing.v1 import AppTest

from src.ai_generator import (
    GeneratedMCQ,
    QuizPayload,
    build_quiz_graph,
    generate_quiz_with_gemini,
)
from src.api_manager import (
    APIUsageMonitor,
    ConcurrencyCoordinator,
    ConcurrencyLimitError,
    DuplicateRequestError,
    GeminiRateLimiter,
    QuotaExceededError,
    QuizGenerationError,
    QuizResponseCache,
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
    GOOGLE_NO_PASSWORD_SENTINEL,
    SAMPLE_DOCS_DIR,
    SOURCE_FREELLMAPI,
    SOURCE_GEMINI,
    SOURCE_LOCAL,
    SOURCE_OPENROUTER,
    SOURCE_SAMPLE,
)
from src.database import Database
from src.document_processor import (
    DocumentProcessingError,
    compress_document_for_prompt,
    process_uploaded_bytes,
)
from src.job_queue import FairQuizJobQueue
from src.local_ai import LocalAIUnavailableError, generate_quiz_with_local_ai, get_local_ai_status
from src.oauth_auth import extract_google_claims, get_google_oauth_status
from src.openrouter_ai import OpenRouterChatAdapter, _clean_json_text, _format_openrouter_http_error, generate_quiz_with_openrouter
from src.provider_manager import (
    PROVIDER_AUTO,
    PROVIDER_FREELLMAPI,
    PROVIDER_LOCAL,
    PROVIDER_OPENROUTER,
    generate_quiz,
)
from src.sample_data import get_sample_preview_questions
from src.studio_ai import (
    FlashcardItem,
    FlashcardsPayload,
    InfographicPayload,
    InfographicStep,
    ComparisonPair,
    MindMapBranch,
    MindMapPayload,
    PresentationPayload,
    SlideItem,
    DefinitionItem,
    StudyGuidePayload,
    answer_document_question,
    generate_studio_artifact,
    get_suggested_questions,
)
from src.studio_renderers import (
    build_infographic_html,
    build_mindmap_markdown,
    build_mindmap_svg,
    build_presentation_html,
    build_presentation_markdown,
    build_study_guide_markdown,
)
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
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("FREELLMAPI_API_KEY", "")
    monkeypatch.setenv("FREELLMAPI_BASE_URL", "")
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
    create_btn = next(b for b in at.button if b.label == "Create Account")
    create_btn.click().run()
    assert not at.exception
    assert at.session_state["user"]["username"] == "aarav_demo"
    assert at.session_state["page"] == "workspace"

    # 2. Navigate to Upload Document and load sample notes
    at.button(key="nav_upload").click().run()
    assert not at.exception
    at.button(key="btn_load_sample_doc").click().run()
    assert not at.exception
    assert at.session_state["selected_doc_id"] is not None

    # 3. Navigate to AI Quiz Generator via Home ("Generate Quiz") and verify Sample Preview works cleanly
    at.button(key="nav_dashboard").click().run()
    assert not at.exception
    at.button(key="home_gen_quiz").click().run()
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

    # 5. Navigate to Results & Analytics and confirm saved attempt is displayed
    at.button(key="nav_results").click().run()
    assert not at.exception
    assert at.session_state["page"] == "results"

    # 6. Logout and verify session cleared
    at.button(key="btn_logout").click().run()
    assert not at.exception
    assert "user" not in at.session_state


# ----------------------------------------------------------------------
# 6. Google OIDC Account Linking, Migrations & Concurrency
# ----------------------------------------------------------------------
def test_google_user_create_link_and_security(tmp_path: Path) -> None:
    db = Database(db_path=tmp_path / "google_auth.db")

    # Reject unverified email
    ok_uv, msg_uv, u_uv = db.get_or_create_google_user(
        google_sub="sub-unverified",
        email="spoof@college.edu",
        full_name="Spoof User",
        email_verified=False,
    )
    assert not ok_uv and u_uv is None and "not verified" in msg_uv.lower()

    # Existing local user with history
    ok_local, _, local_user = db.create_user(
        "Priya Nair", "priya_nair", "priya@college.edu", "Study2026"
    )
    assert ok_local and local_user
    doc_id = db.save_document(
        local_user["id"], "ml.txt", "txt", 900, None, "M" * 200, "sha-ml"
    )
    quiz_id = db.create_quiz(
        user_id=local_user["id"],
        document_id=doc_id,
        title="Priya ML Quiz",
        difficulty="easy",
        time_limit_minutes=5,
        source=SOURCE_SAMPLE,
        questions=get_sample_preview_questions("easy", 3),
    )

    # Same verified email -> links cleanly & preserves username, password, doc & quiz
    ok_link, msg_link, linked = db.get_or_create_google_user(
        google_sub="google-sub-123",
        email="PRIYA@college.edu",
        full_name="Priya Google",
        email_verified=True,
        avatar_url="https://example.com/pic.png",
    )
    assert ok_link and linked
    assert linked["id"] == local_user["id"]
    assert linked["username"] == "priya_nair"
    assert linked["auth_provider"] == "local+google"
    assert "linked" in msg_link.lower()
    assert len(db.get_user_quizzes(linked["id"])) == 1
    assert db.get_document(linked["id"], doc_id) is not None

    # Original password login STILL works
    ok_pw, _, pw_user = db.authenticate_user("priya_nair", "Study2026")
    assert ok_pw and pw_user and pw_user["id"] == local_user["id"]

    # Different google_sub trying to claim same email is BLOCKED
    ok_hijack, msg_hijack, _ = db.get_or_create_google_user(
        google_sub="google-sub-attacker",
        email="priya@college.edu",
        full_name="Attacker",
        email_verified=True,
    )
    assert not ok_hijack and "different google account" in msg_hijack.lower()

    # Brand-new Google user -> auto-created, username collision-safe, password login blocked
    ok_new, _, new_g = db.get_or_create_google_user(
        google_sub="google-sub-new",
        email="priya_nair@gmail.com",  # collides with priya_nair username prefix
        full_name="Other Priya",
        email_verified=True,
    )
    assert ok_new and new_g
    assert new_g["username"] != "priya_nair"
    assert new_g["auth_provider"] == "google"
    assert len(db.get_user_quizzes(new_g["id"])) == 0  # isolated from local Priya

    ok_gpw, msg_gpw, _ = db.authenticate_user(new_g["email"], "anything")
    assert not ok_gpw and "google sign-in" in msg_gpw.lower()
    ok_sentinel, _, _ = db.authenticate_user(new_g["email"], GOOGLE_NO_PASSWORD_SENTINEL)
    assert not ok_sentinel


def test_non_destructive_legacy_migration(tmp_path: Path) -> None:
    import sqlite3

    db_file = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            last_login_at TEXT
        )
        """
    )
    conn.execute(
        """
        INSERT INTO users (full_name, username, email, password_hash, created_at)
        VALUES ('Legacy Student', 'legacy1', 'legacy@college.edu', 'pbkdf2_sha256$1$00$00', '2026-01-01 00:00:00')
        """
    )
    conn.commit()
    conn.close()

    # Opening via Database() must migrate without losing the existing row
    db = Database(db_path=db_file)
    user = db.get_user_by_id(1)
    assert user is not None
    assert user["username"] == "legacy1"
    assert user["auth_provider"] == "local"
    assert user["google_linked"] is False


def test_concurrent_multi_student_sqlite_writes(tmp_path: Path) -> None:
    db = Database(db_path=tmp_path / "concurrent.db")
    sample_qs = get_sample_preview_questions("easy", 3)

    def _student_flow(idx: int) -> int:
        ok, _, u = db.create_user(
            f"Student {idx}", f"student_{idx}", f"student{idx}@college.edu", f"Pass{idx:04d}"
        )
        assert ok and u
        doc_id = db.save_document(
            u["id"], f"notes_{idx}.txt", "txt", 500, None, "Content " * 40, f"hash_{idx}"
        )
        quiz_id = db.create_quiz(
            user_id=u["id"],
            document_id=doc_id,
            title=f"Quiz {idx}",
            difficulty="easy",
            time_limit_minutes=5,
            source=SOURCE_SAMPLE,
            questions=sample_qs,
        )
        quiz = db.get_quiz_with_questions(u["id"], quiz_id)
        assert quiz
        ans = {q["id"]: q["correct_index"] for q in quiz["questions"]}
        att_id = db.save_attempt(
            u["id"], quiz_id, ans, time_taken_seconds=30, started_at="2026-12-23 05:00:00"
        )
        return att_id

    with ThreadPoolExecutor(max_workers=8) as pool:
        attempt_ids = list(pool.map(_student_flow, range(12)))

    assert len(attempt_ids) == 12
    assert len(set(attempt_ids)) == 12


def test_google_claims_extraction_and_logout_semantics() -> None:
    claims = extract_google_claims(
        {
            "is_logged_in": True,
            "sub": "abc-123",
            "email": "Student@College.Edu",
            "email_verified": True,
            "name": "Demo Student",
            "picture": "https://example.com/a.png",
        }
    )
    assert claims is not None
    assert claims["email"] == "student@college.edu"
    assert claims["email_verified"] is True
    assert extract_google_claims({"is_logged_in": False}) is None

    status = get_google_oauth_status()
    # In test environment secrets.toml is not configured, so configured must be False safely
    assert isinstance(status["configured"], bool)


# ----------------------------------------------------------------------
# 7. Gemini API Usage Management (Rate Limiting, Cache, Backoff, Errors)
# ----------------------------------------------------------------------
def test_rate_limiter_cooldown_and_rpm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_USER_RPM", "2")
    monkeypatch.setenv("GEMINI_USER_COOLDOWN_SECONDS", "10")
    monkeypatch.setenv("GEMINI_GLOBAL_RPM", "3")
    monkeypatch.setenv("GEMINI_USER_DAILY_LIMIT", "10")

    limiter = GeminiRateLimiter()
    ok1, _, _ = limiter.check_and_consume(user_id=1, now=100.0)
    assert ok1

    # Cooldown blocks immediate second call
    ok_cd, wait_cd, msg_cd = limiter.check_and_consume(user_id=1, now=102.0)
    assert not ok_cd and wait_cd >= 8 and "wait" in msg_cd.lower()

    # Allowed after cooldown
    ok2, _, _ = limiter.check_and_consume(user_id=1, now=111.0)
    assert ok2

    # Per-user RPM blocks 3rd call inside 60s
    ok_rpm, _, msg_rpm = limiter.check_and_consume(user_id=1, now=125.0)
    assert not ok_rpm and "rate limit" in msg_rpm.lower()

    # Separate student is allowed until global RPM (3) hits
    ok_u2, _, _ = limiter.check_and_consume(user_id=2, now=126.0)
    assert ok_u2
    ok_global, _, msg_global = limiter.check_and_consume(user_id=3, now=127.0)
    assert not ok_global and "busy" in msg_global.lower()


def test_response_cache_ttl_and_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_CACHE_TTL_SECONDS", "60")
    cache = QuizResponseCache()
    key = cache.build_key("Doc text here", "medium", 5, "ML", "gemini-3.5-flash-lite")
    payload = {
        "questions": [{"question": "Q1?", "options": ["A", "B", "C", "D"], "correct_index": 0}],
        "model_name": "gemini-3.5-flash-lite",
        "trace": ["ok"],
    }
    cache.set(key, payload, now=10.0)
    hit = cache.get(key, now=30.0)
    assert hit is not None
    # Mutating returned copy must not corrupt cached copy
    hit["questions"][0]["options"].append("MUTATED")
    hit2 = cache.get(key, now=40.0)
    assert hit2 and len(hit2["questions"][0]["options"]) == 4
    # Expired after TTL
    assert cache.get(key, now=80.0) is None


def test_backoff_retries_transient_and_fails_fast_on_quota() -> None:
    sleeps: List[float] = []
    calls = {"n": 0}

    def _flaky() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("503 UNAVAILABLE: service overloaded")
        return "ok"

    assert invoke_with_backoff(_flaky, max_attempts=3, base_delay=0.5, sleep_fn=sleeps.append) == "ok"
    assert calls["n"] == 3 and len(sleeps) == 2

    # Hard/daily quota error must NOT retry
    quota_calls = {"n": 0}

    def _quota() -> str:
        quota_calls["n"] += 1
        raise RuntimeError("429 RESOURCE_EXHAUSTED: You exceeded your current quota per day")

    with pytest.raises(QuotaExceededError):
        invoke_with_backoff(_quota, max_attempts=3, sleep_fn=sleeps.append)
    assert quota_calls["n"] == 1

    # Always-failing transient error raises TransientAPIError after max attempts
    with pytest.raises(TransientAPIError):
        invoke_with_backoff(
            lambda: (_ for _ in ()).throw(RuntimeError("504 Deadline exceeded")),
            max_attempts=2,
            sleep_fn=sleeps.append,
        )

    assert classify_gemini_error(RuntimeError("404 NOT_FOUND model"))[0] == "model_not_found"
    assert classify_gemini_error(RuntimeError("API_KEY_INVALID"))[0] == "auth"


def test_request_validation_bounds() -> None:
    with pytest.raises(QuizGenerationError, match="too short"):
        validate_generation_request("tiny", "easy", 3)
    with pytest.raises(QuizGenerationError, match="between"):
        validate_generation_request("A" * 200, "easy", 99)
    with pytest.raises(QuizGenerationError, match="120 characters"):
        validate_generation_request("A" * 200, "easy", 5, "T" * 130)


# ----------------------------------------------------------------------
# 8. Idempotent Submissions, Concurrency Controls & 20-Student Load Test
# ----------------------------------------------------------------------
def test_duplicate_submission_prevented_by_token(tmp_path: Path) -> None:
    db = Database(db_path=tmp_path / "idempotent.db")
    ok, _, user = db.create_user("Riya Sen", "riya_s", "riya@college.edu", "Study2026")
    assert ok and user
    quiz_id = db.create_quiz(
        user_id=user["id"],
        title="Idempotency Quiz",
        difficulty="easy",
        time_limit_minutes=5,
        source=SOURCE_SAMPLE,
        questions=get_sample_preview_questions("easy", 3),
    )
    quiz = db.get_quiz_with_questions(user["id"], quiz_id)
    assert quiz
    answers = {q["id"]: q["correct_index"] for q in quiz["questions"]}
    token = "tok-double-submit-001"

    def _submit_same(_: int) -> int:
        return db.save_attempt(
            user_id=user["id"],
            quiz_id=quiz_id,
            answers=answers,
            time_taken_seconds=42,
            started_at="2026-12-23 05:30:00",
            submission_token=token,
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        returned_ids = list(pool.map(_submit_same, range(6)))

    assert len(set(returned_ids)) == 1
    assert len(db.get_user_attempts(user["id"])) == 1
    assert db.get_attempt_by_submission_token(user["id"], token) == returned_ids[0]


def test_concurrency_coordinator_caps_slots_and_blocks_duplicates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    monkeypatch.setenv("GEMINI_MAX_CONCURRENT_REQUESTS", "2")
    monkeypatch.setenv("GEMINI_QUEUE_TIMEOUT_SECONDS", "2")
    monitor = APIUsageMonitor()
    coord = ConcurrencyCoordinator(monitor)

    # Same user duplicate in-flight blocked immediately
    with coord.acquire(user_id=101, queue_timeout_seconds=1.0):
        with pytest.raises(DuplicateRequestError):
            with coord.acquire(user_id=101, queue_timeout_seconds=0.5):
                pass

    # Cap concurrent slots across 6 distinct students to max=2
    def _work(uid: int) -> None:
        with coord.acquire(user_id=uid, queue_timeout_seconds=3.0):
            time.sleep(0.08)

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(_work, range(6)))

    snap = monitor.snapshot()
    assert snap["peak_in_flight"] <= 2
    assert snap["active_in_flight"] == 0
    assert snap["duplicate_inflight"] == 1

    # Queue timeout raised cleanly when slots stay occupied
    hold_started = __import__("threading").Event()
    release = __import__("threading").Event()

    def _holder(uid: int) -> None:
        with coord.acquire(user_id=uid, queue_timeout_seconds=2.0):
            hold_started.set()
            release.wait(timeout=2.0)

    with ThreadPoolExecutor(max_workers=3) as pool:
        f1 = pool.submit(_holder, 201)
        f2 = pool.submit(_holder, 202)
        time.sleep(0.08)
        with pytest.raises(ConcurrencyLimitError):
            with coord.acquire(user_id=203, queue_timeout_seconds=0.2):
                pass
        release.set()
        f1.result()
        f2.result()


def test_sqlite_lock_retry_recovers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import sqlite3

    db = Database(db_path=tmp_path / "retry.db")
    calls = {"n": 0}

    def _flaky_write(conn: sqlite3.Connection) -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise sqlite3.OperationalError("database is locked")
        return "recovered"

    result = db._run_write(_flaky_write)
    assert result == "recovered"
    assert calls["n"] == 3


def test_documents_listing_omits_text_when_requested(tmp_path: Path) -> None:
    db = Database(db_path=tmp_path / "docs_light.db")
    ok, _, user = db.create_user("Doc User", "docuser", "doc@college.edu", "Study2026")
    assert ok and user
    doc_id = db.save_document(
        user["id"], "big.txt", "txt", 5000, None, "Paragraph " * 200, "sha-big"
    )
    meta_only = db.get_user_documents(user["id"], include_text=False)
    assert len(meta_only) == 1
    assert "extracted_text" not in meta_only[0]
    full = db.get_document(user["id"], doc_id)
    assert full is not None and len(full["extracted_text"]) > 1000


def test_twenty_concurrent_students_end_to_end_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time

    monkeypatch.setenv("GEMINI_MAX_CONCURRENT_REQUESTS", "4")
    monkeypatch.setenv("GEMINI_QUEUE_TIMEOUT_SECONDS", "5")
    monkeypatch.setenv("GEMINI_USER_RPM", "5")
    monkeypatch.setenv("GEMINI_USER_COOLDOWN_SECONDS", "0")
    monkeypatch.setenv("GEMINI_GLOBAL_RPM", "30")

    db = Database(db_path=tmp_path / "twenty_students.db")
    monitor = APIUsageMonitor()
    coord = ConcurrencyCoordinator(monitor)
    sample_qs = get_sample_preview_questions("medium", 4)
    sample_txt = (SAMPLE_DOCS_DIR / "machine_learning_notes.txt").read_bytes()

    def _simulate_student(idx: int) -> dict:
        # Mix local & Google accounts
        if idx % 2 == 0:
            ok, _, u = db.create_user(
                f"Local Student {idx}",
                f"local_{idx}",
                f"local{idx}@college.edu",
                f"QuizPass{idx:02d}",
            )
        else:
            ok, _, u = db.get_or_create_google_user(
                google_sub=f"gsub-{idx}",
                email=f"gstudent{idx}@college.edu",
                full_name=f"Google Student {idx}",
                email_verified=True,
            )
        assert ok and u

        # Upload & extract document concurrently
        extracted = process_uploaded_bytes(f"notes_{idx}.txt", sample_txt)
        doc_id = db.save_document(
            u["id"],
            extracted.filename,
            extracted.file_type,
            extracted.file_size_bytes,
            extracted.page_count,
            extracted.text,
            extracted.sha256_hash,
        )

        # Simulate controlled AI generation where student #7 hits quota exhaustion
        ai_failed = False
        try:
            with coord.acquire(user_id=u["id"], queue_timeout_seconds=5.0):
                time.sleep(0.02)
                if idx == 7:
                    monitor.inc("quota_errors")
                    raise QuotaExceededError("Simulated Gemini quota exceeded.")
                monitor.inc("succeeded")
        except QuotaExceededError:
            ai_failed = True

        if ai_failed:
            return {"idx": idx, "user_id": u["id"], "ai_failed": True, "score": None}

        quiz_id = db.create_quiz(
            user_id=u["id"],
            document_id=doc_id,
            title=f"Student {idx} Quiz",
            difficulty="medium",
            time_limit_minutes=5,
            source=SOURCE_GEMINI,
            questions=sample_qs,
            model_name="gemini-3.5-flash-lite",
        )
        quiz = db.get_quiz_with_questions(u["id"], quiz_id)
        assert quiz

        # Answer differently per student & submit with idempotency token
        correct_target = (idx % 4) + 1
        answers = {}
        for pos, q in enumerate(quiz["questions"]):
            answers[q["id"]] = (
                q["correct_index"] if pos < correct_target else (q["correct_index"] + 1) % 4
            )
        tok = f"token-student-{idx}"
        att_id = db.save_attempt(
            u["id"],
            quiz_id,
            answers,
            time_taken_seconds=25 + idx,
            started_at="2026-12-23 05:45:00",
            submission_token=tok,
        )
        # Replay same submission token -> must NOT duplicate
        att_id_replay = db.save_attempt(
            u["id"],
            quiz_id,
            answers,
            time_taken_seconds=25 + idx,
            started_at="2026-12-23 05:45:00",
            submission_token=tok,
        )
        assert att_id == att_id_replay
        details = db.get_attempt_details(u["id"], att_id)
        assert details and details["score"] == correct_target
        return {
            "idx": idx,
            "user_id": u["id"],
            "ai_failed": False,
            "score": details["score"],
            "doc_id": doc_id,
            "attempt_id": att_id,
        }

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(_simulate_student, range(20)))

    failed = [r for r in results if r["ai_failed"]]
    succeeded = [r for r in results if not r["ai_failed"]]
    assert len(failed) == 1 and failed[0]["idx"] == 7
    assert len(succeeded) == 19

    # Strict cross-user isolation check
    first = succeeded[0]
    second = succeeded[1]
    assert db.get_document(second["user_id"], first["doc_id"]) is None
    assert db.get_attempt_details(second["user_id"], first["attempt_id"]) is None
    assert len(db.get_user_attempts(first["user_id"])) == 1
    assert monitor.snapshot()["peak_in_flight"] <= 4
    assert monitor.snapshot()["active_in_flight"] == 0
    assert monitor.snapshot()["quota_errors"] == 1


# ----------------------------------------------------------------------
# 9. Free Local AI (Ollama) & Unified Provider Manager
# ----------------------------------------------------------------------
def test_local_ai_unavailable_raises_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    # Point to an unused local port so probe fails immediately without touching Ollama
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:19999")
    status = get_local_ai_status(timeout=0.4)
    assert status["available"] is False
    assert "Ollama" in status["reason"]

    with pytest.raises(LocalAIUnavailableError, match="Ollama"):
        generate_quiz_with_local_ai(
            "Supervised learning trains models on labeled examples and generalizes to unseen test data.",
            difficulty="easy",
            num_questions=3,
        )


def test_local_ai_generation_and_auto_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    import json
    import httpx
    import src.provider_manager as pm

    quiz_cache.clear()
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    monkeypatch.setenv("LOCAL_AI_MODEL", "qwen2.5:3b")

    sample_json = json.dumps(
        {
            "questions": [
                {
                    "question": "What does supervised learning use during training?",
                    "options": ["Labeled examples", "Only noise", "No inputs", "Random logs"],
                    "correct_index": 0,
                    "explanation": "Supervised learning maps labeled inputs to known outputs.",
                    "topic": "ML Basics",
                    "difficulty": "easy",
                },
                {
                    "question": "Which set measures unbiased final generalization?",
                    "options": ["Test set", "Training set", "Temp cache", "HTML template"],
                    "correct_index": 0,
                    "explanation": "The held-out test set evaluates unseen data performance.",
                    "topic": "Evaluation",
                    "difficulty": "easy",
                },
                {
                    "question": "What issue happens when a model memorizes noise?",
                    "options": ["Overfitting", "Underfitting", "Normalization", "Batching"],
                    "correct_index": 0,
                    "explanation": "Overfitting causes high training accuracy and poor validation accuracy.",
                    "topic": "Generalization",
                    "difficulty": "easy",
                },
            ]
        }
    )

    class _FakeResponse:
        def __init__(self, status_code: int, payload: dict) -> None:
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self) -> dict:
            return self._payload

    class _FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> "_FakeClient":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def get(self, url: str) -> _FakeResponse:
            return _FakeResponse(200, {"models": [{"name": "qwen2.5:3b"}]})

        def post(self, url: str, json: dict) -> _FakeResponse:
            return _FakeResponse(200, {"message": {"content": sample_json}})

    monkeypatch.setattr(httpx, "Client", _FakeClient)

    doc_text = (SAMPLE_DOCS_DIR / "machine_learning_notes.txt").read_text(encoding="utf-8")

    # Direct Local AI generation works with zero Gemini API key
    local_res = generate_quiz(
        document_text=doc_text,
        difficulty="easy",
        num_questions=3,
        provider=PROVIDER_LOCAL,
        user_id=501,
    )
    assert local_res["source"] == SOURCE_LOCAL
    assert local_res["model_name"] == "qwen2.5:3b"
    assert len(local_res["questions"]) == 3
    assert local_res["fallback_used"] is False

    # Auto mode falls back transparently to Local AI when Gemini hits QuotaExceededError
    monkeypatch.setattr(pm, "is_openrouter_configured", lambda: False)
    monkeypatch.setattr(pm, "is_freellmapi_configured", lambda: False)
    monkeypatch.setattr(pm, "is_gemini_configured", lambda: True)

    def _raise_quota(*args: Any, **kwargs: Any) -> dict:
        raise QuotaExceededError("Quota exhausted")

    monkeypatch.setattr(pm, "generate_quiz_with_gemini", _raise_quota)
    fb_res = generate_quiz(
        document_text=doc_text,
        difficulty="easy",
        num_questions=3,
        provider=PROVIDER_AUTO,
        user_id=502,
        bypass_cache=True,
        allow_local_fallback=True,
    )
    assert fb_res["source"] == SOURCE_LOCAL
    assert fb_res["fallback_used"] is True
    assert any("provider_fallback" in step for step in fb_res["trace"])


def test_provider_manager_never_fakes_when_all_down(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.provider_manager as pm

    monkeypatch.setattr(pm, "is_openrouter_configured", lambda: False)
    monkeypatch.setattr(pm, "is_freellmapi_configured", lambda: False)
    monkeypatch.setattr(pm, "is_gemini_configured", lambda: False)
    monkeypatch.setattr(
        pm,
        "get_local_ai_status",
        lambda timeout=1.2: {"available": False, "reason": "Ollama not running"},
    )
    with pytest.raises(QuizGenerationError, match="No live AI provider"):
        generate_quiz(
            document_text="A" * 200,
            difficulty="medium",
            num_questions=3,
            provider=PROVIDER_AUTO,
        )


def test_quizzes_source_migration_allows_local_ai(tmp_path: Path) -> None:
    db = Database(db_path=tmp_path / "local_ai_source.db")
    ok, _, user = db.create_user("Local Tester", "local_t", "localt@college.edu", "Study2026")
    assert ok and user
    quiz_id = db.create_quiz(
        user_id=user["id"],
        title="Ollama Local Quiz",
        difficulty="medium",
        time_limit_minutes=5,
        source=SOURCE_LOCAL,
        questions=get_sample_preview_questions("medium", 3),
        model_name="qwen2.5:3b",
    )
    saved = db.get_quiz_with_questions(user["id"], quiz_id)
    assert saved is not None and saved["source"] == SOURCE_LOCAL


# ----------------------------------------------------------------------
# 10. Gemini API Optimization: Prompt Compression, Shared Pool & Fair Queue
# ----------------------------------------------------------------------
def test_prompt_token_compression_and_focus() -> None:
    boilerplate = "Confidential Lecture Notes - Do Not Redistribute\n"
    raw = (
        "--- Page 1 ---\n"
        + boilerplate
        + "Introduction to databases and normalization rules.\n\n"
        + "--- Page 2 ---\n"
        + boilerplate
        + "Overfitting happens when a model memorizes random training noise and fails on validation data.\n\n"
        + "--- Page 3 ---\n"
        + boilerplate
        + "SQL indexing speeds up SELECT queries using B-tree structures.\n\n"
        + "--- Page 4 ---\n"
        + boilerplate
        + "Unrelated filler paragraph about campus cafeteria hours and sports schedules. " * 20
    )
    compressed = compress_document_for_prompt(raw, topic_focus="overfitting validation", max_chars=400)
    assert "--- Page" not in compressed
    assert "Do Not Redistribute" not in compressed
    assert "Overfitting happens" in compressed
    assert len(compressed) <= 400
    assert len(compressed) < len(raw) * 0.35


def test_persistent_pool_full_and_partial_reuse_saves_api_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import src.ai_generator as ag

    quiz_cache.clear()
    rate_limiter.reset()
    api_monitor.reset()
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-for-mocked-llm")
    monkeypatch.setenv("GEMINI_USER_COOLDOWN_SECONDS", "0")
    monkeypatch.setenv("GEMINI_USER_RPM", "20")
    monkeypatch.setenv("GEMINI_GLOBAL_RPM", "50")

    db = Database(db_path=tmp_path / "pool.db")
    call_log: List[int] = []

    class _CountingStubLLM:
        def __init__(self, **kwargs: Any) -> None:
            pass

        def with_structured_output(self, schema: Any) -> "_CountingStubLLM":
            return self

        def invoke(self, messages: List[Any]) -> QuizPayload:
            text = str(messages)
            # Determine how many NEW questions were requested from prompt
            import re
            m = re.search(r"Generate\s+(\d+)\s+NEW", text)
            n = int(m.group(1)) if m else 4
            call_log.append(n)
            offset = sum(call_log)
            return QuizPayload(
                questions=[
                    GeneratedMCQ(
                        question=f"Unique ML concept question number {offset * 10 + i}?",
                        options=[f"Correct {i}", f"Wrong A {i}", f"Wrong B {i}", f"Wrong C {i}"],
                        correct_index=0,
                        explanation="Grounded explanation.",
                        topic="ML",
                        difficulty="medium",
                    )
                    for i in range(n)
                ]
            )

    monkeypatch.setattr(ag, "ChatGoogleGenerativeAI", _CountingStubLLM)
    doc_text = (SAMPLE_DOCS_DIR / "machine_learning_notes.txt").read_text(encoding="utf-8")

    # Student 1 asks for 4 questions -> 1 Gemini API call requesting 4
    r1 = ag.generate_quiz_with_gemini(
        doc_text, difficulty="medium", num_questions=4, user_id=1, db=db
    )
    assert len(r1["questions"]) == 4
    assert r1["cached"] is False
    assert call_log == [4]

    # Simulate server restart by clearing in-memory cache completely!
    quiz_cache.clear()

    # Student 2 uploads same content (even extra whitespace) & asks for 4 -> 0 API calls!
    r2 = ag.generate_quiz_with_gemini(
        doc_text + "\n\n  ", difficulty="medium", num_questions=4, user_id=2, db=db
    )
    assert len(r2["questions"]) == 4
    assert r2["cached"] is True
    assert call_log == [4]  # STILL only 1 API call total!

    # Student 3 asks for 5 questions -> reuses 4 from pool, requests ONLY 1 delta question!
    quiz_cache.clear()
    r3 = ag.generate_quiz_with_gemini(
        doc_text, difficulty="medium", num_questions=5, user_id=3, db=db
    )
    assert len(r3["questions"]) == 5
    assert r3["partial_reused"] == 4
    assert call_log == [4, 1]  # Delta batch of 1 instead of 5!

    stats = db.get_question_cache_stats()
    assert stats["total_cached_questions"] == 5
    assert stats["total_reuses"] >= 8
    snap = api_monitor.snapshot()
    assert snap["estimated_api_calls_saved"] >= 1
    assert snap["estimated_tokens_saved"] > 0


def test_zero_api_calls_during_quiz_evaluation(tmp_path: Path) -> None:
    api_monitor.reset()
    db = Database(db_path=tmp_path / "zero_eval.db")
    ok, _, user = db.create_user("Eval User", "eval_u", "eval@college.edu", "Study2026")
    assert ok and user
    quiz_id = db.create_quiz(
        user_id=user["id"],
        title="Local Eval Quiz",
        difficulty="easy",
        time_limit_minutes=5,
        source=SOURCE_GEMINI,
        questions=get_sample_preview_questions("easy", 4),
        model_name="gemini-3.5-flash-lite",
    )
    quiz = db.get_quiz_with_questions(user["id"], quiz_id)
    assert quiz
    before = api_monitor.snapshot()["total_requests"]
    answers = {q["id"]: q["correct_index"] for q in quiz["questions"]}
    att_id = db.save_attempt(
        user["id"], quiz_id, answers, time_taken_seconds=22, started_at="2026-12-23 13:00:00", submission_token="zero-eval-tok"
    )
    after = api_monitor.snapshot()["total_requests"]
    assert after == before  # 0 AI API calls used for evaluation!
    details = db.get_attempt_details(user["id"], att_id)
    assert details and details["percentage"] == 100.0


def test_fair_background_queue_and_15_students_api_savings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time
    import src.ai_generator as ag
    import src.job_queue as jq

    quiz_cache.clear()
    rate_limiter.reset()
    api_monitor.reset()
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-for-15-students")
    monkeypatch.setenv("GEMINI_USER_COOLDOWN_SECONDS", "0")
    monkeypatch.setenv("GEMINI_USER_RPM", "10")
    monkeypatch.setenv("GEMINI_GLOBAL_RPM", "50")

    api_calls = {"count": 0}
    lock = __import__("threading").Lock()

    class _SlowStubLLM:
        def __init__(self, **kwargs: Any) -> None:
            pass

        def with_structured_output(self, schema: Any) -> "_SlowStubLLM":
            return self

        def invoke(self, messages: List[Any]) -> QuizPayload:
            time.sleep(0.08)
            with lock:
                api_calls["count"] += 1
            return QuizPayload(
                questions=[
                    GeneratedMCQ(
                        question=f"Shared study notes question {i}?",
                        options=[f"Right {i}", f"W1 {i}", f"W2 {i}", f"W3 {i}"],
                        correct_index=0,
                        explanation="Explanation.",
                        topic="Notes",
                        difficulty="easy",
                    )
                    for i in range(4)
                ]
            )

    monkeypatch.setattr(ag, "ChatGoogleGenerativeAI", _SlowStubLLM)

    db = Database(db_path=tmp_path / "queue_15.db")
    queue = FairQuizJobQueue(max_workers=3)
    doc_text = (SAMPLE_DOCS_DIR / "machine_learning_notes.txt").read_text(encoding="utf-8")

    # Seed 15 students with the same document content
    users = []
    for i in range(15):
        ok, _, u = db.create_user(f"S{i}", f"suser_{i}", f"s{i}@college.edu", f"Pass{i:04d}")
        assert ok and u
        doc_id = db.save_document(u["id"], f"rename_{i}.txt", "txt", len(doc_text), None, doc_text, f"h{i}")
        users.append((u, doc_id))

    # Student 0 generates first (populates pool with 1 real call)
    j0 = queue.enqueue(
        db=db,
        user_id=users[0][0]["id"],
        document_id=users[0][1],
        document_text=doc_text,
        title="Quiz 0",
        difficulty="easy",
        num_questions=4,
        topic_focus="",
        time_limit_minutes=5,
        provider="gemini",
    )
    # Duplicate immediate enqueue by same student is rejected cleanly
    with pytest.raises(DuplicateRequestError):
        queue.enqueue(
            db=db,
            user_id=users[0][0]["id"],
            document_id=users[0][1],
            document_text=doc_text,
            title="Dup Quiz 0",
            difficulty="easy",
            num_questions=4,
            topic_focus="",
            time_limit_minutes=5,
            provider="gemini",
        )

    deadline = time.time() + 5.0
    while time.time() < deadline:
        snap = queue.get_job(j0["job_id"], users[0][0]["id"])
        if snap and snap["status"] in ("completed", "failed"):
            break
        time.sleep(0.03)
    assert queue.get_job(j0["job_id"], users[0][0]["id"])["status"] == "completed"

    # Now remaining 14 students enqueue simultaneously -> ALL hit cache (0 extra API calls!)
    other_jobs = []
    for idx in range(1, 15):
        u, doc_id = users[idx]
        other_jobs.append(
            (
                u["id"],
                queue.enqueue(
                    db=db,
                    user_id=u["id"],
                    document_id=doc_id,
                    document_text=doc_text,
                    title=f"Quiz {idx}",
                    difficulty="easy",
                    num_questions=4,
                    topic_focus="",
                    time_limit_minutes=5,
                    provider="gemini",
                ),
            )
        )

    deadline = time.time() + 5.0
    while time.time() < deadline:
        statuses = [queue.get_job(j["job_id"], uid)["status"] for uid, j in other_jobs]
        if all(s in ("completed", "failed") for s in statuses):
            break
        time.sleep(0.03)

    # All 15 students succeeded with ONLY 1 Gemini API call total (14 saved = 93.3%!)
    assert all(queue.get_job(j["job_id"], uid)["status"] == "completed" for uid, j in other_jobs)
    assert api_calls["count"] == 1
    assert api_monitor.snapshot()["estimated_api_calls_saved"] == 14
    # Cross-user job isolation check
    assert queue.get_job(j0["job_id"], users[1][0]["id"]) is None


# ----------------------------------------------------------------------
# 11. NotebookLM Workspace: Notebooks, AI Chat & Learning Studio Tools
# ----------------------------------------------------------------------
def test_notebooks_chat_isolation_and_suggestions(tmp_path: Path) -> None:
    db = Database(db_path=tmp_path / "nb_chat.db")
    _, _, u1 = db.create_user("Maya", "maya_nb", "maya@college.edu", "Study2026")
    _, _, u2 = db.create_user("Rohan", "rohan_nb", "rohan@college.edu", "Study2026")
    assert u1 and u2

    nb1 = db.get_or_create_default_notebook(u1["id"])
    nb2_id = db.create_notebook(u1["id"], "OS Unit 1", "Operating systems notes")
    assert len(db.get_user_notebooks(u1["id"])) == 2
    # Cross-user notebook isolation
    assert db.get_notebook(u2["id"], nb1["id"]) is None
    assert db.get_notebook(u2["id"], nb2_id) is None

    db.add_chat_message(u1["id"], nb1["id"], "user", "What is overfitting?")
    db.add_chat_message(
        u1["id"],
        nb1["id"],
        "assistant",
        "Overfitting occurs when a model memorizes training noise [Source: ml.txt].",
        references=[{"filename": "ml.txt", "excerpt": "Overfitting happens..."}],
        source_provider="gemini_ai",
        model_name="gemini-3.5-flash-lite",
    )
    msgs = db.get_notebook_messages(u1["id"], nb1["id"])
    assert len(msgs) == 2 and msgs[1]["references"][0]["filename"] == "ml.txt"
    assert db.get_notebook_messages(u2["id"], nb1["id"]) == []

    sample_text = (SAMPLE_DOCS_DIR / "machine_learning_notes.txt").read_text(encoding="utf-8")
    doc_id = db.save_document(u1["id"], "ml.txt", "txt", len(sample_text), None, sample_text, "h-ml", notebook_id=nb1["id"])
    docs = db.get_documents_by_ids(u1["id"], [doc_id])
    assert len(docs) == 1
    assert db.get_documents_by_ids(u2["id"], [doc_id]) == []
    suggestions = get_suggested_questions(docs)
    assert len(suggestions) >= 3

    assert db.clear_notebook_messages(u1["id"], nb1["id"]) == 2
    assert db.get_notebook_messages(u1["id"], nb1["id"]) == []


def test_studio_artifacts_flashcards_mindmap_guide_infographic_slides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import src.studio_ai as sai

    db = Database(db_path=tmp_path / "studio.db")
    _, _, user = db.create_user("Studio User", "studio_u", "studio@college.edu", "Study2026")
    assert user
    nb = db.get_or_create_default_notebook(user["id"])
    sample_text = (SAMPLE_DOCS_DIR / "machine_learning_notes.txt").read_text(encoding="utf-8")
    doc_id = db.save_document(user["id"], "ml.txt", "txt", len(sample_text), None, sample_text, "h-s", notebook_id=nb["id"])
    docs = db.get_documents_by_ids(user["id"], [doc_id])

    calls = {"n": 0}

    class _FakeStudioLLM:
        def __init__(self, schema: Any = None) -> None:
            self._schema = schema

        def with_structured_output(self, schema: Any) -> "_FakeStudioLLM":
            return _FakeStudioLLM(schema=schema)

        def invoke(self, messages: Any) -> Any:
            calls["n"] += 1
            if self._schema is FlashcardsPayload:
                return FlashcardsPayload(
                    flashcards=[
                        FlashcardItem(front="What is overfitting?", back="Memorizing training noise.", topic="Generalization"),
                        FlashcardItem(front="What is F1-score?", back="Harmonic mean of precision & recall.", topic="Metrics"),
                    ]
                )
            if self._schema is MindMapPayload:
                return MindMapPayload(
                    central_topic="Machine Learning",
                    branches=[
                        MindMapBranch(title="Supervised", summary="Uses labeled data.", subtopics=["Classification", "Regression"]),
                        MindMapBranch(title="Unsupervised", summary="Finds structure.", subtopics=["Clustering", "PCA"]),
                        MindMapBranch(title="Evaluation", summary="Measures quality.", subtopics=["F1-score", "Confusion Matrix"]),
                        MindMapBranch(title="Regularization", summary="Controls complexity.", subtopics=["L1", "L2", "Dropout"]),
                    ],
                )
            if self._schema is StudyGuidePayload:
                return StudyGuidePayload(
                    title="ML Study Guide",
                    chapter_summary="Covers core paradigms, preprocessing, and evaluation.",
                    definitions=[DefinitionItem(term="Overfitting", definition="High variance fit to noise.")],
                    key_points=["Split train/val/test sets", "Use F1 for imbalanced classes"],
                    important_questions=["Compare L1 and L2 regularization."],
                    simple_explanation="Think of studying past exams by memorizing vs understanding.",
                )
            if self._schema is InfographicPayload:
                return InfographicPayload(
                    title="ML Pipeline Infographic",
                    subtitle="From raw data to evaluation",
                    core_concepts=["Supervised", "Unsupervised", "Reinforcement"],
                    process_flow=[
                        InfographicStep(step_title="Preprocess Data", detail="Clean and scale features."),
                        InfographicStep(step_title="Train Model", detail="Fit parameters on training split."),
                        InfographicStep(step_title="Evaluate", detail="Score on held-out test set."),
                    ],
                    comparisons=[
                        ComparisonPair(concept_a="Overfitting", point_a="High variance", concept_b="Underfitting", point_b="High bias")
                    ],
                )
            if self._schema is PresentationPayload:
                return PresentationPayload(
                    deck_title="Machine Learning Essentials",
                    slides=[
                        SlideItem(slide_number=1, title="Introduction", bullets=["Learns from data", "Handles unseen inputs"], visual_idea="ML Venn diagram", speaker_notes="Introduce ML clearly."),
                        SlideItem(slide_number=2, title="Evaluation", bullets=["Accuracy", "Precision & Recall", "F1-score"], visual_idea="Confusion matrix", speaker_notes="Explain metric trade-offs."),
                    ],
                )

            class _Resp:
                content = "Supervised learning trains on labeled pairs [Source: ml.txt]."

            return _Resp()

    import src.provider_manager as pm

    monkeypatch.setattr(pm, "build_llm_for_provider", lambda sk, mn=None: (_FakeStudioLLM(), "gemini-3.5-flash-lite"))
    monkeypatch.setattr(pm, "get_ordered_provider_candidates", lambda mode=None, allow_local_fallback=True: ("auto", ["gemini_ai"]))
    rate_limiter.reset()
    monkeypatch.setenv("GEMINI_USER_COOLDOWN_SECONDS", "0")
    monkeypatch.setenv("GEMINI_USER_RPM", "50")
    monkeypatch.setenv("GEMINI_GLOBAL_RPM", "50")

    # 1. Grounded AI chat
    chat_res = answer_document_question("What is supervised learning?", docs, provider="auto", user_id=user["id"])
    assert "labeled" in chat_res["answer"].lower() and len(chat_res["references"]) >= 1

    # 2. Flashcards + persistent Know / Need Revision update
    fc = generate_studio_artifact("flashcards", docs, nb["id"], user["id"], db)
    assert fc["cached"] is False and len(fc["content"]) == 2
    fc["content"][0]["status"] = "know"
    fc["content"][1]["status"] = "revise"
    assert db.update_studio_artifact_content(user["id"], fc["id"], fc["content"])
    fc_cached = generate_studio_artifact("flashcards", docs, nb["id"], user["id"], db)
    assert fc_cached["cached"] is True
    assert fc_cached["content"][0]["status"] == "know"
    assert fc_cached["content"][1]["status"] == "revise"

    # 3. Mind Map + SVG / Markdown export
    mm = generate_studio_artifact("mindmap", docs, nb["id"], user["id"], db)
    assert "<svg" in build_mindmap_svg(mm["content"])
    assert "Machine Learning" in build_mindmap_markdown(mm["content"])

    # 4. Study Guide + Markdown export
    sg = generate_studio_artifact("study_guide", docs, nb["id"], user["id"], db)
    assert "## Important Definitions" in build_study_guide_markdown(sg["content"])

    # 5. Infographic + standalone HTML export
    inf = generate_studio_artifact("infographic", docs, nb["id"], user["id"], db)
    inf_html = build_infographic_html(inf["content"], standalone=True)
    assert "<!doctype html>" in inf_html and "Process Flow" in inf_html

    # 6. Presentation + HTML / Markdown slide deck export
    pres = generate_studio_artifact("presentation", docs, nb["id"], user["id"], db)
    assert "Slide 1" in build_presentation_html(pres["content"])
    assert "## Slide 1:" in build_presentation_markdown(pres["content"])

    # Verify repeat flashcard load used cache (total calls = 1 chat + 5 studio = 6, NOT 7)
    assert calls["n"] == 6


# ----------------------------------------------------------------------
# 12. OpenRouter Integration (Primary AI Provider)
# ----------------------------------------------------------------------
def test_openrouter_json_cleanup_and_error_mapping() -> None:
    raw = '<think>internal reasoning</think>\n```json\n{"questions": [{"a": 1}]}\n```'
    assert _clean_json_text(raw) == '{"questions": [{"a": 1}]}'

    err_401 = _format_openrouter_http_error(401, "invalid key", "prime-intellect/intellect-4:free")
    assert isinstance(err_401, QuizGenerationError) and "OPENROUTER_API_KEY" in str(err_401)
    assert "sk-or-" not in str(err_401)

    err_429_temp = _format_openrouter_http_error(429, "temporarily rate-limited upstream", "prime-intellect/intellect-4:free")
    assert isinstance(err_429_temp, TransientAPIError)

    err_429_quota = _format_openrouter_http_error(429, "insufficient credits", "prime-intellect/intellect-4:free")
    assert isinstance(err_429_quota, QuotaExceededError)

    err_404 = _format_openrouter_http_error(404, "not found", "bad/model")
    assert "OPENROUTER_MODEL" in str(err_404)


def test_openrouter_primary_generation_caching_and_chat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    import httpx
    import src.provider_manager as pm
    import src.studio_ai as sai

    quiz_cache.clear()
    rate_limiter.reset()
    api_monitor.reset()
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key-not-real")
    monkeypatch.setenv("OPENROUTER_MODEL", "prime-intellect/intellect-4:free")
    monkeypatch.setenv("GEMINI_USER_COOLDOWN_SECONDS", "0")
    monkeypatch.setenv("GEMINI_USER_RPM", "20")
    monkeypatch.setenv("GEMINI_GLOBAL_RPM", "50")

    mcq_json = json.dumps(
        {
            "questions": [
                {
                    "question": "Which paradigm uses labeled training examples?",
                    "options": ["Supervised learning", "Clustering", "PCA", "Random walk"],
                    "correct_index": 0,
                    "explanation": "Supervised learning trains on labeled input-output pairs.",
                    "topic": "ML Paradigms",
                    "difficulty": "easy",
                },
                {
                    "question": "Which metric balances precision and recall?",
                    "options": ["F1-score", "MSE", "RMSE", "R-squared"],
                    "correct_index": 0,
                    "explanation": "F1-score is the harmonic mean of precision and recall.",
                    "topic": "Evaluation",
                    "difficulty": "easy",
                },
                {
                    "question": "What occurs when a model memorizes training noise?",
                    "options": ["Overfitting", "Underfitting", "Scaling", "Imputation"],
                    "correct_index": 0,
                    "explanation": "Overfitting causes high train accuracy and poor validation accuracy.",
                    "topic": "Generalization",
                    "difficulty": "easy",
                },
            ]
        }
    )

    http_calls = {"n": 0}

    class _FakeORResp:
        def __init__(self, content: str) -> None:
            self.status_code = 200
            self.text = ""
            self._data = {"choices": [{"message": {"content": content}}]}

        def json(self) -> dict:
            return self._data

    class _FakeORClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> "_FakeORClient":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def post(self, url: str, headers: dict, json: dict) -> _FakeORResp:
            http_calls["n"] += 1
            assert url.endswith("/chat/completions")
            assert headers["Authorization"].startswith("Bearer ")
            if "response_format" in json:
                return _FakeORResp(f"<think>plan</think>```json\n{mcq_json}\n```")
            return _FakeORResp("Supervised learning learns from labeled examples [Source: ml.txt].")

    monkeypatch.setattr(httpx, "Client", _FakeORClient)

    db = Database(db_path=tmp_path / "openrouter.db")
    doc_text = (SAMPLE_DOCS_DIR / "machine_learning_notes.txt").read_text(encoding="utf-8")

    # Explicit OpenRouter mode + standalone OpenRouter fallback when Gemini is absent
    monkeypatch.setattr(pm, "is_gemini_configured", lambda: False)
    summary = pm.get_providers_summary(timeout=0.2)
    assert summary["active_mode"] == "openrouter"
    assert "prime-intellect/intellect-4:free" in summary["active_label"]

    r1 = generate_quiz(doc_text, difficulty="easy", num_questions=3, provider=PROVIDER_OPENROUTER, user_id=701, db=db)
    assert r1["source"] == SOURCE_OPENROUTER
    assert r1["model_name"] == "prime-intellect/intellect-4:free"
    assert len(r1["questions"]) == 3
    assert http_calls["n"] == 1

    # Clearing in-memory cache still serves from persistent SQLite pool (0 extra HTTP calls!)
    quiz_cache.clear()
    r2 = generate_quiz(doc_text, difficulty="easy", num_questions=3, provider=PROVIDER_OPENROUTER, user_id=702, db=db)
    assert r2["cached"] is True and r2["source"] == SOURCE_OPENROUTER
    assert http_calls["n"] == 1

    # Document-based AI Chat uses OpenRouter cleanly in OpenRouter/Auto (when Gemini unset)
    chat_res = answer_document_question(
        "What is supervised learning?",
        [{"filename": "ml.txt", "extracted_text": doc_text}],
        provider="openrouter",
        user_id=703,
    )
    assert chat_res["source_provider"] == "openrouter_ai"
    assert "labeled" in chat_res["answer"].lower()
    assert http_calls["n"] == 2


# ----------------------------------------------------------------------
# 11. Dark-Modern Interactive Studio Widgets & Streaming Chat Guard
# ----------------------------------------------------------------------
def test_flashcard_flip_and_interactive_mindmap_renderers() -> None:
    from src.studio_renderers import build_flashcard_flip_html, build_interactive_mindmap_html

    fc_html = build_flashcard_flip_html(
        front="What is <Overfitting>?",
        back="Memorizing training noise instead of generalizing.",
        topic="ML Basics",
        card_pos_label="1/6",
        status_label="Need Revision",
    )
    assert "rotateY(180deg)" in fc_html
    assert "What is &lt;Overfitting&gt;?" in fc_html
    assert "Memorizing training noise" in fc_html
    assert "Need Revision" in fc_html
    assert "1/6" in fc_html

    mm_html = build_interactive_mindmap_html(
        {
            "central_topic": "Machine Learning",
            "branches": [
                {"title": "Supervised", "summary": "Labeled data", "subtopics": ["Regression", "Classification"]},
                {"title": "Unsupervised", "summary": "Unlabeled data", "subtopics": ["Clustering"]},
            ],
        }
    )
    assert "zoom" in mm_html.lower()
    assert "Reset" in mm_html
    assert "Machine Learning" in mm_html
    assert "Supervised" in mm_html
    assert "Clustering" in mm_html


def test_openrouter_stream_strips_think_and_guards_telemetry(monkeypatch: pytest.MonkeyPatch) -> None:
    import json
    import httpx
    from src.openrouter_ai import OpenRouterChatAdapter
    from src.studio_ai import stream_guarded_chat

    rate_limiter.reset()
    api_monitor.reset()
    monkeypatch.setenv("GEMINI_USER_COOLDOWN_SECONDS", "0")
    monkeypatch.setenv("GEMINI_USER_RPM", "20")
    monkeypatch.setenv("GEMINI_GLOBAL_RPM", "50")

    sse_lines = [
        'data: ' + json.dumps({"choices": [{"delta": {"content": "<think>internal"}}]}),
        'data: ' + json.dumps({"choices": [{"delta": {"content": " reasoning</think>Hello "}}]}),
        'data: ' + json.dumps({"choices": [{"delta": {"content": "<think>skip</think>world!"}}]}),
        "data: [DONE]",
    ]

    class _FakeStreamResp:
        status_code = 200

        def __enter__(self) -> "_FakeStreamResp":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def iter_lines(self):
            for line in sse_lines:
                yield line

    class _FakeStreamClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> "_FakeStreamClient":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def stream(self, method: str, url: str, headers: dict, json: dict) -> _FakeStreamResp:
            assert method == "POST" and json.get("stream") is True
            return _FakeStreamResp()

    monkeypatch.setattr(httpx, "Client", _FakeStreamClient)

    adapter = OpenRouterChatAdapter(model="prime-intellect/intellect-4:free", api_key="fake-key")
    tokens = list(stream_guarded_chat(adapter, "openrouter_ai", [{"role": "user", "content": "Hi"}], user_id=88))
    combined = "".join(tokens)
    assert combined == "Hello world!"
    assert "internal" not in combined
    assert "skip" not in combined
    snap = api_monitor.snapshot()
    assert snap["total_requests"] == 1
    assert snap["succeeded"] == 1
    assert snap["active_in_flight"] == 0


# ----------------------------------------------------------------------
# 12. Centralized Dual-Provider Manager (Gemini Primary -> OpenRouter Fallback)
# ----------------------------------------------------------------------
def test_provider_manager_mode_env_and_gemini_primary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import src.provider_manager as pm
    from src.config import get_ai_provider_mode

    monkeypatch.setenv("AI_PROVIDER_MODE", "openrouter")
    assert get_ai_provider_mode() == "openrouter"
    assert pm.get_effective_provider_mode(None) == "openrouter"
    assert pm.get_effective_provider_mode("gemini") == "gemini"

    monkeypatch.setenv("AI_PROVIDER_MODE", "bogus_value")
    assert get_ai_provider_mode() == "auto"

    # When Gemini, OpenRouter, and FreeLLMAPI are configured, verify full fallback order
    monkeypatch.setenv("GEMINI_API_KEY", "test-gem-secret-key-123456")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-or-secret-key-789012")
    monkeypatch.setenv("FREELLMAPI_API_KEY", "test-fl-secret-key-345678")
    monkeypatch.setenv("FREELLMAPI_BASE_URL", "http://127.0.0.1:31415/v1")
    monkeypatch.setenv("AI_PROVIDER_MODE", "auto")
    monkeypatch.setattr(
        pm,
        "get_local_ai_status",
        lambda timeout=0.8: {"available": True, "selected_model": "qwen2.5:3b", "models": ["qwen2.5:3b"], "base_url": "http://127.0.0.1:11434", "model_installed": True, "reason": ""},
    )

    summary = pm.get_providers_summary(timeout=0.2)
    assert summary["active_mode"] == "gemini"
    assert summary["gemini"]["role"] == "Primary"
    assert summary["openrouter"]["role"] == "Automatic Fallback"
    eff, cands = pm.get_ordered_provider_candidates("auto", allow_local_fallback=False)
    assert eff == "auto"
    assert cands == [SOURCE_GEMINI, SOURCE_OPENROUTER, SOURCE_FREELLMAPI]

    # Full 4-provider automatic fallback order: Gemini -> OpenRouter -> FreeLLMAPI -> Ollama
    _, cands_all = pm.get_ordered_provider_candidates("auto", allow_local_fallback=True)
    assert cands_all == [SOURCE_GEMINI, SOURCE_OPENROUTER, SOURCE_FREELLMAPI, SOURCE_LOCAL]

    # Explicit single-provider selection returns ONLY that provider
    assert pm.get_ordered_provider_candidates("gemini")[1] == [SOURCE_GEMINI]
    assert pm.get_ordered_provider_candidates("openrouter")[1] == [SOURCE_OPENROUTER]
    assert pm.get_ordered_provider_candidates("freellmapi")[1] == [SOURCE_FREELLMAPI]
    assert pm.get_ordered_provider_candidates("local")[1] == [SOURCE_LOCAL]


def test_auto_fallback_gemini_to_openrouter_for_mcq_and_explicit_modes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import src.provider_manager as pm

    pm.clear_recent_ai_logs()
    rate_limiter.reset()
    api_monitor.reset()
    quiz_cache.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "secret-gem-key-abc12345")
    monkeypatch.setenv("OPENROUTER_API_KEY", "secret-or-key-xyz98765")
    monkeypatch.setenv("GEMINI_USER_COOLDOWN_SECONDS", "30")  # ensures fallback skips double cooldown!
    monkeypatch.setenv("AI_PROVIDER_MODE", "auto")

    calls: List[tuple[str, bool]] = []
    sample_qs = get_sample_preview_questions("easy", 3)

    def _gem_fail(*args: Any, **kwargs: Any) -> dict:
        calls.append(("gemini", bool(kwargs.get("_skip_rate_limit", False))))
        raise QuotaExceededError("429 Quota exhausted for secret-gem-key-abc12345")

    def _or_ok(*args: Any, **kwargs: Any) -> dict:
        calls.append(("openrouter", bool(kwargs.get("_skip_rate_limit", False))))
        return {
            "questions": sample_qs,
            "model_name": "prime-intellect/intellect-4:free",
            "trace": ["openrouter_ok"],
            "attempts": 1,
            "cached": False,
        }

    monkeypatch.setattr(pm, "generate_quiz_with_gemini", _gem_fail)
    monkeypatch.setattr(pm, "generate_quiz_with_openrouter", _or_ok)

    doc_text = (SAMPLE_DOCS_DIR / "machine_learning_notes.txt").read_text(encoding="utf-8")

    # Auto mode: Gemini fails with quota -> seamlessly falls back to OpenRouter
    res = pm.generate_quiz(doc_text, difficulty="easy", num_questions=3, provider="auto", user_id=901)
    assert res["source"] == SOURCE_OPENROUTER
    assert res["fallback_used"] is True
    assert calls == [("gemini", False), ("openrouter", True)]
    assert any("provider_fallback" in s for s in res["trace"])

    # Logs must record fallback AND redact API keys completely!
    logs = pm.get_recent_ai_logs(10)
    assert any(l["status"] == "fallback" and l["provider"] == SOURCE_GEMINI for l in logs)
    assert any(l["status"] == "ok" and l["provider"] == SOURCE_OPENROUTER and l["fallback_used"] for l in logs)
    assert all("secret-gem-key-abc12345" not in l["detail"] for l in logs)

    # Explicit Gemini mode: MUST raise Gemini error without falling back to OpenRouter
    calls.clear()
    with pytest.raises(QuotaExceededError):
        pm.generate_quiz(doc_text, difficulty="easy", num_questions=3, provider="gemini", user_id=902)
    assert calls == [("gemini", False)]

    # Explicit OpenRouter mode: MUST call OpenRouter directly without touching Gemini
    calls.clear()
    or_res = pm.generate_quiz(doc_text, difficulty="easy", num_questions=3, provider="openrouter", user_id=903)
    assert or_res["source"] == SOURCE_OPENROUTER
    assert or_res["fallback_used"] is False
    assert calls == [("openrouter", False)]


def test_chat_streaming_and_all_studio_tools_fallback_to_openrouter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import src.provider_manager as pm
    from langchain_core.messages import AIMessage
    from src.studio_ai import (
        FlashcardItem,
        FlashcardsPayload,
        InfographicPayload,
        InfographicStep,
        ComparisonPair,
        MindMapBranch,
        MindMapPayload,
        PresentationPayload,
        SlideItem,
        StudyGuidePayload,
        DefinitionItem,
        answer_document_question,
        generate_studio_artifact,
        stream_chat_with_fallback,
    )

    pm.clear_recent_ai_logs()
    rate_limiter.reset()
    api_monitor.reset()
    monkeypatch.setenv("GEMINI_API_KEY", "gem-key-never-leak-999")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key-never-leak-888")
    monkeypatch.setenv("GEMINI_USER_COOLDOWN_SECONDS", "30")  # verify single rate slot covers fallback
    monkeypatch.setenv("GEMINI_USER_RPM", "20")
    monkeypatch.setenv("GEMINI_GLOBAL_RPM", "50")

    class _FailingGeminiLLM:
        def invoke(self, messages: Any) -> Any:
            raise TransientAPIError("503 Gemini service temporarily unavailable")

        def stream(self, messages: Any):
            raise TransientAPIError("503 Gemini stream unavailable")
            yield ""  # pragma: no cover

        def with_structured_output(self, schema: Any) -> "_FailingGeminiLLM":
            return self

    class _WorkingOpenRouterLLM:
        def __init__(self, schema: Any = None) -> None:
            self._schema = schema

        def with_structured_output(self, schema: Any) -> "_WorkingOpenRouterLLM":
            return _WorkingOpenRouterLLM(schema=schema)

        def invoke(self, messages: Any) -> Any:
            if self._schema is FlashcardsPayload:
                return FlashcardsPayload(
                    flashcards=[FlashcardItem(front="Q1", back="A1", topic="ML")]
                )
            if self._schema is MindMapPayload:
                return MindMapPayload(
                    central_topic="ML",
                    branches=[MindMapBranch(title="Core", summary="Basics", subtopics=["Supervised"])],
                )
            if self._schema is StudyGuidePayload:
                return StudyGuidePayload(
                    title="ML Guide",
                    chapter_summary="Summary text.",
                    definitions=[DefinitionItem(term="ML", definition="Machine learning.")],
                    key_points=["Point 1"],
                    important_questions=["What is ML?"],
                    simple_explanation="Learning from examples.",
                )
            if self._schema is InfographicPayload:
                return InfographicPayload(
                    title="ML Visual",
                    subtitle="Overview",
                    core_concepts=["Data"],
                    process_flow=[InfographicStep(step_title="Train", detail="Fit model")],
                    comparisons=[ComparisonPair(concept_a="Train", point_a="Fit", concept_b="Test", point_b="Eval")],
                )
            if self._schema is PresentationPayload:
                return PresentationPayload(
                    deck_title="ML Deck",
                    slides=[SlideItem(slide_number=1, title="Intro", bullets=["A"], visual_idea="Chart", speaker_notes="Notes")],
                )
            return AIMessage(content="Grounded fallback reply [Source: ml.txt].")

        def stream(self, messages: Any):
            yield "Streamed "
            yield "fallback reply."

    def _fake_build(source_key: str, model_name: Optional[str] = None):
        if source_key == SOURCE_GEMINI:
            return _FailingGeminiLLM(), "gemini-3.5-flash-lite"
        return _WorkingOpenRouterLLM(), "prime-intellect/intellect-4:free"

    monkeypatch.setattr(pm, "build_llm_for_provider", _fake_build)
    monkeypatch.setattr(pm, "get_local_ai_status", lambda timeout=0.8: {"available": False})

    db = Database(db_path=tmp_path / "dual_studio.db")
    ok, _, user = db.create_user("Dual User", "dual_u", "dual@college.edu", "Study2026")
    assert ok and user
    nb = db.get_or_create_default_notebook(user["id"])
    doc_text = (SAMPLE_DOCS_DIR / "machine_learning_notes.txt").read_text(encoding="utf-8")
    docs = [{"id": 1, "filename": "ml.txt", "extracted_text": doc_text, "sha256_hash": "abc", "char_count": len(doc_text)}]

    # 1. Non-streaming AI Chat falls back cleanly
    chat = answer_document_question("What is ML?", docs, provider="auto", user_id=101)
    assert chat["source_provider"] == SOURCE_OPENROUTER
    assert chat["fallback_used"] is True
    assert "fallback reply" in chat["answer"]

    # 2. Streaming AI Chat falls back cleanly
    s_iter, meta, _ = stream_chat_with_fallback("What is ML?", docs, provider="auto", user_id=102)
    streamed = "".join(s_iter)
    assert streamed == "Streamed fallback reply."
    assert meta["source_provider"] == SOURCE_OPENROUTER
    assert meta["fallback_used"] is True

    # 3. All 5 structured Learning Studio tools fall back cleanly via same provider manager
    for tool_idx, tool in enumerate(["flashcards", "mindmap", "study_guide", "infographic", "presentation"], start=201):
        art = generate_studio_artifact(
            artifact_type=tool,
            selected_docs=docs,
            notebook_id=nb["id"],
            user_id=user["id"],
            db=db,
            provider="auto",
            bypass_cache=True,
        )
        # Note: use unique user cooldown check by resetting between distinct studio requests
        rate_limiter.reset()
        assert art["source_provider"] == SOURCE_OPENROUTER
        assert art["fallback_used"] is True
        assert art["cached"] is False

    # Verify structured logs captured every fallback safely
    logs = pm.get_recent_ai_logs(30)
    features_logged = {l["feature"] for l in logs}
    assert {"ai_chat", "flashcards", "mindmap", "study_guide", "infographic", "presentation"}.issubset(features_logged)
    assert all("gem-key-never-leak-999" not in l["detail"] for l in logs)
    assert all("or-key-never-leak-888" not in l["detail"] for l in logs)


def test_startup_validation_and_both_providers_failed_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import src.provider_manager as pm

    monkeypatch.setenv("GEMINI_API_KEY", "test-gem-val-123456")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-or-val-789012")
    monkeypatch.setenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    cfg = pm.validate_ai_configuration()
    assert cfg["valid"] is True
    assert cfg["fallback_ready"] is True
    assert "test-gem-val-123456" not in str(cfg)
    assert "test-or-val-789012" not in str(cfg)

    monkeypatch.setenv("OPENROUTER_BASE_URL", "invalid-url")
    bad_cfg = pm.validate_ai_configuration()
    assert bad_cfg["valid"] is False
    assert any("OPENROUTER_BASE_URL" in w for w in bad_cfg["warnings"])

    # Automatic mode: when Gemini and OpenRouter fail (and FreeLLMAPI/Local unavailable) -> clear combined message
    monkeypatch.setenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("FREELLMAPI_API_KEY", "")
    monkeypatch.setenv("FREELLMAPI_BASE_URL", "")
    monkeypatch.setattr(pm, "is_freellmapi_configured", lambda: False)
    monkeypatch.setattr(pm, "generate_quiz_with_gemini", lambda *a, **kw: (_ for _ in ()).throw(QuotaExceededError("Gemini 429 quota")))
    monkeypatch.setattr(pm, "generate_quiz_with_openrouter", lambda *a, **kw: (_ for _ in ()).throw(TransientAPIError("OpenRouter 503 down")))
    monkeypatch.setattr(pm, "get_local_ai_status", lambda timeout=0.8: {"available": False})

    doc_text = (SAMPLE_DOCS_DIR / "machine_learning_notes.txt").read_text(encoding="utf-8")
    with pytest.raises(QuizGenerationError, match="Both primary and fallback AI providers failed"):
        pm.generate_quiz(doc_text, difficulty="easy", num_questions=3, provider="auto", user_id=950)


def test_theme_persistence_and_dual_theme_design_tokens(tmp_path: Path) -> None:
    from src.styles import THEMES, build_css
    from src.studio_renderers import (
        build_flashcard_flip_html,
        build_infographic_html,
        build_interactive_mindmap_html,
        build_presentation_html,
    )

    # Current Lumina Learn Dark & Light theme palettes
    assert THEMES["dark"]["bg"] == "#0F172A"
    assert THEMES["dark"]["sidebar"] == "#111827"
    assert THEMES["dark"]["panel"] == "#1E293B"
    assert THEMES["dark"]["card"] == "#1E293B"
    assert THEMES["dark"]["accent"] == "#A78BFA"
    assert THEMES["dark"]["btn_primary"] == "#6D28D9"
    assert THEMES["dark"]["btn_text"] == "#FFFFFF"

    assert THEMES["light"]["bg"] == "#FAF9FF"
    assert THEMES["light"]["sidebar"] == "#FFFFFF"
    assert THEMES["light"]["accent"] == "#6D28D9"
    assert THEMES["light"]["heading"] == "#1E1B4B"
    assert THEMES["light"]["body"] == "#1E1B4B"
    assert THEMES["light"]["btn_primary"] == "#6D28D9"

    dark_css = build_css("dark")
    light_css = build_css("light")
    for var_name in (
        "--bg-primary",
        "--bg-secondary",
        "--bg-card",
        "--text-primary",
        "--text-secondary",
        "--text-muted",
        "--border-color",
        "--accent-color",
        "--button-text",
    ):
        assert var_name in dark_css
        assert var_name in light_css
    assert "#0F172A" in dark_css
    assert "#FAF9FF" in light_css

    db = Database(db_path=tmp_path / "theme.db")
    ok1, _, u1 = db.create_user("Theme One", "theme_one", "t1@college.edu", "Study2026")
    ok2, _, u2 = db.create_user("Theme Two", "theme_two", "t2@college.edu", "Study2026")
    assert ok1 and u1 and ok2 and u2
    assert db.get_user_theme(u1["id"]) == "dark"
    assert db.update_user_theme(u1["id"], "light") == "light"
    # Isolated per student!
    assert db.get_user_theme(u1["id"]) == "light"
    assert db.get_user_theme(u2["id"]) == "dark"

    # Weak-topic analytics query (empty safely for new user)
    assert db.get_topic_performance(u1["id"]) == []

    fc_light = build_flashcard_flip_html("Front", "Back", "ML", "1/3", "Know", theme="light")
    assert "#1E1B4B" in fc_light
    mm_light = build_interactive_mindmap_html(
        {"central_topic": "AI", "branches": [{"title": "ML", "subtopics": ["Trees"]}]},
        theme="light",
    )
    assert "#6D28D9" in mm_light
    inf_light = build_infographic_html({"title": "Info", "core_concepts": ["A"], "process_flow": []}, theme="light")
    assert "#1E1B4B" in inf_light
    pres_light = build_presentation_html({"deck_title": "Deck", "slides": []}, theme="light")
    assert "#FAF9FF" in pres_light


def test_freellmapi_integration_fallback_and_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mocked unit tests for FreeLLMAPI generation, fallback order, auth & connection errors."""
    import json
    import httpx
    import src.freellmapi_ai as fl
    import src.provider_manager as pm

    quiz_cache.clear()
    rate_limiter.reset()
    fake_secret = "fl-unit-test-secret-998877"
    monkeypatch.setenv("FREELLMAPI_API_KEY", fake_secret)
    monkeypatch.setenv("FREELLMAPI_BASE_URL", "http://127.0.0.1:31415/v1")
    monkeypatch.setenv("FREELLMAPI_MODEL", "auto")

    valid_mcq_json = json.dumps(
        {
            "questions": [
                {
                    "question": "What pigment absorbs light during photosynthesis?",
                    "options": ["Chlorophyll", "Melanin", "Hemoglobin", "Keratin"],
                    "correct_index": 0,
                    "explanation": "Chlorophyll absorbs red and blue light in chloroplasts.",
                    "topic": "Photosynthesis",
                    "difficulty": "easy",
                },
                {
                    "question": "Which gas is released as a byproduct of photosynthesis?",
                    "options": ["Oxygen", "Nitrogen", "Methane", "Argon"],
                    "correct_index": 0,
                    "explanation": "Water is split to release oxygen gas during photosynthesis.",
                    "topic": "Photosynthesis",
                    "difficulty": "easy",
                },
                {
                    "question": "Where does photosynthesis occur inside plant cells?",
                    "options": ["Chloroplasts", "Ribosomes", "Lysosomes", "Centrioles"],
                    "correct_index": 0,
                    "explanation": "Photosynthesis takes place inside chloroplasts.",
                    "topic": "Cell Biology",
                    "difficulty": "easy",
                },
            ]
        }
    )

    class _MockResp:
        def __init__(self, status_code: int, payload: dict) -> None:
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self) -> dict:
            return self._payload

    def _make_client_cls(mode: str):
        class _Client:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                pass

            def __enter__(self) -> "_Client":
                return self

            def __exit__(self, *args: Any) -> None:
                return None

            def get(self, url: str, headers: dict | None = None) -> _MockResp:
                if mode == "connect_error":
                    raise httpx.ConnectError("connection refused")
                if mode == "auth_error":
                    return _MockResp(401, {"error": {"message": f"Invalid key {fake_secret}"}})
                return _MockResp(200, {"data": [{"id": "auto"}]})

            def post(self, url: str, headers: dict | None = None, json: dict | None = None) -> _MockResp:
                if mode == "connect_error":
                    raise httpx.ConnectError("connection refused")
                if mode == "auth_error":
                    return _MockResp(401, {"error": {"message": f"Invalid key {fake_secret}"}})
                return _MockResp(
                    200,
                    {"choices": [{"message": {"content": valid_mcq_json}}]},
                )

        return _Client

    doc_text = (SAMPLE_DOCS_DIR / "machine_learning_notes.txt").read_text(encoding="utf-8")

    # 1. Explicit FreeLLMAPI selection succeeds with schema-validated MCQs
    monkeypatch.setattr(httpx, "Client", _make_client_cls("ok"))
    st_ok = fl.get_freellmapi_status(timeout=0.5)
    assert st_ok["available"] is True
    assert fake_secret not in str(st_ok)

    res = generate_quiz(
        document_text=doc_text,
        difficulty="easy",
        num_questions=3,
        provider=PROVIDER_FREELLMAPI,
        user_id=701,
        bypass_cache=True,
    )
    assert res["source"] == SOURCE_FREELLMAPI
    assert res["model_name"] == "auto"
    assert res["fallback_used"] is False
    assert len(res["questions"]) == 3
    for q in res["questions"]:
        assert set(q.keys()) == {"question", "options", "correct_index", "explanation", "topic", "difficulty"}
        assert len(q["options"]) == 4
        assert q["correct_index"] in (0, 1, 2, 3)

    # 2. Automatic fallback: Gemini -> OpenRouter -> FreeLLMAPI succeeds
    monkeypatch.setattr(pm, "is_gemini_configured", lambda: True)
    monkeypatch.setattr(pm, "is_openrouter_configured", lambda: True)
    monkeypatch.setattr(pm, "is_freellmapi_configured", lambda: True)
    monkeypatch.setattr(pm, "generate_quiz_with_gemini", lambda *a, **kw: (_ for _ in ()).throw(QuotaExceededError("Gemini quota")))
    monkeypatch.setattr(pm, "generate_quiz_with_openrouter", lambda *a, **kw: (_ for _ in ()).throw(TransientAPIError("OpenRouter 503")))
    monkeypatch.setattr(pm, "get_local_ai_status", lambda timeout=0.8: {"available": False})

    fb = generate_quiz(
        document_text=doc_text,
        difficulty="easy",
        num_questions=3,
        provider=PROVIDER_AUTO,
        user_id=702,
        bypass_cache=True,
    )
    assert fb["source"] == SOURCE_FREELLMAPI
    assert fb["fallback_used"] is True

    # 3. Authentication failure (HTTP 401) raises QuizGenerationError and never leaks secret
    monkeypatch.setattr(httpx, "Client", _make_client_cls("auth_error"))
    st_auth = fl.get_freellmapi_status(timeout=0.5)
    assert st_auth["available"] is False
    assert fake_secret not in str(st_auth)
    with pytest.raises(QuizGenerationError, match="authentication failed"):
        generate_quiz(
            document_text=doc_text,
            difficulty="easy",
            num_questions=3,
            provider=PROVIDER_FREELLMAPI,
            user_id=703,
            bypass_cache=True,
        )

    # 4. Connection error raises TransientAPIError and status reports unavailable cleanly
    monkeypatch.setattr(httpx, "Client", _make_client_cls("connect_error"))
    st_conn = fl.get_freellmapi_status(timeout=0.5)
    assert st_conn["available"] is False
    with pytest.raises(TransientAPIError, match="Network error contacting FreeLLMAPI"):
        generate_quiz(
            document_text=doc_text,
            difficulty="easy",
            num_questions=3,
            provider=PROVIDER_FREELLMAPI,
            user_id=704,
            bypass_cache=True,
        )

    # 5. All 4 providers failing never returns fake questions
    monkeypatch.setattr(pm, "generate_quiz_with_local_ai", lambda *a, **kw: (_ for _ in ()).throw(LocalAIUnavailableError("Ollama down")))
    monkeypatch.setattr(pm, "get_local_ai_status", lambda timeout=0.8: {"available": False})
    with pytest.raises(QuizGenerationError):
        generate_quiz(
            document_text=doc_text,
            difficulty="easy",
            num_questions=3,
            provider=PROVIDER_AUTO,
            user_id=705,
            bypass_cache=True,
        )

    # 6. Verify secret is never present in recent logs
    logs_text = str(pm.get_recent_ai_logs(limit=20))
    assert fake_secret not in logs_text










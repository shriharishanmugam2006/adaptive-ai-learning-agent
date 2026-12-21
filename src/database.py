"""SQLite persistence layer for QUIZ AI."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from src.config import get_db_path
from src.security import hash_password, verify_password


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class Database:
    """Thread-safe SQLite helper with user-scoped queries."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else get_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        """Create database tables and indexes if they do not exist."""
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    full_name TEXT NOT NULL,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    last_login_at TEXT
                );

                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    filename TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    file_size_bytes INTEGER NOT NULL,
                    page_count INTEGER,
                    char_count INTEGER NOT NULL,
                    word_count INTEGER NOT NULL,
                    sha256_hash TEXT NOT NULL,
                    extracted_text TEXT NOT NULL,
                    uploaded_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS quizzes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    document_id INTEGER,
                    title TEXT NOT NULL,
                    topic_focus TEXT,
                    difficulty TEXT NOT NULL CHECK (difficulty IN ('easy', 'medium', 'hard')),
                    question_count INTEGER NOT NULL,
                    time_limit_minutes INTEGER NOT NULL,
                    source TEXT NOT NULL CHECK (source IN ('gemini_ai', 'sample_preview')),
                    model_name TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                    FOREIGN KEY (document_id) REFERENCES documents (id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS questions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    quiz_id INTEGER NOT NULL,
                    question_order INTEGER NOT NULL,
                    question_text TEXT NOT NULL,
                    options_json TEXT NOT NULL,
                    correct_index INTEGER NOT NULL CHECK (correct_index BETWEEN 0 AND 3),
                    explanation TEXT,
                    topic TEXT,
                    difficulty TEXT NOT NULL,
                    FOREIGN KEY (quiz_id) REFERENCES quizzes (id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    quiz_id INTEGER NOT NULL,
                    score INTEGER NOT NULL,
                    total_questions INTEGER NOT NULL,
                    correct_count INTEGER NOT NULL,
                    incorrect_count INTEGER NOT NULL,
                    unanswered_count INTEGER NOT NULL,
                    percentage REAL NOT NULL,
                    time_taken_seconds INTEGER NOT NULL,
                    auto_submitted INTEGER NOT NULL DEFAULT 0,
                    started_at TEXT NOT NULL,
                    completed_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                    FOREIGN KEY (quiz_id) REFERENCES quizzes (id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS attempt_answers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    attempt_id INTEGER NOT NULL,
                    question_id INTEGER NOT NULL,
                    selected_index INTEGER,
                    is_correct INTEGER NOT NULL,
                    FOREIGN KEY (attempt_id) REFERENCES attempts (id) ON DELETE CASCADE,
                    FOREIGN KEY (question_id) REFERENCES questions (id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_documents_user ON documents(user_id);
                CREATE INDEX IF NOT EXISTS idx_quizzes_user ON quizzes(user_id);
                CREATE INDEX IF NOT EXISTS idx_questions_quiz ON questions(quiz_id);
                CREATE INDEX IF NOT EXISTS idx_attempts_user ON attempts(user_id);
                CREATE INDEX IF NOT EXISTS idx_attempts_quiz ON attempts(quiz_id);
                """
            )

    # ------------------------------------------------------------------
    # Users & Authentication
    # ------------------------------------------------------------------
    def create_user(
        self, full_name: str, username: str, email: str, password: str
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """Register a new user. Returns ``(ok, message, user_dict)``."""
        full_name = full_name.strip()
        username = username.strip()
        email = email.strip().lower()
        pw_hash = hash_password(password)
        now = _utc_now()

        try:
            with self.connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO users (full_name, username, email, password_hash, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (full_name, username, email, pw_hash, now),
                )
                user_id = cur.lastrowid
                row = conn.execute(
                    "SELECT id, full_name, username, email, created_at, last_login_at FROM users WHERE id = ?",
                    (user_id,),
                ).fetchone()
                return True, "Account created successfully.", dict(row) if row else None
        except sqlite3.IntegrityError as exc:
            err = str(exc).lower()
            if "username" in err:
                return False, "That username is already registered. Please choose another.", None
            if "email" in err:
                return False, "That email address is already registered. Try logging in.", None
            return False, "Could not create account due to duplicate information.", None

    def authenticate_user(
        self, identifier: str, password: str
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """Authenticate by username or email. Never returns password_hash."""
        ident = identifier.strip()
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT id, full_name, username, email, password_hash, created_at, last_login_at
                FROM users
                WHERE username = ? OR email = ?
                """,
                (ident, ident.lower()),
            ).fetchone()
            if not row or not verify_password(password, row["password_hash"]):
                return False, "Invalid username/email or password.", None

            now = _utc_now()
            conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, row["id"]))
            user = {
                "id": row["id"],
                "full_name": row["full_name"],
                "username": row["username"],
                "email": row["email"],
                "created_at": row["created_at"],
                "last_login_at": now,
            }
            return True, "Login successful.", user

    # ------------------------------------------------------------------
    # Documents
    # ------------------------------------------------------------------
    def save_document(
        self,
        user_id: int,
        filename: str,
        file_type: str,
        file_size_bytes: int,
        page_count: Optional[int],
        extracted_text: str,
        sha256_hash: str,
    ) -> int:
        char_count = len(extracted_text)
        word_count = len(extracted_text.split())
        now = _utc_now()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO documents (
                    user_id, filename, file_type, file_size_bytes, page_count,
                    char_count, word_count, sha256_hash, extracted_text, uploaded_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    filename,
                    file_type,
                    file_size_bytes,
                    page_count,
                    char_count,
                    word_count,
                    sha256_hash,
                    extracted_text,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def get_user_documents(self, user_id: int) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, user_id, filename, file_type, file_size_bytes, page_count,
                       char_count, word_count, sha256_hash, extracted_text, uploaded_at
                FROM documents
                WHERE user_id = ?
                ORDER BY uploaded_at DESC, id DESC
                """,
                (user_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_document(self, user_id: int, document_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT id, user_id, filename, file_type, file_size_bytes, page_count,
                       char_count, word_count, sha256_hash, extracted_text, uploaded_at
                FROM documents
                WHERE id = ? AND user_id = ?
                """,
                (document_id, user_id),
            ).fetchone()
            return dict(row) if row else None

    def delete_document(self, user_id: int, document_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM documents WHERE id = ? AND user_id = ?",
                (document_id, user_id),
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Quizzes & Questions
    # ------------------------------------------------------------------
    def create_quiz(
        self,
        user_id: int,
        title: str,
        difficulty: str,
        time_limit_minutes: int,
        source: str,
        questions: List[Dict[str, Any]],
        document_id: Optional[int] = None,
        topic_focus: str = "",
        model_name: Optional[str] = None,
    ) -> int:
        now = _utc_now()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO quizzes (
                    user_id, document_id, title, topic_focus, difficulty,
                    question_count, time_limit_minutes, source, model_name, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    document_id,
                    title.strip(),
                    (topic_focus or "").strip(),
                    difficulty,
                    len(questions),
                    int(time_limit_minutes),
                    source,
                    model_name,
                    now,
                ),
            )
            quiz_id = int(cur.lastrowid)

            for idx, q in enumerate(questions, start=1):
                conn.execute(
                    """
                    INSERT INTO questions (
                        quiz_id, question_order, question_text, options_json,
                        correct_index, explanation, topic, difficulty
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        quiz_id,
                        idx,
                        q["question"],
                        json.dumps(q["options"], ensure_ascii=False),
                        int(q["correct_index"]),
                        q.get("explanation", ""),
                        q.get("topic", "General"),
                        q.get("difficulty", difficulty),
                    ),
                )
            return quiz_id

    def get_user_quizzes(self, user_id: int) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT q.*,
                       d.filename AS document_filename,
                       COUNT(a.id) AS attempt_count,
                       MAX(a.percentage) AS best_percentage
                FROM quizzes q
                LEFT JOIN documents d ON d.id = q.document_id
                LEFT JOIN attempts a ON a.quiz_id = q.id
                WHERE q.user_id = ?
                GROUP BY q.id
                ORDER BY q.created_at DESC, q.id DESC
                """,
                (user_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_quiz_with_questions(
        self, user_id: int, quiz_id: int
    ) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            quiz_row = conn.execute(
                """
                SELECT q.*, d.filename AS document_filename
                FROM quizzes q
                LEFT JOIN documents d ON d.id = q.document_id
                WHERE q.id = ? AND q.user_id = ?
                """,
                (quiz_id, user_id),
            ).fetchone()
            if not quiz_row:
                return None

            q_rows = conn.execute(
                """
                SELECT * FROM questions
                WHERE quiz_id = ?
                ORDER BY question_order ASC, id ASC
                """,
                (quiz_id,),
            ).fetchall()

            quiz = dict(quiz_row)
            quiz["questions"] = [
                {
                    "id": qr["id"],
                    "order": qr["question_order"],
                    "question": qr["question_text"],
                    "options": json.loads(qr["options_json"]),
                    "correct_index": qr["correct_index"],
                    "explanation": qr["explanation"] or "",
                    "topic": qr["topic"] or "General",
                    "difficulty": qr["difficulty"],
                }
                for qr in q_rows
            ]
            return quiz

    def delete_quiz(self, user_id: int, quiz_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM quizzes WHERE id = ? AND user_id = ?",
                (quiz_id, user_id),
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Attempts & Results
    # ------------------------------------------------------------------
    def save_attempt(
        self,
        user_id: int,
        quiz_id: int,
        answers: Dict[int, Optional[int]],
        time_taken_seconds: int,
        started_at: str,
        auto_submitted: bool = False,
    ) -> int:
        """Grade and persist a completed quiz attempt."""
        quiz = self.get_quiz_with_questions(user_id, quiz_id)
        if not quiz:
            raise ValueError("Quiz not found or does not belong to user.")

        questions = quiz["questions"]
        total = len(questions)
        correct_count = 0
        incorrect_count = 0
        unanswered_count = 0
        graded_rows: List[Tuple[int, Optional[int], int]] = []

        for q in questions:
            qid = q["id"]
            selected = answers.get(qid)
            if selected is None:
                unanswered_count += 1
                is_correct = 0
            elif int(selected) == int(q["correct_index"]):
                correct_count += 1
                is_correct = 1
            else:
                incorrect_count += 1
                is_correct = 0
            graded_rows.append((qid, selected if selected is None else int(selected), is_correct))

        percentage = round((correct_count / total) * 100.0, 2) if total > 0 else 0.0
        completed_at = _utc_now()

        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO attempts (
                    user_id, quiz_id, score, total_questions, correct_count,
                    incorrect_count, unanswered_count, percentage, time_taken_seconds,
                    auto_submitted, started_at, completed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    quiz_id,
                    correct_count,
                    total,
                    correct_count,
                    incorrect_count,
                    unanswered_count,
                    percentage,
                    max(0, int(time_taken_seconds)),
                    1 if auto_submitted else 0,
                    started_at,
                    completed_at,
                ),
            )
            attempt_id = int(cur.lastrowid)

            for qid, selected, is_correct in graded_rows:
                conn.execute(
                    """
                    INSERT INTO attempt_answers (attempt_id, question_id, selected_index, is_correct)
                    VALUES (?, ?, ?, ?)
                    """,
                    (attempt_id, qid, selected, is_correct),
                )
            return attempt_id

    def get_attempt_details(
        self, user_id: int, attempt_id: int
    ) -> Optional[Dict[str, Any]]:
        """Fetch full attempt summary with per-question answers and explanations."""
        with self.connect() as conn:
            att = conn.execute(
                """
                SELECT a.*, q.title AS quiz_title, q.difficulty AS quiz_difficulty,
                       q.source AS quiz_source, q.model_name AS quiz_model_name,
                       q.time_limit_minutes, d.filename AS document_filename
                FROM attempts a
                JOIN quizzes q ON q.id = a.quiz_id
                LEFT JOIN documents d ON d.id = q.document_id
                WHERE a.id = ? AND a.user_id = ?
                """,
                (attempt_id, user_id),
            ).fetchone()
            if not att:
                return None

            ans_rows = conn.execute(
                """
                SELECT aa.selected_index, aa.is_correct,
                       qs.id AS question_id, qs.question_order, qs.question_text,
                       qs.options_json, qs.correct_index, qs.explanation,
                       qs.topic, qs.difficulty
                FROM attempt_answers aa
                JOIN questions qs ON qs.id = aa.question_id
                WHERE aa.attempt_id = ?
                ORDER BY qs.question_order ASC, qs.id ASC
                """,
                (attempt_id,),
            ).fetchall()

            result = dict(att)
            result["items"] = [
                {
                    "question_id": r["question_id"],
                    "order": r["question_order"],
                    "question": r["question_text"],
                    "options": json.loads(r["options_json"]),
                    "correct_index": r["correct_index"],
                    "selected_index": r["selected_index"],
                    "is_correct": bool(r["is_correct"]),
                    "explanation": r["explanation"] or "",
                    "topic": r["topic"] or "General",
                    "difficulty": r["difficulty"],
                }
                for r in ans_rows
            ]
            return result

    def get_user_attempts(self, user_id: int) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT a.*, q.title AS quiz_title, q.difficulty AS quiz_difficulty,
                       q.source AS quiz_source, q.model_name AS quiz_model_name,
                       d.filename AS document_filename
                FROM attempts a
                JOIN quizzes q ON q.id = a.quiz_id
                LEFT JOIN documents d ON d.id = q.document_id
                WHERE a.user_id = ?
                ORDER BY a.completed_at DESC, a.id DESC
                """,
                (user_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_attempt(self, user_id: int, attempt_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM attempts WHERE id = ? AND user_id = ?",
                (attempt_id, user_id),
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Dashboard Analytics
    # ------------------------------------------------------------------
    def get_dashboard_stats(self, user_id: int) -> Dict[str, Any]:
        with self.connect() as conn:
            doc_count = conn.execute(
                "SELECT COUNT(*) FROM documents WHERE user_id = ?", (user_id,)
            ).fetchone()[0]
            quiz_count = conn.execute(
                "SELECT COUNT(*) FROM quizzes WHERE user_id = ?", (user_id,)
            ).fetchone()[0]
            att_row = conn.execute(
                """
                SELECT COUNT(*) AS completed,
                       COALESCE(AVG(percentage), 0.0) AS avg_score,
                       COALESCE(MAX(percentage), 0.0) AS best_score,
                       COALESCE(SUM(total_questions), 0) AS total_answered_questions,
                       COALESCE(SUM(correct_count), 0) AS total_correct
                FROM attempts
                WHERE user_id = ?
                """,
                (user_id,),
            ).fetchone()
            recent_attempts = conn.execute(
                """
                SELECT a.id, a.quiz_id, a.score, a.total_questions, a.percentage,
                       a.time_taken_seconds, a.completed_at,
                       q.title AS quiz_title, q.difficulty AS quiz_difficulty,
                       q.source AS quiz_source
                FROM attempts a
                JOIN quizzes q ON q.id = a.quiz_id
                WHERE a.user_id = ?
                ORDER BY a.completed_at DESC, a.id DESC
                LIMIT 6
                """,
                (user_id,),
            ).fetchall()

            return {
                "documents_count": int(doc_count),
                "total_quizzes": int(quiz_count),
                "completed_quizzes": int(att_row["completed"]),
                "average_score": round(float(att_row["avg_score"]), 1),
                "best_score": round(float(att_row["best_score"]), 1),
                "total_questions_practiced": int(att_row["total_answered_questions"]),
                "total_correct": int(att_row["total_correct"]),
                "recent_attempts": [dict(r) for r in recent_attempts],
            }

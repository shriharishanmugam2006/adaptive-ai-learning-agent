"""SQLite persistence layer for QUIZ AI with WAL concurrency and Google OAuth support."""

from __future__ import annotations

import json
import random
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple, TypeVar

from src.config import GOOGLE_NO_PASSWORD_SENTINEL, get_db_path
from src.security import hash_password, sanitize_username_base, verify_password

T = TypeVar("T")

_LOCK_REGISTRY_GUARD = threading.Lock()
_DB_LOCKS: Dict[str, threading.RLock] = {}

_BUSY_TIMEOUT_MS = 30_000
_CONNECT_TIMEOUT_SECONDS = 30.0
_MAX_LOCK_RETRIES = 5


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _get_path_lock(db_path: Path) -> threading.RLock:
    """Return a process-wide reentrant lock scoped to a specific SQLite file path."""
    key = str(db_path.resolve())
    with _LOCK_REGISTRY_GUARD:
        lock = _DB_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _DB_LOCKS[key] = lock
        return lock


def _is_locked_error(exc: sqlite3.OperationalError) -> bool:
    msg = str(exc).lower()
    return "locked" in msg or "busy" in msg


def _public_user(row: sqlite3.Row, last_login_override: Optional[str] = None) -> Dict[str, Any]:
    """Convert a SQLite user row into a safe dictionary without password_hash."""
    keys = row.keys()
    return {
        "id": row["id"],
        "full_name": row["full_name"],
        "username": row["username"],
        "email": row["email"],
        "auth_provider": row["auth_provider"] if "auth_provider" in keys else "local",
        "email_verified": bool(row["email_verified"]) if "email_verified" in keys else False,
        "google_linked": bool(row["google_sub"]) if "google_sub" in keys else False,
        "avatar_url": row["avatar_url"] if "avatar_url" in keys else None,
        "theme_preference": (
            row["theme_preference"]
            if "theme_preference" in keys and row["theme_preference"] in ("dark", "light")
            else "dark"
        ),
        "theme_preset": (
            str(row["theme_preset"])
            if "theme_preset" in keys and row["theme_preset"]
            else "ocean_blue"
        ),
        "theme_custom_json": (
            row["theme_custom_json"] if "theme_custom_json" in keys else None
        ),
        "created_at": row["created_at"],
        "last_login_at": last_login_override if last_login_override is not None else row["last_login_at"],
    }


class Database:
    """Concurrent SQLite helper with WAL mode, retries, migrations, and user-scoped queries."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else get_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = _get_path_lock(self.db_path)
        self.init_schema()

    def _open_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=_CONNECT_TIMEOUT_SECONDS,
            isolation_level=None,  # explicit BEGIN / COMMIT / ROLLBACK
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS};")
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @contextmanager
    def connect(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection with transaction safety.

        For write transactions, acquires a per-database reentrant lock and uses
        ``BEGIN IMMEDIATE`` so concurrent students queue cleanly instead of hitting
        late ``SQLITE_BUSY`` errors mid-transaction.
        """
        if write:
            with self._write_lock:
                conn = self._open_connection()
                try:
                    conn.execute("BEGIN IMMEDIATE;")
                    yield conn
                    conn.execute("COMMIT;")
                except Exception:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK;")
                    raise
                finally:
                    conn.close()
        else:
            conn = self._open_connection()
            try:
                yield conn
            finally:
                conn.close()

    def _run_write(self, fn: Callable[[sqlite3.Connection], T]) -> T:
        """Execute a write callback inside a retrying ``BEGIN IMMEDIATE`` transaction."""
        last_exc: Optional[sqlite3.OperationalError] = None
        for attempt in range(_MAX_LOCK_RETRIES):
            try:
                with self.connect(write=True) as conn:
                    return fn(conn)
            except sqlite3.OperationalError as exc:
                if _is_locked_error(exc) and attempt < _MAX_LOCK_RETRIES - 1:
                    last_exc = exc
                    backoff = (0.05 * (2 ** attempt)) + random.uniform(0.0, 0.05)
                    time.sleep(backoff)
                    continue
                raise
        if last_exc:
            raise last_exc
        raise RuntimeError("Database write failed unexpectedly.")

    def init_schema(self) -> None:
        """Create tables, enable WAL mode, and apply non-destructive migrations."""
        def _migrate(conn: sqlite3.Connection) -> None:
            # WAL improves concurrent reads while a student writes results/uploads
            try:
                conn.execute("PRAGMA journal_mode = WAL;")
                conn.execute("PRAGMA synchronous = NORMAL;")
            except sqlite3.OperationalError:
                pass

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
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

            # Non-destructive column migrations preserving existing rows in quiz_ai.db
            existing_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()
            }
            if "google_sub" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN google_sub TEXT;")
            if "auth_provider" not in existing_cols:
                conn.execute(
                    "ALTER TABLE users ADD COLUMN auth_provider TEXT NOT NULL DEFAULT 'local';"
                )
            if "email_verified" not in existing_cols:
                conn.execute(
                    "ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0;"
                )
            if "avatar_url" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN avatar_url TEXT;")
            if "theme_preference" not in existing_cols:
                conn.execute(
                    "ALTER TABLE users ADD COLUMN theme_preference TEXT NOT NULL DEFAULT 'dark';"
                )
            if "theme_preset" not in existing_cols:
                conn.execute(
                    "ALTER TABLE users ADD COLUMN theme_preset TEXT NOT NULL DEFAULT 'ocean_blue';"
                )
            if "theme_custom_json" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN theme_custom_json TEXT;")

            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub
                ON users(google_sub)
                WHERE google_sub IS NOT NULL
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS learning_activities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    activity_type TEXT NOT NULL,
                    resource_key TEXT NOT NULL,
                    title TEXT NOT NULL,
                    document_id INTEGER,
                    status TEXT NOT NULL DEFAULT 'in_progress',
                    progress_pct REAL NOT NULL DEFAULT 0.0,
                    progress_label TEXT,
                    state_json TEXT,
                    created_at TEXT NOT NULL,
                    last_accessed_at TEXT NOT NULL,
                    completed_at TEXT,
                    UNIQUE (user_id, activity_type, resource_key),
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_learning_activities_user_status "
                "ON learning_activities(user_id, status, last_accessed_at DESC)"
            )

            conn.execute(
                """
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
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS quizzes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    document_id INTEGER,
                    title TEXT NOT NULL,
                    topic_focus TEXT,
                    difficulty TEXT NOT NULL CHECK (difficulty IN ('easy', 'medium', 'hard')),
                    question_count INTEGER NOT NULL,
                    time_limit_minutes INTEGER NOT NULL,
                    source TEXT NOT NULL CHECK (source IN ('openrouter_ai', 'gemini_ai', 'freellmapi_ai', 'local_ai', 'sample_preview')),
                    model_name TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                    FOREIGN KEY (document_id) REFERENCES documents (id) ON DELETE SET NULL
                )
                """
            )

            conn.execute(
                """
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
                )
                """
            )

            conn.execute(
                """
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
                )
                """
            )

            # Non-destructive migration for idempotent quiz submissions
            att_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(attempts)").fetchall()
            }
            if "submission_token" not in att_cols:
                conn.execute("ALTER TABLE attempts ADD COLUMN submission_token TEXT;")

            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_attempts_submission_token
                ON attempts(submission_token)
                WHERE submission_token IS NOT NULL
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS attempt_answers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    attempt_id INTEGER NOT NULL,
                    question_id INTEGER NOT NULL,
                    selected_index INTEGER,
                    is_correct INTEGER NOT NULL,
                    FOREIGN KEY (attempt_id) REFERENCES attempts (id) ON DELETE CASCADE,
                    FOREIGN KEY (question_id) REFERENCES questions (id) ON DELETE CASCADE
                )
                """
            )

            conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_user ON documents(user_id);")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_documents_user_uploaded ON documents(user_id, uploaded_at DESC, id DESC);"
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_quizzes_user ON quizzes(user_id);")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_quizzes_user_created ON quizzes(user_id, created_at DESC, id DESC);"
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_questions_quiz ON questions(quiz_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_attempts_user ON attempts(user_id);")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_attempts_user_completed ON attempts(user_id, completed_at DESC, id DESC);"
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_attempts_quiz ON attempts(quiz_id);")

            # Non-destructive migration: attach documents to optional notebooks
            doc_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(documents)").fetchall()
            }
            if "notebook_id" not in doc_cols:
                conn.execute("ALTER TABLE documents ADD COLUMN notebook_id INTEGER;")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS notebooks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_notebooks_user ON notebooks(user_id, updated_at DESC, id DESC);")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    notebook_id INTEGER NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    references_json TEXT NOT NULL DEFAULT '[]',
                    source_provider TEXT,
                    model_name TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                    FOREIGN KEY (notebook_id) REFERENCES notebooks (id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_chat_user_nb ON chat_messages(user_id, notebook_id, id ASC);"
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS studio_artifacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    notebook_id INTEGER NOT NULL,
                    artifact_type TEXT NOT NULL CHECK (artifact_type IN ('summary', 'notes', 'topics', 'flashcards', 'mindmap', 'study_guide', 'infographic', 'presentation')),
                    title TEXT NOT NULL,
                    content_json TEXT NOT NULL,
                    doc_ids_hash TEXT NOT NULL,
                    source_provider TEXT,
                    model_name TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                    FOREIGN KEY (notebook_id) REFERENCES notebooks (id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_studio_lookup ON studio_artifacts(user_id, notebook_id, artifact_type, doc_ids_hash);"
            )

            # Persistent cross-user, cross-restart question bank to minimize AI API calls
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS question_cache (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content_hash TEXT NOT NULL,
                    difficulty TEXT NOT NULL CHECK (difficulty IN ('easy', 'medium', 'hard')),
                    topic_focus_norm TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL CHECK (source IN ('openrouter_ai', 'gemini_ai', 'freellmapi_ai', 'local_ai')),
                    model_name TEXT NOT NULL,
                    stem_hash TEXT NOT NULL,
                    question_text TEXT NOT NULL,
                    options_json TEXT NOT NULL,
                    correct_index INTEGER NOT NULL CHECK (correct_index BETWEEN 0 AND 3),
                    explanation TEXT,
                    topic TEXT,
                    hit_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    UNIQUE (content_hash, difficulty, topic_focus_norm, source, stem_hash)
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_qcache_lookup "
                "ON question_cache(content_hash, difficulty, topic_focus_norm, source);"
            )

        # PRAGMA journal_mode cannot run inside BEGIN IMMEDIATE transaction on SQLite
        with self._write_lock:
            conn = self._open_connection()
            try:
                conn.execute("PRAGMA journal_mode = WAL;")
                conn.execute("PRAGMA synchronous = NORMAL;")
            except sqlite3.OperationalError:
                pass
            finally:
                conn.close()

        self._run_write(_migrate)
        self._migrate_quizzes_source_check()
        self._migrate_question_cache_source_check()
        self._migrate_studio_artifact_types()

    def _migrate_question_cache_source_check(self) -> None:
        """Non-destructively widen question_cache.source CHECK to allow 'openrouter_ai' and 'freellmapi_ai'."""
        with self._write_lock:
            conn = self._open_connection()
            try:
                row = conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name='question_cache'"
                ).fetchone()
                if not row or not row["sql"] or "'freellmapi_ai'" in row["sql"]:
                    return
                before = conn.execute("SELECT COUNT(*) FROM question_cache").fetchone()[0]
                conn.execute("BEGIN IMMEDIATE;")
                try:
                    conn.execute(
                        """
                        CREATE TABLE question_cache_new (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            content_hash TEXT NOT NULL,
                            difficulty TEXT NOT NULL CHECK (difficulty IN ('easy', 'medium', 'hard')),
                            topic_focus_norm TEXT NOT NULL DEFAULT '',
                            source TEXT NOT NULL CHECK (source IN ('openrouter_ai', 'gemini_ai', 'freellmapi_ai', 'local_ai')),
                            model_name TEXT NOT NULL,
                            stem_hash TEXT NOT NULL,
                            question_text TEXT NOT NULL,
                            options_json TEXT NOT NULL,
                            correct_index INTEGER NOT NULL CHECK (correct_index BETWEEN 0 AND 3),
                            explanation TEXT,
                            topic TEXT,
                            hit_count INTEGER NOT NULL DEFAULT 0,
                            created_at TEXT NOT NULL,
                            UNIQUE (content_hash, difficulty, topic_focus_norm, source, stem_hash)
                        )
                        """
                    )
                    conn.execute(
                        """
                        INSERT INTO question_cache_new (
                            id, content_hash, difficulty, topic_focus_norm, source,
                            model_name, stem_hash, question_text, options_json,
                            correct_index, explanation, topic, hit_count, created_at
                        )
                        SELECT
                            id, content_hash, difficulty, topic_focus_norm, source,
                            model_name, stem_hash, question_text, options_json,
                            correct_index, explanation, topic, hit_count, created_at
                        FROM question_cache
                        """
                    )
                    conn.execute("DROP TABLE question_cache;")
                    conn.execute("ALTER TABLE question_cache_new RENAME TO question_cache;")
                    conn.execute(
                        "CREATE INDEX IF NOT EXISTS idx_qcache_lookup "
                        "ON question_cache(content_hash, difficulty, topic_focus_norm, source);"
                    )
                    after = conn.execute("SELECT COUNT(*) FROM question_cache").fetchone()[0]
                    if after != before:
                        raise RuntimeError("question_cache migration count mismatch; rolling back.")
                    conn.execute("COMMIT;")
                except Exception:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK;")
                    raise
            finally:
                conn.close()

    def _migrate_studio_artifact_types(self) -> None:
        """Non-destructively widen studio_artifacts.artifact_type CHECK for new Studio tools."""
        with self._write_lock:
            conn = self._open_connection()
            try:
                row = conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name='studio_artifacts'"
                ).fetchone()
                if not row or not row["sql"] or "'mindmap'" in row["sql"]:
                    return
                before = conn.execute("SELECT COUNT(*) FROM studio_artifacts").fetchone()[0]
                conn.execute("PRAGMA foreign_keys = OFF;")
                conn.execute("BEGIN IMMEDIATE;")
                try:
                    conn.execute(
                        """
                        CREATE TABLE studio_artifacts_new (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            user_id INTEGER NOT NULL,
                            notebook_id INTEGER NOT NULL,
                            artifact_type TEXT NOT NULL CHECK (artifact_type IN ('summary', 'notes', 'topics', 'flashcards', 'mindmap', 'study_guide', 'infographic', 'presentation')),
                            title TEXT NOT NULL,
                            content_json TEXT NOT NULL,
                            doc_ids_hash TEXT NOT NULL,
                            source_provider TEXT,
                            model_name TEXT,
                            created_at TEXT NOT NULL,
                            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                            FOREIGN KEY (notebook_id) REFERENCES notebooks (id) ON DELETE CASCADE
                        )
                        """
                    )
                    conn.execute(
                        """
                        INSERT INTO studio_artifacts_new (
                            id, user_id, notebook_id, artifact_type, title,
                            content_json, doc_ids_hash, source_provider, model_name, created_at
                        )
                        SELECT
                            id, user_id, notebook_id, artifact_type, title,
                            content_json, doc_ids_hash, source_provider, model_name, created_at
                        FROM studio_artifacts
                        """
                    )
                    conn.execute("DROP TABLE studio_artifacts;")
                    conn.execute("ALTER TABLE studio_artifacts_new RENAME TO studio_artifacts;")
                    conn.execute(
                        "CREATE INDEX IF NOT EXISTS idx_studio_lookup ON studio_artifacts(user_id, notebook_id, artifact_type, doc_ids_hash);"
                    )
                    after = conn.execute("SELECT COUNT(*) FROM studio_artifacts").fetchone()[0]
                    if after != before:
                        raise RuntimeError("studio_artifacts migration count mismatch; rolling back.")
                    conn.execute("COMMIT;")
                except Exception:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK;")
                    raise
                finally:
                    conn.execute("PRAGMA foreign_keys = ON;")
            finally:
                conn.close()

    def _migrate_quizzes_source_check(self) -> None:
        """Non-destructively widen quizzes.source CHECK to allow 'openrouter_ai', 'freellmapi_ai', and 'local_ai'."""
        with self._write_lock:
            conn = self._open_connection()
            try:
                row = conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name='quizzes'"
                ).fetchone()
                if not row or not row["sql"] or "'freellmapi_ai'" in row["sql"]:
                    return

                before_quizzes = conn.execute("SELECT COUNT(*) FROM quizzes").fetchone()[0]
                before_questions = conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
                before_attempts = conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]

                conn.execute("PRAGMA foreign_keys = OFF;")
                conn.execute("BEGIN IMMEDIATE;")
                try:
                    conn.execute(
                        """
                        CREATE TABLE quizzes_new (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            user_id INTEGER NOT NULL,
                            document_id INTEGER,
                            title TEXT NOT NULL,
                            topic_focus TEXT,
                            difficulty TEXT NOT NULL CHECK (difficulty IN ('easy', 'medium', 'hard')),
                            question_count INTEGER NOT NULL,
                            time_limit_minutes INTEGER NOT NULL,
                            source TEXT NOT NULL CHECK (source IN ('openrouter_ai', 'gemini_ai', 'freellmapi_ai', 'local_ai', 'sample_preview')),
                            model_name TEXT,
                            created_at TEXT NOT NULL,
                            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                            FOREIGN KEY (document_id) REFERENCES documents (id) ON DELETE SET NULL
                        )
                        """
                    )
                    conn.execute(
                        """
                        INSERT INTO quizzes_new (
                            id, user_id, document_id, title, topic_focus, difficulty,
                            question_count, time_limit_minutes, source, model_name, created_at
                        )
                        SELECT
                            id, user_id, document_id, title, topic_focus, difficulty,
                            question_count, time_limit_minutes, source, model_name, created_at
                        FROM quizzes
                        """
                    )
                    conn.execute("DROP TABLE quizzes;")
                    conn.execute("ALTER TABLE quizzes_new RENAME TO quizzes;")
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_quizzes_user ON quizzes(user_id);")
                    conn.execute(
                        "CREATE INDEX IF NOT EXISTS idx_quizzes_user_created ON quizzes(user_id, created_at DESC, id DESC);"
                    )

                    after_quizzes = conn.execute("SELECT COUNT(*) FROM quizzes").fetchone()[0]
                    after_questions = conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
                    after_attempts = conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
                    if (
                        after_quizzes != before_quizzes
                        or after_questions != before_questions
                        or after_attempts != before_attempts
                    ):
                        raise RuntimeError("Migration verification count mismatch; rolling back.")

                    conn.execute("COMMIT;")
                except Exception:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK;")
                    raise
                finally:
                    conn.execute("PRAGMA foreign_keys = ON;")
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # Users & Authentication
    # ------------------------------------------------------------------
    def create_user(
        self, full_name: str, username: str, email: str, password: str
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """Register a new local user. Returns ``(ok, message, user_dict)``."""
        full_name = full_name.strip()
        username = username.strip()
        email = email.strip().lower()
        pw_hash = hash_password(password)
        now = _utc_now()

        def _insert(conn: sqlite3.Connection) -> Dict[str, Any]:
            cur = conn.execute(
                """
                INSERT INTO users (
                    full_name, username, email, password_hash,
                    auth_provider, email_verified, created_at
                )
                VALUES (?, ?, ?, ?, 'local', 0, ?)
                """,
                (full_name, username, email, pw_hash, now),
            )
            row = conn.execute(
                "SELECT * FROM users WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            return _public_user(row)

        try:
            user = self._run_write(_insert)
            return True, "Account created successfully.", user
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

        def _auth(conn: sqlite3.Connection) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
            row = conn.execute(
                """
                SELECT * FROM users
                WHERE username = ? OR email = ?
                """,
                (ident, ident.lower()),
            ).fetchone()
            if not row:
                return False, "Invalid username/email or password.", None
            if row["password_hash"] == GOOGLE_NO_PASSWORD_SENTINEL:
                return (
                    False,
                    "This account uses Google Sign-In. Please click 'Continue with Google' to sign in.",
                    None,
                )
            if not verify_password(password, row["password_hash"]):
                return False, "Invalid username/email or password.", None

            now = _utc_now()
            conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, row["id"]))
            return True, "Login successful.", _public_user(row, last_login_override=now)

        return self._run_write(_auth)

    def get_or_create_google_user(
        self,
        google_sub: str,
        email: str,
        full_name: str,
        email_verified: bool,
        avatar_url: Optional[str] = None,
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """Sign in or safely link/create a user authenticated via Google OIDC.

        Security rules:
        - Refuses unverified Google emails so attackers cannot hijack existing accounts.
        - Matches by stable ``google_sub`` first.
        - Links to an existing account with the same verified email ONLY if it has no
          conflicting ``google_sub``.
        - Preserves existing username, password login, documents, quizzes, and history.
        """
        sub = (google_sub or "").strip()
        norm_email = (email or "").strip().lower()
        clean_name = (full_name or "").strip() or norm_email.split("@", 1)[0]
        clean_avatar = (avatar_url or "").strip() or None

        if not sub or not norm_email:
            return False, "Google did not return the required account identifier or email.", None
        if not email_verified:
            return (
                False,
                "Your Google email address is not verified. Verify it with Google before signing in.",
                None,
            )

        def _upsert(conn: sqlite3.Connection) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
            now = _utc_now()

            # 1. Existing user already linked to this Google subject ID
            by_sub = conn.execute(
                "SELECT * FROM users WHERE google_sub = ?", (sub,)
            ).fetchone()
            if by_sub:
                conn.execute(
                    """
                    UPDATE users
                    SET last_login_at = ?,
                        email_verified = 1,
                        avatar_url = COALESCE(?, avatar_url)
                    WHERE id = ?
                    """,
                    (now, clean_avatar, by_sub["id"]),
                )
                return True, "Signed in with Google.", _public_user(by_sub, last_login_override=now)

            # 2. Existing user with matching verified email -> safely link accounts
            by_email = conn.execute(
                "SELECT * FROM users WHERE email = ?", (norm_email,)
            ).fetchone()
            if by_email:
                existing_sub = by_email["google_sub"]
                if existing_sub and existing_sub != sub:
                    return (
                        False,
                        "This email is already linked to a different Google account.",
                        None,
                    )
                new_provider = (
                    "local+google"
                    if by_email["password_hash"] != GOOGLE_NO_PASSWORD_SENTINEL
                    else "google"
                )
                conn.execute(
                    """
                    UPDATE users
                    SET google_sub = ?,
                        auth_provider = ?,
                        email_verified = 1,
                        avatar_url = COALESCE(?, avatar_url),
                        last_login_at = ?
                    WHERE id = ?
                    """,
                    (sub, new_provider, clean_avatar, now, by_email["id"]),
                )
                updated = conn.execute(
                    "SELECT * FROM users WHERE id = ?", (by_email["id"],)
                ).fetchone()
                return (
                    True,
                    "Google account linked to your existing QUIZ AI account.",
                    _public_user(updated),
                )

            # 3. Brand-new Google user -> generate collision-free username
            base_username = sanitize_username_base(norm_email, clean_name)
            candidate = base_username
            suffix = 1
            while conn.execute(
                "SELECT 1 FROM users WHERE username = ?", (candidate,)
            ).fetchone():
                suffix += 1
                candidate = f"{base_username[:26]}_{suffix}"

            cur = conn.execute(
                """
                INSERT INTO users (
                    full_name, username, email, password_hash,
                    google_sub, auth_provider, email_verified, avatar_url,
                    created_at, last_login_at
                )
                VALUES (?, ?, ?, ?, ?, 'google', 1, ?, ?, ?)
                """,
                (
                    clean_name[:80],
                    candidate,
                    norm_email,
                    GOOGLE_NO_PASSWORD_SENTINEL,
                    sub,
                    clean_avatar,
                    now,
                    now,
                ),
            )
            created = conn.execute(
                "SELECT * FROM users WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            return True, "Google account registered and signed in.", _public_user(created)

        try:
            return self._run_write(_upsert)
        except sqlite3.IntegrityError:
            return False, "Could not complete Google Sign-In due to a conflicting account record.", None

    def get_user_by_id(self, user_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return _public_user(row) if row else None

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
        notebook_id: Optional[int] = None,
    ) -> int:
        char_count = len(extracted_text)
        word_count = len(extracted_text.split())
        now = _utc_now()

        def _insert(conn: sqlite3.Connection) -> int:
            cur = conn.execute(
                """
                INSERT INTO documents (
                    user_id, notebook_id, filename, file_type, file_size_bytes, page_count,
                    char_count, word_count, sha256_hash, extracted_text, uploaded_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    notebook_id,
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
            if notebook_id is not None:
                conn.execute(
                    "UPDATE notebooks SET updated_at = ? WHERE id = ? AND user_id = ?",
                    (now, notebook_id, user_id),
                )
            return int(cur.lastrowid)

        return self._run_write(_insert)

    def get_user_documents(
        self,
        user_id: int,
        include_text: bool = True,
        notebook_id: Optional[int] = None,
        include_unassigned: bool = True,
    ) -> List[Dict[str, Any]]:
        """Return documents belonging to a user, optionally filtered by notebook.

        Set ``include_text=False`` for selectors/listings to reduce memory usage
        when multiple students upload large PDFs.
        """
        cols = (
            "id, user_id, notebook_id, filename, file_type, file_size_bytes, page_count, "
            "char_count, word_count, sha256_hash, extracted_text, uploaded_at"
            if include_text
            else "id, user_id, notebook_id, filename, file_type, file_size_bytes, page_count, "
            "char_count, word_count, sha256_hash, uploaded_at"
        )
        params: List[Any] = [user_id]
        nb_clause = ""
        if notebook_id is not None:
            if include_unassigned:
                nb_clause = "AND (notebook_id = ? OR notebook_id IS NULL)"
            else:
                nb_clause = "AND notebook_id = ?"
            params.append(int(notebook_id))
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT {cols}
                FROM documents
                WHERE user_id = ? {nb_clause}
                ORDER BY uploaded_at DESC, id DESC
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_documents_by_ids(
        self, user_id: int, document_ids: List[int]
    ) -> List[Dict[str, Any]]:
        """Fetch full text for a specific set of user-owned document IDs."""
        clean_ids = [int(i) for i in document_ids if i is not None]
        if not clean_ids:
            return []
        placeholders = ",".join("?" for _ in clean_ids)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT id, user_id, notebook_id, filename, file_type, file_size_bytes,
                       page_count, char_count, word_count, sha256_hash, extracted_text, uploaded_at
                FROM documents
                WHERE user_id = ? AND id IN ({placeholders})
                ORDER BY uploaded_at DESC, id DESC
                """,
                [user_id, *clean_ids],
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
        def _delete(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "DELETE FROM documents WHERE id = ? AND user_id = ?",
                (document_id, user_id),
            )
            return cur.rowcount > 0

        return self._run_write(_delete)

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

        def _create(conn: sqlite3.Connection) -> int:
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

        return self._run_write(_create)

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
        def _delete(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "DELETE FROM quizzes WHERE id = ? AND user_id = ?",
                (quiz_id, user_id),
            )
            return cur.rowcount > 0

        return self._run_write(_delete)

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
        submission_token: Optional[str] = None,
    ) -> int:
        """Grade and persist a completed quiz attempt inside one atomic transaction.

        If ``submission_token`` is supplied and already committed for this user,
        returns the existing attempt ID instead of creating a duplicate row.
        """
        clean_token = (submission_token or "").strip() or None

        def _save(conn: sqlite3.Connection) -> int:
            if clean_token:
                existing = conn.execute(
                    "SELECT id, user_id FROM attempts WHERE submission_token = ?",
                    (clean_token,),
                ).fetchone()
                if existing:
                    if int(existing["user_id"]) != int(user_id):
                        raise ValueError("Invalid submission token for this user.")
                    return int(existing["id"])

            quiz_row = conn.execute(
                "SELECT id FROM quizzes WHERE id = ? AND user_id = ?",
                (quiz_id, user_id),
            ).fetchone()
            if not quiz_row:
                raise ValueError("Quiz not found or does not belong to user.")

            questions = conn.execute(
                """
                SELECT id, correct_index FROM questions
                WHERE quiz_id = ?
                ORDER BY question_order ASC, id ASC
                """,
                (quiz_id,),
            ).fetchall()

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
                graded_rows.append(
                    (qid, selected if selected is None else int(selected), is_correct)
                )

            percentage = round((correct_count / total) * 100.0, 2) if total > 0 else 0.0
            completed_at = _utc_now()

            cur = conn.execute(
                """
                INSERT INTO attempts (
                    user_id, quiz_id, score, total_questions, correct_count,
                    incorrect_count, unanswered_count, percentage, time_taken_seconds,
                    auto_submitted, submission_token, started_at, completed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    clean_token,
                    started_at,
                    completed_at,
                ),
            )
            attempt_id = int(cur.lastrowid)

            conn.executemany(
                """
                INSERT INTO attempt_answers (attempt_id, question_id, selected_index, is_correct)
                VALUES (?, ?, ?, ?)
                """,
                [(attempt_id, qid, selected, is_correct) for qid, selected, is_correct in graded_rows],
            )
            return attempt_id

        try:
            return self._run_write(_save)
        except sqlite3.IntegrityError:
            # Handle rare cross-process race on submission_token uniqueness
            if clean_token:
                existing_id = self.get_attempt_by_submission_token(user_id, clean_token)
                if existing_id is not None:
                    return existing_id
            raise

    def get_attempt_by_submission_token(
        self, user_id: int, submission_token: str
    ) -> Optional[int]:
        """Look up an already-saved attempt ID by idempotency token for this user."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT id FROM attempts WHERE submission_token = ? AND user_id = ?",
                (submission_token.strip(), user_id),
            ).fetchone()
            return int(row["id"]) if row else None

    # ------------------------------------------------------------------
    # Persistent Cross-User Question Cache (Minimizes AI API Calls)
    # ------------------------------------------------------------------
    def get_cached_questions(
        self,
        content_hash: str,
        difficulty: str,
        topic_focus_norm: str,
        limit: int,
        source: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Retrieve reusable validated MCQs for identical document content & settings."""
        if limit <= 0:
            return []
        params: List[Any] = [content_hash, difficulty.lower(), topic_focus_norm]
        source_clause = ""
        if source:
            source_clause = "AND source = ?"
            params.append(source)
        params.append(int(limit))

        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT id, source, model_name, question_text, options_json,
                       correct_index, explanation, topic, difficulty
                FROM question_cache
                WHERE content_hash = ?
                  AND difficulty = ?
                  AND topic_focus_norm = ?
                  {source_clause}
                ORDER BY hit_count ASC, id ASC
                LIMIT ?
                """,
                params,
            ).fetchall()
            if not rows:
                return []

            ids = [int(r["id"]) for r in rows]
            result = [
                {
                    "id": int(r["id"]),
                    "source": r["source"],
                    "model_name": r["model_name"],
                    "question": r["question_text"],
                    "options": json.loads(r["options_json"]),
                    "correct_index": int(r["correct_index"]),
                    "explanation": r["explanation"] or "",
                    "topic": r["topic"] or "General",
                    "difficulty": r["difficulty"],
                }
                for r in rows
            ]

        def _bump_hits(conn: sqlite3.Connection) -> None:
            placeholders = ",".join("?" for _ in ids)
            conn.execute(
                f"UPDATE question_cache SET hit_count = hit_count + 1 WHERE id IN ({placeholders})",
                ids,
            )

        self._run_write(_bump_hits)
        return result

    def store_cached_questions(
        self,
        content_hash: str,
        difficulty: str,
        topic_focus_norm: str,
        source: str,
        model_name: str,
        questions: List[Dict[str, Any]],
    ) -> int:
        """Persist validated MCQs into the shared question pool (deduplicated)."""
        if not questions or source not in ("openrouter_ai", "gemini_ai", "freellmapi_ai", "local_ai"):
            return 0
        import hashlib
        import re

        now = _utc_now()

        def _insert(conn: sqlite3.Connection) -> int:
            inserted = 0
            for q in questions:
                stem = str(q.get("question", "")).strip()
                norm_stem = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", "", stem.lower())).strip()
                if not norm_stem:
                    continue
                stem_hash = hashlib.sha256(norm_stem.encode("utf-8")).hexdigest()[:32]
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO question_cache (
                        content_hash, difficulty, topic_focus_norm, source,
                        model_name, stem_hash, question_text, options_json,
                        correct_index, explanation, topic, hit_count, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        content_hash,
                        difficulty.lower(),
                        topic_focus_norm,
                        source,
                        model_name,
                        stem_hash,
                        stem,
                        json.dumps(list(q["options"]), ensure_ascii=False),
                        int(q["correct_index"]),
                        str(q.get("explanation", "")),
                        str(q.get("topic", "General")),
                        now,
                    ),
                )
                if cur.rowcount > 0:
                    inserted += 1
            return inserted

        return self._run_write(_insert)

    def get_question_cache_stats(self) -> Dict[str, int]:
        """Return total pooled questions and cumulative question reuses."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS total_questions,
                       COUNT(DISTINCT content_hash) AS unique_documents,
                       COALESCE(SUM(hit_count), 0) AS total_reuses
                FROM question_cache
                """
            ).fetchone()
            return {
                "total_cached_questions": int(row["total_questions"]),
                "unique_documents": int(row["unique_documents"]),
                "total_reuses": int(row["total_reuses"]),
            }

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
        def _delete(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "DELETE FROM attempts WHERE id = ? AND user_id = ?",
                (attempt_id, user_id),
            )
            return cur.rowcount > 0

        return self._run_write(_delete)

    # ------------------------------------------------------------------
    # Notebooks, AI Chat & Learning Studio Artifacts
    # ------------------------------------------------------------------
    def get_or_create_default_notebook(self, user_id: int) -> Dict[str, Any]:
        """Ensure a user always has at least one active notebook."""
        notebooks = self.get_user_notebooks(user_id)
        if notebooks:
            return notebooks[0]
        nb_id = self.create_notebook(
            user_id=user_id,
            title="General Study Notebook",
            description="Your default NotebookLM-style study workspace.",
        )
        nb = self.get_notebook(user_id, nb_id)
        if not nb:
            raise RuntimeError("Failed to create default notebook.")
        return nb

    def create_notebook(
        self, user_id: int, title: str, description: str = ""
    ) -> int:
        clean_title = (title or "").strip()[:80] or "Untitled Notebook"
        clean_desc = (description or "").strip()[:240]
        now = _utc_now()

        def _insert(conn: sqlite3.Connection) -> int:
            cur = conn.execute(
                """
                INSERT INTO notebooks (user_id, title, description, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, clean_title, clean_desc, now, now),
            )
            return int(cur.lastrowid)

        return self._run_write(_insert)

    def get_user_notebooks(self, user_id: int) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT n.*,
                       (SELECT COUNT(*) FROM documents d WHERE d.user_id = n.user_id AND (d.notebook_id = n.id OR d.notebook_id IS NULL)) AS doc_count,
                       (SELECT COUNT(*) FROM chat_messages c WHERE c.user_id = n.user_id AND c.notebook_id = n.id) AS message_count
                FROM notebooks n
                WHERE n.user_id = ?
                ORDER BY n.updated_at DESC, n.id DESC
                """,
                (user_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_notebook(self, user_id: int, notebook_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM notebooks WHERE id = ? AND user_id = ?",
                (int(notebook_id), user_id),
            ).fetchone()
            return dict(row) if row else None

    def delete_notebook(self, user_id: int, notebook_id: int) -> bool:
        def _del(conn: sqlite3.Connection) -> bool:
            conn.execute(
                "UPDATE documents SET notebook_id = NULL WHERE user_id = ? AND notebook_id = ?",
                (user_id, int(notebook_id)),
            )
            cur = conn.execute(
                "DELETE FROM notebooks WHERE id = ? AND user_id = ?",
                (int(notebook_id), user_id),
            )
            return cur.rowcount > 0

        return self._run_write(_del)

    def add_chat_message(
        self,
        user_id: int,
        notebook_id: int,
        role: str,
        content: str,
        references: Optional[List[Dict[str, str]]] = None,
        source_provider: Optional[str] = None,
        model_name: Optional[str] = None,
    ) -> int:
        now = _utc_now()
        refs_json = json.dumps(references or [], ensure_ascii=False)

        def _insert(conn: sqlite3.Connection) -> int:
            cur = conn.execute(
                """
                INSERT INTO chat_messages (
                    user_id, notebook_id, role, content, references_json,
                    source_provider, model_name, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    int(notebook_id),
                    role,
                    content,
                    refs_json,
                    source_provider,
                    model_name,
                    now,
                ),
            )
            conn.execute(
                "UPDATE notebooks SET updated_at = ? WHERE id = ? AND user_id = ?",
                (now, int(notebook_id), user_id),
            )
            return int(cur.lastrowid)

        return self._run_write(_insert)

    def get_notebook_messages(
        self, user_id: int, notebook_id: int, limit: int = 60
    ) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, role, content, references_json, source_provider, model_name, created_at
                FROM chat_messages
                WHERE user_id = ? AND notebook_id = ?
                ORDER BY id ASC
                LIMIT ?
                """,
                (user_id, int(notebook_id), int(limit)),
            ).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "role": r["role"],
                    "content": r["content"],
                    "references": json.loads(r["references_json"] or "[]"),
                    "source_provider": r["source_provider"],
                    "model_name": r["model_name"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def clear_notebook_messages(self, user_id: int, notebook_id: int) -> int:
        def _clear(conn: sqlite3.Connection) -> int:
            cur = conn.execute(
                "DELETE FROM chat_messages WHERE user_id = ? AND notebook_id = ?",
                (user_id, int(notebook_id)),
            )
            return cur.rowcount

        return self._run_write(_clear)

    def get_cached_studio_artifact(
        self,
        user_id: int,
        notebook_id: int,
        artifact_type: str,
        doc_ids_hash: str,
    ) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM studio_artifacts
                WHERE user_id = ? AND notebook_id = ? AND artifact_type = ? AND doc_ids_hash = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (user_id, int(notebook_id), artifact_type, doc_ids_hash),
            ).fetchone()
            if not row:
                return None
            return {
                "id": int(row["id"]),
                "artifact_type": row["artifact_type"],
                "title": row["title"],
                "content": json.loads(row["content_json"]),
                "source_provider": row["source_provider"],
                "model_name": row["model_name"],
                "created_at": row["created_at"],
            }

    def save_studio_artifact(
        self,
        user_id: int,
        notebook_id: int,
        artifact_type: str,
        title: str,
        content: Any,
        doc_ids_hash: str,
        source_provider: str,
        model_name: str,
    ) -> int:
        now = _utc_now()

        def _insert(conn: sqlite3.Connection) -> int:
            cur = conn.execute(
                """
                INSERT INTO studio_artifacts (
                    user_id, notebook_id, artifact_type, title, content_json,
                    doc_ids_hash, source_provider, model_name, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    int(notebook_id),
                    artifact_type,
                    title.strip()[:120],
                    json.dumps(content, ensure_ascii=False),
                    doc_ids_hash,
                    source_provider,
                    model_name,
                    now,
                ),
            )
            return int(cur.lastrowid)

        return self._run_write(_insert)

    def get_studio_artifact_by_id(
        self, user_id: int, artifact_id: int
    ) -> Optional[Dict[str, Any]]:
        """Load a single user-isolated studio artifact by ID (for Continue Learning resume)."""
        with self.connect(write=False) as conn:
            row = conn.execute(
                """
                SELECT id, notebook_id, user_id, artifact_type, title,
                       doc_ids_hash, content_json, source_provider, model_name, created_at
                FROM studio_artifacts
                WHERE id = ? AND user_id = ?
                """,
                (int(artifact_id), int(user_id)),
            ).fetchone()
        if not row:
            return None
        try:
            content = json.loads(row["content_json"])
        except Exception:
            content = []
        return {
            "id": int(row["id"]),
            "notebook_id": row["notebook_id"],
            "user_id": int(row["user_id"]),
            "artifact_type": row["artifact_type"],
            "title": row["title"],
            "doc_ids_hash": row["doc_ids_hash"],
            "content": content,
            "source_provider": row["source_provider"],
            "model_name": row["model_name"],
            "created_at": row["created_at"],
        }

    def update_studio_artifact_content(
        self, user_id: int, artifact_id: int, content: Any
    ) -> bool:
        """Persist interactive updates (such as Flashcard Know/Need Revision status)."""
        def _upd(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "UPDATE studio_artifacts SET content_json = ? WHERE id = ? AND user_id = ?",
                (json.dumps(content, ensure_ascii=False), int(artifact_id), user_id),
            )
            return cur.rowcount > 0

        return self._run_write(_upd)

    def rename_studio_artifact(
        self, user_id: int, artifact_id: int, new_title: str
    ) -> bool:
        """Rename a saved Learning Studio item (e.g., presentation) safely."""
        clean_title = (new_title or "").strip()[:120]
        if not clean_title:
            return False

        def _ren(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "UPDATE studio_artifacts SET title = ? WHERE id = ? AND user_id = ?",
                (clean_title, int(artifact_id), user_id),
            )
            return cur.rowcount > 0

        return self._run_write(_ren)

    def delete_studio_artifact(self, user_id: int, artifact_id: int) -> bool:
        """Delete a saved Learning Studio item owned by this user."""
        def _del(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "DELETE FROM studio_artifacts WHERE id = ? AND user_id = ?",
                (int(artifact_id), user_id),
            )
            return cur.rowcount > 0

        return self._run_write(_del)

    def get_user_presentations(
        self, user_id: int, limit: int = 25
    ) -> List[Dict[str, Any]]:
        """List saved presentations for a student, separate from active workspace sources."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, artifact_type, title, content_json, source_provider, model_name, created_at
                FROM studio_artifacts
                WHERE user_id = ? AND artifact_type = 'presentation'
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, int(limit)),
            ).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "artifact_type": r["artifact_type"],
                    "title": r["title"],
                    "content": json.loads(r["content_json"]),
                    "source_provider": r["source_provider"],
                    "model_name": r["model_name"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def get_user_studio_artifacts(
        self, user_id: int, limit: int = 12
    ) -> List[Dict[str, Any]]:
        """List saved Learning Studio items belonging directly to a student account."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, artifact_type, title, content_json, source_provider, model_name, created_at
                FROM studio_artifacts
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, int(limit)),
            ).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "artifact_type": r["artifact_type"],
                    "title": r["title"],
                    "content": json.loads(r["content_json"]),
                    "source_provider": r["source_provider"],
                    "model_name": r["model_name"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def get_notebook_studio_artifacts(
        self, user_id: int, notebook_id: int, limit: int = 12
    ) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, artifact_type, title, content_json, source_provider, model_name, created_at
                FROM studio_artifacts
                WHERE user_id = ? AND notebook_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, int(notebook_id), int(limit)),
            ).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "artifact_type": r["artifact_type"],
                    "title": r["title"],
                    "content": json.loads(r["content_json"]),
                    "source_provider": r["source_provider"],
                    "model_name": r["model_name"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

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

    def get_user_theme(self, user_id: int) -> str:
        """Return persisted UI theme preference ('dark' or 'light') for a user."""
        with self.connect(write=False) as conn:
            row = conn.execute(
                "SELECT theme_preference FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        if row and row["theme_preference"] in ("dark", "light"):
            return str(row["theme_preference"])
        return "dark"

    def update_user_theme(self, user_id: int, theme: str) -> str:
        """Persist UI theme preference ('dark' or 'light') for a user."""
        clean = "light" if str(theme).strip().lower() == "light" else "dark"

        def _op(conn: sqlite3.Connection) -> str:
            conn.execute(
                "UPDATE users SET theme_preference = ? WHERE id = ?",
                (clean, user_id),
            )
            return clean

        return self._run_write(_op)

    def get_user_theme_config(self, user_id: int) -> Dict[str, Any]:
        """Return full persisted theme config (mode, preset, custom colors) for a user."""
        with self.connect(write=False) as conn:
            row = conn.execute(
                "SELECT theme_preference, theme_preset, theme_custom_json FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        mode = "dark"
        preset = "ocean_blue"
        custom: Dict[str, str] = {}
        if row:
            if row["theme_preference"] in ("dark", "light"):
                mode = str(row["theme_preference"])
            if row["theme_preset"]:
                preset = str(row["theme_preset"])
            if row["theme_custom_json"]:
                try:
                    parsed = json.loads(row["theme_custom_json"])
                    if isinstance(parsed, dict):
                        custom = {
                            k: str(v)
                            for k, v in parsed.items()
                            if k in ("primary", "secondary", "button", "highlight")
                            and isinstance(v, str)
                            and v.startswith("#")
                            and len(v) in (4, 7)
                        }
                except Exception:
                    custom = {}
        return {"mode": mode, "preset": preset, "custom": custom}

    def update_user_theme_config(
        self,
        user_id: int,
        mode: Optional[str] = None,
        preset: Optional[str] = None,
        custom: Optional[Dict[str, str]] = None,
        clear_custom: bool = False,
    ) -> Dict[str, Any]:
        """Persist a student's theme mode, preset, and/or custom accent colors independently."""
        current = self.get_user_theme_config(user_id)
        new_mode = (
            ("light" if str(mode).strip().lower() == "light" else "dark")
            if mode is not None
            else current["mode"]
        )
        new_preset = str(preset).strip().lower() if preset is not None else current["preset"]
        if clear_custom:
            new_custom: Dict[str, str] = {}
        elif custom is not None:
            new_custom = {
                k: str(v).strip()
                for k, v in custom.items()
                if k in ("primary", "secondary", "button", "highlight")
                and isinstance(v, str)
                and v.strip().startswith("#")
                and len(v.strip()) in (4, 7)
            }
        else:
            new_custom = current["custom"]

        custom_json = json.dumps(new_custom) if new_custom else None

        def _op(conn: sqlite3.Connection) -> Dict[str, Any]:
            conn.execute(
                "UPDATE users SET theme_preference = ?, theme_preset = ?, theme_custom_json = ? WHERE id = ?",
                (new_mode, new_preset, custom_json, user_id),
            )
            return {"mode": new_mode, "preset": new_preset, "custom": new_custom}

        return self._run_write(_op)

    def get_topic_performance(self, user_id: int) -> List[Dict[str, Any]]:
        """Return per-topic accuracy across a user's completed quiz attempts (weakest first)."""
        with self.connect(write=False) as conn:
            rows = conn.execute(
                """
                SELECT COALESCE(NULLIF(TRIM(q.topic), ''), 'General') AS topic,
                       COUNT(*) AS total,
                       SUM(CASE WHEN aa.is_correct = 1 THEN 1 ELSE 0 END) AS correct
                FROM attempt_answers aa
                JOIN attempts a ON a.id = aa.attempt_id
                JOIN questions q ON q.id = aa.question_id
                WHERE a.user_id = ?
                GROUP BY COALESCE(NULLIF(TRIM(q.topic), ''), 'General')
                ORDER BY (CAST(SUM(CASE WHEN aa.is_correct = 1 THEN 1 ELSE 0 END) AS FLOAT) / COUNT(*)) ASC,
                         COUNT(*) DESC
                """,
                (user_id,),
            ).fetchall()
        results: List[Dict[str, Any]] = []
        for r in rows:
            total = int(r["total"])
            correct = int(r["correct"])
            acc = round((correct / total) * 100.0, 1) if total else 0.0
            results.append(
                {
                    "topic": str(r["topic"]),
                    "correct": correct,
                    "total": total,
                    "accuracy": acc,
                }
            )
        return results

    def upsert_learning_activity(
        self,
        user_id: int,
        activity_type: str,
        resource_key: str,
        title: str,
        status: str = "in_progress",
        progress_pct: float = 0.0,
        progress_label: str = "",
        state: Optional[Dict[str, Any]] = None,
        document_id: Optional[int] = None,
        allow_reopen: bool = False,
    ) -> int:
        """Idempotently save/update a student's resumable learning activity."""
        now = _utc_now()
        pct = max(0.0, min(100.0, float(progress_pct)))
        state_json = json.dumps(state, ensure_ascii=False) if state is not None else None
        completed_at = now if status == "completed" else None

        def _op(conn: sqlite3.Connection) -> int:
            existing = conn.execute(
                """
                SELECT id, status FROM learning_activities
                WHERE user_id = ? AND activity_type = ? AND resource_key = ?
                """,
                (user_id, activity_type, resource_key),
            ).fetchone()
            if existing:
                # Never overwrite a completed activity with in_progress unless explicitly reopened
                if existing["status"] == "completed" and status != "completed" and not allow_reopen:
                    return int(existing["id"])
                conn.execute(
                    """
                    UPDATE learning_activities
                    SET title = ?, document_id = ?, status = ?, progress_pct = ?,
                        progress_label = ?, state_json = ?, last_accessed_at = ?,
                        completed_at = COALESCE(?, completed_at)
                    WHERE id = ? AND user_id = ?
                    """,
                    (
                        title,
                        document_id,
                        status,
                        pct,
                        progress_label,
                        state_json,
                        now,
                        completed_at,
                        existing["id"],
                        user_id,
                    ),
                )
                return int(existing["id"])
            cur = conn.execute(
                """
                INSERT INTO learning_activities (
                    user_id, activity_type, resource_key, title, document_id,
                    status, progress_pct, progress_label, state_json,
                    created_at, last_accessed_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    activity_type,
                    resource_key,
                    title,
                    document_id,
                    status,
                    pct,
                    progress_label,
                    state_json,
                    now,
                    now,
                    completed_at,
                ),
            )
            return int(cur.lastrowid)

        return self._run_write(_op)

    def get_resumable_activities(self, user_id: int, limit: int = 6) -> List[Dict[str, Any]]:
        """Return unfinished ('in_progress') activities for a user, newest first."""
        with self.connect(write=False) as conn:
            rows = conn.execute(
                """
                SELECT la.*, d.filename AS document_filename
                FROM learning_activities la
                LEFT JOIN documents d ON d.id = la.document_id AND d.user_id = la.user_id
                WHERE la.user_id = ? AND la.status = 'in_progress'
                ORDER BY la.last_accessed_at DESC, la.id DESC
                LIMIT ?
                """,
                (user_id, max(1, int(limit))),
            ).fetchall()
        out: List[Dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            if item.get("state_json"):
                try:
                    item["state"] = json.loads(item["state_json"])
                except Exception:
                    item["state"] = {}
            else:
                item["state"] = {}
            out.append(item)
        return out

    def get_learning_activities(
        self,
        user_id: int,
        status: Optional[str] = None,
        activity_type: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Return bounded, user-isolated learning history records."""
        clauses = ["la.user_id = ?"]
        params: List[Any] = [user_id]
        if status and status != "all":
            clauses.append("la.status = ?")
            params.append(status)
        if activity_type and activity_type != "all":
            clauses.append("la.activity_type = ?")
            params.append(activity_type)
        params.append(max(1, int(limit)))
        sql = f"""
            SELECT la.*, d.filename AS document_filename
            FROM learning_activities la
            LEFT JOIN documents d ON d.id = la.document_id AND d.user_id = la.user_id
            WHERE {' AND '.join(clauses)}
            ORDER BY la.last_accessed_at DESC, la.id DESC
            LIMIT ?
        """
        with self.connect(write=False) as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [dict(r) for r in rows]

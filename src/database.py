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

            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub
                ON users(google_sub)
                WHERE google_sub IS NOT NULL
                """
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
                    source TEXT NOT NULL CHECK (source IN ('gemini_ai', 'local_ai', 'sample_preview')),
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

            # Persistent cross-user, cross-restart question bank to minimize AI API calls
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS question_cache (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content_hash TEXT NOT NULL,
                    difficulty TEXT NOT NULL CHECK (difficulty IN ('easy', 'medium', 'hard')),
                    topic_focus_norm TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL CHECK (source IN ('gemini_ai', 'local_ai')),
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

    def _migrate_quizzes_source_check(self) -> None:
        """Non-destructively widen quizzes.source CHECK to allow 'local_ai'."""
        with self._write_lock:
            conn = self._open_connection()
            try:
                row = conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name='quizzes'"
                ).fetchone()
                if not row or not row["sql"] or "'local_ai'" in row["sql"]:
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
                            source TEXT NOT NULL CHECK (source IN ('gemini_ai', 'local_ai', 'sample_preview')),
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
    ) -> int:
        char_count = len(extracted_text)
        word_count = len(extracted_text.split())
        now = _utc_now()

        def _insert(conn: sqlite3.Connection) -> int:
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

        return self._run_write(_insert)

    def get_user_documents(
        self, user_id: int, include_text: bool = True
    ) -> List[Dict[str, Any]]:
        """Return documents belonging to a user.

        Set ``include_text=False`` for selectors/listings to reduce memory usage
        when multiple students upload large PDFs.
        """
        cols = (
            "id, user_id, filename, file_type, file_size_bytes, page_count, "
            "char_count, word_count, sha256_hash, extracted_text, uploaded_at"
            if include_text
            else "id, user_id, filename, file_type, file_size_bytes, page_count, "
            "char_count, word_count, sha256_hash, uploaded_at"
        )
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT {cols}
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
        if not questions or source not in ("gemini_ai", "local_ai"):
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

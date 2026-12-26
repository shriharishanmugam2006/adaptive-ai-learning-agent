"""Automated structural, SQL/RLS, and migration-planner tests for backend/."""

from __future__ import annotations

import ast
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
SQL_PATH = BACKEND_DIR / "migrations" / "001_initial_supabase_schema.sql"


def test_all_backend_python_files_parse_cleanly() -> None:
    py_files = sorted(BACKEND_DIR.rglob("*.py"))
    assert len(py_files) >= 12
    for path in py_files:
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def test_supabase_schema_covers_all_tables_and_rls() -> None:
    sql = SQL_PATH.read_text(encoding="utf-8")
    expected_tables = (
        "profiles",
        "documents",
        "notebooks",
        "chat_messages",
        "studio_artifacts",
        "quizzes",
        "questions",
        "attempts",
        "attempt_answers",
        "learning_activities",
        "question_cache",
    )
    for table in expected_tables:
        assert f"CREATE TABLE IF NOT EXISTS public.{table}" in sql
        assert f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;" in sql
        assert "CREATE POLICY" in sql
    assert "freellmapi_ai" in sql
    assert "openrouter_ai" in sql
    assert "gemini_ai" in sql
    assert "auth.uid()" in sql


def test_backend_exposes_all_required_route_modules() -> None:
    main_src = (BACKEND_DIR / "app" / "main.py").read_text(encoding="utf-8")
    for name in (
        "/health",
        "/health/ready",
        "auth.router",
        "documents.router",
        "chat.router",
        "quizzes.router",
        "trivia.router",
        "spark.router",
        "history.router",
        "flashcards_router",
        "study_guides_router",
        "mindmaps_router",
        "presentations_router",
        "analytics.router",
        "settings_route.router",
    ):
        assert name in main_src


def test_backend_contains_no_hardcoded_secrets() -> None:
    forbidden = ("AIza" + "Sy", "sk-or-" + "v1-", "sk-" + "proj-")
    this_file = Path(__file__).resolve()
    for path in BACKEND_DIR.rglob("*"):
        if not path.is_file() or "__pycache__" in str(path) or path.resolve() == this_file:
            continue
        if path.suffix not in (".py", ".sql", ".md", ".txt", ".example"):
            continue
        txt = path.read_text(encoding="utf-8", errors="ignore")
        for marker in forbidden:
            assert marker not in txt, f"Possible hardcoded key prefix {marker!r} in {path}"


def test_backend_config_rejects_placeholders() -> None:
    import sys

    sys.path.insert(0, str(BACKEND_DIR.parent))
    from backend.app.config import Settings

    s = Settings()
    # Default example values must never be treated as configured
    s.supabase_url = "https://YOUR_PROJECT_REF.supabase.co"
    s.supabase_anon_key = "placeholder"
    s.supabase_jwt_secret = "your_supabase_jwt_secret_here"
    assert s.supabase_configured is False
    assert s.jwt_configured is False


def test_dry_run_migration_script_reads_existing_sqlite() -> None:
    import sys

    sys.path.insert(0, str(BACKEND_DIR.parent))
    from backend.scripts.migrate_sqlite_to_supabase import audit_sqlite

    db_path = BACKEND_DIR.parent / "data" / "quiz_ai.db"
    if not db_path.exists():
        return
    report = audit_sqlite(db_path)
    assert report["mode"] == "read_only_dry_run"
    assert report["row_counts"]["users"] >= 1
    assert "fk_import_order" in report and report["fk_import_order"][0] == "users"


def test_backend_requirements_include_pypdf() -> None:
    reqs = (BACKEND_DIR / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "pypdf" in reqs


def test_trivia_complete_matches_learning_activities_schema() -> None:
    trivia_src = (BACKEND_DIR / "app" / "routes" / "trivia.py").read_text(encoding="utf-8")
    assert '"resource_key":' in trivia_src
    assert '"activity_type": "trivia_time"' in trivia_src
    assert '"mode": payload.mode,\n        "progress_pct"' not in trivia_src

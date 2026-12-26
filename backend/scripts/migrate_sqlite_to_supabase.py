"""Read-only SQLite audit & dry-run migration planner for Supabase PostgreSQL."""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

TABLES = (
    "users",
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


def audit_sqlite(db_path: Path) -> dict:
    if not db_path.exists():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        counts = {}
        existing = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        for table in TABLES:
            counts[table] = (
                conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                if table in existing
                else None
            )
        return {
            "database": str(db_path),
            "mode": "read_only_dry_run",
            "fk_import_order": list(TABLES),
            "row_counts": counts,
        }
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Audit legacy SQLite DB before Supabase migration.")
    parser.add_argument("--db", default="data/quiz_ai.db", help="Path to existing SQLite database.")
    parser.add_argument("--out", default="", help="Optional path to write JSON dry-run audit report.")
    args = parser.parse_args()
    report = audit_sqlite(Path(args.db))
    text = json.dumps(report, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
    print(text)

# Lumina Learn / QUIZ AI — FastAPI + Supabase Backend (Phase 2)

This directory prepares the **FastAPI + Supabase PostgreSQL** backend for Phase 2 without modifying the working Streamlit application in the repository root.

## Structure

- `migrations/001_initial_supabase_schema.sql` — PostgreSQL schema mirroring all 11 SQLite tables with Row Level Security (RLS) policies on every user-owned table.
- `app/config.py` — Environment-only configuration (never hardcodes or logs credentials).
- `app/auth.py` — Supabase JWT verification (`HS256` / `RS256` via `PyJWT`) and `get_current_user` FastAPI dependency.
- `app/db.py` — Per-request Supabase client factory enforcing the caller's JWT for RLS.
- `app/providers.py` — Thin bridge reusing the root `src.provider_manager` (preserving Gemini → OpenRouter → FreeLLMAPI → Ollama fallback and secret redaction).
- `app/routes/` — Modular routers for all 12 API domains:
  1. `auth`
  2. `documents`
  3. `chat`
  4. `quizzes`
  5. `trivia`
  6. `history`
  7. `flashcards`
  8. `study_guides`
  9. `mindmaps`
  10. `presentations`
  11. `analytics`
  12. `settings`
- `scripts/migrate_sqlite_to_supabase.py` — Read-only SQLite audit & dry-run migration planner mapping legacy student records to Supabase Auth UUIDs.

## Setup (isolated venv recommended)

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\pip install -r backend\requirements.txt
copy backend\.env.example backend\.env
# Run backend\migrations\001_initial_supabase_schema.sql in Supabase SQL Editor
backend\.venv\Scripts\uvicorn backend.app.main:app --reload --port 8000
```

## SQLite → Supabase Migration Plan

1. **Schema rollout**: Execute `migrations/001_initial_supabase_schema.sql` on Supabase PostgreSQL.
2. **Dry-run audit**: Run `python backend/scripts/migrate_sqlite_to_supabase.py --db data/quiz_ai.db` to inspect row counts and verify no data loss before importing.
3. **Identity mapping**: Create or invite each legacy `users` row in Supabase Auth (`auth.users`) and record `legacy_user_id -> auth_user_uuid`.
   - Google OAuth users auto-link by verified email.
   - Local password users can trigger a password reset flow (avoiding weak re-hashing assumptions) or authenticate once against the legacy PBKDF2-SHA256 hash during cutover.
4. **Data backfill (idempotent)**: Copy in FK order: `profiles` → `documents` → `notebooks` → `chat_messages` → `studio_artifacts` → `quizzes` → `questions` → `attempts` → `attempt_answers` → `learning_activities` → `question_cache`.
5. **Dual-read verification**: Compare per-user counts (`documents`, `quizzes`, `attempts`, `studio_artifacts`, `learning_activities`) between SQLite and Supabase.
6. **Cutover**: Point the React frontend to FastAPI; keep SQLite read-only as a rollback snapshot.

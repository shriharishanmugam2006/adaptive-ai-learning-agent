-- ============================================================================
-- LUMINA AI — Safe Minimum-Privilege GRANT Script for Supabase `authenticated`
-- Fixes PostgreSQL 42501 ("permission denied for table ...") while keeping
-- Row Level Security (RLS) strictly enabled on all 11 tables.
--
-- SAFETY:
--   - Does NOT disable RLS.
--   - Does NOT grant access to `anon` or `PUBLIC`.
--   - Does NOT drop, reset, truncate, or modify any existing data.
--   - Safely rerunnable (idempotent).
--
-- SEQUENCES:
--   - All 11 tables use UUID primary keys via gen_random_uuid() (no SERIAL or
--     IDENTITY columns), so no sequence privileges are required.
-- ============================================================================

-- Allow PostgREST authenticated role to resolve objects in schema `public`
GRANT USAGE ON SCHEMA public TO authenticated;

-- 1. profiles: owner SELECT / INSERT / UPDATE only (no DELETE)
GRANT SELECT, INSERT, UPDATE ON TABLE public.profiles TO authenticated;

-- 2–10. User-owned tables (every row restricted by RLS auth.uid() = user_id)
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.documents TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.notebooks TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.chat_messages TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.studio_artifacts TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.quizzes TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.questions TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.attempts TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.attempt_answers TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.learning_activities TO authenticated;

-- 11. question_cache: read-only for authenticated (writes reserved for service_role)
GRANT SELECT ON TABLE public.question_cache TO authenticated;

-- Explicitly ensure `anon` has no table privileges on user data tables
REVOKE ALL ON TABLE
    public.profiles,
    public.documents,
    public.notebooks,
    public.chat_messages,
    public.studio_artifacts,
    public.quizzes,
    public.questions,
    public.attempts,
    public.attempt_answers,
    public.learning_activities,
    public.question_cache
FROM anon;

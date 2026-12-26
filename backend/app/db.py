"""Supabase PostgreSQL client factory scoped to caller JWT for Row Level Security."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status

from backend.app.config import get_settings


def get_user_supabase_client(access_token: str) -> Any:
    """Return a Supabase client authenticated as the caller so PostgreSQL RLS is enforced."""
    settings = get_settings()
    if not settings.supabase_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase is not configured. Set SUPABASE_URL and SUPABASE_ANON_KEY.",
        )
    try:
        from supabase import create_client  # type: ignore
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="supabase-py is not installed. Install backend/requirements.txt.",
        ) from exc

    client = create_client(settings.supabase_url, settings.supabase_anon_key)
    client.postgrest.auth(access_token)
    return client

"""Quiz History routes (RLS-scoped user attempts)."""

from fastapi import APIRouter, Depends, Query

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.db import get_user_supabase_client

router = APIRouter(prefix="/history", tags=["Quiz History"])


@router.get("")
def get_quiz_history(
    limit: int = Query(default=50, ge=1, le=200),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    sb = get_user_supabase_client(user.access_token)
    res = (
        sb.table("attempts")
        .select("*")
        .eq("user_id", user.user_id)
        .order("completed_at", desc=True)
        .limit(limit)
        .execute()
    )
    return {"attempts": res.data or []}

"""Quiz History routes (RLS-scoped user attempts)."""

from fastapi import APIRouter, Depends

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.db import get_user_supabase_client

router = APIRouter(prefix="/history", tags=["Quiz History"])


@router.get("")
def get_quiz_history(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    sb = get_user_supabase_client(user.access_token)
    res = sb.table("attempts").select("*").order("completed_at", desc=True).limit(50).execute()
    return {"attempts": res.data or []}

"""Quiz History routes (RLS-scoped user attempts)."""

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.db import get_user_supabase_client
from backend.app.evaluator import evaluate_assessment

router = APIRouter(prefix="/history", tags=["Quiz History"])

# The database only accepts these values for quizzes.source
ALLOWED_SOURCES = {"gemini_ai", "openrouter_ai", "freellmapi_ai", "local_ai", "sample_preview"}


class SaveAttemptRequest(BaseModel):
    title: str = "Practice Quiz"
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    source: str = "gemini_ai"
    items: List[Dict[str, Any]] = Field(min_length=1, max_length=50)


@router.post("")
def save_quiz_attempt(payload: SaveAttemptRequest, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    """Grade the answers on the server, then store the quiz and the attempt."""
    result = evaluate_assessment(payload.items)
    sb = get_user_supabase_client(user.access_token)
    quiz = (
        sb.table("quizzes")
        .insert(
            {
                "user_id": user.user_id,
                "title": payload.title.strip() or "Practice Quiz",
                "difficulty": payload.difficulty,
                "question_count": result["total_questions"],
                "time_limit_minutes": 1,  # practice quizzes are untimed; column must be > 0
                "source": payload.source if payload.source in ALLOWED_SOURCES else "gemini_ai",
            }
        )
        .execute()
    )
    quiz_id = quiz.data[0]["id"]
    row = {"user_id": user.user_id, "quiz_id": quiz_id}
    for key in ("score", "total_questions", "percentage", "correct_count", "incorrect_count", "unanswered_count"):
        row[key] = result[key]
    try:
        attempt = sb.table("attempts").insert(row).execute()
    except Exception:
        # Do not leave a quiz behind with no attempt
        sb.table("quizzes").delete().eq("id", quiz_id).eq("user_id", user.user_id).execute()
        raise
    return {"saved": True, "attempt": attempt.data[0]}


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

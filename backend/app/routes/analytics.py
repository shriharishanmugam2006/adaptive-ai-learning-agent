"""Analytics and Adaptive Learning routes."""

from fastapi import APIRouter, Depends

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.db import get_user_supabase_client

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/summary")
def analytics_summary(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    sb = get_user_supabase_client(user.access_token)
    attempts = (
        sb.table("attempts")
        .select("percentage,score,total_questions")
        .eq("user_id", user.user_id)
        .order("completed_at", desc=True)
        .limit(500)
        .execute()
    ).data or []
    docs = (
        sb.table("documents")
        .select("id")
        .eq("user_id", user.user_id)
        .limit(500)
        .execute()
    ).data or []
    avg = round(sum(float(a["percentage"]) for a in attempts) / len(attempts), 1) if attempts else 0.0
    best = round(max((float(a["percentage"]) for a in attempts), default=0.0), 1)
    return {
        "completed_quizzes": len(attempts),
        "average_score": avg,
        "best_score": best,
        "documents_count": len(docs),
    }

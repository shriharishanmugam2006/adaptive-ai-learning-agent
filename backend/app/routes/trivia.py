"""Trivia Time routes (Quick, Challenge, Presentation, Revision)."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.db import get_user_supabase_client
from backend.app.providers import generate_mcq_quiz

router = APIRouter(prefix="/trivia", tags=["Trivia Time"])


class TriviaStartRequest(BaseModel):
    mode: str = Field(pattern="^(quick|challenge|presentation|revision)$")
    document_ids: List[str] = []
    num_questions: int = Field(default=4, ge=3, le=15)
    difficulty: str = Field(default="easy", pattern="^(easy|medium|hard)$")
    category: str = ""
    provider: Optional[str] = None


class TriviaCompleteRequest(BaseModel):
    title: str = "Trivia Time Session"
    mode: str = Field(default="quick", pattern="^(quick|challenge|presentation|revision)$")
    difficulty: str = Field(default="easy", pattern="^(easy|medium|hard)$")
    category: str = ""
    score: int = Field(ge=0)
    total_questions: int = Field(ge=1)
    percentage: float = Field(ge=0.0, le=100.0)
    elapsed_seconds: int = Field(default=0, ge=0)


@router.get("/history")
def trivia_history(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    sb = get_user_supabase_client(user.access_token)
    res = (
        sb.table("learning_activities")
        .select("*")
        .eq("user_id", user.user_id)
        .eq("activity_type", "trivia_time")
        .order("last_accessed_at", desc=True)
        .limit(20)
        .execute()
    )
    return {"sessions": res.data or []}


@router.post("/complete")
def complete_trivia(payload: TriviaCompleteRequest, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    from datetime import datetime, timezone
    from uuid import uuid4

    now_iso = datetime.now(timezone.utc).isoformat()
    pct = round(float(payload.percentage), 1)
    sb = get_user_supabase_client(user.access_token)
    row = {
        "user_id": user.user_id,
        "activity_type": "trivia_time",
        "resource_key": f"trivia_{payload.mode}_{uuid4().hex[:12]}",
        "title": payload.title.strip() or "Trivia Time Session",
        "status": "completed",
        "progress_pct": pct,
        "progress_label": f"{payload.score}/{payload.total_questions} ({pct}%)",
        "state_json": {
            "mode": payload.mode,
            "difficulty": payload.difficulty,
            "category": payload.category.strip(),
            "score": payload.score,
            "total_questions": payload.total_questions,
            "percentage": pct,
            "elapsed_seconds": payload.elapsed_seconds,
        },
        "last_accessed_at": now_iso,
        "completed_at": now_iso,
    }
    res = sb.table("learning_activities").insert(row).execute()
    return {"saved": True, "session": (res.data or [row])[0]}


@router.post("/start")
def start_trivia(payload: TriviaStartRequest, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    if payload.mode in ("quick", "challenge"):
        if not payload.document_ids:
            raise HTTPException(status_code=400, detail="Explicitly select study material first.")
        sb = get_user_supabase_client(user.access_token)
        docs = (
            sb.table("documents")
            .select("extracted_text")
            .eq("user_id", user.user_id)
            .in_("id", payload.document_ids)
            .execute()
        ).data or []
        if not docs:
            raise HTTPException(status_code=404, detail="Selected documents not found.")
        combined = "\n\n".join(str(d.get("extracted_text") or "") for d in docs)
        return generate_mcq_quiz(
            document_text=combined,
            difficulty=payload.difficulty,
            num_questions=payload.num_questions,
            topic_focus=payload.category.strip(),
            provider=payload.provider,
            user_id=user.user_id,
        )
    return {"mode": payload.mode, "note": "Presentation and Revision trivia load from saved user records."}

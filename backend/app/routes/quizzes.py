"""Quiz generation and listing routes reusing src.provider_manager."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.db import get_user_supabase_client
from backend.app.providers import generate_mcq_quiz

router = APIRouter(prefix="/quizzes", tags=["Quizzes"])


class QuizGenerateRequest(BaseModel):
    document_ids: List[str]
    title: str = "AI Generated Quiz"
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    num_questions: int = Field(default=5, ge=3, le=15)
    topic_focus: str = ""
    provider: Optional[str] = None


@router.get("")
def list_quizzes(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    sb = get_user_supabase_client(user.access_token)
    res = sb.table("quizzes").select("*").order("created_at", desc=True).execute()
    return {"quizzes": res.data or []}


@router.post("/generate")
def generate_quiz_endpoint(payload: QuizGenerateRequest, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    if not payload.document_ids:
        raise HTTPException(status_code=400, detail="Select at least one document.")
    sb = get_user_supabase_client(user.access_token)
    docs_res = sb.table("documents").select("id,filename,extracted_text").in_("id", payload.document_ids).execute()
    docs = docs_res.data or []
    if not docs:
        raise HTTPException(status_code=404, detail="Selected documents were not found.")
    combined = "\n\n".join(str(d.get("extracted_text") or "") for d in docs)
    return generate_mcq_quiz(
        document_text=combined,
        difficulty=payload.difficulty,
        num_questions=payload.num_questions,
        topic_focus=payload.topic_focus,
        provider=payload.provider,
        user_id=user.user_id,
    )

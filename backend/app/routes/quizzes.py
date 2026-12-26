"""Quiz generation and listing routes reusing src.provider_manager."""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.db import get_user_supabase_client
from backend.app.evaluator import evaluate_assessment
from backend.app.providers import generate_mcq_quiz
from backend.app.question_bank import generate_typed_questions, get_usage_snapshot

router = APIRouter(prefix="/quizzes", tags=["Quizzes"])


class QuizGenerateRequest(BaseModel):
    document_ids: List[str]
    title: str = "AI Generated Quiz"
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    num_questions: int = Field(default=5, ge=3, le=15)
    topic_focus: str = ""
    provider: Optional[str] = None


class EvaluationItemRequest(BaseModel):
    question: Dict[str, Any]
    selected_index: Optional[int] = None
    selected_text: Optional[str] = None
    question_type: Optional[str] = None


class EvaluateAssessmentRequest(BaseModel):
    items: List[EvaluationItemRequest] = Field(min_length=1)


class TypedQuizGenerateRequest(BaseModel):
    document_ids: List[str] = []
    topic_text: str = ""
    question_type: str = Field(
        default="mcq",
        pattern="^(mcq|true_false|fill_blank|short_answer|descriptive)$",
    )
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    num_questions: int = Field(default=5, ge=1, le=15)
    topic_focus: str = ""
    use_cache: bool = True
    fresh: bool = False
    exclude_stems: List[str] = []
    provider: Optional[str] = None


@router.get("/usage")
def quiz_usage_endpoint(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    """Return safe API usage and smart question cache statistics (no secrets)."""
    _ = user
    return get_usage_snapshot()


@router.post("/generate-typed")
def generate_typed_quiz_endpoint(
    payload: TypedQuizGenerateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    """Generate validated MCQ, True/False, Fill-in-the-blank, Short, or Descriptive questions."""
    source_parts: List[str] = []
    if payload.document_ids:
        sb = get_user_supabase_client(user.access_token)
        docs_res = (
            sb.table("documents")
            .select("id,filename,extracted_text")
            .eq("user_id", user.user_id)
            .in_("id", payload.document_ids)
            .execute()
        )
        docs = docs_res.data or []
        if not docs:
            raise HTTPException(status_code=404, detail="Selected documents were not found for your account.")
        source_parts.extend(str(d.get("extracted_text") or "") for d in docs)

    if payload.topic_text.strip():
        source_parts.append(payload.topic_text.strip())

    combined = "\n\n".join(p for p in source_parts if p.strip())
    if len(combined.strip()) < 30:
        raise HTTPException(
            status_code=400,
            detail="Select a document or enter at least 30 characters of topic material.",
        )

    try:
        return generate_typed_questions(
            source_text=combined,
            question_type=payload.question_type,
            difficulty=payload.difficulty,
            num_questions=payload.num_questions,
            topic_focus=payload.topic_focus,
            provider=payload.provider,
            user_id=user.user_id,
            use_cache=payload.use_cache,
            fresh=payload.fresh,
            exclude_stems=payload.exclude_stems,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="AI provider could not generate validated questions right now. Please retry shortly.",
        ) from exc


@router.post("/evaluate")
def evaluate_quiz_endpoint(
    payload: EvaluateAssessmentRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    """Authoritative backend answer evaluation for all question types and modules."""
    _ = user  # Auth required; keeps evaluation strictly scoped to signed-in callers
    return evaluate_assessment([item.model_dump() for item in payload.items])


@router.get("")
def list_quizzes(
    limit: int = Query(default=50, ge=1, le=200),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    sb = get_user_supabase_client(user.access_token)
    res = (
        sb.table("quizzes")
        .select("*")
        .eq("user_id", user.user_id)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return {"quizzes": res.data or []}


@router.post("/generate")
def generate_quiz_endpoint(payload: QuizGenerateRequest, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    if not payload.document_ids:
        raise HTTPException(status_code=400, detail="Select at least one document.")
    sb = get_user_supabase_client(user.access_token)
    docs_res = (
        sb.table("documents")
        .select("id,filename,extracted_text")
        .eq("user_id", user.user_id)
        .in_("id", payload.document_ids)
        .execute()
    )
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

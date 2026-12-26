"""Spark Study routes (Quick Spark, Study Quest, Deep Focus)."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.db import get_user_supabase_client
from backend.app.providers import generate_spark

router = APIRouter(prefix="/spark", tags=["Spark Study"])


class SparkGenerateRequest(BaseModel):
    mode: str = Field(default="quick_spark", pattern="^(quick_spark|study_quest|deep_focus)$")
    source_text: Optional[str] = None
    source_label: str = "Pasted Notes"
    document_ids: List[str] = []
    provider: Optional[str] = None


@router.get("/sessions")
def list_spark_sessions(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    sb = get_user_supabase_client(user.access_token)
    res = (
        sb.table("learning_activities")
        .select("*")
        .eq("user_id", user.user_id)
        .eq("activity_type", "spark_study")
        .order("last_accessed_at", desc=True)
        .limit(20)
        .execute()
    )
    return {"sessions": res.data or []}


@router.post("/generate")
def generate_spark_endpoint(
    payload: SparkGenerateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    text = (payload.source_text or "").strip()
    label = payload.source_label
    if not text and payload.document_ids:
        sb = get_user_supabase_client(user.access_token)
        docs = (
            sb.table("documents")
            .select("filename,extracted_text")
            .eq("user_id", user.user_id)
            .in_("id", payload.document_ids)
            .execute()
        ).data or []
        if not docs:
            raise HTTPException(status_code=404, detail="Selected documents were not found.")
        text = "\n\n".join(str(d.get("extracted_text") or "") for d in docs)
        label = ", ".join(str(d.get("filename") or "Document") for d in docs)
    if len(text) < 80:
        raise HTTPException(
            status_code=400,
            detail="Provide at least 80 characters of study material or select a document.",
        )
    return generate_spark(
        source_text=text,
        source_label=label,
        mode=payload.mode,
        provider=payload.provider,
        user_id=user.user_id,
    )

"""AI Chat routes: document-grounded Q&A + general academic & programming assistant."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.db import get_user_supabase_client
from backend.app.providers import answer_chat

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["AI Chat"])


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    document_ids: List[str] = []
    provider: Optional[str] = None
    history: List[Dict[str, Any]] = []


def _answer_general_question(
    question: str,
    history: List[Dict[str, Any]],
    provider: Optional[str],
    user_id: str,
) -> Dict[str, Any]:
    """Answer general academic, coding, exam prep, or quiz-review questions without requiring a document."""
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
    from src.provider_manager import invoke_llm_with_fallback

    messages: List[Any] = [
        SystemMessage(
            content=(
                "You are LUMINA AI, a clear, friendly educational tutor. Help students understand concepts, "
                "solve problems step-by-step, explain code and debugging errors, summarize notes, prepare for exams, "
                "and explain incorrect quiz answers. Use simple language and structured headings/bullets. "
                "Clearly state uncertainty instead of inventing facts."
            )
        )
    ]
    for msg in history[-6:]:
        role = str(msg.get("role") or "")
        content = str(msg.get("content") or "").strip()
        if not content:
            continue
        if role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "assistant":
            messages.append(AIMessage(content=content))
    messages.append(HumanMessage(content=question))

    wrapped = invoke_llm_with_fallback(
        feature="ai_chat_general",
        call_fn=lambda llm, _m: llm.invoke(messages),
        provider=provider,
        user_id=user_id,
    )
    raw = wrapped["result"].content if hasattr(wrapped["result"], "content") else str(wrapped["result"])
    if isinstance(raw, list):
        raw = "".join(str(p.get("text", p) if isinstance(p, dict) else p) for p in raw)
    return {
        "answer": str(raw).strip(),
        "references": [],
        "source_grounded": False,
        "source_provider": wrapped.get("source_provider"),
        "model_name": wrapped.get("model_name"),
    }


@router.post("")
def send_chat_message(payload: ChatRequest, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Please enter a question.")

    if payload.document_ids:
        sb = get_user_supabase_client(user.access_token)
        docs_res = (
            sb.table("documents")
            .select("id,filename,extracted_text,sha256_hash,char_count")
            .eq("user_id", user.user_id)
            .in_("id", payload.document_ids)
            .execute()
        )
        docs = docs_res.data or []
        if not docs:
            raise HTTPException(status_code=404, detail="No matching accessible documents found.")
        try:
            return answer_chat(
                question=question,
                selected_docs=docs,
                chat_history=payload.history,
                provider=payload.provider,
                user_id=user.user_id,
            )
        except Exception:
            logger.exception("Document AI chat error for user %s", user.user_id)
            raise HTTPException(
                status_code=502,
                detail="AI assistant could not respond right now. Please try again shortly.",
            )

    try:
        return _answer_general_question(
            question=question,
            history=payload.history,
            provider=payload.provider,
            user_id=user.user_id,
        )
    except Exception:
        logger.exception("General AI chat error for user %s", user.user_id)
        raise HTTPException(
            status_code=502,
            detail="AI assistant could not respond right now. Please try again shortly.",
        )

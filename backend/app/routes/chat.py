"""AI Chat routes grounded strictly in caller-selected documents."""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.db import get_user_supabase_client
from backend.app.providers import answer_chat

router = APIRouter(prefix="/chat", tags=["AI Chat"])


class ChatRequest(BaseModel):
    question: str
    document_ids: List[str]
    provider: Optional[str] = None
    history: List[Dict[str, Any]] = []


@router.post("")
def send_chat_message(payload: ChatRequest, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    if not payload.document_ids:
        raise HTTPException(status_code=400, detail="Select at least one document before chatting.")
    sb = get_user_supabase_client(user.access_token)
    docs_res = sb.table("documents").select("id,filename,extracted_text,sha256_hash,char_count").in_("id", payload.document_ids).execute()
    docs = docs_res.data or []
    if not docs:
        raise HTTPException(status_code=404, detail="No matching accessible documents found.")
    result = answer_chat(
        question=payload.question,
        selected_docs=docs,
        chat_history=payload.history,
        provider=payload.provider,
        user_id=user.user_id,
    )
    return result

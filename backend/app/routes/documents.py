"""Documents routes (RLS-scoped CRUD + real multipart PDF/TXT/DOCX/PPTX extraction)."""

import sys
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.db import get_user_supabase_client

ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

router = APIRouter(prefix="/documents", tags=["Documents"])


class DocumentCreate(BaseModel):
    filename: str
    file_type: str
    file_size_bytes: int
    page_count: int | None = None
    extracted_text: str
    sha256_hash: str


@router.get("")
def list_documents(
    limit: int = Query(default=100, ge=1, le=200),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    sb = get_user_supabase_client(user.access_token)
    res = (
        sb.table("documents")
        .select("id,filename,file_type,file_size_bytes,page_count,word_count,created_at")
        .eq("user_id", user.user_id)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return {"documents": res.data or []}


@router.get("/{document_id}")
def get_document(document_id: str, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    sb = get_user_supabase_client(user.access_token)
    res = (
        sb.table("documents")
        .select("*")
        .eq("id", document_id)
        .eq("user_id", user.user_id)
        .limit(1)
        .execute()
    )
    rows = res.data or []
    if not rows:
        raise HTTPException(status_code=404, detail="Document not found.")
    return {"document": rows[0]}


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    """Validate and extract real text from uploaded PDF/TXT/DOCX/PPTX files via document_processor."""
    from src.document_processor import DocumentProcessingError, extract_spark_source_bytes

    data = await file.read()
    try:
        extracted = extract_spark_source_bytes(file.filename or "upload.txt", data)
    except DocumentProcessingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    sb = get_user_supabase_client(user.access_token)
    row = {
        "user_id": user.user_id,
        "filename": extracted.filename,
        "file_type": extracted.file_type,
        "file_size_bytes": extracted.file_size_bytes,
        "page_count": extracted.page_count,
        "extracted_text": extracted.text,
        "char_count": extracted.char_count,
        "word_count": extracted.word_count,
        "sha256_hash": extracted.sha256_hash,
    }
    res = sb.table("documents").insert(row).execute()
    return {"document": (res.data or [row])[0]}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_document(payload: DocumentCreate, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    if payload.file_type not in ("pdf", "txt", "docx", "pptx"):
        raise HTTPException(status_code=400, detail="Unsupported file type.")
    sb = get_user_supabase_client(user.access_token)
    words = len(payload.extracted_text.split())
    row = {
        "user_id": user.user_id,
        "filename": payload.filename,
        "file_type": payload.file_type,
        "file_size_bytes": payload.file_size_bytes,
        "page_count": payload.page_count,
        "extracted_text": payload.extracted_text,
        "char_count": len(payload.extracted_text),
        "word_count": words,
        "sha256_hash": payload.sha256_hash,
    }
    res = sb.table("documents").insert(row).execute()
    return {"document": (res.data or [row])[0]}


@router.delete("/{document_id}")
def delete_document(document_id: str, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    sb = get_user_supabase_client(user.access_token)
    sb.table("documents").delete().eq("id", document_id).eq("user_id", user.user_id).execute()
    return {"deleted": True, "id": document_id}

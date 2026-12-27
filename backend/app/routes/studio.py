"""Learning Studio routers: Flashcards, Study Guides, Infographics, Mind Maps, and Presentations."""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.db import get_user_supabase_client
from backend.app.providers import generate_artifact

logger = logging.getLogger(__name__)


class StudioGenerateRequest(BaseModel):
    document_ids: List[str] = Field(min_length=1, description="One or more uploaded document IDs.")
    provider: Optional[str] = None
    presentation_options: Optional[Dict[str, Any]] = None


def _validate_artifact_response(artifact_type: str, result: Any) -> Dict[str, Any]:
    """Ensure generated studio responses are structured dicts before returning to clients."""
    if not isinstance(result, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI provider returned an invalid {artifact_type} response.",
        )
    if artifact_type == "flashcards":
        cards = result.get("content")
        if isinstance(cards, dict) and isinstance(cards.get("flashcards"), list):
            cards = cards["flashcards"]
        if not isinstance(cards, list) or len(cards) == 0:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="No valid flashcards were generated from the selected document.",
            )
        valid_cards = [
            c for c in cards if isinstance(c, dict) and str(c.get("front") or "").strip() and str(c.get("back") or "").strip()
        ]
        if not valid_cards:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Generated flashcards were incomplete or malformed. Please try again.",
            )
        return {**result, "content": valid_cards}
    return result


def _build_studio_router(prefix: str, tag: str, artifact_type: str) -> APIRouter:
    r = APIRouter(prefix=prefix, tags=[tag])

    @r.get("")
    def list_items(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
        sb = get_user_supabase_client(user.access_token)
        res = (
            sb.table("studio_artifacts")
            .select("id,artifact_type,title,content_json,source_provider,model_name,created_at")
            .eq("user_id", user.user_id)
            .eq("artifact_type", artifact_type)
            .order("created_at", desc=True)
            .limit(50)
            .execute()
        )
        return {"items": res.data or []}

    @r.post("/generate")
    def generate_item(payload: StudioGenerateRequest, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
        doc_ids = [str(d).strip() for d in payload.document_ids if str(d).strip()]
        if not doc_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Select at least one uploaded document first.",
            )

        sb = get_user_supabase_client(user.access_token)
        docs = (
            sb.table("documents")
            .select("id,filename,extracted_text,sha256_hash,char_count")
            .eq("user_id", user.user_id)
            .in_("id", doc_ids)
            .execute()
        ).data or []
        if not docs:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Selected documents were not found for your account.",
            )

        usable_docs = [d for d in docs if len(str(d.get("extracted_text") or "").strip()) >= 20]
        if not usable_docs:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Selected document does not contain enough readable text to generate study materials.",
            )

        try:
            started = time.monotonic()
            raw_result = generate_artifact(
                artifact_type=artifact_type,
                selected_docs=usable_docs,
                user_id=user.user_id,
                provider=payload.provider,
                presentation_options=payload.presentation_options if artifact_type == "presentation" else None,
            )
            logger.warning(
                "TIMING %s: %.1f seconds, provider=%s, model=%s",
                artifact_type,
                time.monotonic() - started,
                raw_result.get("source_provider") if isinstance(raw_result, dict) else None,
                raw_result.get("model_name") if isinstance(raw_result, dict) else None,
            )
        except ModuleNotFoundError as exc:
            logger.error("Missing backend runtime dependency during %s generation: %s", artifact_type, exc.name)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI generation dependencies are not installed in the backend environment. Install backend/requirements.txt.",
            ) from exc
        except TimeoutError as exc:
            logger.warning("Timeout during %s generation for user %s", artifact_type, user.user_id)
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="AI generation timed out. Please try again shortly.",
            ) from exc
        except HTTPException:
            raise
        except Exception as exc:
            exc_name = type(exc).__name__
            if exc_name == "QuizGenerationError":
                logger.warning("%s generation error: %s", artifact_type, str(exc)[:200])
                if "rate limit" in str(exc).lower():
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail="AI request limit reached. Wait one minute, then try again.",
                    ) from exc
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="AI provider could not generate this resource right now. Please try again or check provider settings.",
                ) from exc
            logger.exception("Unexpected error during %s generation", artifact_type)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Unable to generate {artifact_type.replace('_', ' ')} right now. Please try again.",
            ) from exc

        return _validate_artifact_response(artifact_type, raw_result)

    return r


flashcards_router = _build_studio_router("/flashcards", "Flashcards", "flashcards")
study_guides_router = _build_studio_router("/study-guides", "Study Guides", "study_guide")
infographics_router = _build_studio_router("/infographics", "Infographics", "infographic")
mindmaps_router = _build_studio_router("/mindmaps", "Mind Maps", "mindmap")
presentations_router = _build_studio_router("/presentations", "Presentations", "presentation")

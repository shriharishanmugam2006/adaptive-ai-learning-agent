"""User Settings routes (theme preferences; never exposes API keys)."""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.db import get_user_supabase_client
from backend.app.providers import get_provider_status

router = APIRouter(prefix="/settings", tags=["User Settings"])


class ThemeUpdateRequest(BaseModel):
    theme_preference: Optional[str] = Field(default=None, pattern="^(dark|light)$")
    theme_preset: Optional[str] = None
    theme_custom_json: Optional[Dict[str, Any]] = None


@router.get("")
def get_settings_endpoint(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    sb = get_user_supabase_client(user.access_token)
    res = sb.table("profiles").select("theme_preference,theme_preset,theme_custom_json").eq("id", user.user_id).execute()
    profile = (res.data or [{}])[0]
    providers = get_provider_status(timeout=0.5)
    return {
        "theme": profile,
        "providers": {
            k: {"available": providers[k]["available"], "role": providers[k]["role"]}
            for k in ("gemini", "openrouter", "freellmapi", "local")
        },
    }


@router.patch("/theme")
def update_theme(payload: ThemeUpdateRequest, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if updates:
        sb = get_user_supabase_client(user.access_token)
        sb.table("profiles").update(updates).eq("id", user.user_id).execute()
    return {"updated": True, "changes": updates}

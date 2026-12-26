"""Authentication routes (Supabase JWT identity inspection)."""

from fastapi import APIRouter, Depends

from backend.app.auth import AuthenticatedUser, get_current_user
from backend.app.config import get_settings

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.get("/me")
def get_me(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return {"user_id": user.user_id, "email": user.email, "role": user.role}


@router.get("/status")
def auth_status() -> dict:
    settings = get_settings()
    return {
        "supabase_configured": settings.supabase_configured,
        "jwt_configured": settings.jwt_configured,
        "mode": "supabase_jwt",
    }

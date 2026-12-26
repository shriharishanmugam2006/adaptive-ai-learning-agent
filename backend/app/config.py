"""Environment-only backend configuration (never hardcodes or exposes secrets)."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent

# Load backend/.env if present, then root .env without overriding explicit env vars
load_dotenv(dotenv_path=BACKEND_DIR / ".env", override=False)
load_dotenv(dotenv_path=ROOT_DIR / ".env", override=False)


DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "https://adaptive-ai-learning-agent.pages.dev",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://localhost:8501",
)


def _parse_cors_origins(raw_origins: str | None) -> List[str]:
    """Parse comma-separated CORS origins, rejecting wildcards for credentialed requests."""
    if not raw_origins:
        return list(DEFAULT_CORS_ORIGINS)
    seen: set[str] = set()
    origins: List[str] = []
    for item in raw_origins.split(","):
        origin = item.strip().strip('"').strip("'").rstrip("/")
        if not origin or origin == "*" or origin in seen:
            continue
        seen.add(origin)
        origins.append(origin)
    return origins or list(DEFAULT_CORS_ORIGINS)


class Settings:
    def __init__(self) -> None:
        self.app_name: str = "LUMINA AI API"
        self.app_version: str = "2.0.0"
        self.app_env: str = os.getenv("APP_ENV", "development").strip()
        raw_origins = os.getenv("CORS_ORIGINS")
        self.cors_origins: List[str] = _parse_cors_origins(raw_origins)

        # Supabase config (never printed or logged)
        self.supabase_url: str = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
        self.supabase_anon_key: str = os.getenv("SUPABASE_ANON_KEY", "").strip()
        self.supabase_jwt_secret: str = os.getenv("SUPABASE_JWT_SECRET", "").strip()
        self.supabase_jwt_audience: str = os.getenv("SUPABASE_JWT_AUDIENCE", "authenticated").strip()

    @property
    def supabase_url_valid(self) -> bool:
        return bool(
            self.supabase_url
            and "YOUR_PROJECT_REF" not in self.supabase_url
            and self.supabase_url.startswith(("https://", "http://"))
        )

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url_valid and self.supabase_anon_key)

    @property
    def supabase_issuer(self) -> str:
        return f"{self.supabase_url}/auth/v1" if self.supabase_url_valid else ""

    @property
    def supabase_jwks_url(self) -> str:
        return f"{self.supabase_url}/auth/v1/.well-known/jwks.json" if self.supabase_url_valid else ""

    @property
    def jwks_configured(self) -> bool:
        """True when Supabase URL is configured for asymmetric JWKS (ES256 / RS256) verification."""
        return self.supabase_url_valid

    @property
    def hs256_configured(self) -> bool:
        """True only when a non-placeholder legacy HS256 JWT secret is explicitly set."""
        return bool(
            self.supabase_jwt_secret
            and self.supabase_jwt_secret != "your_supabase_jwt_secret_here"
        )

    @property
    def jwt_configured(self) -> bool:
        """True when ES256 JWKS verification and/or legacy HS256 verification is configured."""
        return bool(self.jwks_configured or self.hs256_configured)

    @property
    def jwt_mode(self) -> str:
        if self.jwks_configured and self.hs256_configured:
            return "jwks+hs256"
        if self.jwks_configured:
            return "jwks"
        if self.hs256_configured:
            return "hs256"
        return "unconfigured"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

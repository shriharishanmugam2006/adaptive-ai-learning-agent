"""Supabase JWT verification dependency for FastAPI routes (ES256 JWKS primary, optional HS256)."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.app.config import get_settings

_bearer = HTTPBearer(auto_error=False)
_ASYMMETRIC_ALGS = ("ES256", "RS256")


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    email: str
    role: str
    access_token: str


@lru_cache(maxsize=4)
def _get_jwks_client(jwks_url: str):
    import jwt  # type: ignore

    return jwt.PyJWKClient(jwks_url)


def verify_supabase_jwt(token: str) -> AuthenticatedUser:
    """Verify a Supabase-issued JWT using PyJWT.

    - Supports ES256 (active P-256 Supabase signing key) and RS256 via JWKS without
      requiring the legacy HS256 secret.
    - Supports legacy HS256 only when SUPABASE_JWT_SECRET is explicitly configured.
    - Always enforces signature, expiration, audience, and issuer verification.
    - Rejects unsigned tokens (`alg: none`) and missing/unsupported algorithms.
    """
    settings = get_settings()
    if not token or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token.",
        )
    if not settings.jwt_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase JWT verification is not configured on this server.",
        )

    try:
        import jwt  # type: ignore
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PyJWT is required for JWT verification. Install backend/requirements.txt.",
        ) from exc

    decode_options = {
        "verify_signature": True,
        "verify_exp": True,
        "verify_aud": True,
        "verify_iss": bool(settings.supabase_issuer),
        "require": ["exp", "sub", "aud"] + (["iss"] if settings.supabase_issuer else []),
    }

    try:
        header = jwt.get_unverified_header(token)
        alg = str(header.get("alg") or "").strip().upper()
        if not alg or alg == "NONE":
            raise jwt.InvalidTokenError("Unsigned or algorithm-less JWT is not allowed.")

        if alg in _ASYMMETRIC_ALGS:
            if not settings.jwks_configured:
                raise jwt.InvalidTokenError("JWKS verification is not configured.")
            jwks_client = _get_jwks_client(settings.supabase_jwks_url)
            signing_key = jwks_client.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                audience=settings.supabase_jwt_audience,
                issuer=settings.supabase_issuer,
                options=decode_options,
            )
        elif alg == "HS256":
            if not settings.hs256_configured:
                raise jwt.InvalidTokenError("HS256 JWT verification is not configured.")
            payload = jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience=settings.supabase_jwt_audience,
                issuer=settings.supabase_issuer or None,
                options=decode_options,
            )
        else:
            raise jwt.InvalidTokenError("Unsupported JWT algorithm.")
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        ) from exc
    except Exception as exc:
        # Handle JWKS fetch/key errors cleanly without leaking secrets or internals
        if type(exc).__name__.startswith("PyJWK"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication signing key.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication verification failed.",
        ) from exc

    sub = str(payload.get("sub") or "").strip()
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token missing subject claim.",
        )

    return AuthenticatedUser(
        user_id=sub,
        email=str(payload.get("email") or "").strip().lower(),
        role=str(payload.get("role") or "authenticated"),
        access_token=token,
    )


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> AuthenticatedUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header with Bearer token is required.",
        )
    return verify_supabase_jwt(credentials.credentials)

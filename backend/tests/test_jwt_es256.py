"""Tests for ES256 JWKS JWT readiness configuration and strict verification rules."""

from __future__ import annotations

import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.config import Settings


def test_es256_jwks_marks_jwt_configured_without_hs256_secret() -> None:
    s = Settings()
    s.supabase_url = "https://exampleproj.supabase.co"
    s.supabase_anon_key = "anon-public-key"
    s.supabase_jwt_secret = ""

    assert s.supabase_configured is True
    assert s.jwks_configured is True
    assert s.hs256_configured is False
    assert s.jwt_configured is True
    assert s.jwt_mode == "jwks"
    assert s.supabase_jwks_url == "https://exampleproj.supabase.co/auth/v1/.well-known/jwks.json"
    assert s.supabase_issuer == "https://exampleproj.supabase.co/auth/v1"


def test_both_jwks_and_hs256_reports_combined_mode() -> None:
    s = Settings()
    s.supabase_url = "https://exampleproj.supabase.co"
    s.supabase_anon_key = "anon-public-key"
    s.supabase_jwt_secret = "explicit-legacy-secret"

    assert s.jwks_configured is True
    assert s.hs256_configured is True
    assert s.jwt_configured is True
    assert s.jwt_mode == "jwks+hs256"


def test_placeholder_values_stay_unconfigured() -> None:
    s = Settings()
    s.supabase_url = "https://YOUR_PROJECT_REF.supabase.co"
    s.supabase_anon_key = "placeholder"
    s.supabase_jwt_secret = "your_supabase_jwt_secret_here"

    assert s.supabase_configured is False
    assert s.jwks_configured is False
    assert s.hs256_configured is False
    assert s.jwt_configured is False
    assert s.jwt_mode == "unconfigured"


def _load_auth_with_stubs(monkeypatch: pytest.MonkeyPatch, fake_jwt: types.ModuleType, fake_settings: Settings):
    """Import backend.app.auth cleanly even when fastapi/PyJWT are in backend/.venv."""
    fake_fastapi = types.ModuleType("fastapi")

    class _HTTPException(Exception):
        def __init__(self, status_code: int, detail: str = "") -> None:
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

    fake_fastapi.Depends = lambda fn=None: fn
    fake_fastapi.HTTPException = _HTTPException
    fake_fastapi.status = SimpleNamespace(
        HTTP_401_UNAUTHORIZED=401,
        HTTP_503_SERVICE_UNAVAILABLE=503,
    )

    fake_sec = types.ModuleType("fastapi.security")
    fake_sec.HTTPAuthorizationCredentials = object
    fake_sec.HTTPBearer = lambda auto_error=False: object()

    monkeypatch.setitem(sys.modules, "fastapi", fake_fastapi)
    monkeypatch.setitem(sys.modules, "fastapi.security", fake_sec)
    monkeypatch.setitem(sys.modules, "jwt", fake_jwt)
    sys.modules.pop("backend.app.auth", None)

    import backend.app.auth as auth_mod

    monkeypatch.setattr(auth_mod, "get_settings", lambda: fake_settings)
    auth_mod._get_jwks_client.cache_clear()
    return auth_mod, _HTTPException


def test_es256_jwks_verification_and_rejection_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict = {}

    class _InvalidTokenError(Exception):
        pass

    class _ExpiredSignatureError(_InvalidTokenError):
        pass

    class _FakeJWKSClient:
        def __init__(self, url: str) -> None:
            captured["jwks_url"] = url

        def get_signing_key_from_jwt(self, token: str):
            captured["key_token"] = token
            return SimpleNamespace(key="EC_P256_PUBLIC_KEY")

    fake_jwt = types.ModuleType("jwt")
    fake_jwt.InvalidTokenError = _InvalidTokenError
    fake_jwt.ExpiredSignatureError = _ExpiredSignatureError
    fake_jwt.PyJWKClient = _FakeJWKSClient

    def _get_header(token: str) -> dict:
        if token == "unsigned":
            return {"alg": "none"}
        if token == "hs256_tok":
            return {"alg": "HS256"}
        return {"alg": "ES256"}

    def _decode(token: str, key, algorithms, audience, issuer, options):
        captured["decode"] = {
            "key": key,
            "algorithms": algorithms,
            "audience": audience,
            "issuer": issuer,
            "options": options,
        }
        if token == "expired_es256":
            raise _ExpiredSignatureError("expired")
        if token == "no_sub":
            return {"email": "a@b.com"}
        return {"sub": "user-uuid-123", "email": "Student@College.EDU", "role": "authenticated"}

    fake_jwt.get_unverified_header = _get_header
    fake_jwt.decode = _decode

    settings = Settings()
    settings.supabase_url = "https://myproj.supabase.co"
    settings.supabase_anon_key = "anon-key"
    settings.supabase_jwt_secret = ""  # Legacy HS256 NOT configured
    settings.supabase_jwt_audience = "authenticated"

    auth_mod, http_exc = _load_auth_with_stubs(monkeypatch, fake_jwt, settings)

    # 1. Valid ES256 token passes via JWKS without HS256 secret
    user = auth_mod.verify_supabase_jwt("valid_es256")
    assert user.user_id == "user-uuid-123"
    assert user.email == "student@college.edu"
    assert captured["jwks_url"] == "https://myproj.supabase.co/auth/v1/.well-known/jwks.json"
    assert captured["decode"]["key"] == "EC_P256_PUBLIC_KEY"
    assert captured["decode"]["algorithms"] == ["ES256"]
    assert captured["decode"]["audience"] == "authenticated"
    assert captured["decode"]["issuer"] == "https://myproj.supabase.co/auth/v1"
    assert captured["decode"]["options"]["verify_signature"] is True
    assert captured["decode"]["options"]["verify_exp"] is True
    assert captured["decode"]["options"]["verify_aud"] is True
    assert captured["decode"]["options"]["verify_iss"] is True

    # 2. Unsigned alg=none token rejected with 401
    with pytest.raises(http_exc) as exc_info:
        auth_mod.verify_supabase_jwt("unsigned")
    assert exc_info.value.status_code == 401

    # 3. HS256 token rejected when SUPABASE_JWT_SECRET is not configured
    with pytest.raises(http_exc) as exc_info:
        auth_mod.verify_supabase_jwt("hs256_tok")
    assert exc_info.value.status_code == 401

    # 4. Expired ES256 token rejected with 401
    with pytest.raises(http_exc) as exc_info:
        auth_mod.verify_supabase_jwt("expired_es256")
    assert exc_info.value.status_code == 401

    # 5. Missing sub claim rejected with 401
    with pytest.raises(http_exc) as exc_info:
        auth_mod.verify_supabase_jwt("no_sub")
    assert exc_info.value.status_code == 401

    # 6. Empty token rejected with 401
    with pytest.raises(http_exc) as exc_info:
        auth_mod.verify_supabase_jwt("")
    assert exc_info.value.status_code == 401

"""Native Streamlit OpenID Connect (Google Sign-In) helpers — no Firebase."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Dict, Optional

import streamlit as st

_PLACEHOLDER_MARKERS = (
    "your_google_client_id",
    "your_google_client_secret",
    "your_random_cookie_secret",
    "replace_with_",
    "changeme",
)


def _is_placeholder(value: Any) -> bool:
    if not isinstance(value, str):
        return True
    cleaned = value.strip()
    if not cleaned:
        return True
    low = cleaned.lower()
    return any(marker in low for marker in _PLACEHOLDER_MARKERS)


def is_authlib_ready() -> bool:
    """Return True if Authlib >= 1.3.2 is installed (required by Streamlit OIDC)."""
    try:
        import authlib

        parts = tuple(int(p) for p in authlib.__version__.split(".")[:3])
        return parts >= (1, 3, 2)
    except Exception:
        return False


def get_google_oauth_status() -> Dict[str, Any]:
    """Inspect `.streamlit/secrets.toml` safely without raising if missing.

    Supports both:
    - Named provider `[auth.google]` (recommended — invokes `st.login("google")`)
    - Default single provider `[auth]` (invokes `st.login()`)
    """
    authlib_ok = is_authlib_ready()
    if not authlib_ok:
        return {
            "configured": False,
            "provider": None,
            "authlib_ready": False,
            "weak_cookie_secret": False,
            "redirect_uri": "",
            "reason": "Authlib >= 1.3.2 is not installed. Run: pip install \"streamlit[auth]>=1.66.0\"",
        }

    try:
        if "auth" not in st.secrets:
            return {
                "configured": False,
                "provider": None,
                "authlib_ready": True,
                "weak_cookie_secret": False,
                "redirect_uri": "",
                "reason": "Google OAuth is not configured yet. Create `.streamlit/secrets.toml` from `.streamlit/secrets.toml.example`.",
            }
        auth_section = st.secrets["auth"]
    except Exception:
        return {
            "configured": False,
            "provider": None,
            "authlib_ready": True,
            "weak_cookie_secret": False,
            "redirect_uri": "",
            "reason": "Google OAuth secrets could not be loaded. Check `.streamlit/secrets.toml`.",
        }

    if not isinstance(auth_section, Mapping):
        return {
            "configured": False,
            "provider": None,
            "authlib_ready": True,
            "weak_cookie_secret": False,
            "redirect_uri": "",
            "reason": "Invalid `[auth]` section in `.streamlit/secrets.toml`.",
        }

    redirect_uri = str(auth_section.get("redirect_uri", "")).strip()
    cookie_secret = str(auth_section.get("cookie_secret", "")).strip()

    if _is_placeholder(redirect_uri) or _is_placeholder(cookie_secret):
        return {
            "configured": False,
            "provider": None,
            "authlib_ready": True,
            "weak_cookie_secret": False,
            "redirect_uri": redirect_uri,
            "reason": "Set valid `redirect_uri` and `cookie_secret` under `[auth]` in `.streamlit/secrets.toml`.",
        }

    provider_name: Optional[str] = None
    provider_section: Optional[Mapping[str, Any]] = None

    if "google" in auth_section and isinstance(auth_section["google"], Mapping):
        provider_name = "google"
        provider_section = auth_section["google"]
    elif all(k in auth_section for k in ("client_id", "client_secret", "server_metadata_url")):
        provider_name = None
        provider_section = auth_section

    if provider_section is None:
        return {
            "configured": False,
            "provider": None,
            "authlib_ready": True,
            "weak_cookie_secret": False,
            "redirect_uri": redirect_uri,
            "reason": "Add `[auth.google]` with `client_id`, `client_secret`, and `server_metadata_url` in `.streamlit/secrets.toml`.",
        }

    client_id = str(provider_section.get("client_id", "")).strip()
    client_secret = str(provider_section.get("client_secret", "")).strip()
    metadata_url = str(provider_section.get("server_metadata_url", "")).strip()

    if _is_placeholder(client_id) or _is_placeholder(client_secret) or _is_placeholder(metadata_url):
        return {
            "configured": False,
            "provider": provider_name,
            "authlib_ready": True,
            "weak_cookie_secret": False,
            "redirect_uri": redirect_uri,
            "reason": "Replace placeholder Google OAuth `client_id` / `client_secret` values in `.streamlit/secrets.toml`.",
        }

    return {
        "configured": True,
        "provider": provider_name,
        "authlib_ready": True,
        "weak_cookie_secret": len(cookie_secret) < 16,
        "redirect_uri": redirect_uri,
        "reason": "",
    }


def _read_claim(user_obj: Any, key: str, default: Any = None) -> Any:
    """Safely read a claim from Streamlit's `st.user` proxy or a dict."""
    if user_obj is None:
        return default
    if isinstance(user_obj, Mapping):
        return user_obj.get(key, default)
    try:
        return getattr(user_obj, key, default)
    except Exception:
        pass
    try:
        return user_obj.get(key, default)
    except Exception:
        return default


def extract_google_claims(user_obj: Any = None) -> Optional[Dict[str, Any]]:
    """Return normalized Google OIDC claims when the user is signed in, else None."""
    target = st.user if user_obj is None else user_obj
    try:
        logged_in = bool(_read_claim(target, "is_logged_in", False))
    except Exception:
        return None
    if not logged_in:
        return None

    sub = str(_read_claim(target, "sub", "") or "").strip()
    email = str(_read_claim(target, "email", "") or "").strip().lower()
    raw_verified = _read_claim(target, "email_verified", False)
    if isinstance(raw_verified, str):
        email_verified = raw_verified.strip().lower() in ("true", "1", "yes")
    else:
        email_verified = bool(raw_verified)

    name = str(_read_claim(target, "name", "") or "").strip()
    if not name:
        given = str(_read_claim(target, "given_name", "") or "").strip()
        family = str(_read_claim(target, "family_name", "") or "").strip()
        name = f"{given} {family}".strip()
    if not name and email:
        name = email.split("@", 1)[0]

    picture = str(_read_claim(target, "picture", "") or "").strip() or None

    return {
        "sub": sub,
        "email": email,
        "email_verified": email_verified,
        "name": name,
        "picture": picture,
    }


def trigger_google_login(provider: Optional[str]) -> None:
    """Invoke Streamlit's native OpenID Connect login flow."""
    if provider:
        st.login(provider)
    else:
        st.login()


def is_oidc_logged_in() -> bool:
    """Return True if Streamlit reports an active OIDC login session."""
    try:
        return bool(getattr(st.user, "is_logged_in", False))
    except Exception:
        return False


def clear_session_state() -> None:
    """Clear all app-specific session keys safely."""
    for key in list(st.session_state.keys()):
        del st.session_state[key]


def perform_logout() -> None:
    """Log out local and/or Google OIDC sessions properly."""
    was_google = st.session_state.get("auth_provider") == "google"
    oidc_active = is_oidc_logged_in()
    clear_session_state()
    if was_google or oidc_active:
        # st.logout() clears the signed OIDC auth cookie and reruns the app
        st.logout()
    else:
        st.rerun()

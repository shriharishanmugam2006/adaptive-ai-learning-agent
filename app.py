"""Main entry point for QUIZ AI – AI-Based Automatic Quiz Generation System."""

from __future__ import annotations

import html
from typing import Optional

import streamlit as st

from src.config import APP_NAME, APP_TAGLINE, get_db_path
from src.job_queue import quiz_job_queue
from src.provider_manager import get_providers_summary
from src.database import Database
from src.oauth_auth import (
    extract_google_claims,
    is_oidc_logged_in,
    perform_logout,
)
from src.styles import inject_css
from src.views.auth_page import render_auth_page
from src.views.dashboard_page import render_dashboard_page
from src.views.generate_page import render_generate_page
from src.views.history_page import render_history_page
from src.views.quiz_page import render_quiz_page
from src.views.results_page import render_results_page
from src.views.upload_page import render_upload_page

st.set_page_config(
    page_title=f"{APP_NAME} – Automatic Quiz Generator",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded",
)

NAV_ITEMS = [
    ("dashboard", "Dashboard"),
    ("upload", "Upload Document"),
    ("generate", "AI Quiz Generator"),
    ("quiz", "Take Quiz"),
    ("results", "Results"),
    ("history", "Quiz History"),
]


@st.cache_resource(show_spinner=False)
def _get_cached_db(db_path_str: str) -> Database:
    return Database(db_path=db_path_str)


def _get_db() -> Database:
    db_path_str = str(get_db_path().resolve())
    db = _get_cached_db(db_path_str)
    # Guard against stale @st.cache_resource instances after Streamlit hot-reloads
    if not isinstance(db, Database) or not hasattr(db, "get_question_cache_stats"):
        _get_cached_db.clear()
        db = _get_cached_db(db_path_str)
    return db


def _sync_google_oidc_session(db: Database) -> Optional[str]:
    """If Streamlit native OIDC session is active, resolve/link the SQLite user.

    Returns an error message if Google login succeeded at the IdP but failed
    application verification (for example, unverified email).
    """
    claims = extract_google_claims()
    if not claims:
        return None

    ok, msg, user = db.get_or_create_google_user(
        google_sub=claims["sub"],
        email=claims["email"],
        full_name=claims["name"],
        email_verified=claims["email_verified"],
        avatar_url=claims["picture"],
    )
    if ok and user:
        st.session_state["user"] = user
        st.session_state["auth_provider"] = "google"
        st.session_state["page"] = st.session_state.get("page", "dashboard")
        if "linked" in msg.lower():
            st.session_state["flash_info"] = msg
        st.session_state.pop("active_quiz", None)
        st.session_state.pop("last_attempt_id", None)
        return None
    return msg


def _provider_label(auth_provider: str) -> str:
    return {
        "google": "Google Account",
        "local+google": "Local + Google",
    }.get(auth_provider or "local", "Email / Password")


def _render_sidebar(user: dict, current_page: str) -> None:
    summary = get_providers_summary(timeout=0.5)
    if summary["active_mode"] == "gemini":
        pill_html = f'<span class="status-pill-live">● {html.escape(summary["active_label"])}</span>'
    elif summary["active_mode"] == "local":
        pill_html = f'<span class="status-pill-live">● {html.escape(summary["active_label"])}</span>'
    else:
        pill_html = '<span class="status-pill-preview">● Sample Preview Mode</span>'
    provider_text = _provider_label(user.get("auth_provider", "local"))

    with st.sidebar:
        st.markdown(
            f"""
            <div class="brand-box">
                <div class="brand-title">{APP_NAME}</div>
                <div class="brand-sub">{APP_TAGLINE}</div>
                {pill_html}
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown(
            f"""
            <div class="sidebar-user">
                <div class="sidebar-user-name">{html.escape(user['full_name'])}</div>
                <div class="sidebar-user-handle">@{html.escape(user['username'])} · {html.escape(user['email'])}</div>
                <div class="sidebar-user-handle" style="margin-top:0.2rem; color:#99F6E4;">Signed in via {html.escape(provider_text)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("<div style='font-size:0.72rem; text-transform:uppercase; letter-spacing:0.08em; color:#94A3B8; font-weight:700; margin:0.5rem 0 0.35rem 0.25rem;'>Navigation</div>", unsafe_allow_html=True)

        for key, label in NAV_ITEMS:
            is_active = current_page == key
            if st.button(
                label,
                key=f"nav_{key}",
                type="primary" if is_active else "secondary",
                use_container_width=True,
            ):
                if key != "quiz":
                    st.session_state.pop("confirm_submit_quiz", None)
                st.session_state["page"] = key
                st.rerun()

        active_job = quiz_job_queue.get_user_latest_job(user["id"])
        if active_job and active_job["status"] in ("queued", "running"):
            st.caption(
                f"⏳ Quiz job {active_job['status']}: {active_job['title'][:22]}"
            )
        elif active_job and active_job["status"] == "completed":
            st.caption(f"✅ Quiz ready: {active_job['title'][:22]}")

        st.markdown("<div style='height:0.35rem;'></div>", unsafe_allow_html=True)
        st.divider()
        if st.button("Logout", key="btn_logout", use_container_width=True):
            perform_logout()


def main() -> None:
    inject_css()
    db = _get_db()

    user = st.session_state.get("user")
    if not user:
        oidc_error = _sync_google_oidc_session(db)
        user = st.session_state.get("user")
        if oidc_error and not user:
            st.error(oidc_error)
            if is_oidc_logged_in() and st.button("Sign Out of Google", key="btn_google_error_logout"):
                perform_logout()
            st.divider()

    if not user:
        render_auth_page(db)
        return

    flash = st.session_state.pop("flash_info", None)
    if flash:
        st.toast(flash)

    current_page = st.session_state.get("page", "dashboard")
    if current_page not in {k for k, _ in NAV_ITEMS}:
        current_page = "dashboard"
        st.session_state["page"] = current_page

    _render_sidebar(user, current_page)

    if current_page == "dashboard":
        render_dashboard_page(db, user)
    elif current_page == "upload":
        render_upload_page(db, user)
    elif current_page == "generate":
        render_generate_page(db, user)
    elif current_page == "quiz":
        render_quiz_page(db, user)
    elif current_page == "results":
        render_results_page(db, user)
    elif current_page == "history":
        render_history_page(db, user)


if __name__ == "__main__":
    main()

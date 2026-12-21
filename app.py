"""Main entry point for QUIZ AI – AI-Based Automatic Quiz Generation System."""

from __future__ import annotations

import html
import streamlit as st

from src.config import APP_NAME, APP_TAGLINE, get_gemini_model, is_gemini_configured
from src.database import Database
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


def _get_db() -> Database:
    return Database()


def _render_sidebar(user: dict, current_page: str) -> None:
    api_ready = is_gemini_configured()
    pill_html = (
        f'<span class="status-pill-live">● Gemini AI ({html.escape(get_gemini_model())})</span>'
        if api_ready
        else '<span class="status-pill-preview">● Sample Preview Mode</span>'
    )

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

        st.markdown("<div style='height:1.1rem;'></div>", unsafe_allow_html=True)
        st.divider()
        if st.button("Logout", key="btn_logout", use_container_width=True):
            for k in list(st.session_state.keys()):
                del st.session_state[k]
            st.rerun()


def main() -> None:
    inject_css()
    db = _get_db()

    user = st.session_state.get("user")
    if not user:
        render_auth_page(db)
        return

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

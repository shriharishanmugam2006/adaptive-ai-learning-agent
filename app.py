"""Main entry point for QUIZ AI – Premium AI SaaS Learning Platform (no Notebooks)."""

from __future__ import annotations

import html
from typing import List, Optional

import streamlit as st

from src.config import APP_NAME, SAMPLE_DOCS_DIR, get_db_path
from src.database import Database
from src.document_processor import DocumentProcessingError, process_uploaded_bytes
from src.job_queue import quiz_job_queue
from src.oauth_auth import (
    extract_google_claims,
    is_oidc_logged_in,
    perform_logout,
)
from src.provider_manager import get_effective_provider_mode, get_providers_summary
from src.styles import get_active_theme, inject_css
from src.views.auth_page import render_auth_page
from src.views.dashboard_page import render_dashboard_page
from src.views.generate_page import render_generate_page
from src.views.history_page import render_history_page
from src.views.quiz_page import render_quiz_page
from src.views.results_page import render_results_page
from src.views.settings_page import render_settings_page
from src.views.upload_page import render_upload_page
from src.views.workspace_page import render_workspace_page

st.set_page_config(
    page_title=f"{APP_NAME} – AI Learning Platform",
    page_icon="◆",
    layout="wide",
    initial_sidebar_state="expanded",
)

SIDEBAR_NAV = [
    ("dashboard", "Dashboard"),
    ("workspace", "AI Chat"),
    ("upload", "Upload Documents"),
    ("studio", "Learning Studio"),
    ("history", "Quiz History"),
    ("settings", "Settings"),
]


@st.cache_resource(show_spinner=False)
def _get_cached_db(db_path_str: str) -> Database:
    return Database(db_path=db_path_str)


def _get_db() -> Database:
    db_path_str = str(get_db_path().resolve())
    db = _get_cached_db(db_path_str)
    if (
        not isinstance(db, Database)
        or not hasattr(db, "get_question_cache_stats")
        or not hasattr(db, "get_user_studio_artifacts")
        or not hasattr(db, "get_user_theme")
        or not hasattr(db, "get_user_theme_config")
        or not hasattr(db, "get_topic_performance")
    ):
        _get_cached_db.clear()
        db = _get_cached_db(db_path_str)
    return db


def _sync_google_oidc_session(db: Database) -> Optional[str]:
    """If Streamlit native OIDC session is active, resolve/link the SQLite user."""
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
        theme_cfg = db.get_user_theme_config(user["id"])
        st.session_state["ui_theme"] = theme_cfg["mode"]
        st.session_state["ui_theme_config"] = theme_cfg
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


def _render_sidebar(db: Database, user: dict, current_page: str) -> List[int]:
    """Left SaaS sidebar: Navigation, Sources, quick theme toggle, profile & logout."""
    summary = get_providers_summary(timeout=0.5)
    active_theme = get_active_theme()
    mode = get_effective_provider_mode(st.session_state.get("ai_provider_mode"))
    st.session_state.setdefault("ai_provider_mode", mode)

    pill_text = (
        f"● {html.escape(summary['active_label'])}"
        if summary["any_ai_available"]
        else "● Sample Preview"
    )
    pill_cls = "status-pill-live" if summary["any_ai_available"] else "status-pill-preview"
    provider_text = _provider_label(user.get("auth_provider", "local"))
    selected_doc_ids: List[int] = []

    with st.sidebar:
        st.markdown(
            f"""
            <div class="saas-brand">
                <div class="saas-logo">Q</div>
                <div class="saas-brand-title">{APP_NAME}</div>
            </div>
            <span class="{pill_cls}">{pill_text}</span>
            """,
            unsafe_allow_html=True,
        )

        st.divider()

        st.markdown("<div class='saas-section-label'>Workspace</div>", unsafe_allow_html=True)
        studio_art_open = bool(st.session_state.get("active_studio_artifact"))
        for key, label in SIDEBAR_NAV:
            if key == "studio":
                is_active = current_page in ("studio", "generate") or (
                    current_page == "workspace" and studio_art_open
                )
            elif key == "workspace":
                is_active = current_page == "workspace" and not studio_art_open
            else:
                is_active = current_page == key
            if st.button(
                label,
                key=f"nav_{key}",
                type="primary" if is_active else "secondary",
                use_container_width=True,
            ):
                if key != "quiz":
                    st.session_state.pop("confirm_submit_quiz", None)
                if key == "workspace":
                    st.session_state.pop("active_studio_artifact", None)
                st.session_state["page"] = key
                st.rerun()

        st.divider()

        # Uploaded documents as selectable AI sources (no notebooks)
        st.markdown("<div class='saas-section-label'>Sources</div>", unsafe_allow_html=True)
        sb_file = st.file_uploader(
            "Add PDF or TXT",
            type=["pdf", "txt"],
            key="sidebar_source_uploader",
            label_visibility="collapsed",
        )
        if sb_file is not None:
            file_bytes = sb_file.getvalue()
            if st.button("Add Source", key="btn_sb_add_source", type="primary", use_container_width=True):
                try:
                    extracted = process_uploaded_bytes(sb_file.name, file_bytes)
                    doc_id = db.save_document(
                        user_id=user["id"],
                        filename=extracted.filename,
                        file_type=extracted.file_type,
                        file_size_bytes=extracted.file_size_bytes,
                        page_count=extracted.page_count,
                        extracted_text=extracted.text,
                        sha256_hash=extracted.sha256_hash,
                    )
                    st.session_state["selected_doc_id"] = doc_id
                    st.session_state[f"src_chk_{doc_id}"] = True
                    st.toast(f"Added {extracted.filename}.")
                    st.rerun()
                except DocumentProcessingError as exc:
                    st.error(str(exc))
                except Exception as exc:
                    st.error(f"Upload failed: {exc}")

        docs = db.get_user_documents(user["id"], include_text=False)
        if not docs:
            st.caption("No documents uploaded yet.")
            sample_path = SAMPLE_DOCS_DIR / "machine_learning_notes.txt"
            if sample_path.exists():
                if st.button("Load Sample Notes", key="btn_sb_sample", use_container_width=True):
                    extracted = process_uploaded_bytes(sample_path.name, sample_path.read_bytes())
                    doc_id = db.save_document(
                        user_id=user["id"],
                        filename=extracted.filename,
                        file_type=extracted.file_type,
                        file_size_bytes=extracted.file_size_bytes,
                        page_count=extracted.page_count,
                        extracted_text=extracted.text,
                        sha256_hash=extracted.sha256_hash,
                    )
                    st.session_state["selected_doc_id"] = doc_id
                    st.session_state[f"src_chk_{doc_id}"] = True
                    st.rerun()
        else:
            st.caption(f"{len(docs)} source(s) available:")
            for doc in docs:
                d_id = doc["id"]
                chk_key = f"src_chk_{d_id}"
                if chk_key not in st.session_state:
                    st.session_state[chk_key] = True
                checked = st.checkbox(
                    f"{doc['filename']} ({doc['word_count']:,}w)",
                    key=chk_key,
                )
                if checked:
                    selected_doc_ids.append(d_id)
                row_prev, row_del = st.columns([1.2, 1.0], gap="small")
                with row_prev:
                    with st.popover("Preview", use_container_width=True, help=f"Preview {doc['filename']}"):
                        full_d = db.get_document(user["id"], d_id)
                        if full_d:
                            st.markdown(f"**{full_d['filename']}**")
                            st.caption(
                                f"{full_d['file_type'].upper()} · {full_d['word_count']:,} words"
                                + (f" · {full_d['page_count']} pages" if full_d.get("page_count") else "")
                            )
                            st.text_area(
                                "Excerpt",
                                value=full_d["extracted_text"][:1600],
                                height=200,
                                disabled=True,
                                label_visibility="collapsed",
                                key=f"prev_txt_{d_id}",
                            )
                with row_del:
                    if st.button("Remove", key=f"sb_del_{d_id}", help=f"Remove {doc['filename']}", use_container_width=True):
                        db.delete_document(user["id"], d_id)
                        st.session_state.pop(chk_key, None)
                        if st.session_state.get("selected_doc_id") == d_id:
                            st.session_state.pop("selected_doc_id", None)
                        st.toast("Document removed.")
                        st.rerun()

        active_job = quiz_job_queue.get_user_latest_job(user["id"])
        if active_job and active_job["status"] in ("queued", "running"):
            st.caption(f"Quiz job {active_job['status']}: {active_job['title'][:22]}")
        elif active_job and active_job["status"] == "completed":
            st.caption(f"Quiz ready: {active_job['title'][:22]}")

        st.divider()

        st.markdown(
            f"""
            <div class="sidebar-user">
                <div class="sidebar-user-name">{html.escape(user['full_name'])}</div>
                <div class="sidebar-user-handle">@{html.escape(user['username'])} · {html.escape(provider_text)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Logout", key="btn_logout", use_container_width=True):
            perform_logout()

    return selected_doc_ids


def _render_top_bar(db: Database, user: dict, current_page: str) -> None:
    """Clean top navigation bar with page label and instant Moon/Sun theme switcher."""
    active_theme = get_active_theme()
    page_titles = {
        "dashboard": "Dashboard",
        "workspace": "AI Chat",
        "upload": "Upload Documents",
        "studio": "Learning Studio",
        "generate": "Practice Quizzes",
        "quiz": "Take Quiz",
        "results": "Quiz Results",
        "history": "Quiz History",
        "settings": "Settings",
    }
    col_lbl, col_sp, col_th = st.columns([3.0, 2.2, 1.35])
    with col_lbl:
        st.markdown(
            f'<div class="saas-topbar-title">{APP_NAME} &nbsp;/&nbsp; {html.escape(page_titles.get(current_page, "Workspace"))}</div>',
            unsafe_allow_html=True,
        )
    with col_th:
        t1, t2 = st.columns(2, gap="small")
        with t1:
            if st.button(
                "☾ Dark",
                key="top_theme_dark",
                type="primary" if active_theme == "dark" else "secondary",
                use_container_width=True,
            ):
                if active_theme != "dark":
                    db.update_user_theme(user["id"], "dark")
                    st.session_state["ui_theme"] = "dark"
                    st.session_state["user"]["theme_preference"] = "dark"
                    st.rerun()
        with t2:
            if st.button(
                "☀ Light",
                key="top_theme_light",
                type="primary" if active_theme == "light" else "secondary",
                use_container_width=True,
            ):
                if active_theme != "light":
                    db.update_user_theme(user["id"], "light")
                    st.session_state["ui_theme"] = "light"
                    st.session_state["user"]["theme_preference"] = "light"
                    st.rerun()


def main() -> None:
    db = _get_db()

    user = st.session_state.get("user")
    if not user:
        oidc_error = _sync_google_oidc_session(db)
        user = st.session_state.get("user")
        if oidc_error and not user:
            inject_css(get_active_theme())
            st.error(oidc_error)
            if is_oidc_logged_in() and st.button("Sign Out of Google", key="btn_google_error_logout"):
                perform_logout()
            st.divider()

    # Load persisted per-user theme preference immediately before injecting CSS
    if user and "ui_theme_config" not in st.session_state:
        theme_cfg = db.get_user_theme_config(user["id"])
        st.session_state["ui_theme"] = theme_cfg["mode"]
        st.session_state["ui_theme_config"] = theme_cfg
    elif user and "ui_theme" not in st.session_state:
        st.session_state["ui_theme"] = db.get_user_theme(user["id"])
    elif not user and "ui_theme" not in st.session_state:
        st.session_state["ui_theme"] = "dark"
        st.session_state.setdefault("ui_theme_config", {"mode": "dark", "preset": "ocean_blue", "custom": {}})

    inject_css(get_active_theme())

    if not user:
        render_auth_page(db)
        return

    flash = st.session_state.pop("flash_info", None)
    if flash:
        st.toast(flash)

    current_page = st.session_state.get("page", "dashboard")
    valid_pages = {"dashboard", "workspace", "upload", "studio", "generate", "quiz", "results", "history", "settings"}
    if current_page not in valid_pages:
        current_page = "dashboard"
        st.session_state["page"] = current_page

    selected_doc_ids = _render_sidebar(db, user, current_page)
    _render_top_bar(db, user, current_page)

    if selected_doc_ids and st.session_state.get("selected_doc_id") not in selected_doc_ids:
        st.session_state["selected_doc_id"] = selected_doc_ids[0]

    if current_page == "dashboard":
        render_dashboard_page(db, user)
    elif current_page == "workspace":
        render_workspace_page(db, user, selected_doc_ids, studio_landing=False)
    elif current_page == "studio":
        render_workspace_page(db, user, selected_doc_ids, studio_landing=True)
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
    elif current_page == "settings":
        render_settings_page(db, user)


if __name__ == "__main__":
    main()

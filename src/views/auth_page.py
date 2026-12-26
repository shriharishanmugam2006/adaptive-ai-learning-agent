"""Minimal commercial authentication screen displaying ONLY QUIZ AI branding."""

from __future__ import annotations

import streamlit as st

from src.config import APP_NAME
from src.database import Database
from src.oauth_auth import get_google_oauth_status, trigger_google_login
from src.security import validate_login, validate_registration
from src.styles import get_active_theme


def render_auth_page(db: Database) -> None:
    """Render a clean, minimal, centered Login / Register screen."""
    theme = get_active_theme()

    # Compact top-right Moon / Sun theme toggle
    _, top_toggle = st.columns([5.2, 1.3])
    with top_toggle:
        t1, t2 = st.columns(2, gap="small")
        with t1:
            if st.button(
                "☾ Dark",
                key="auth_theme_dark",
                type="primary" if theme == "dark" else "secondary",
                use_container_width=True,
            ):
                if theme != "dark":
                    st.session_state["ui_theme"] = "dark"
                    st.rerun()
        with t2:
            if st.button(
                "☀ Light",
                key="auth_theme_light",
                type="primary" if theme == "light" else "secondary",
                use_container_width=True,
            ):
                if theme != "light":
                    st.session_state["ui_theme"] = "light"
                    st.rerun()

    # Centered authentication card containing ONLY "QUIZ AI" heading + auth controls
    _, center_col, _ = st.columns([1.0, 1.35, 1.0])
    with center_col:
        st.markdown(
            f'<h1 class="auth-brand-only">{APP_NAME}</h1>',
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            tab_login, tab_register = st.tabs(["Login", "Register"])

            with tab_login:
                with st.form("login_form", clear_on_submit=False, border=False, enter_to_submit=False):
                    identifier = st.text_input(
                        "Username or Email",
                        placeholder="Enter username or email",
                        key="login_identifier",
                    )
                    password = st.text_input(
                        "Password",
                        type="password",
                        placeholder="Enter password",
                        key="login_password",
                    )
                    submit_login = st.form_submit_button(
                        "Sign In", type="primary", use_container_width=True
                    )

                if submit_login:
                    valid, msg = validate_login(identifier, password)
                    if not valid:
                        st.error(msg)
                    else:
                        ok, auth_msg, user = db.authenticate_user(identifier, password)
                        if ok and user:
                            st.session_state["user"] = user
                            st.session_state["auth_provider"] = "local"
                            st.session_state["ui_theme"] = user.get("theme_preference", "dark")
                            st.session_state["page"] = "workspace"
                            st.session_state["selected_source_ids"] = []
                            st.session_state.pop("selected_doc_id", None)
                            st.session_state.pop("active_studio_artifact", None)
                            st.session_state.pop("active_quiz", None)
                            st.session_state.pop("last_attempt_id", None)
                            for _k in [k for k in st.session_state.keys() if str(k).startswith("ws_src_chk_")]:
                                st.session_state.pop(_k, None)
                            st.rerun()
                        else:
                            st.error(auth_msg)

                st.markdown('<div class="auth-or">OR</div>', unsafe_allow_html=True)

                oauth_status = get_google_oauth_status()
                if oauth_status["configured"]:
                    if st.button(
                        "Continue with Google",
                        key="btn_google_signin",
                        use_container_width=True,
                    ):
                        try:
                            trigger_google_login(oauth_status["provider"])
                        except Exception as exc:
                            st.error(f"Could not start Google Sign-In: {exc}")
                    if oauth_status["weak_cookie_secret"]:
                        st.warning(
                            "Security notice: `cookie_secret` in `.streamlit/secrets.toml` is shorter than 16 characters."
                        )
                else:
                    st.button(
                        "Continue with Google (Setup Required)",
                        key="btn_google_signin_disabled",
                        disabled=True,
                        use_container_width=True,
                    )
                    st.caption(oauth_status["reason"])

                st.markdown(
                    """
                    <div class="security-note">
                        Passwords are protected with per-user salted <strong>PBKDF2-SHA256</strong> hashing
                        (260,000 iterations) and verified in constant time. Google Sign-In uses
                        Streamlit's native OpenID Connect authentication.
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            with tab_register:
                with st.form("register_form", clear_on_submit=False, border=False, enter_to_submit=False):
                    full_name = st.text_input(
                        "Full Name",
                        placeholder="Enter full name",
                        key="reg_name",
                    )
                    username = st.text_input(
                        "Username",
                        placeholder="3–32 characters (letters, numbers, _ . -)",
                        key="reg_username",
                    )
                    email = st.text_input(
                        "Email Address",
                        placeholder="name@example.com",
                        key="reg_email",
                    )
                    reg_pw = st.text_input(
                        "Password",
                        type="password",
                        placeholder="Min. 8 chars with letters & numbers",
                        key="reg_password",
                    )
                    reg_confirm = st.text_input(
                        "Confirm Password",
                        type="password",
                        placeholder="Re-enter password",
                        key="reg_confirm",
                    )
                    submit_reg = st.form_submit_button(
                        "Create Account", type="primary", use_container_width=True
                    )

                if submit_reg:
                    valid, err_msg = validate_registration(
                        full_name, username, email, reg_pw, reg_confirm
                    )
                    if not valid:
                        st.error(err_msg)
                    else:
                        ok, create_msg, user = db.create_user(full_name, username, email, reg_pw)
                        if ok and user:
                            st.session_state["user"] = user
                            st.session_state["auth_provider"] = "local"
                            st.session_state["ui_theme"] = user.get("theme_preference", "dark")
                            st.session_state["page"] = "workspace"
                            st.session_state["selected_source_ids"] = []
                            st.session_state.pop("selected_doc_id", None)
                            st.session_state.pop("active_studio_artifact", None)
                            for _k in [k for k in st.session_state.keys() if str(k).startswith("ws_src_chk_")]:
                                st.session_state.pop(_k, None)
                            st.rerun()
                        else:
                            st.error(create_msg)

"""Login and Registration page."""

from __future__ import annotations

import streamlit as st

from src.config import APP_NAME, APP_TAGLINE, is_gemini_configured
from src.database import Database
from src.oauth_auth import get_google_oauth_status, trigger_google_login
from src.security import validate_login, validate_registration


def render_auth_page(db: Database) -> None:
    """Render the Login / Register screen with clean split layout."""
    col_brand, col_gap, col_form = st.columns([1.08, 0.06, 1.0], gap="medium")

    with col_brand:
        api_ready = is_gemini_configured()
        mode_note = (
            "Gemini AI API detected — live AI generation is ready."
            if api_ready
            else "No Gemini API key detected — Sample Preview Mode available for demo."
        )
        st.markdown(
            f"""
            <div class="auth-hero">
                <span class="badge" style="background: rgba(255,255,255,0.18); color: #E0F2FE;">
                    Intelligent Assessment Platform
                </span>
                <h1>{APP_NAME}</h1>
                <p>{APP_TAGLINE}. Turn PDFs and lecture notes into validated, timed
                   multiple-choice quizzes in seconds using Gemini AI, LangChain, and LangGraph.</p>
                <div class="auth-feature"><strong>1. Upload Documents</strong><br/>Extract and inspect text from PDF and TXT study materials.</div>
                <div class="auth-feature"><strong>2. LangGraph AI Pipeline</strong><br/>Generate &amp; validate MCQs with Easy, Medium, and Hard difficulty levels.</div>
                <div class="auth-feature"><strong>3. Interactive Timed Quizzes</strong><br/>One-question-at-a-time interface with live countdown &amp; progress tracker.</div>
                <div class="auth-feature"><strong>4. Instant Analytics &amp; History</strong><br/>Automatic scoring, answer review, and persistent SQLite history.</div>
                <p style="margin-top: 1.1rem; font-size: 0.84rem; color: #CCFBF1;">
                    <strong>Status:</strong> {mode_note}
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col_form:
        st.markdown("### Welcome Back")
        st.caption("Sign in to your account or create a new student account to get started.")

        tab_login, tab_register = st.tabs(["Login", "Register"])

        with tab_login:
            with st.form("login_form", clear_on_submit=False):
                identifier = st.text_input(
                    "Username or Email",
                    placeholder="e.g., alex_student or alex@college.edu",
                    key="login_identifier",
                )
                password = st.text_input(
                    "Password",
                    type="password",
                    placeholder="Enter your password",
                    key="login_password",
                )
                submit_login = st.form_submit_button("Sign In", type="primary", use_container_width=True)

            if submit_login:
                valid, msg = validate_login(identifier, password)
                if not valid:
                    st.error(msg)
                else:
                    ok, auth_msg, user = db.authenticate_user(identifier, password)
                    if ok and user:
                        st.session_state["user"] = user
                        st.session_state["auth_provider"] = "local"
                        st.session_state["page"] = "dashboard"
                        st.session_state.pop("active_quiz", None)
                        st.session_state.pop("last_attempt_id", None)
                        st.success(f"Welcome back, {user['full_name']}!")
                        st.rerun()
                    else:
                        st.error(auth_msg)

            st.markdown(
                "<div style='text-align:center; color:#64748B; font-size:0.8rem; "
                "font-weight:600; margin:0.65rem 0 0.55rem 0;'>— OR —</div>",
                unsafe_allow_html=True,
            )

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
                        "Security notice: `cookie_secret` in `.streamlit/secrets.toml` is shorter than 16 characters. "
                        "Use a strong random secret for production."
                    )
            else:
                st.button(
                    "Continue with Google (Setup Required)",
                    key="btn_google_signin_disabled",
                    disabled=True,
                    use_container_width=True,
                )
                st.caption(oauth_status["reason"])

            st.info(
                "Passwords are protected with per-user salted **PBKDF2-SHA256** hashing "
                "(260,000 iterations) and verified in constant time. Google Sign-In uses "
                "Streamlit's native OpenID Connect authentication."
            )

        with tab_register:
            with st.form("register_form", clear_on_submit=False):
                full_name = st.text_input(
                    "Full Name",
                    placeholder="e.g., Priya Sharma",
                    key="reg_name",
                )
                username = st.text_input(
                    "Username",
                    placeholder="3–32 characters (letters, numbers, _ . -)",
                    key="reg_username",
                )
                email = st.text_input(
                    "Email Address",
                    placeholder="priya@college.edu",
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
                    placeholder="Re-enter your password",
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
                        st.session_state["page"] = "dashboard"
                        st.success("Account created! Redirecting to your dashboard…")
                        st.rerun()
                    else:
                        st.error(create_msg)

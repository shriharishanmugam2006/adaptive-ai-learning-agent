"""Custom Blue & Teal CSS styling and reusable HTML components for QUIZ AI."""

from __future__ import annotations

import html
import streamlit as st


CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

:root {
    --navy: #0F2942;
    --blue: #0284C7;
    --blue-dark: #0369A1;
    --blue-soft: #E0F2FE;
    --teal: #0D9488;
    --teal-light: #14B8A6;
    --teal-soft: #CCFBF1;
    --bg: #F0F7FA;
    --surface: #FFFFFF;
    --border: #DCE6EE;
    --text: #0F172A;
    --text-muted: #475569;
    --success: #059669;
    --success-bg: #ECFDF5;
    --danger: #DC2626;
    --danger-bg: #FEF2F2;
    --warning: #B45309;
    --warning-bg: #FFFBEB;
}

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}

.stApp {
    background: linear-gradient(180deg, #EAF4F8 0%, #F4F9FC 42%, #F8FAFC 100%);
    color: var(--text);
}

/* Main container width & spacing */
.block-container {
    padding-top: 3.35rem !important;
    padding-bottom: 2.5rem !important;
    padding-left: 2rem !important;
    padding-right: 2rem !important;
    max-width: 1320px !important;
}

/* Hide Streamlit footer & menu clutter while keeping sidebar toggle */
#MainMenu { visibility: hidden; }
footer { visibility: hidden; }

/* Sidebar theme */
section[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #0B2540 0%, #0F3554 55%, #0D4B5E 100%) !important;
    border-right: 1px solid rgba(255, 255, 255, 0.08);
}

section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {
    padding-top: 1.0rem !important;
    padding-bottom: 0.8rem !important;
}

section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
    gap: 0.42rem !important;
}

section[data-testid="stSidebar"] hr {
    margin: 0.45rem 0 !important;
    border-color: rgba(255, 255, 255, 0.14) !important;
}

section[data-testid="stSidebar"] * {
    color: #F1F5F9;
}

section[data-testid="stSidebar"] .stButton > button {
    background: rgba(255, 255, 255, 0.06);
    color: #E2E8F0 !important;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 10px;
    padding: 0.42rem 0.82rem;
    font-size: 0.88rem;
    font-weight: 500;
    text-align: left;
    justify-content: flex-start;
    transition: all 0.18s ease;
    width: 100%;
}

section[data-testid="stSidebar"] .stButton > button:hover {
    background: rgba(20, 184, 166, 0.22);
    border-color: rgba(20, 184, 166, 0.55);
    color: #FFFFFF !important;
    transform: translateX(2px);
}

section[data-testid="stSidebar"] .stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #0284C7 0%, #0D9488 100%) !important;
    border-color: transparent !important;
    color: #FFFFFF !important;
    font-weight: 600;
    box-shadow: 0 4px 12px rgba(2, 132, 199, 0.35);
}

/* Primary & secondary buttons in main content */
.stMain .stButton > button,
.stMain .stDownloadButton > button,
.stMain .stFormSubmitButton > button {
    border-radius: 10px;
    font-weight: 600;
    font-size: 0.86rem;
    padding: 0.48rem 0.72rem;
    transition: all 0.18s ease;
    border: 1px solid #CBD5E1;
    background-color: #FFFFFF;
    color: #0F2942;
}

.stMain .stButton > button:hover,
.stMain .stDownloadButton > button:hover {
    border-color: #0284C7;
    color: #0284C7;
    background-color: #F0F9FF;
}

.stMain .stButton > button[kind="primary"],
.stMain .stFormSubmitButton > button[kind="primary"],
.stMain .stFormSubmitButton > button {
    background: linear-gradient(135deg, #0284C7 0%, #0D9488 100%) !important;
    color: #FFFFFF !important;
    border: none !important;
    box-shadow: 0 4px 12px rgba(2, 132, 199, 0.24);
}

.stMain .stButton > button[kind="primary"]:hover,
.stMain .stFormSubmitButton > button[kind="primary"]:hover,
.stMain .stFormSubmitButton > button:hover {
    filter: brightness(1.05);
    box-shadow: 0 6px 16px rgba(13, 148, 136, 0.30);
    color: #FFFFFF !important;
}

/* Inputs & widgets */
.stTextInput > div > div > input,
.stTextArea > div > div > textarea,
.stSelectbox > div > div,
.stNumberInput > div > div > input {
    border-radius: 10px !important;
    border-color: #CBD5E1 !important;
    background-color: #FFFFFF !important;
    color: #0F172A !important;
}

.stTextInput > div > div > input:focus,
.stTextArea > div > div > textarea:focus {
    border-color: #0284C7 !important;
    box-shadow: 0 0 0 2px rgba(2, 132, 199, 0.16) !important;
}

/* Radio option cards for Take Quiz */
div[data-testid="stRadio"] > div[role="radiogroup"] > label {
    background: #FFFFFF;
    border: 1.5px solid #DCE6EE;
    border-radius: 12px;
    padding: 0.85rem 1.05rem;
    margin-bottom: 0.55rem;
    cursor: pointer;
    transition: all 0.15s ease;
    width: 100%;
    color: #0F172A !important;
}

div[data-testid="stRadio"] > div[role="radiogroup"] > label:hover {
    border-color: #0284C7;
    background: #F0F9FF;
}

div[data-testid="stRadio"] > div[role="radiogroup"] > label:has(input:checked) {
    border-color: #0D9488;
    background: #F0FDFA;
    box-shadow: 0 0 0 2px rgba(13, 148, 136, 0.14);
}

/* Tabs */
.stTabs [data-baseweb="tab-list"] {
    gap: 0.5rem;
    background: #E6F1F6;
    padding: 0.3rem;
    border-radius: 12px;
}

.stTabs [data-baseweb="tab"] {
    border-radius: 9px;
    padding: 0.5rem 1rem;
    font-weight: 600;
    color: #334155;
}

.stTabs [aria-selected="true"] {
    background: #FFFFFF !important;
    color: #0369A1 !important;
    box-shadow: 0 2px 6px rgba(15, 41, 66, 0.08);
}

/* Custom components */
.brand-box {
    padding: 0.45rem 0.45rem 0.75rem 0.45rem;
    border-bottom: 1px solid rgba(255, 255, 255, 0.12);
    margin-bottom: 0.65rem;
}

.brand-title {
    font-size: 1.28rem;
    font-weight: 800;
    letter-spacing: -0.02em;
    color: #FFFFFF;
    margin: 0;
    line-height: 1.2;
}

.brand-sub {
    font-size: 0.72rem;
    color: #99F6E4;
    margin-top: 0.15rem;
    font-weight: 500;
}

.sidebar-user {
    background: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 12px;
    padding: 0.6rem 0.75rem;
    margin: 0.55rem 0;
}

.sidebar-user-name {
    font-weight: 700;
    font-size: 0.92rem;
    color: #FFFFFF;
}

.sidebar-user-handle {
    font-size: 0.76rem;
    color: #CBD5E1;
}

.status-pill-live {
    display: inline-block;
    background: rgba(16, 185, 129, 0.2);
    border: 1px solid rgba(52, 211, 153, 0.45);
    color: #A7F3D0 !important;
    font-size: 0.74rem;
    font-weight: 600;
    padding: 0.22rem 0.6rem;
    border-radius: 999px;
    margin-top: 0.35rem;
}

.status-pill-preview {
    display: inline-block;
    background: rgba(251, 191, 36, 0.18);
    border: 1px solid rgba(251, 191, 36, 0.5);
    color: #FDE68A !important;
    font-size: 0.74rem;
    font-weight: 600;
    padding: 0.22rem 0.6rem;
    border-radius: 999px;
    margin-top: 0.35rem;
}

.hero-banner {
    background: linear-gradient(125deg, #0F2942 0%, #0369A1 55%, #0D9488 100%);
    color: #FFFFFF;
    padding: 1.55rem 1.85rem;
    border-radius: 16px;
    margin-bottom: 1.25rem;
    box-shadow: 0 10px 28px rgba(15, 41, 66, 0.14);
}

.hero-banner h1 {
    margin: 0;
    font-size: 1.7rem;
    font-weight: 800;
    letter-spacing: -0.02em;
    color: #FFFFFF;
}

.hero-banner p {
    margin: 0.38rem 0 0 0;
    font-size: 0.96rem;
    color: #E0F2FE;
}

.kpi-card {
    background: #FFFFFF;
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 0.95rem 1.05rem;
    box-shadow: 0 4px 14px rgba(15, 41, 66, 0.05);
    border-top: 4px solid #0284C7;
    min-height: 118px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
}

.kpi-card.teal {
    border-top-color: #0D9488;
}

.kpi-card.navy {
    border-top-color: #0F2942;
}

.kpi-card.sky {
    border-top-color: #0EA5E9;
}

.kpi-label {
    font-size: 0.72rem;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    font-weight: 700;
    color: #64748B;
    margin-bottom: 0.3rem;
    line-height: 1.25;
    word-break: keep-all;
}

.kpi-value {
    font-size: clamp(1.35rem, 2.0vw, 1.8rem);
    font-weight: 800;
    color: #0F2942;
    line-height: 1.1;
    white-space: nowrap;
}

.kpi-sub {
    font-size: 0.76rem;
    color: #475569;
    margin-top: 0.3rem;
    line-height: 1.3;
}

.q-card {
    background: #FFFFFF;
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 1.4rem 1.6rem;
    box-shadow: 0 6px 20px rgba(15, 41, 66, 0.06);
    margin-bottom: 1rem;
}

.q-card h3 {
    margin: 0.45rem 0 0 0;
    font-size: 1.2rem;
    font-weight: 700;
    color: #0F172A;
    line-height: 1.45;
}

.badge {
    display: inline-block;
    padding: 0.22rem 0.65rem;
    border-radius: 999px;
    font-size: 0.73rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    margin-right: 0.35rem;
}

.badge-easy { background: #DCFCE7; color: #166534; }
.badge-medium { background: #E0F2FE; color: #075985; }
.badge-hard { background: #FEE2E2; color: #991B1B; }
.badge-ai { background: #CCFBF1; color: #115E59; }
.badge-local { background: #DBEAFE; color: #1E40AF; }
.badge-sample { background: #FEF3C7; color: #92400E; }
.badge-topic { background: #F1F5F9; color: #334155; }
.badge-correct { background: #DCFCE7; color: #166534; }
.badge-incorrect { background: #FEE2E2; color: #991B1B; }
.badge-unanswered { background: #F1F5F9; color: #475569; }

.timer-box {
    background: linear-gradient(135deg, #0F2942 0%, #0369A1 100%);
    color: #FFFFFF;
    border-radius: 12px;
    padding: 0.65rem 1.1rem;
    text-align: center;
    box-shadow: 0 4px 12px rgba(15, 41, 66, 0.16);
}

.timer-box.urgent {
    background: linear-gradient(135deg, #B91C1C 0%, #DC2626 100%);
}

.timer-label {
    font-size: 0.7rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #E0F2FE;
    font-weight: 600;
}

.timer-value {
    font-size: 1.55rem;
    font-weight: 800;
    font-variant-numeric: tabular-nums;
    line-height: 1.15;
}

.preview-notice {
    background: #FFFBEB;
    border: 1px solid #FCD34D;
    border-left: 5px solid #D97706;
    color: #78350F;
    border-radius: 12px;
    padding: 0.9rem 1.1rem;
    margin-bottom: 1rem;
    font-size: 0.92rem;
}

.review-card {
    background: #FFFFFF;
    border: 1px solid var(--border);
    border-left: 5px solid #94A3B8;
    border-radius: 12px;
    padding: 1.05rem 1.25rem;
    margin-bottom: 0.85rem;
    box-shadow: 0 2px 8px rgba(15, 41, 66, 0.04);
}

.review-card.correct { border-left-color: #059669; }
.review-card.incorrect { border-left-color: #DC2626; }
.review-card.unanswered { border-left-color: #64748B; }

.extracted-box {
    background: #FFFFFF;
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 1.1rem 1.25rem;
    max-height: 360px;
    overflow-y: auto;
    white-space: pre-wrap;
    font-size: 0.9rem;
    line-height: 1.6;
    color: #1E293B;
}

.score-hero {
    background: linear-gradient(135deg, #0F2942 0%, #0284C7 60%, #0D9488 100%);
    color: #FFFFFF;
    border-radius: 18px;
    padding: 1.8rem 2rem;
    text-align: center;
    box-shadow: 0 12px 30px rgba(15, 41, 66, 0.16);
    margin-bottom: 1.25rem;
}

.score-hero-pct {
    font-size: 3.1rem;
    font-weight: 800;
    line-height: 1.05;
}

.score-hero-grade {
    display: inline-block;
    margin-top: 0.45rem;
    background: rgba(255, 255, 255, 0.18);
    border: 1px solid rgba(255, 255, 255, 0.3);
    padding: 0.25rem 0.9rem;
    border-radius: 999px;
    font-weight: 700;
    font-size: 0.88rem;
}

.auth-hero {
    background: linear-gradient(145deg, #0B2540 0%, #0369A1 58%, #0D9488 100%);
    color: #FFFFFF;
    border-radius: 20px;
    padding: 2.3rem 2rem;
    height: 100%;
    box-shadow: 0 16px 36px rgba(15, 41, 66, 0.18);
}

.auth-hero h1 {
    color: #FFFFFF;
    font-size: 2.15rem;
    font-weight: 800;
    margin: 0.2rem 0 0.5rem 0;
    letter-spacing: -0.025em;
}

.auth-hero p {
    color: #E0F2FE;
    font-size: 1rem;
    line-height: 1.55;
}

.auth-feature {
    background: rgba(255, 255, 255, 0.1);
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 12px;
    padding: 0.72rem 0.95rem;
    margin-top: 0.7rem;
    font-size: 0.9rem;
    color: #F8FAFC;
}

.info-card {
    background: #FFFFFF;
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 1.2rem 1.35rem;
    box-shadow: 0 4px 12px rgba(15, 41, 66, 0.04);
    margin-bottom: 1rem;
}
</style>
"""


def inject_css() -> None:
    """Inject global custom CSS once per rerun."""
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def render_hero(title: str, subtitle: str) -> None:
    st.markdown(
        f"""
        <div class="hero-banner">
            <h1>{html.escape(title)}</h1>
            <p>{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(label: str, value: str, sub: str = "", accent: str = "blue") -> None:
    accent_class = accent if accent in ("teal", "navy", "sky") else ""
    st.markdown(
        f"""
        <div class="kpi-card {accent_class}">
            <div class="kpi-label">{html.escape(label)}</div>
            <div class="kpi-value">{html.escape(str(value))}</div>
            <div class="kpi-sub">{html.escape(sub)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_preview_banner(message: str | None = None) -> None:
    text = message or (
        "Sample Preview Mode is active because no real Gemini API key is configured. "
        "Sample quizzes contain curated built-in demo questions — they are NOT AI-generated from your uploaded document. "
        "Add your key to the .env file as GEMINI_API_KEY to enable real Gemini AI generation."
    )
    st.markdown(
        f"""
        <div class="preview-notice">
            <strong>Sample Preview Mode:</strong> {html.escape(text)}
        </div>
        """,
        unsafe_allow_html=True,
    )


def difficulty_badge_html(difficulty: str) -> str:
    d = (difficulty or "medium").lower()
    cls = {"easy": "badge-easy", "medium": "badge-medium", "hard": "badge-hard"}.get(
        d, "badge-medium"
    )
    return f'<span class="badge {cls}">{html.escape(d.title())}</span>'


def source_badge_html(source: str) -> str:
    if source == "gemini_ai":
        return '<span class="badge badge-ai">Gemini AI</span>'
    if source == "local_ai":
        return '<span class="badge badge-local">Local AI</span>'
    return '<span class="badge badge-sample">Sample Preview</span>'


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    mins, secs = divmod(seconds, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"

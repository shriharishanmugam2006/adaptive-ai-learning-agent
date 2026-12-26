"""Quick Help — deterministic, context-aware AI Support & safe diagnostics API.

Zero secret exposure: never accesses or returns API keys, passwords, JWTs, or user documents.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter
from pydantic import BaseModel, Field

from backend.app.config import get_settings
from backend.app.question_bank import get_usage_snapshot

router = APIRouter(prefix="/support", tags=["Quick Help"])


class SupportAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    current_route: str = "/dashboard"
    error_context: str = ""
    history: List[Dict[str, str]] = []


_ROUTE_GUIDES: Dict[str, Tuple[str, str]] = {
    "/dashboard": (
        "Dashboard",
        "Shows your Completed Attempts, Average Score, Best Score, Uploaded Documents, recent activity, and quick links to Learning Studio and Trivia Time.",
    ),
    "/documents": (
        "Upload Documents",
        "Upload private PDF, TXT, DOCX, or PPTX study files. Files are extracted automatically and only used when you explicitly select them.",
    ),
    "/studio": (
        "Learning Studio",
        "Contains 6 tools: Flashcards, Study Guides, Infographics, Mind Maps, Practice Quizzes (MCQ, True/False, Fill-in-the-blank, Short Answer, Descriptive — untimed or timed), and Presentations.",
    ),
    "/trivia": (
        "Trivia Time",
        "Play Quick (3–5) or Challenge (5–15) trivia with optional timer, difficulty, and category. Answers are evaluated by the backend with explanations and saved to history.",
    ),
    "/chat": (
        "AI Chat & Voice Assistant",
        "Ask general academic/coding questions or select uploaded documents for source-grounded answers. Use the Microphone button for speech-to-text (editable before sending) and Listen to hear replies aloud.",
    ),
    "/history": (
        "Quiz History",
        "Displays your previous quiz attempts, percentages, and raw scores sorted by most recent.",
    ),
    "/analytics": (
        "Analytics",
        "Tracks completed quizzes, average/best scores, document count, and your score progression bar chart.",
    ),
    "/settings": (
        "Settings & Themes",
        "Switch between Dark and Light mode and choose any of the 9 color presets saved to your account.",
    ),
}

_SUPPORT_RULES: List[Tuple[Tuple[str, ...], str, List[str], Optional[str]]] = [
    (
        ("cors", "preflight", "access-control", "blocked by cors"),
        "CORS Policy Error",
        [
            "This happens when the backend does not list your frontend URL in `CORS_ORIGINS` (or the backend is still waking up / crashed on a 500).",
            "1. Confirm the backend URL matches your live Render service.",
            "2. Check that `CORS_ORIGINS` on Render includes your exact frontend origin with no trailing slash.",
            "3. Click **Run Diagnostics** below to verify `/health` and `/health/ready` respond cleanly.",
        ],
        "run_diagnostics",
    ),
    (
        ("pgrst205", "schema cache", "could not find the table"),
        "Missing Database Table (PGRST205)",
        [
            "Supabase returned PGRST205 because a required table has not been created yet.",
            "1. Open Supabase Dashboard → SQL Editor → New query.",
            "2. Run `backend/migrations/001_initial_supabase_schema.sql` (safely rerunnable, never deletes data).",
            "3. Then run `backend/migrations/002_grant_authenticated_privileges.sql`.",
        ],
        "run_diagnostics",
    ),
    (
        ("42501", "permission denied", "row-level security", "rls"),
        "Database Permission Error (42501)",
        [
            "The `authenticated` role needs minimum table privileges alongside Row Level Security.",
            "1. Run `backend/migrations/002_grant_authenticated_privileges.sql` in Supabase SQL Editor.",
            "2. Confirm you are signed in so your user JWT is forwarded to Supabase.",
            "3. Retry loading the page.",
        ],
        "run_diagnostics",
    ),
    (
        ("401", "unauthorized", "jwt", "token", "expired", "session", "login", "sign in", "logout"),
        "Authentication / Session Issue",
        [
            "Your login session may have expired or is missing.",
            "1. Sign out and sign back in to refresh your Supabase session token.",
            "2. If using Google OAuth, ensure your site URL is configured in Supabase Redirect URLs.",
            "3. Refresh the page and try again.",
        ],
        "refresh_page",
    ),
    (
        ("502", "503", "504", "provider", "gemini", "openrouter", "rate limit", "quota", "timeout", "unavailable", "outage"),
        "AI Provider Unavailable / Timeout",
        [
            "The AI provider may be rate-limited, temporarily busy, or missing runtime packages.",
            "1. Wait 15–30 seconds and retry — LUMINA AI automatically falls back across configured providers.",
            "2. In Practice Quizzes, keep **Generate fresh** unchecked to reuse cached questions without spending API quota.",
            "3. Click **Run Diagnostics** to confirm the backend is reachable.",
        ],
        "run_diagnostics",
    ),
    (
        ("upload", "uplaod", "pdf", "txt", "docx", "pptx", "scanned", "blank", "too short", "extract", "file"),
        "Document Upload & Extraction Help",
        [
            "LUMINA AI accepts `.pdf`, `.txt`, `.docx`, and `.pptx` files with selectable text (at least 80 characters).",
            "1. Scanned image-only PDFs have no selectable text — use OCR or export as text first.",
            "2. Check that your file is not password-protected or corrupted.",
            "3. Go to **Upload Documents**, drop the file, and wait for extraction to finish.",
        ],
        None,
    ),
    (
        ("mic", "micro", "micropone", "voice", "speech", "speak", "listen", "audio", "speaker", "permission"),
        "Voice Assistant & Microphone Help",
        [
            "Voice Input uses your browser's built-in Speech Recognition (works best in Chrome and Edge).",
            "1. Click the padlock/site-info icon in your browser address bar and allow **Microphone** access.",
            "2. Speak clearly after clicking the mic button — you can edit the recognized text before sending.",
            "3. Click **Listen** on any AI reply to hear it read aloud (Pause / Resume / Stop supported). Audio is never recorded or stored.",
        ],
        None,
    ),
    (
        ("flashcard", "flshcrd", "flashcrd", "flip", "review"),
        "Flashcards Help",
        [
            "1. Open **Learning Studio → Flashcards**.",
            "2. Select one or more uploaded documents in the Sources bar.",
            "3. Click **Generate Flashcards**, click any card to flip between Prompt and Answer, and use **Mark Reviewed** to track progress.",
        ],
        None,
    ),
    (
        ("study guide", "notes", "infographic", "mind map", "mindmap", "presentation", "slide"),
        "Learning Studio Tools Help",
        [
            "1. Open **Learning Studio** and choose Study Guides, Infographics, Mind Maps, or Presentations.",
            "2. Select at least one document in the Sources bar.",
            "3. Click **Generate**. Mind Maps support zoom and expand/collapse; Presentations include slide navigation, speaker notes, and JSON export.",
        ],
        None,
    ),
    (
        ("trivia", "triva", "timer", "challenge", "quick trivia"),
        "Trivia Time Help",
        [
            "1. Open **Trivia Time** from the sidebar.",
            "2. Choose Quick (3–5 questions) or Challenge (5–15), Difficulty, Category, and optional Timer.",
            "3. Select your study sources and click **Start Trivia Time**. Each answer is evaluated by the backend with an explanation and saved to history.",
        ],
        None,
    ),
    (
        ("wrong", "incorrect", "marked wrong", "score", "answer", "evaluate", "true/false", "true false", "fill in"),
        "Answer Evaluation & Question Types",
        [
            "LUMINA AI evaluates all answers using the authoritative backend evaluator (`POST /api/v1/quizzes/evaluate`).",
            "- **MCQs** are graded by option ID (`correct_index`), not just text.",
            "- **True/False** accepts Boolean equivalents (`True`/`False`, `Yes`/`No`).",
            "- **Fill-in-the-blank, Short & Descriptive** accept equivalent wording while rejecting contradictions.",
            "After submitting, check the **Correct answer** and **Explanation** shown under each question.",
        ],
        None,
    ),
    (
        ("network", "fetch", "reach", "connect", "cold start", "waking", "slow", "loading", "blank screen", "500"),
        "Connection / Backend Waking Up",
        [
            "Free-tier backends sleep after ~15 minutes of inactivity and take 30–60 seconds to wake up.",
            "1. Click **Run Diagnostics** below to check if the backend responds now.",
            "2. Wait a moment and retry your action if it was waking up.",
            "3. If the problem persists, click **Refresh Page Data**.",
        ],
        "run_diagnostics",
    ),
    (
        ("theme", "dark", "light", "color", "colour", "preset", "contrast", "settings"),
        "Themes & Settings Help",
        [
            "Toggle **Dark** or **Light** mode from the top header bar anytime.",
            "Open **Settings** to pick any of the 9 color presets — preferences are saved locally and synced to your account.",
        ],
        None,
    ),
    (
        ("history", "analytics", "progress", "chart", "weak"),
        "Quiz History & Analytics Help",
        [
            "Open **Quiz History** to view previous quiz attempts and scores.",
            "Open **Analytics** to see your average score, best score, document count, and score progression chart.",
        ],
        None,
    ),
]


def _normalize_text(text: str) -> str:
    return re.sub(r"[^a-z0-9\s\-/]+", " ", text.lower()).strip()


def diagnose_support_question(
    question: str,
    current_route: str = "/dashboard",
    error_context: str = "",
) -> Dict[str, Any]:
    """Match user questions, typos, and error codes safely with context-aware guidance."""
    combined = f"{question} {error_context}".strip()
    norm = _normalize_text(combined)

    route_key = next((r for r in _ROUTE_GUIDES if current_route.startswith(r)), "/dashboard")
    page_name, page_summary = _ROUTE_GUIDES[route_key]

    # Explicit "Explain this feature" shortcut
    if "explain this feature" in norm or "what is this page" in norm or "how does this page work" in norm:
        return {
            "title": f"About {page_name}",
            "answer": f"**{page_name}**: {page_summary}",
            "steps": [],
            "suggested_action": None,
            "current_page": page_name,
        }

    # Explicit "Diagnose this problem" shortcut without error text
    if ("diagnose" in norm or "check status" in norm) and not error_context.strip():
        return {
            "title": "Quick Diagnostic Check",
            "answer": f"I'm checking from **{page_name}**. Click **Run Diagnostics** below to safely test backend connectivity, database readiness, and cache health — no secrets or personal data are exposed.",
            "steps": [],
            "suggested_action": "run_diagnostics",
            "current_page": page_name,
        }

    best_match: Optional[Tuple[int, str, List[str], Optional[str]]] = None
    for keywords, title, steps, action in _SUPPORT_RULES:
        score = sum(1 for kw in keywords if kw in norm)
        if score > 0 and (best_match is None or score > best_match[0]):
            best_match = (score, title, steps, action)

    if best_match:
        _, title, steps, action = best_match
        return {
            "title": title,
            "answer": f"Here's how to handle **{title}** (while viewing **{page_name}**):",
            "steps": steps,
            "suggested_action": action,
            "current_page": page_name,
        }

    # Friendly fallback tailored to current page
    return {
        "title": f"Quick Help — {page_name}",
        "answer": f"You're currently on **{page_name}**. {page_summary} Try asking about uploads, flashcards, quizzes, True/False, AI Chat voice/mic, CORS, or login errors.",
        "steps": [
            "Describe the error message or feature name (short phrases are fine).",
            "Use **Run Diagnostics** to check if the backend is healthy right now.",
        ],
        "suggested_action": "run_diagnostics",
        "current_page": page_name,
    }


@router.get("/diagnostics")
def safe_diagnostics() -> dict:
    """Safe, read-only health diagnostics (never exposes secrets, keys, or user data)."""
    cfg = get_settings()
    usage = get_usage_snapshot()
    return {
        "status": "ok",
        "backend_reachable": True,
        "supabase_configured": cfg.supabase_configured,
        "jwt_configured": cfg.jwt_configured,
        "jwt_mode": cfg.jwt_mode,
        "cache_hit_rate_pct": usage["cache_hit_rate_pct"],
        "cached_sets": usage["cached_sets"],
    }


@router.post("/ask")
def ask_quick_help(payload: SupportAskRequest) -> dict:
    """Answer LUMINA AI support doubts and diagnose common issues without exposing secrets."""
    return diagnose_support_question(
        question=payload.question,
        current_route=payload.current_route,
        error_context=payload.error_context,
    )

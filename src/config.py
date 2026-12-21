"""Application configuration and environment helpers for QUIZ AI."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
DATA_DIR = BASE_DIR / "data"
SAMPLE_DOCS_DIR = BASE_DIR / "sample_docs"

# Load .env if present (never fail when absent)
load_dotenv(dotenv_path=ENV_PATH, override=False)

APP_NAME = "QUIZ AI"
APP_TAGLINE = "AI-Based Automatic Quiz Generation System"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
SUPPORTED_EXTENSIONS = (".pdf", ".txt")
MAX_UPLOAD_SIZE_MB = 15
MAX_UPLOAD_SIZE_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024
MIN_DOCUMENT_CHARS = 80
MAX_AI_CONTEXT_CHARS = 24000

DIFFICULTY_LEVELS = ("easy", "medium", "hard")
MIN_QUESTIONS = 3
MAX_QUESTIONS = 15
DEFAULT_QUESTIONS = 5

SOURCE_GEMINI = "gemini_ai"
SOURCE_SAMPLE = "sample_preview"

_PLACEHOLDER_KEYS = {
    "",
    "your_gemini_api_key_here",
    "your_api_key_here",
    "replace_with_your_key",
    "changeme",
    "none",
}


def get_db_path() -> Path:
    """Return the active SQLite database file path."""
    override = os.getenv("DATABASE_PATH", "").strip()
    if override:
        path = Path(override)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR / "quiz_ai.db"


def get_gemini_api_key() -> str:
    """Return the configured Gemini API key, or empty string if unset/placeholder."""
    # Re-read .env only if key isn't already in os.environ so edits work cleanly
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if key.lower() in _PLACEHOLDER_KEYS:
        if ENV_PATH.exists():
            load_dotenv(dotenv_path=ENV_PATH, override=True)
            key = os.getenv("GEMINI_API_KEY", "").strip()
    if key.lower() in _PLACEHOLDER_KEYS:
        return ""
    return key


def get_gemini_model() -> str:
    """Return the configured Gemini model name."""
    if ENV_PATH.exists():
        load_dotenv(dotenv_path=ENV_PATH, override=False)
    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip()
    return model or DEFAULT_GEMINI_MODEL


def is_gemini_configured() -> bool:
    """Return True when a non-placeholder Gemini API key is configured."""
    return bool(get_gemini_api_key())

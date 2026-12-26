"""Application configuration and environment helpers for QUIZ AI."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
DATA_DIR = BASE_DIR / "data"
SAMPLE_DOCS_DIR = BASE_DIR / "sample_docs"

# Load .env if present (never fail when absent)
load_dotenv(dotenv_path=ENV_PATH, override=False)

APP_NAME = "Lumina Learn"
APP_TAGLINE = "Learn Smarter. Understand Deeper."
DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODEL = "prime-intellect/intellect-4:free"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_FREELLMAPI_BASE_URL = "http://127.0.0.1:31415/v1"
DEFAULT_FREELLMAPI_MODEL = "auto"
DEFAULT_AI_PROVIDER_MODE = "auto"
VALID_AI_PROVIDER_MODES = ("auto", "gemini", "openrouter", "freellmapi", "local")
SUPPORTED_EXTENSIONS = (".pdf", ".txt")
MAX_UPLOAD_SIZE_MB = 15
MAX_UPLOAD_SIZE_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024
MIN_DOCUMENT_CHARS = 80
MAX_AI_CONTEXT_CHARS = 12000

DIFFICULTY_LEVELS = ("easy", "medium", "hard")
MIN_QUESTIONS = 3
MAX_QUESTIONS = 15
DEFAULT_QUESTIONS = 5

SOURCE_OPENROUTER = "openrouter_ai"
SOURCE_GEMINI = "gemini_ai"
SOURCE_FREELLMAPI = "freellmapi_ai"
SOURCE_LOCAL = "local_ai"
SOURCE_SAMPLE = "sample_preview"

DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_LOCAL_AI_MODEL = "qwen2.5:3b"
DEFAULT_LOCAL_AI_TIMEOUT_SECONDS = 120
DEFAULT_LOCAL_AI_MAX_CONCURRENT = 1

GOOGLE_NO_PASSWORD_SENTINEL = "!google_oauth_no_password"

DEFAULT_USER_RPM = 3
DEFAULT_USER_COOLDOWN_SECONDS = 10
DEFAULT_GLOBAL_RPM = 10
DEFAULT_USER_DAILY_LIMIT = 25
DEFAULT_CACHE_TTL_SECONDS = 1800
DEFAULT_CACHE_MAX_ENTRIES = 64
DEFAULT_MAX_CONCURRENT_REQUESTS = 3
DEFAULT_QUEUE_TIMEOUT_SECONDS = 30
DEFAULT_REQUEST_TIMEOUT_SECONDS = 45

_PLACEHOLDER_KEYS = {
    "",
    "your_openrouter_api_key_here",
    "your_gemini_api_key_here",
    "your_api_key_here",
    "replace_with_your_key",
    "changeme",
    "none",
}


def _read_st_secret(name: str) -> str:
    """Safely read a top-level string setting from Streamlit secrets if present."""
    try:
        import streamlit as st

        if name in st.secrets:
            val = st.secrets[name]
            if isinstance(val, (str, int, float, bool)):
                return str(val).strip()
    except Exception:
        pass
    return ""


def _get_setting(name: str, default: str = "") -> str:
    """Read setting from env vars, .env file, or Streamlit secrets (in priority order)."""
    val = os.getenv(name, "").strip()
    if val:
        return val
    if ENV_PATH.exists():
        load_dotenv(dotenv_path=ENV_PATH, override=False)
        val = os.getenv(name, "").strip()
        if val:
            return val
    secret_val = _read_st_secret(name)
    if secret_val:
        return secret_val
    return default


def _get_int_setting(name: str, default: int, minimum: int = 0) -> int:
    raw = _get_setting(name, str(default))
    try:
        return max(minimum, int(raw))
    except (TypeError, ValueError):
        return default


def get_db_path() -> Path:
    """Return the active SQLite database file path."""
    override = _get_setting("DATABASE_PATH", "")
    if override:
        path = Path(override)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR / "quiz_ai.db"


def get_openrouter_api_key() -> str:
    """Return the configured OpenRouter API key, or empty string if unset/placeholder."""
    key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if key.lower() in _PLACEHOLDER_KEYS and ENV_PATH.exists():
        load_dotenv(dotenv_path=ENV_PATH, override=True)
        key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if key.lower() in _PLACEHOLDER_KEYS:
        key = _read_st_secret("OPENROUTER_API_KEY")
    if key.lower() in _PLACEHOLDER_KEYS:
        return ""
    return key


def get_openrouter_model() -> str:
    """Return the configured OpenRouter model name."""
    model = _get_setting("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL)
    return model or DEFAULT_OPENROUTER_MODEL


def get_openrouter_base_url() -> str:
    """Return the configured OpenRouter API base URL."""
    url = _get_setting("OPENROUTER_BASE_URL", DEFAULT_OPENROUTER_BASE_URL).rstrip("/")
    return url or DEFAULT_OPENROUTER_BASE_URL


def is_openrouter_configured() -> bool:
    """Return True when a non-placeholder OpenRouter API key is configured."""
    return bool(get_openrouter_api_key())


def get_freellmapi_api_key() -> str:
    """Return the configured FreeLLMAPI key, or empty string if unset/placeholder."""
    key = os.getenv("FREELLMAPI_API_KEY", "").strip()
    if key.lower() in _PLACEHOLDER_KEYS and ENV_PATH.exists():
        load_dotenv(dotenv_path=ENV_PATH, override=True)
        key = os.getenv("FREELLMAPI_API_KEY", "").strip()
    if key.lower() in _PLACEHOLDER_KEYS:
        key = _read_st_secret("FREELLMAPI_API_KEY")
    if key.lower() in _PLACEHOLDER_KEYS:
        return ""
    return key


def get_freellmapi_model() -> str:
    """Return the configured FreeLLMAPI model name."""
    model = _get_setting("FREELLMAPI_MODEL", DEFAULT_FREELLMAPI_MODEL)
    return model or DEFAULT_FREELLMAPI_MODEL


def get_freellmapi_base_url() -> str:
    """Return the configured FreeLLMAPI OpenAI-compatible base URL."""
    url = _get_setting("FREELLMAPI_BASE_URL", DEFAULT_FREELLMAPI_BASE_URL).rstrip("/")
    return url or DEFAULT_FREELLMAPI_BASE_URL


def is_freellmapi_configured() -> bool:
    """Return True when FreeLLMAPI API key and base URL are configured."""
    return bool(get_freellmapi_api_key() and get_freellmapi_base_url())


def get_freellmapi_timeout_seconds() -> int:
    """Return timeout in seconds for FreeLLMAPI requests."""
    rl = get_rate_limit_config()
    default_timeout = max(45, rl["request_timeout_seconds"])
    return _get_int_setting("FREELLMAPI_REQUEST_TIMEOUT_SECONDS", default_timeout, minimum=5)


def is_freellmapi_autostart_enabled() -> bool:
    """Return True when automatic FreeLLMAPI Desktop startup is enabled via FREELLMAPI_AUTOSTART."""
    raw = _get_setting("FREELLMAPI_AUTOSTART", "true").lower()
    return raw not in ("0", "false", "no", "off")


def get_gemini_api_key() -> str:
    """Return the configured Gemini API key, or empty string if unset/placeholder."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if key.lower() in _PLACEHOLDER_KEYS and ENV_PATH.exists():
        load_dotenv(dotenv_path=ENV_PATH, override=True)
        key = os.getenv("GEMINI_API_KEY", "").strip()
    if key.lower() in _PLACEHOLDER_KEYS:
        key = _read_st_secret("GEMINI_API_KEY")
    if key.lower() in _PLACEHOLDER_KEYS:
        return ""
    return key


def get_gemini_model() -> str:
    """Return the configured Gemini model name."""
    model = _get_setting("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    return model or DEFAULT_GEMINI_MODEL


def get_rate_limit_config() -> dict:
    """Return rate-limit and cache settings for Gemini API usage management."""
    return {
        "user_rpm": _get_int_setting("GEMINI_USER_RPM", DEFAULT_USER_RPM, minimum=1),
        "user_cooldown_seconds": _get_int_setting(
            "GEMINI_USER_COOLDOWN_SECONDS", DEFAULT_USER_COOLDOWN_SECONDS, minimum=0
        ),
        "global_rpm": _get_int_setting("GEMINI_GLOBAL_RPM", DEFAULT_GLOBAL_RPM, minimum=1),
        "user_daily_limit": _get_int_setting(
            "GEMINI_USER_DAILY_LIMIT", DEFAULT_USER_DAILY_LIMIT, minimum=1
        ),
        "cache_ttl_seconds": _get_int_setting(
            "GEMINI_CACHE_TTL_SECONDS", DEFAULT_CACHE_TTL_SECONDS, minimum=0
        ),
        "cache_max_entries": _get_int_setting(
            "GEMINI_CACHE_MAX_ENTRIES", DEFAULT_CACHE_MAX_ENTRIES, minimum=1
        ),
        "max_concurrent_requests": _get_int_setting(
            "GEMINI_MAX_CONCURRENT_REQUESTS", DEFAULT_MAX_CONCURRENT_REQUESTS, minimum=1
        ),
        "queue_timeout_seconds": _get_int_setting(
            "GEMINI_QUEUE_TIMEOUT_SECONDS", DEFAULT_QUEUE_TIMEOUT_SECONDS, minimum=1
        ),
        "request_timeout_seconds": _get_int_setting(
            "GEMINI_REQUEST_TIMEOUT_SECONDS", DEFAULT_REQUEST_TIMEOUT_SECONDS, minimum=5
        ),
        "max_context_chars": _get_int_setting(
            "GEMINI_MAX_CONTEXT_CHARS", MAX_AI_CONTEXT_CHARS, minimum=1000
        ),
        "persistent_cache_enabled": _get_setting("PERSISTENT_QUESTION_CACHE", "true").lower()
        not in ("0", "false", "no", "off"),
        # On Windows dual-stack networks IPv6 to Google APIs can stall; default True on Windows only.
        "force_ipv4": _get_setting(
            "GEMINI_FORCE_IPV4", "true" if sys.platform == "win32" else "false"
        ).lower()
        not in ("0", "false", "no", "off"),
    }


def get_local_ai_config() -> dict:
    """Return local AI (Ollama) runtime configuration from env, .env, or st.secrets."""
    base_url = _get_setting("OLLAMA_BASE_URL", DEFAULT_OLLAMA_BASE_URL).rstrip("/")
    model = _get_setting("LOCAL_AI_MODEL", DEFAULT_LOCAL_AI_MODEL)
    return {
        "base_url": base_url or DEFAULT_OLLAMA_BASE_URL,
        "model": model or DEFAULT_LOCAL_AI_MODEL,
        "timeout_seconds": _get_int_setting(
            "LOCAL_AI_TIMEOUT_SECONDS", DEFAULT_LOCAL_AI_TIMEOUT_SECONDS, minimum=10
        ),
        "max_concurrent": _get_int_setting(
            "LOCAL_AI_MAX_CONCURRENT", DEFAULT_LOCAL_AI_MAX_CONCURRENT, minimum=1
        ),
        "queue_timeout_seconds": _get_int_setting(
            "LOCAL_AI_QUEUE_TIMEOUT_SECONDS", 60, minimum=1
        ),
    }


def is_gemini_configured() -> bool:
    """Return True when a non-placeholder Gemini API key is configured."""
    return bool(get_gemini_api_key())


def get_ai_provider_mode() -> str:
    """Return default AI provider mode from AI_PROVIDER_MODE env var (auto|gemini|openrouter|local)."""
    mode = _get_setting("AI_PROVIDER_MODE", DEFAULT_AI_PROVIDER_MODE).lower()
    if mode not in VALID_AI_PROVIDER_MODES:
        return DEFAULT_AI_PROVIDER_MODE
    return mode


def get_openrouter_timeout_seconds() -> int:
    """Return timeout in seconds for OpenRouter requests."""
    rl = get_rate_limit_config()
    default_timeout = max(45, rl["request_timeout_seconds"])
    return _get_int_setting("OPENROUTER_REQUEST_TIMEOUT_SECONDS", default_timeout, minimum=5)


def get_ai_log_path() -> Path:
    """Return local path for safe AI request logs (excluded from git via data/)."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR / "ai_requests.log"

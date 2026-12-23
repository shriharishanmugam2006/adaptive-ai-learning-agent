"""Unified AI Provider Manager supporting free Local AI (Ollama) and Google Gemini."""

from __future__ import annotations

from typing import Any, Dict, Optional

from src.ai_generator import generate_quiz_with_gemini
from src.api_manager import (
    ConcurrencyLimitError,
    DuplicateRequestError,
    QuotaExceededError,
    QuizGenerationError,
    RateLimitExceededError,
    TransientAPIError,
)
from src.config import (
    SOURCE_GEMINI,
    SOURCE_LOCAL,
    get_gemini_model,
    is_gemini_configured,
)
from src.local_ai import (
    LocalAIUnavailableError,
    generate_quiz_with_local_ai,
    get_local_ai_status,
)

PROVIDER_AUTO = "auto"
PROVIDER_GEMINI = "gemini"
PROVIDER_LOCAL = "local"


def get_providers_summary(timeout: float = 1.2) -> Dict[str, Any]:
    """Return live availability summary for Gemini AI and Local AI (Ollama)."""
    gemini_ready = is_gemini_configured()
    local_status = get_local_ai_status(timeout=timeout)
    if gemini_ready:
        active_label = f"Gemini AI ({get_gemini_model()})"
        active_mode = "gemini"
    elif local_status["available"]:
        active_label = f"Local AI ({local_status['selected_model']})"
        active_mode = "local"
    else:
        active_label = "Sample Preview Mode"
        active_mode = "sample"

    return {
        "gemini": {
            "available": gemini_ready,
            "model": get_gemini_model(),
        },
        "local": local_status,
        "active_mode": active_mode,
        "active_label": active_label,
        "any_ai_available": bool(gemini_ready or local_status["available"]),
    }


def generate_quiz(
    document_text: str,
    difficulty: str = "medium",
    num_questions: int = 5,
    topic_focus: str = "",
    provider: str = PROVIDER_AUTO,
    local_model_name: Optional[str] = None,
    gemini_model_name: Optional[str] = None,
    user_id: Optional[int | str] = None,
    bypass_cache: bool = False,
    allow_local_fallback: bool = True,
    db: Any = None,
) -> Dict[str, Any]:
    """Generate validated MCQs via the selected provider (Gemini, Local AI, or Auto).

    Never returns fake/hardcoded questions when AI providers fail or are unavailable.
    """
    choice = (provider or PROVIDER_AUTO).strip().lower()

    if choice == PROVIDER_LOCAL:
        res = generate_quiz_with_local_ai(
            document_text=document_text,
            difficulty=difficulty,
            num_questions=num_questions,
            topic_focus=topic_focus,
            model_name=local_model_name,
            user_id=user_id,
            bypass_cache=bypass_cache,
            db=db,
        )
        res["source"] = SOURCE_LOCAL
        res["fallback_used"] = False
        return res

    if choice == PROVIDER_GEMINI:
        res = generate_quiz_with_gemini(
            document_text=document_text,
            difficulty=difficulty,
            num_questions=num_questions,
            topic_focus=topic_focus,
            model_name=gemini_model_name,
            user_id=user_id,
            bypass_cache=bypass_cache,
            db=db,
        )
        res["source"] = SOURCE_GEMINI
        res["fallback_used"] = False
        return res

    # Auto mode: prefer Gemini when configured, fall back to Local AI only if actually running
    gemini_ready = is_gemini_configured()
    if gemini_ready:
        try:
            res = generate_quiz_with_gemini(
                document_text=document_text,
                difficulty=difficulty,
                num_questions=num_questions,
                topic_focus=topic_focus,
                model_name=gemini_model_name,
                user_id=user_id,
                bypass_cache=bypass_cache,
                db=db,
            )
            res["source"] = SOURCE_GEMINI
            res["fallback_used"] = False
            return res
        except (QuotaExceededError, RateLimitExceededError, TransientAPIError, ConcurrencyLimitError) as gem_exc:
            if allow_local_fallback:
                local_status = get_local_ai_status(timeout=1.2)
                if local_status["available"]:
                    res = generate_quiz_with_local_ai(
                        document_text=document_text,
                        difficulty=difficulty,
                        num_questions=num_questions,
                        topic_focus=topic_focus,
                        model_name=local_model_name,
                        user_id=user_id,
                        bypass_cache=bypass_cache,
                        db=db,
                    )
                    res["source"] = SOURCE_LOCAL
                    res["fallback_used"] = True
                    res["fallback_reason"] = str(gem_exc)
                    res["trace"] = [
                        f"provider_fallback: Gemini unavailable ({type(gem_exc).__name__}); switched to free Local AI ({res['model_name']})"
                    ] + list(res.get("trace", []))
                    return res
            raise
        except DuplicateRequestError:
            raise

    # Gemini not configured -> try Local AI directly
    local_status = get_local_ai_status(timeout=1.2)
    if local_status["available"]:
        res = generate_quiz_with_local_ai(
            document_text=document_text,
            difficulty=difficulty,
            num_questions=num_questions,
            topic_focus=topic_focus,
            model_name=local_model_name,
            user_id=user_id,
            bypass_cache=bypass_cache,
            db=db,
        )
        res["source"] = SOURCE_LOCAL
        res["fallback_used"] = False
        return res

    raise QuizGenerationError(
        "No live AI provider is currently available. Configure `GEMINI_API_KEY` in `.env` / `.streamlit/secrets.toml`, "
        "or start free Local AI (Ollama) on your laptop (`ollama pull qwen2.5:3b`). "
        "You can also use the clearly labeled Sample Preview Mode for interface demos."
    )

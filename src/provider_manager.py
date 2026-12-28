"""Centralized AI Provider Manager: Gemini (primary) -> OpenRouter -> FreeLLMAPI -> Local AI.

All AI features route through this module:
- AI Chat (streaming and non-streaming)
- MCQ Quiz Generation
- Flashcards
- Mind Maps
- Study Guides
- Infographics
- Presentations
- Summary / Study Notes / Important Topics
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable, Deque, Dict, Iterator, List, Optional, Tuple

import httpx
from langchain_google_genai import ChatGoogleGenerativeAI

from src.ai_generator import generate_quiz_with_gemini
from src.api_manager import (
    ConcurrencyLimitError,
    DuplicateRequestError,
    QuotaExceededError,
    QuizGenerationError,
    RateLimitExceededError,
    TransientAPIError,
    api_monitor,
    concurrency_coordinator,
    invoke_with_backoff,
    rate_limiter,
)
from src.config import (
    SOURCE_FREELLMAPI,
    SOURCE_GEMINI,
    SOURCE_LOCAL,
    SOURCE_OPENROUTER,
    get_ai_log_path,
    get_ai_provider_mode,
    get_freellmapi_api_key,
    get_freellmapi_base_url,
    get_freellmapi_model,
    get_freellmapi_timeout_seconds,
    get_gemini_api_key,
    get_gemini_model,
    get_local_ai_config,
    get_openrouter_api_key,
    get_openrouter_base_url,
    get_openrouter_model,
    get_openrouter_timeout_seconds,
    get_rate_limit_config,
    is_freellmapi_configured,
    is_gemini_configured,
    is_openrouter_configured,
)
from src.freellmapi_ai import (
    FreeLLMAPIChatAdapter,
    generate_quiz_with_freellmapi,
    get_freellmapi_status,
    is_freellmapi_known_down,
)
from src.local_ai import (
    OllamaChatAdapter,
    generate_quiz_with_local_ai,
    get_local_ai_status,
    local_concurrency,
)
from src.openrouter_ai import OpenRouterChatAdapter, generate_quiz_with_openrouter

PROVIDER_AUTO = "auto"
PROVIDER_GEMINI = "gemini"
PROVIDER_OPENROUTER = "openrouter"
PROVIDER_FREELLMAPI = "freellmapi"
PROVIDER_LOCAL = "local"

FALLBACK_EXCEPTIONS = (
    QuotaExceededError,
    RateLimitExceededError,
    TransientAPIError,
    ConcurrencyLimitError,
)

# ---------------------------------------------------------------------------
# Safe structured request logger (never logs API keys or document contents)
# ---------------------------------------------------------------------------
_LOG_LOCK = threading.Lock()
_RECENT_LOGS: Deque[Dict[str, Any]] = deque(maxlen=60)
_FILE_LOGGER: Optional[logging.Logger] = None


def _get_file_logger() -> logging.Logger:
    global _FILE_LOGGER
    if _FILE_LOGGER is not None:
        return _FILE_LOGGER
    logger = logging.getLogger("quiz_ai.providers")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        try:
            handler = logging.FileHandler(str(get_ai_log_path()), encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
            logger.addHandler(handler)
        except Exception:
            logger.addHandler(logging.NullHandler())
    _FILE_LOGGER = logger
    return logger


def _sanitize_detail(text: str) -> str:
    """Strip any accidental secret fragments from log details."""
    clean = str(text or "").replace("\n", " ").strip()
    for secret in (get_gemini_api_key(), get_openrouter_api_key(), get_freellmapi_api_key()):
        if secret and len(secret) >= 8 and secret in clean:
            clean = clean.replace(secret, "[REDACTED]")
    return clean[:240]


def log_ai_event(
    *,
    feature: str,
    mode: str,
    provider: str,
    model: str,
    status: str,
    latency_ms: int = 0,
    fallback_used: bool = False,
    cached: bool = False,
    user_id: Optional[int | str] = None,
    detail: str = "",
) -> None:
    """Record a safe structured AI request event to memory and data/ai_requests.log."""
    safe_detail = _sanitize_detail(detail)
    entry = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "feature": feature,
        "mode": mode,
        "provider": provider,
        "model": model,
        "status": status,
        "latency_ms": max(0, int(latency_ms)),
        "fallback_used": bool(fallback_used),
        "cached": bool(cached),
        "user_id": str(user_id) if user_id is not None else "-",
        "detail": safe_detail,
    }
    with _LOG_LOCK:
        _RECENT_LOGS.appendleft(entry)
    msg = (
        f"feature={feature} mode={mode} provider={provider} model={model} "
        f"status={status} latency_ms={entry['latency_ms']} fallback={fallback_used} "
        f"cached={cached} user={entry['user_id']}"
        + (f" detail={safe_detail}" if safe_detail else "")
    )
    level = logging.INFO if status in ("ok", "cached", "stream_ok") else logging.WARNING
    _get_file_logger().log(level, msg)


def get_recent_ai_logs(limit: int = 20) -> List[Dict[str, Any]]:
    """Return most recent safe AI request logs for admin monitoring."""
    with _LOG_LOCK:
        return list(_RECENT_LOGS)[: max(1, int(limit))]


def clear_recent_ai_logs() -> None:
    """Clear in-memory request logs (used in tests)."""
    with _LOG_LOCK:
        _RECENT_LOGS.clear()


# ---------------------------------------------------------------------------
# Provider resolution & status summary
# ---------------------------------------------------------------------------
def get_effective_provider_mode(selected_mode: Optional[str] = None) -> str:
    """Resolve provider mode from explicit selection or AI_PROVIDER_MODE env var."""
    raw = (selected_mode or "").strip().lower()
    if raw in (
        PROVIDER_AUTO,
        PROVIDER_GEMINI,
        PROVIDER_OPENROUTER,
        PROVIDER_FREELLMAPI,
        PROVIDER_LOCAL,
    ):
        return raw
    return get_ai_provider_mode()


_SUMMARY_CACHE_LOCK = threading.Lock()
_SUMMARY_CACHE_TTL_SECONDS = 15.0
_SUMMARY_CACHE: Dict[str, Any] = {"ts": 0.0, "key": None, "value": None}


def get_providers_summary(timeout: float = 1.2, force_refresh: bool = False) -> Dict[str, Any]:
    """Return availability summary across Gemini, OpenRouter, FreeLLMAPI, and Local AI.

    Uses a 15s TTL cache keyed on configured provider flags to prevent blocking
    every Streamlit rerun with live HTTP probes. Pass ``force_refresh=True`` to bypass.
    """
    gemini_ready = is_gemini_configured()
    openrouter_ready = is_openrouter_configured()
    freellmapi_ok = is_freellmapi_configured()
    default_mode = get_ai_provider_mode()
    gem_model = get_gemini_model()
    or_model = get_openrouter_model()
    fl_model = get_freellmapi_model()
    fl_base = get_freellmapi_base_url()

    cache_key = (
        gemini_ready,
        openrouter_ready,
        freellmapi_ok,
        default_mode,
        gem_model,
        or_model,
        fl_model,
        fl_base,
    )
    now = time.monotonic()
    if not force_refresh:
        with _SUMMARY_CACHE_LOCK:
            if (
                _SUMMARY_CACHE["value"] is not None
                and _SUMMARY_CACHE["key"] == cache_key
                and (now - _SUMMARY_CACHE["ts"]) < _SUMMARY_CACHE_TTL_SECONDS
            ):
                return dict(_SUMMARY_CACHE["value"])

    freellmapi_status = get_freellmapi_status(timeout=timeout)
    freellmapi_ready = bool(freellmapi_status["available"])
    local_status = get_local_ai_status(timeout=timeout)

    if gemini_ready:
        active_label = f"Gemini AI ({gem_model})"
        active_mode = PROVIDER_GEMINI
    elif openrouter_ready:
        active_label = f"OpenRouter ({or_model})"
        active_mode = PROVIDER_OPENROUTER
    elif freellmapi_ready:
        active_label = f"FreeLLMAPI ({fl_model})"
        active_mode = PROVIDER_FREELLMAPI
    elif local_status["available"]:
        active_label = f"Local AI ({local_status['selected_model']})"
        active_mode = PROVIDER_LOCAL
    else:
        active_label = "Sample Preview Mode"
        active_mode = "sample"

    result = {
        "default_mode": default_mode,
        "gemini": {
            "available": gemini_ready,
            "model": gem_model,
            "role": "Primary",
        },
        "openrouter": {
            "available": openrouter_ready,
            "model": or_model,
            "role": "Automatic Fallback",
        },
        "freellmapi": {
            **freellmapi_status,
            "role": "Optional FreeLLMAPI",
        },
        "local": {
            **local_status,
            "role": "Optional Local",
        },
        "active_mode": active_mode,
        "active_label": active_label,
        "any_ai_available": bool(
            gemini_ready or openrouter_ready or freellmapi_ready or local_status["available"]
        ),
    }
    with _SUMMARY_CACHE_LOCK:
        _SUMMARY_CACHE["ts"] = time.monotonic()
        _SUMMARY_CACHE["key"] = cache_key
        _SUMMARY_CACHE["value"] = result
    return dict(result)


def validate_ai_configuration() -> Dict[str, Any]:
    """Validate AI env configuration safely at startup (never returns secret values)."""
    warnings: List[str] = []
    gemini_ok = is_gemini_configured()
    openrouter_ok = is_openrouter_configured()
    freellmapi_ok = is_freellmapi_configured()
    gem_model = get_gemini_model()
    or_model = get_openrouter_model()
    or_base = get_openrouter_base_url()
    fl_model = get_freellmapi_model()
    fl_base = get_freellmapi_base_url()
    mode = get_ai_provider_mode()

    if not gemini_ok and not openrouter_ok and not freellmapi_ok:
        warnings.append(
            "No cloud or FreeLLMAPI key is configured in .env; "
            "live AI features require at least one configured provider (Sample Preview Mode remains available)."
        )
    elif not gemini_ok:
        warnings.append(
            "GEMINI_API_KEY is not configured; Automatic mode will route to the next configured provider."
        )
    elif not openrouter_ok and not freellmapi_ok:
        warnings.append(
            "Neither OPENROUTER_API_KEY nor FREELLMAPI_API_KEY is configured; automatic fallback from Gemini is inactive."
        )

    if not gem_model.strip():
        warnings.append("GEMINI_MODEL is empty; falling back to default model name.")
    if not or_model.strip():
        warnings.append("OPENROUTER_MODEL is empty; falling back to default model name.")
    if or_base and not (or_base.startswith("https://") or or_base.startswith("http://")):
        warnings.append("OPENROUTER_BASE_URL must start with https:// or http://.")
    if freellmapi_ok and fl_base and not (fl_base.startswith("https://") or fl_base.startswith("http://")):
        warnings.append("FREELLMAPI_BASE_URL must start with https:// or http://.")

    return {
        "valid": bool(
            (gemini_ok or openrouter_ok or freellmapi_ok)
            and (not or_base or or_base.startswith(("https://", "http://")))
            and (not freellmapi_ok or not fl_base or fl_base.startswith(("https://", "http://")))
        ),
        "mode": mode,
        "gemini_configured": gemini_ok,
        "gemini_model": gem_model,
        "openrouter_configured": openrouter_ok,
        "openrouter_model": or_model,
        "openrouter_base_url": or_base,
        "freellmapi_configured": freellmapi_ok,
        "freellmapi_model": fl_model,
        "freellmapi_base_url": fl_base,
        "fallback_ready": bool(sum([gemini_ok, openrouter_ok, freellmapi_ok]) >= 2),
        "warnings": warnings,
    }


def _create_gemini_llm(model_name: Optional[str] = None) -> Tuple[Any, str]:
    api_key = get_gemini_api_key()
    if not api_key:
        raise QuizGenerationError(
            "GEMINI_API_KEY is not configured. Add it to `.env`, select OpenRouter, or use Auto mode."
        )
    rl_cfg = get_rate_limit_config()
    model = (model_name or "").strip() or get_gemini_model()
    llm_kwargs: Dict[str, Any] = {
        "model": model,
        "google_api_key": api_key,
        "timeout": rl_cfg["request_timeout_seconds"],
        "max_retries": 0,
    }
    if rl_cfg.get("force_ipv4"):
        llm_kwargs["client_args"] = {
            "transport": httpx.HTTPTransport(local_address="0.0.0.0")
        }
    return ChatGoogleGenerativeAI(**llm_kwargs), model


def _create_openrouter_llm(model_name: Optional[str] = None) -> Tuple[OpenRouterChatAdapter, str]:
    api_key = get_openrouter_api_key()
    if not api_key:
        raise QuizGenerationError(
            "OPENROUTER_API_KEY is not configured. Add it to `.env`, select Gemini, or use Auto mode."
        )
    rl_cfg = get_rate_limit_config()
    model = (model_name or "").strip() or get_openrouter_model()
    adapter = OpenRouterChatAdapter(
        model=model,
        api_key=api_key,
        base_url=get_openrouter_base_url(),
        timeout_seconds=get_openrouter_timeout_seconds(),
        force_ipv4=bool(rl_cfg.get("force_ipv4")),
    )
    return adapter, model


def _create_freellmapi_llm(model_name: Optional[str] = None) -> Tuple[FreeLLMAPIChatAdapter, str]:
    api_key = get_freellmapi_api_key()
    base_url = get_freellmapi_base_url()
    if not api_key or not base_url:
        raise QuizGenerationError(
            "FREELLMAPI_API_KEY or FREELLMAPI_BASE_URL is not configured. Add them to `.env`, select another provider, or use Auto mode."
        )
    model = (model_name or "").strip() or get_freellmapi_model()
    adapter = FreeLLMAPIChatAdapter(
        model=model,
        api_key=api_key,
        base_url=base_url,
        timeout_seconds=get_freellmapi_timeout_seconds(),
    )
    return adapter, model


def _create_local_llm(model_name: Optional[str] = None) -> Tuple[OllamaChatAdapter, str]:
    status = get_local_ai_status(timeout=1.0)
    if not status["available"]:
        raise QuizGenerationError(status["reason"])
    cfg = get_local_ai_config()
    model = (model_name or "").strip() or status["selected_model"]
    return (
        OllamaChatAdapter(
            model=model,
            base_url=cfg["base_url"],
            timeout_seconds=cfg["timeout_seconds"],
        ),
        model,
    )


def get_ordered_provider_candidates(
    mode: Optional[str] = None,
    allow_local_fallback: bool = True,
) -> Tuple[str, List[str]]:
    """Return ``(effective_mode, ordered_provider_keys)`` for Chat/Studio/Quiz."""
    eff = get_effective_provider_mode(mode)
    if eff == PROVIDER_GEMINI:
        return eff, [SOURCE_GEMINI]
    if eff == PROVIDER_OPENROUTER:
        return eff, [SOURCE_OPENROUTER]
    if eff == PROVIDER_FREELLMAPI:
        return eff, [SOURCE_FREELLMAPI]
    if eff == PROVIDER_LOCAL:
        return eff, [SOURCE_LOCAL]

    # Automatic mode: Gemini (primary) -> OpenRouter -> FreeLLMAPI -> Local AI (optional)
    candidates: List[str] = []
    if is_gemini_configured():
        candidates.append(SOURCE_GEMINI)
    if is_openrouter_configured():
        candidates.append(SOURCE_OPENROUTER)
    if is_freellmapi_configured():
        candidates.append(SOURCE_FREELLMAPI)
    if allow_local_fallback and get_local_ai_status(timeout=0.8)["available"]:
        candidates.append(SOURCE_LOCAL)
    # Skip FreeLLMAPI while the monitor reports it down, unless it is the only option.
    if len(candidates) > 1 and SOURCE_FREELLMAPI in candidates and is_freellmapi_known_down():
        candidates.remove(SOURCE_FREELLMAPI)
    return eff, candidates


def build_llm_for_provider(
    source_key: str,
    model_name: Optional[str] = None,
) -> Tuple[Any, str]:
    """Instantiate a single provider LLM client for the given source key."""
    if source_key == SOURCE_GEMINI:
        return _create_gemini_llm(model_name)
    if source_key == SOURCE_OPENROUTER:
        return _create_openrouter_llm(model_name)
    if source_key == SOURCE_FREELLMAPI:
        return _create_freellmapi_llm(model_name)
    if source_key == SOURCE_LOCAL:
        return _create_local_llm(model_name)
    raise QuizGenerationError(f"Unknown AI provider key: {source_key}")


def _should_fallback(exc: Exception) -> bool:
    """Return True if an exception qualifies for automatic fallback to the next provider."""
    if isinstance(exc, DuplicateRequestError):
        return False
    if isinstance(exc, FALLBACK_EXCEPTIONS):
        return True
    low = str(exc).lower()
    return any(
        tok in low
        for tok in ("429", "quota", "rate limit", "resource_exhausted", "503", "502", "500", "timeout", "unavailable", "overload")
    )


# ---------------------------------------------------------------------------
# Centralized execution for Chat & Studio tools (Gemini -> OpenRouter fallback)
# ---------------------------------------------------------------------------
def invoke_llm_with_fallback(
    *,
    feature: str,
    call_fn: Callable[[Any, str], Any],
    provider: Optional[str] = None,
    user_id: Optional[int | str] = None,
    allow_local_fallback: bool = True,
) -> Dict[str, Any]:
    """Execute a synchronous LLM call via the centralized provider manager.

    Returns ``{"result", "source_provider", "model_name", "fallback_used", "fallback_reason"}``.
    """
    eff_mode, candidates = get_ordered_provider_candidates(
        mode=provider, allow_local_fallback=allow_local_fallback
    )
    if not candidates:
        raise QuizGenerationError(
            "No live AI provider is configured. Add `GEMINI_API_KEY` (primary) "
            "or `OPENROUTER_API_KEY` (fallback) to `.env`, or start free Local AI (Ollama)."
        )

    rl_cfg = get_rate_limit_config()
    last_exc: Optional[Exception] = None
    fallback_reason = ""
    rate_slot_consumed = False

    for idx, source_key in enumerate(candidates):
        is_fallback = idx > 0
        t0 = time.monotonic()
        model_name = (
            get_gemini_model()
            if source_key == SOURCE_GEMINI
            else (
                get_openrouter_model()
                if source_key == SOURCE_OPENROUTER
                else (
                    get_freellmapi_model()
                    if source_key == SOURCE_FREELLMAPI
                    else get_local_ai_config()["model"]
                )
            )
        )
        try:
            llm, model_name = build_llm_for_provider(source_key)
            if source_key in (SOURCE_GEMINI, SOURCE_OPENROUTER, SOURCE_FREELLMAPI):
                api_monitor.inc("total_requests")
                with concurrency_coordinator.acquire(
                    user_id=user_id, queue_timeout_seconds=rl_cfg["queue_timeout_seconds"]
                ):
                    if not rate_slot_consumed:
                        allowed, retry_after, reason = rate_limiter.check_and_consume(user_id=user_id)
                        if not allowed:
                            api_monitor.inc("rate_limited")
                            raise RateLimitExceededError(reason, retry_after_seconds=retry_after)
                        rate_slot_consumed = True
                    res = invoke_with_backoff(
                        lambda: call_fn(llm, model_name), max_attempts=2, base_delay=0.9
                    )
                    api_monitor.inc("succeeded")
            else:
                with local_concurrency.acquire(user_id=user_id):
                    res = call_fn(llm, model_name)

            elapsed_ms = int((time.monotonic() - t0) * 1000)
            log_ai_event(
                feature=feature,
                mode=eff_mode,
                provider=source_key,
                model=model_name,
                status="ok",
                latency_ms=elapsed_ms,
                fallback_used=is_fallback,
                user_id=user_id,
                detail=f"fallback_from={candidates[0]}" if is_fallback else "",
            )
            return {
                "result": res,
                "source_provider": source_key,
                "model_name": model_name,
                "fallback_used": is_fallback,
                "fallback_reason": fallback_reason if is_fallback else "",
            }
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            if isinstance(exc, QuotaExceededError):
                api_monitor.inc("quota_errors")
            elif isinstance(exc, TransientAPIError):
                api_monitor.inc("transient_errors")

            has_next = idx + 1 < len(candidates)
            can_fallback = has_next and _should_fallback(exc)
            log_ai_event(
                feature=feature,
                mode=eff_mode,
                provider=source_key,
                model=model_name,
                status="fallback" if can_fallback else "error",
                latency_ms=elapsed_ms,
                fallback_used=is_fallback,
                user_id=user_id,
                detail=f"{type(exc).__name__}: {exc}",
            )
            last_exc = exc
            if can_fallback:
                fallback_reason = str(exc)
                continue
            if is_fallback and fallback_reason:
                raise QuizGenerationError(
                    f"Both primary and fallback AI providers failed. "
                    f"Primary ({candidates[0]}): {_sanitize_detail(fallback_reason)} | "
                    f"Fallback ({source_key}): {_sanitize_detail(str(exc))}"
                ) from exc
            raise

    assert last_exc is not None
    raise last_exc


def stream_llm_with_fallback(
    *,
    feature: str,
    messages: List[Any],
    provider: Optional[str] = None,
    user_id: Optional[int | str] = None,
    allow_local_fallback: bool = True,
) -> Tuple[Iterator[str], Dict[str, Any]]:
    """Return ``(token_generator, meta_dict)`` using Gemini -> OpenRouter automatic fallback.

    ``meta_dict`` is updated live with ``source_provider``, ``model_name``,
    ``fallback_used``, and ``fallback_reason`` as streaming progresses.
    """
    eff_mode, candidates = get_ordered_provider_candidates(
        mode=provider, allow_local_fallback=allow_local_fallback
    )
    if not candidates:
        raise QuizGenerationError(
            "No live AI provider is configured. Add `GEMINI_API_KEY` (primary) "
            "or `OPENROUTER_API_KEY` (fallback) to `.env`, or start free Local AI (Ollama)."
        )

    meta: Dict[str, Any] = {
        "mode": eff_mode,
        "source_provider": candidates[0],
        "model_name": "",
        "fallback_used": False,
        "fallback_reason": "",
    }
    rl_cfg = get_rate_limit_config()

    def _gen() -> Iterator[str]:
        last_exc: Optional[Exception] = None
        rate_slot_consumed = False

        for idx, source_key in enumerate(candidates):
            is_fallback = idx > 0
            t0 = time.monotonic()
            yielded_any = False
            model_name = (
                get_gemini_model()
                if source_key == SOURCE_GEMINI
                else (
                    get_openrouter_model()
                    if source_key == SOURCE_OPENROUTER
                    else (
                        get_freellmapi_model()
                        if source_key == SOURCE_FREELLMAPI
                        else get_local_ai_config()["model"]
                    )
                )
            )
            meta["source_provider"] = source_key
            meta["model_name"] = model_name
            meta["fallback_used"] = is_fallback

            try:
                llm, model_name = build_llm_for_provider(source_key)
                meta["model_name"] = model_name

                def _iter_chunks() -> Iterator[str]:
                    if hasattr(llm, "stream"):
                        for ch in llm.stream(messages):
                            text = ch.content if hasattr(ch, "content") else str(ch)
                            if isinstance(text, list):
                                text = "".join(
                                    str(p.get("text", "")) if isinstance(p, dict) else str(p)
                                    for p in text
                                )
                            if text:
                                yield str(text)
                    else:
                        resp = llm.invoke(messages)
                        text = resp.content if hasattr(resp, "content") else str(resp)
                        if text:
                            yield str(text)

                if source_key in (SOURCE_GEMINI, SOURCE_OPENROUTER, SOURCE_FREELLMAPI):
                    api_monitor.inc("total_requests")
                    with concurrency_coordinator.acquire(
                        user_id=user_id, queue_timeout_seconds=rl_cfg["queue_timeout_seconds"]
                    ):
                        if not rate_slot_consumed:
                            allowed, retry_after, reason = rate_limiter.check_and_consume(user_id=user_id)
                            if not allowed:
                                api_monitor.inc("rate_limited")
                                raise RateLimitExceededError(reason, retry_after_seconds=retry_after)
                            rate_slot_consumed = True
                        for token in _iter_chunks():
                            yielded_any = True
                            yield token
                        api_monitor.inc("succeeded")
                else:
                    with local_concurrency.acquire(user_id=user_id):
                        for token in _iter_chunks():
                            yielded_any = True
                            yield token

                elapsed_ms = int((time.monotonic() - t0) * 1000)
                log_ai_event(
                    feature=feature,
                    mode=eff_mode,
                    provider=source_key,
                    model=model_name,
                    status="stream_ok",
                    latency_ms=elapsed_ms,
                    fallback_used=is_fallback,
                    user_id=user_id,
                    detail=f"fallback_from={candidates[0]}" if is_fallback else "",
                )
                return
            except Exception as exc:
                elapsed_ms = int((time.monotonic() - t0) * 1000)
                if isinstance(exc, QuotaExceededError):
                    api_monitor.inc("quota_errors")
                elif isinstance(exc, TransientAPIError):
                    api_monitor.inc("transient_errors")

                has_next = idx + 1 < len(candidates)
                # Only fall back if no partial tokens were emitted yet
                can_fallback = (not yielded_any) and has_next and _should_fallback(exc)
                log_ai_event(
                    feature=feature,
                    mode=eff_mode,
                    provider=source_key,
                    model=model_name,
                    status="fallback" if can_fallback else "error",
                    latency_ms=elapsed_ms,
                    fallback_used=is_fallback,
                    user_id=user_id,
                    detail=f"{type(exc).__name__}: {exc}",
                )
                last_exc = exc
                if can_fallback:
                    meta["fallback_reason"] = str(exc)
                    continue
                raise

        if last_exc is not None:
            raise last_exc

    return _gen(), meta


# ---------------------------------------------------------------------------
# Centralized MCQ quiz generation (Gemini primary -> OpenRouter -> Local AI)
# ---------------------------------------------------------------------------
def generate_quiz(
    document_text: str,
    difficulty: str = "medium",
    num_questions: int = 5,
    topic_focus: str = "",
    provider: Optional[str] = None,
    local_model_name: Optional[str] = None,
    gemini_model_name: Optional[str] = None,
    openrouter_model_name: Optional[str] = None,
    freellmapi_model_name: Optional[str] = None,
    user_id: Optional[int | str] = None,
    bypass_cache: bool = False,
    allow_local_fallback: bool = True,
    db: Any = None,
) -> Dict[str, Any]:
    """Generate validated MCQs via Gemini -> OpenRouter -> FreeLLMAPI -> Local AI.

    Never returns fake/hardcoded questions when AI providers fail or are unavailable.
    """
    eff_mode = get_effective_provider_mode(provider)

    def _run_one(source_key: str, skip_rl: bool) -> Dict[str, Any]:
        if source_key == SOURCE_GEMINI:
            res = generate_quiz_with_gemini(
                document_text=document_text,
                difficulty=difficulty,
                num_questions=num_questions,
                topic_focus=topic_focus,
                model_name=gemini_model_name,
                user_id=user_id,
                bypass_cache=bypass_cache,
                db=db,
                _skip_rate_limit=skip_rl,
            )
            res["source"] = SOURCE_GEMINI
            return res
        if source_key == SOURCE_OPENROUTER:
            res = generate_quiz_with_openrouter(
                document_text=document_text,
                difficulty=difficulty,
                num_questions=num_questions,
                topic_focus=topic_focus,
                model_name=openrouter_model_name,
                user_id=user_id,
                bypass_cache=bypass_cache,
                db=db,
                _skip_rate_limit=skip_rl,
            )
            res["source"] = SOURCE_OPENROUTER
            return res
        if source_key == SOURCE_FREELLMAPI:
            res = generate_quiz_with_freellmapi(
                document_text=document_text,
                difficulty=difficulty,
                num_questions=num_questions,
                topic_focus=topic_focus,
                model_name=freellmapi_model_name,
                user_id=user_id,
                bypass_cache=bypass_cache,
                db=db,
                _skip_rate_limit=skip_rl,
            )
            res["source"] = SOURCE_FREELLMAPI
            return res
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
        return res

    # Explicit single-provider selection (no silent fallback)
    if eff_mode in (PROVIDER_GEMINI, PROVIDER_OPENROUTER, PROVIDER_FREELLMAPI, PROVIDER_LOCAL):
        target_key = {
            PROVIDER_GEMINI: SOURCE_GEMINI,
            PROVIDER_OPENROUTER: SOURCE_OPENROUTER,
            PROVIDER_FREELLMAPI: SOURCE_FREELLMAPI,
            PROVIDER_LOCAL: SOURCE_LOCAL,
        }[eff_mode]
        t0 = time.monotonic()
        try:
            res = _run_one(target_key, skip_rl=False)
            res["fallback_used"] = False
            log_ai_event(
                feature="mcq_quiz",
                mode=eff_mode,
                provider=target_key,
                model=str(res.get("model_name", "")),
                status="cached" if res.get("cached") else "ok",
                latency_ms=int((time.monotonic() - t0) * 1000),
                fallback_used=False,
                cached=bool(res.get("cached")),
                user_id=user_id,
                detail=f"difficulty={difficulty} n={num_questions}",
            )
            return res
        except Exception as exc:
            err_model = (
                get_gemini_model()
                if target_key == SOURCE_GEMINI
                else (
                    get_openrouter_model()
                    if target_key == SOURCE_OPENROUTER
                    else (
                        get_freellmapi_model()
                        if target_key == SOURCE_FREELLMAPI
                        else get_local_ai_config()["model"]
                    )
                )
            )
            log_ai_event(
                feature="mcq_quiz",
                mode=eff_mode,
                provider=target_key,
                model=err_model,
                status="error",
                latency_ms=int((time.monotonic() - t0) * 1000),
                user_id=user_id,
                detail=f"{type(exc).__name__}: {exc}",
            )
            raise

    # Automatic mode: Gemini (primary) -> OpenRouter -> FreeLLMAPI -> Local AI (optional)
    _, candidates = get_ordered_provider_candidates(
        mode=PROVIDER_AUTO, allow_local_fallback=allow_local_fallback
    )
    if not candidates:
        raise QuizGenerationError(
            "No live AI provider is currently available. Configure `GEMINI_API_KEY`, "
            "`OPENROUTER_API_KEY`, or `FREELLMAPI_API_KEY` in `.env`, or start free Local AI (Ollama) on your laptop. "
            "You can also use the clearly labeled Sample Preview Mode for interface demos."
        )

    last_exc: Optional[Exception] = None
    fallback_reason = ""
    prior_provider = ""

    for idx, source_key in enumerate(candidates):
        is_fallback = idx > 0
        t0 = time.monotonic()
        model_hint = (
            gemini_model_name or get_gemini_model()
            if source_key == SOURCE_GEMINI
            else (
                openrouter_model_name or get_openrouter_model()
                if source_key == SOURCE_OPENROUTER
                else (
                    freellmapi_model_name or get_freellmapi_model()
                    if source_key == SOURCE_FREELLMAPI
                    else local_model_name or get_local_ai_config()["model"]
                )
            )
        )
        try:
            res = _run_one(source_key, skip_rl=is_fallback)
            res["fallback_used"] = is_fallback
            if is_fallback:
                res["fallback_reason"] = fallback_reason
                res["trace"] = [
                    f"provider_fallback: {prior_provider} unavailable; switched to {source_key} ({res.get('model_name', '')})"
                ] + list(res.get("trace", []))
            log_ai_event(
                feature="mcq_quiz",
                mode=eff_mode,
                provider=source_key,
                model=str(res.get("model_name", model_hint)),
                status="cached" if res.get("cached") else "ok",
                latency_ms=int((time.monotonic() - t0) * 1000),
                fallback_used=is_fallback,
                cached=bool(res.get("cached")),
                user_id=user_id,
                detail=(
                    f"fallback_from={prior_provider} difficulty={difficulty} n={num_questions}"
                    if is_fallback
                    else f"difficulty={difficulty} n={num_questions}"
                ),
            )
            return res
        except Exception as exc:
            has_next = idx + 1 < len(candidates)
            can_fallback = has_next and _should_fallback(exc)
            log_ai_event(
                feature="mcq_quiz",
                mode=eff_mode,
                provider=source_key,
                model=model_hint,
                status="fallback" if can_fallback else "error",
                latency_ms=int((time.monotonic() - t0) * 1000),
                fallback_used=is_fallback,
                user_id=user_id,
                detail=f"{type(exc).__name__}: {exc}",
            )
            last_exc = exc
            if can_fallback:
                fallback_reason = str(exc)
                prior_provider = source_key
                continue
            if is_fallback and fallback_reason:
                raise QuizGenerationError(
                    f"Both primary and fallback AI providers failed. "
                    f"Primary ({prior_provider}): {_sanitize_detail(fallback_reason)} | "
                    f"Fallback ({source_key}): {_sanitize_detail(str(exc))}"
                ) from exc
            raise

    assert last_exc is not None
    raise last_exc

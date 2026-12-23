"""Gemini API usage management: rate limiting, caching, validation, and backoff retries."""

from __future__ import annotations

import hashlib
import random
import threading
import time
from collections import OrderedDict, deque
from contextlib import contextmanager
from typing import Any, Callable, Deque, Dict, Iterator, List, Optional, Tuple, TypeVar

from src.config import (
    DIFFICULTY_LEVELS,
    MAX_QUESTIONS,
    MIN_DOCUMENT_CHARS,
    MIN_QUESTIONS,
    get_rate_limit_config,
)

T = TypeVar("T")


class QuizGenerationError(RuntimeError):
    """Base error raised when live Gemini AI quiz generation cannot complete."""


class RateLimitExceededError(QuizGenerationError):
    """Raised when per-user or app-wide rate limiting blocks a request."""

    def __init__(self, message: str, retry_after_seconds: int = 0) -> None:
        super().__init__(message)
        self.retry_after_seconds = max(0, int(retry_after_seconds))


class QuotaExceededError(QuizGenerationError):
    """Raised when Gemini reports API quota or billing exhaustion."""


class TransientAPIError(QuizGenerationError):
    """Raised when temporary API/network failures persist after retries."""


class ConcurrencyLimitError(QuizGenerationError):
    """Raised when the controlled concurrency queue times out under heavy load."""


class DuplicateRequestError(QuizGenerationError):
    """Raised when the same student already has an AI generation request in flight."""


class APIUsageMonitor:
    """Thread-safe in-process telemetry for Gemini API usage & reliability monitoring."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: Dict[str, int] = {
            "total_requests": 0,
            "succeeded": 0,
            "cache_hits": 0,
            "persistent_cache_hits": 0,
            "partial_cache_reused": 0,
            "estimated_api_calls_saved": 0,
            "estimated_tokens_saved": 0,
            "rate_limited": 0,
            "concurrency_timeouts": 0,
            "duplicate_inflight": 0,
            "quota_errors": 0,
            "transient_errors": 0,
            "auth_errors": 0,
            "other_errors": 0,
            "active_in_flight": 0,
            "peak_in_flight": 0,
        }

    def inc(self, key: str, amount: int = 1) -> None:
        with self._lock:
            self._counters[key] = self._counters.get(key, 0) + amount

    def enter_inflight(self) -> None:
        with self._lock:
            self._counters["active_in_flight"] += 1
            if self._counters["active_in_flight"] > self._counters["peak_in_flight"]:
                self._counters["peak_in_flight"] = self._counters["active_in_flight"]

    def exit_inflight(self) -> None:
        with self._lock:
            self._counters["active_in_flight"] = max(0, self._counters["active_in_flight"] - 1)

    def snapshot(self) -> Dict[str, int]:
        with self._lock:
            return dict(self._counters)

    def reset(self) -> None:
        with self._lock:
            for k in self._counters:
                self._counters[k] = 0


class ConcurrencyCoordinator:
    """Controls simultaneous Gemini API calls and prevents duplicate per-user requests."""

    def __init__(self, monitor: APIUsageMonitor) -> None:
        self._lock = threading.Lock()
        self._monitor = monitor
        self._max_slots: int = get_rate_limit_config()["max_concurrent_requests"]
        self._semaphore = threading.BoundedSemaphore(self._max_slots)
        self._inflight_users: set[str] = set()
        self._waiting_count: int = 0

    def _sync_capacity(self) -> None:
        desired = get_rate_limit_config()["max_concurrent_requests"]
        with self._lock:
            if desired != self._max_slots and not self._inflight_users and self._waiting_count == 0:
                self._max_slots = desired
                self._semaphore = threading.BoundedSemaphore(desired)

    @contextmanager
    def acquire(
        self,
        user_id: Optional[int | str] = None,
        queue_timeout_seconds: Optional[float] = None,
    ) -> Iterator[float]:
        """Acquire per-user in-flight guard and a bounded global API slot.

        Yields the number of seconds spent waiting in the queue.
        """
        self._sync_capacity()
        user_key = f"u:{user_id}" if user_id is not None else "u:anon"
        timeout = (
            float(queue_timeout_seconds)
            if queue_timeout_seconds is not None
            else float(get_rate_limit_config()["queue_timeout_seconds"])
        )

        # Prevent the same user from firing overlapping duplicate AI requests
        with self._lock:
            if user_id is not None and user_key in self._inflight_users:
                self._monitor.inc("duplicate_inflight")
                raise DuplicateRequestError(
                    "You already have an AI quiz generation running. "
                    "Please wait for it to finish before submitting another request."
                )
            if user_id is not None:
                self._inflight_users.add(user_key)
            self._waiting_count += 1
            sem = self._semaphore

        acquired = False
        wait_start = time.monotonic()
        try:
            acquired = sem.acquire(timeout=max(0.1, timeout))
            waited = time.monotonic() - wait_start
            if not acquired:
                self._monitor.inc("concurrency_timeouts")
                raise ConcurrencyLimitError(
                    "Several students are generating AI quizzes at the same time and the request queue timed out. "
                    "Your session is safe — please retry in a few seconds or use Sample Preview Mode."
                )
            with self._lock:
                self._waiting_count = max(0, self._waiting_count - 1)
            self._monitor.enter_inflight()
            try:
                yield waited
            finally:
                self._monitor.exit_inflight()
        finally:
            with self._lock:
                if not acquired:
                    self._waiting_count = max(0, self._waiting_count - 1)
                if user_id is not None:
                    self._inflight_users.discard(user_key)
            if acquired:
                sem.release()

    def status(self) -> Dict[str, int]:
        with self._lock:
            return {
                "max_concurrent": self._max_slots,
                "active_users": len(self._inflight_users),
                "waiting_requests": self._waiting_count,
            }

    def reset(self) -> None:
        with self._lock:
            self._max_slots = get_rate_limit_config()["max_concurrent_requests"]
            self._semaphore = threading.BoundedSemaphore(self._max_slots)
            self._inflight_users.clear()
            self._waiting_count = 0


class GeminiRateLimiter:
    """Thread-safe sliding-window rate limiter protecting shared Gemini API quota."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._user_minute: Dict[str, Deque[float]] = {}
        self._user_day: Dict[str, Deque[float]] = {}
        self._global_minute: Deque[float] = deque()

    def _prune(self, dq: Deque[float], cutoff: float) -> None:
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def _get_deques(self, user_key: str) -> Tuple[Deque[float], Deque[float]]:
        u_min = self._user_minute.setdefault(user_key, deque())
        u_day = self._user_day.setdefault(user_key, deque())
        return u_min, u_day

    def check_and_consume(
        self,
        user_id: Optional[int | str] = None,
        now: Optional[float] = None,
    ) -> Tuple[bool, int, str]:
        """Atomically check rate limits and consume a slot if allowed.

        Returns ``(allowed, retry_after_seconds, reason)``.
        """
        cfg = get_rate_limit_config()
        ts = time.monotonic() if now is None else float(now)
        user_key = f"u:{user_id}" if user_id is not None else "u:anon"

        with self._lock:
            u_min, u_day = self._get_deques(user_key)
            self._prune(u_min, ts - 60.0)
            self._prune(u_day, ts - 86_400.0)
            self._prune(self._global_minute, ts - 60.0)

            cooldown = cfg["user_cooldown_seconds"]
            if cooldown > 0 and u_min:
                elapsed = ts - u_min[-1]
                if elapsed < cooldown:
                    wait = max(1, int(cooldown - elapsed + 0.999))
                    return (
                        False,
                        wait,
                        f"Please wait {wait} second(s) before generating another AI quiz.",
                    )

            if len(u_min) >= cfg["user_rpm"]:
                wait = max(1, int(60.0 - (ts - u_min[0]) + 0.999))
                return (
                    False,
                    wait,
                    f"Rate limit reached ({cfg['user_rpm']} AI quiz request(s) per minute per student). "
                    f"Please try again in {wait} second(s).",
                )

            if len(self._global_minute) >= cfg["global_rpm"]:
                wait = max(1, int(60.0 - (ts - self._global_minute[0]) + 0.999))
                return (
                    False,
                    wait,
                    f"The shared Gemini API is busy right now ({cfg['global_rpm']} requests/min limit). "
                    f"Please try again in {wait} second(s).",
                )

            if len(u_day) >= cfg["user_daily_limit"]:
                wait = max(60, int(86_400.0 - (ts - u_day[0]) + 0.999))
                return (
                    False,
                    wait,
                    f"Daily AI generation limit reached ({cfg['user_daily_limit']} quizzes/24h for your account). "
                    "You can retake saved quizzes or use Sample Preview Mode until your limit resets.",
                )

            u_min.append(ts)
            u_day.append(ts)
            self._global_minute.append(ts)
            return True, 0, ""

    def get_usage(
        self,
        user_id: Optional[int | str] = None,
        now: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Return current rate-limit usage snapshot for display in the UI."""
        cfg = get_rate_limit_config()
        ts = time.monotonic() if now is None else float(now)
        user_key = f"u:{user_id}" if user_id is not None else "u:anon"

        with self._lock:
            u_min, u_day = self._get_deques(user_key)
            self._prune(u_min, ts - 60.0)
            self._prune(u_day, ts - 86_400.0)
            self._prune(self._global_minute, ts - 60.0)
            return {
                "user_minute_used": len(u_min),
                "user_minute_limit": cfg["user_rpm"],
                "user_day_used": len(u_day),
                "user_day_limit": cfg["user_daily_limit"],
                "global_minute_used": len(self._global_minute),
                "global_minute_limit": cfg["global_rpm"],
                "cooldown_seconds": cfg["user_cooldown_seconds"],
                "cache_ttl_seconds": cfg["cache_ttl_seconds"],
            }

    def reset(self) -> None:
        """Clear all counters (used in tests)."""
        with self._lock:
            self._user_minute.clear()
            self._user_day.clear()
            self._global_minute.clear()


class QuizResponseCache:
    """Thread-safe TTL + LRU cache to avoid redundant Gemini API calls."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: "OrderedDict[str, Tuple[float, Dict[str, Any]]]" = OrderedDict()

    @staticmethod
    def build_key(
        document_text: str,
        difficulty: str,
        num_questions: int,
        topic_focus: str,
        model_name: str,
    ) -> str:
        norm_text = " ".join((document_text or "").split())
        norm_topic = " ".join((topic_focus or "").lower().split())
        payload = f"{model_name}|{difficulty.lower()}|{int(num_questions)}|{norm_topic}|{norm_text}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def get(self, key: str, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
        cfg = get_rate_limit_config()
        if cfg["cache_ttl_seconds"] <= 0:
            return None
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            item = self._entries.get(key)
            if item is None:
                return None
            expires_at, data = item
            if ts >= expires_at:
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            # Deep-copy question list/options so shuffling never mutates cache
            cloned = dict(data)
            cloned["questions"] = [
                {**q, "options": list(q["options"])} for q in data["questions"]
            ]
            cloned["trace"] = list(data.get("trace", []))
            return cloned

    def set(self, key: str, value: Dict[str, Any], now: Optional[float] = None) -> None:
        cfg = get_rate_limit_config()
        ttl = cfg["cache_ttl_seconds"]
        max_entries = cfg["cache_max_entries"]
        if ttl <= 0:
            return
        ts = time.monotonic() if now is None else float(now)
        snapshot = {
            **value,
            "questions": [{**q, "options": list(q["options"])} for q in value["questions"]],
            "trace": list(value.get("trace", [])),
        }
        with self._lock:
            self._entries[key] = (ts + ttl, snapshot)
            self._entries.move_to_end(key)
            while len(self._entries) > max_entries:
                self._entries.popitem(last=False)

    def size(self) -> int:
        with self._lock:
            return len(self._entries)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


# Shared process-wide instances
rate_limiter = GeminiRateLimiter()
quiz_cache = QuizResponseCache()
api_monitor = APIUsageMonitor()
concurrency_coordinator = ConcurrencyCoordinator(api_monitor)


def get_api_status_snapshot(user_id: Optional[int | str] = None) -> Dict[str, Any]:
    """Return combined usage, concurrency, cache, and telemetry snapshot."""
    return {
        "usage": rate_limiter.get_usage(user_id),
        "concurrency": concurrency_coordinator.status(),
        "telemetry": api_monitor.snapshot(),
        "cache_entries": quiz_cache.size(),
    }


def validate_generation_request(
    document_text: str,
    difficulty: str,
    num_questions: int,
    topic_focus: str = "",
) -> Tuple[str, str, int, str]:
    """Validate and normalize inputs before calling rate limiter or Gemini API."""
    text = (document_text or "").strip()
    if len(text) < MIN_DOCUMENT_CHARS:
        raise QuizGenerationError(
            f"Document text is too short ({len(text)} chars). "
            f"Please upload at least {MIN_DOCUMENT_CHARS} characters of study material."
        )

    diff = (difficulty or "").strip().lower()
    if diff not in DIFFICULTY_LEVELS:
        raise QuizGenerationError(
            f"Unsupported difficulty '{difficulty}'. Choose easy, medium, or hard."
        )

    try:
        count = int(num_questions)
    except (TypeError, ValueError) as exc:
        raise QuizGenerationError("Question count must be a whole number.") from exc
    if count < MIN_QUESTIONS or count > MAX_QUESTIONS:
        raise QuizGenerationError(
            f"Question count must be between {MIN_QUESTIONS} and {MAX_QUESTIONS}."
        )

    topic = " ".join((topic_focus or "").strip().split())
    if len(topic) > 120:
        raise QuizGenerationError("Topic focus must be 120 characters or fewer.")

    return text, diff, count, topic


def classify_gemini_error(exc: Exception) -> Tuple[str, str]:
    """Classify an API exception into ``(kind, user_friendly_message)``.

    Kinds: ``'auth'``, ``'quota_exhausted'``, ``'model_not_found'``, ``'transient'``, ``'other'``.
    """
    msg = str(exc or "")
    low = msg.lower()

    if any(tok in low for tok in ("api_key_invalid", "invalid api key", "api key not valid", "401", "unauthenticated", "permission_denied", "403")):
        return (
            "auth",
            "Gemini API authentication failed. Please check `GEMINI_API_KEY` in `.env` or `.streamlit/secrets.toml`.",
        )

    if any(tok in low for tok in ("not_found", "404", "no longer available", "model not found")):
        return (
            "model_not_found",
            "The configured Gemini model was not found or is unavailable for your API key. "
            "Check `GEMINI_MODEL` in `.env` (for example, `gemini-3.5-flash-lite`).",
        )

    # Distinguish hard/daily quota exhaustion from brief per-minute throttling
    is_quota = any(tok in low for tok in ("resource_exhausted", "quota", "billing", "exceeded your current quota", "limit: 0"))
    is_daily_or_hard = is_quota and any(
        tok in low for tok in ("per day", "per_day", "daily", "billing", "limit: 0", "exceeded your current quota")
    )
    if is_daily_or_hard:
        return (
            "quota_exhausted",
            "Your Gemini API quota appears to be exhausted. Please check your Google AI Studio usage/billing limits, "
            "wait for the quota reset, or use Sample Preview Mode in the meantime.",
        )

    if is_quota or any(
        tok in low
        for tok in (
            "429",
            "rate limit",
            "too many requests",
            "500",
            "502",
            "503",
            "504",
            "unavailable",
            "overloaded",
            "deadline exceeded",
            "timed out",
            "timeout",
            "connection reset",
            "connection error",
            "temporarily",
        )
    ):
        return (
            "transient",
            "Gemini API is temporarily rate-limited or unavailable. Please wait a moment and try again.",
        )

    return "other", f"Gemini generation failed: {msg}"


def invoke_with_backoff(
    fn: Callable[[], T],
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 8.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> T:
    """Invoke a callable with exponential backoff + jitter for transient API failures.

    Never retries authentication failures, missing models, or exhausted daily quotas.
    """
    last_exc: Optional[Exception] = None
    attempts = max(1, int(max_attempts))

    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:
            kind, friendly = classify_gemini_error(exc)
            last_exc = exc

            if kind == "quota_exhausted":
                msg = str(exc) if "openrouter" in str(exc).lower() else friendly
                raise QuotaExceededError(msg) from exc
            if kind == "auth":
                msg = str(exc) if "openrouter" in str(exc).lower() else friendly
                raise QuizGenerationError(msg) from exc
            if kind == "model_not_found":
                msg = str(exc) if "openrouter" in str(exc).lower() else friendly
                raise QuizGenerationError(msg) from exc

            if kind == "transient" and attempt < attempts - 1:
                delay = min(max_delay, base_delay * (2 ** attempt)) + random.uniform(0.05, 0.35)
                sleep_fn(delay)
                continue

            if kind == "transient":
                base_msg = str(exc) if "openrouter" in str(exc).lower() else friendly
                raise TransientAPIError(
                    f"{base_msg} (retried {attempts} attempt(s)). "
                    "You can also use Sample Preview Mode while the API recovers."
                ) from exc

            raise
    if last_exc:
        raise last_exc
    raise TransientAPIError("Gemini API call failed after retries.")

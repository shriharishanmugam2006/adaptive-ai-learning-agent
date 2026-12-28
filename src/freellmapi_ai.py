"""FreeLLMAPI OpenAI-compatible local/desktop AI adapter with JSON validation, retries, and caching."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

import httpx
from dotenv import load_dotenv
from langchain_core.messages import AIMessage, BaseMessage
from langchain_openai import ChatOpenAI

from src.api_manager import (
    QuotaExceededError,
    QuizGenerationError,
    RateLimitExceededError,
    TransientAPIError,
    api_monitor,
    concurrency_coordinator,
    quiz_cache,
    rate_limiter,
    validate_generation_request,
)
from src.config import (
    ENV_PATH,
    SOURCE_FREELLMAPI,
    get_freellmapi_api_key,
    get_freellmapi_base_url,
    get_freellmapi_model,
    get_freellmapi_timeout_seconds,
    get_rate_limit_config,
    is_freellmapi_autostart_enabled,
)
from src.document_processor import compute_content_hash

load_dotenv(dotenv_path=ENV_PATH, override=False)


def create_freellmapi_llm() -> ChatOpenAI:
    """Create a LangChain ChatOpenAI client configured for FreeLLMAPI."""
    api_key = get_freellmapi_api_key()
    base_url = get_freellmapi_base_url()
    model = get_freellmapi_model()

    if not api_key or not base_url:
        raise ValueError(
            "FreeLLMAPI API key or base URL is missing."
        )

    return ChatOpenAI(
        model=model,
        base_url=base_url,
        api_key=api_key,
        timeout=get_freellmapi_timeout_seconds(),
        max_retries=1,
    )


def _to_openai_messages(messages: List[Any]) -> List[Dict[str, str]]:
    converted: List[Dict[str, str]] = []
    for msg in messages:
        if isinstance(msg, BaseMessage):
            role = {
                "system": "system",
                "human": "user",
                "user": "user",
                "ai": "assistant",
                "assistant": "assistant",
            }.get(msg.type, "user")
            content = msg.content if isinstance(msg.content, str) else str(msg.content)
        elif isinstance(msg, dict):
            role = str(msg.get("role", "user"))
            content = str(msg.get("content", ""))
        else:
            role = "user"
            content = str(msg)
        converted.append({"role": role, "content": content})
    return converted


def _clean_json_text(raw: str) -> str:
    """Strip reasoning blocks (<think>...</think>) and markdown code fences before JSON parse."""
    text = (raw or "").strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE).strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    start_obj = text.find("{")
    end_obj = text.rfind("}")
    if start_obj != -1 and end_obj > start_obj:
        return text[start_obj : end_obj + 1]
    return text


def _format_freellmapi_http_error(status_code: int, body_text: str, model: str) -> Exception:
    """Map FreeLLMAPI HTTP status codes to clear, safe, typed errors (never leaks API key)."""
    low = (body_text or "").lower()
    if status_code in (401, 403):
        return QuizGenerationError(
            "FreeLLMAPI authentication failed. Please verify `FREELLMAPI_API_KEY` in your `.env` file."
        )
    if status_code == 404:
        return QuizGenerationError(
            f"FreeLLMAPI model `{model}` or endpoint was not found. Check `FREELLMAPI_BASE_URL` and `FREELLMAPI_MODEL` in `.env`."
        )
    if status_code == 429:
        if "daily" in low or "per day" in low or "insufficient" in low or "credits" in low:
            return QuotaExceededError(
                f"FreeLLMAPI quota exhausted for `{model}`. "
                "Please wait for quota reset or try another AI provider."
            )
        return TransientAPIError(
            f"429 Rate limit: FreeLLMAPI `{model}` is temporarily rate-limited. "
            "Please wait a moment and retry."
        )
    if status_code >= 500:
        return TransientAPIError(
            f"FreeLLMAPI returned temporary server error HTTP {status_code}. Please retry shortly."
        )
    try:
        parsed = json.loads(body_text)
        msg = str(parsed.get("error", {}).get("message", "")) or body_text[:200]
    except Exception:
        msg = body_text[:200]
    return QuizGenerationError(f"FreeLLMAPI error (HTTP {status_code}): {msg}")


def ensure_freellmapi_running(wait_seconds: float = 15.0) -> bool:
    """Best-effort helper to launch FreeLLMAPI Desktop if not already listening on its local port.

    Safe no-op on non-Windows platforms, remote base URLs, or if already running.
    Never exposes or reads API keys.
    """
    import os
    import socket
    import subprocess
    import sys
    import time
    from pathlib import Path
    from urllib.parse import urlparse

    base_url = get_freellmapi_base_url()
    parsed = urlparse(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    def _is_open() -> bool:
        try:
            with socket.create_connection((host, port), timeout=0.6):
                return True
        except OSError:
            return False

    if _is_open():
        return True
    if sys.platform != "win32" or host not in ("127.0.0.1", "localhost"):
        return False

    local_app = os.environ.get("LOCALAPPDATA", "")
    exe_path = Path(local_app) / "Programs" / "freellmapi-desktop" / "FreeLLMAPI.exe"
    if not exe_path.exists():
        return False

    try:
        subprocess.Popen(
            [str(exe_path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
    except Exception:
        return False

    deadline = time.monotonic() + max(1.0, float(wait_seconds))
    while time.monotonic() < deadline:
        if _is_open():
            return True
        time.sleep(0.5)
    return False


import logging as _logging
import threading as _threading
import time as _time

_monitor_logger = _logging.getLogger(__name__)

_AUTOSTART_LOCK = _threading.Lock()
_AUTOSTART_STATE: Dict[str, Any] = {
    "attempted": False,
    "status": "idle",  # idle | disabled | not_configured | running | starting | ready | failed
    "message": "",
}


def get_freellmapi_autostart_state() -> Dict[str, Any]:
    """Return a copy of the non-blocking FreeLLMAPI auto-start status (no secrets)."""
    with _AUTOSTART_LOCK:
        return dict(_AUTOSTART_STATE)


def start_freellmapi_in_background(wait_seconds: float = 20.0) -> Dict[str, Any]:
    """Start FreeLLMAPI Desktop at most once per process without blocking the Streamlit UI."""
    with _AUTOSTART_LOCK:
        if _AUTOSTART_STATE["attempted"]:
            return dict(_AUTOSTART_STATE)
        _AUTOSTART_STATE["attempted"] = True

        if not is_freellmapi_autostart_enabled():
            _AUTOSTART_STATE["status"] = "disabled"
            _AUTOSTART_STATE["message"] = "FreeLLMAPI auto-start is disabled (FREELLMAPI_AUTOSTART=false)."
            return dict(_AUTOSTART_STATE)

        if not get_freellmapi_api_key() or not get_freellmapi_base_url():
            _AUTOSTART_STATE["status"] = "not_configured"
            _AUTOSTART_STATE["message"] = "FreeLLMAPI is not configured in .env."
            return dict(_AUTOSTART_STATE)

        _AUTOSTART_STATE["status"] = "starting"
        _AUTOSTART_STATE["message"] = "Checking FreeLLMAPI service in background..."

    def _worker() -> None:
        try:
            ok = ensure_freellmapi_running(wait_seconds=wait_seconds)
            with _AUTOSTART_LOCK:
                if ok:
                    _AUTOSTART_STATE["status"] = "ready"
                    _AUTOSTART_STATE["message"] = "FreeLLMAPI is running and ready."
                else:
                    _AUTOSTART_STATE["status"] = "failed"
                    _AUTOSTART_STATE["message"] = (
                        "FreeLLMAPI Desktop did not start automatically. "
                        "Run Start_FreeLLMAPI.bat if you want to use FreeLLMAPI."
                    )
        except Exception as exc:
            with _AUTOSTART_LOCK:
                _AUTOSTART_STATE["status"] = "failed"
                _AUTOSTART_STATE["message"] = f"FreeLLMAPI auto-start failed: {type(exc).__name__}."

    t = _threading.Thread(target=_worker, name="freellmapi-autostart", daemon=True)
    t.start()
    return get_freellmapi_autostart_state()


def get_freellmapi_status(timeout: float = 1.5) -> Dict[str, Any]:
    """Probe the configured FreeLLMAPI endpoint without raising or leaking secrets."""
    api_key = get_freellmapi_api_key()
    base_url = get_freellmapi_base_url()
    configured_model = get_freellmapi_model()

    if not api_key or not base_url:
        return {
            "available": False,
            "configured": False,
            "base_url": base_url,
            "model": configured_model,
            "models": [],
            "reason": "FREELLMAPI_API_KEY or FREELLMAPI_BASE_URL is not configured in .env.",
        }

    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(f"{base_url}/models", headers=headers)
        if resp.status_code in (401, 403):
            return {
                "available": False,
                "configured": True,
                "base_url": base_url,
                "model": configured_model,
                "models": [],
                "reason": "FreeLLMAPI rejected the configured API key (HTTP "
                + str(resp.status_code)
                + ").",
            }
        if resp.status_code >= 400:
            return {
                "available": False,
                "configured": True,
                "base_url": base_url,
                "model": configured_model,
                "models": [],
                "reason": f"FreeLLMAPI returned HTTP {resp.status_code} at {base_url}.",
            }
        data = resp.json()
        models = [
            str(m.get("id", "")).strip()
            for m in (data.get("data") or [])
            if isinstance(m, dict) and m.get("id")
        ]
        return {
            "available": True,
            "configured": True,
            "base_url": base_url,
            "model": configured_model,
            "models": models,
            "reason": "",
        }
    except Exception:
        return {
            "available": False,
            "configured": True,
            "base_url": base_url,
            "model": configured_model,
            "models": [],
            "reason": (
                f"FreeLLMAPI Desktop is not reachable at {base_url}. "
                "Start FreeLLMAPI Desktop and try again."
            ),
        }


class FreeLLMAPIChatAdapter:
    """LangChain-compatible FreeLLMAPI HTTP client supporting structured Pydantic JSON and streaming."""

    def __init__(
        self,
        model: str,
        api_key: str,
        base_url: str = "http://127.0.0.1:31415/v1",
        timeout_seconds: int = 60,
        schema: Any = None,
    ) -> None:
        self.model = model
        self._api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._schema = schema

    def with_structured_output(self, schema: Any) -> "FreeLLMAPIChatAdapter":
        return FreeLLMAPIChatAdapter(
            model=self.model,
            api_key=self._api_key,
            base_url=self.base_url,
            timeout_seconds=self.timeout_seconds,
            schema=schema,
        )

    def _post_completions(self, payload: Dict[str, Any]) -> str:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise TransientAPIError(
                f"FreeLLMAPI request timed out after {self.timeout_seconds}s. Please try again."
            ) from exc
        except httpx.HTTPError as exc:
            raise TransientAPIError(
                f"Network error contacting FreeLLMAPI: {type(exc).__name__}"
            ) from exc

        if resp.status_code != 200:
            raise _format_freellmapi_http_error(resp.status_code, resp.text, self.model)

        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise QuizGenerationError("FreeLLMAPI returned an empty choices list.")
        content = choices[0].get("message", {}).get("content", "")
        if isinstance(content, list):
            content = "\n".join(
                str(part.get("text", "")) if isinstance(part, dict) else str(part)
                for part in content
            )
        cleaned = str(content or "").strip()
        if not cleaned:
            raise QuizGenerationError("FreeLLMAPI returned an empty message.")
        return cleaned

    def invoke(self, messages: List[Any]) -> Any:
        oai_msgs = _to_openai_messages(messages)

        if self._schema is not None:
            schema_json = json.dumps(self._schema.model_json_schema(), ensure_ascii=False)
            schema_instruction = (
                "Return ONLY valid JSON matching this exact JSON Schema "
                "(no markdown fences, no commentary):\n" + schema_json
            )
            augmented = list(oai_msgs)
            if augmented and augmented[0]["role"] == "system":
                augmented[0] = {
                    "role": "system",
                    "content": augmented[0]["content"] + "\n\n" + schema_instruction,
                }
            else:
                augmented.insert(0, {"role": "system", "content": schema_instruction})

            payload: Dict[str, Any] = {
                "model": self.model,
                "messages": augmented,
                "temperature": 0.3,
                "response_format": {"type": "json_object"},
            }
            try:
                raw_text = self._post_completions(payload)
            except QuizGenerationError as exc:
                if (
                    "response_format" in str(exc).lower()
                    or "json" in str(exc).lower()
                    or "http 400" in str(exc).lower()
                ):
                    payload.pop("response_format", None)
                    raw_text = self._post_completions(payload)
                else:
                    raise

            json_str = _clean_json_text(raw_text)
            parsed = json.loads(json_str)
            return self._schema.model_validate(parsed)

        raw_text = self._post_completions(
            {"model": self.model, "messages": oai_msgs, "temperature": 0.35}
        )
        clean_reply = re.sub(
            r"<think>.*?</think>", "", raw_text, flags=re.DOTALL | re.IGNORECASE
        ).strip()
        return AIMessage(content=clean_reply or raw_text)

    def stream(self, messages: List[Any]):
        """Yield text chunks from FreeLLMAPI SSE streaming."""
        oai_msgs = _to_openai_messages(messages)
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": oai_msgs,
            "temperature": 0.35,
            "stream": True,
        }
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                with client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                ) as resp:
                    if resp.status_code != 200:
                        body = resp.read().decode("utf-8", errors="ignore")
                        raise _format_freellmapi_http_error(resp.status_code, body, self.model)
                    in_think = False
                    for line in resp.iter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        chunk_str = line[5:].strip()
                        if chunk_str == "[DONE]":
                            break
                        try:
                            event = json.loads(chunk_str)
                        except json.JSONDecodeError:
                            continue
                        delta = (event.get("choices") or [{}])[0].get("delta", {})
                        token = delta.get("content") or ""
                        if not token:
                            continue
                        out_parts: List[str] = []
                        buf = token
                        while buf:
                            if in_think:
                                end_idx = buf.find("</think>")
                                if end_idx == -1:
                                    buf = ""
                                else:
                                    in_think = False
                                    buf = buf[end_idx + len("</think>") :]
                            else:
                                start_idx = buf.find("<think>")
                                if start_idx == -1:
                                    out_parts.append(buf)
                                    buf = ""
                                else:
                                    if start_idx > 0:
                                        out_parts.append(buf[:start_idx])
                                    in_think = True
                                    buf = buf[start_idx + len("<think>") :]
                        clean_tok = "".join(out_parts)
                        if clean_tok:
                            yield clean_tok
        except httpx.TimeoutException as exc:
            raise TransientAPIError(
                f"FreeLLMAPI stream timed out after {self.timeout_seconds}s. Please try again."
            ) from exc
        except httpx.HTTPError as exc:
            raise TransientAPIError(
                f"Network error contacting FreeLLMAPI: {type(exc).__name__}"
            ) from exc


def generate_quiz_with_freellmapi(
    document_text: str,
    difficulty: str = "medium",
    num_questions: int = 5,
    topic_focus: str = "",
    max_retries: int = 2,
    model_name: Optional[str] = None,
    user_id: Optional[int | str] = None,
    bypass_cache: bool = False,
    db: Any = None,
    _skip_rate_limit: bool = False,
) -> Dict[str, Any]:
    """Generate validated MCQs using FreeLLMAPI + existing LangGraph pipeline & caching.

    Never returns fake questions when FreeLLMAPI fails or is unavailable.
    """
    from src.ai_generator import _shuffle_questions, build_quiz_graph

    clean_text, diff, count, clean_topic = validate_generation_request(
        document_text=document_text,
        difficulty=difficulty,
        num_questions=num_questions,
        topic_focus=topic_focus,
    )

    active_model = (model_name or "").strip() or get_freellmapi_model()
    rl_cfg = get_rate_limit_config()
    topic_norm = clean_topic.lower()
    content_hash = compute_content_hash(clean_text)
    est_tokens_per_call = max(
        250, min(len(clean_text), rl_cfg["max_context_chars"]) // 4 + count * 110
    )

    api_monitor.inc("total_requests")

    # Layer 1: In-memory TTL+LRU exact cache
    cache_key = quiz_cache.build_key(
        document_text=clean_text,
        difficulty=diff,
        num_questions=count,
        topic_focus=clean_topic,
        model_name=f"freellmapi:{active_model}",
    )
    if not bypass_cache:
        cached = quiz_cache.get(cache_key)
        if cached is not None:
            api_monitor.inc("cache_hits")
            api_monitor.inc("estimated_api_calls_saved")
            api_monitor.inc("estimated_tokens_saved", est_tokens_per_call)
            return {
                "questions": _shuffle_questions(cached["questions"]),
                "model_name": cached["model_name"],
                "source": SOURCE_FREELLMAPI,
                "trace": [
                    f"memory_cache_hit: saved 1 FreeLLMAPI call (~{est_tokens_per_call:,} tokens)"
                ]
                + list(cached.get("trace", [])),
                "attempts": 0,
                "cached": True,
                "partial_reused": count,
                "queue_wait_seconds": 0.0,
            }

    # Layer 2: Persistent cross-student SQLite question pool
    pooled_questions: List[Dict[str, Any]] = []
    if not bypass_cache and db is not None and rl_cfg["persistent_cache_enabled"]:
        pooled_questions = db.get_cached_questions(
            content_hash=content_hash,
            difficulty=diff,
            topic_focus_norm=topic_norm,
            limit=count,
            source=SOURCE_FREELLMAPI,
        )
        if len(pooled_questions) >= count:
            api_monitor.inc("persistent_cache_hits")
            api_monitor.inc("estimated_api_calls_saved")
            api_monitor.inc("estimated_tokens_saved", est_tokens_per_call)
            pool_model = pooled_questions[0].get("model_name") or active_model
            result_payload = {
                "questions": _shuffle_questions(pooled_questions[:count]),
                "model_name": pool_model,
                "source": SOURCE_FREELLMAPI,
                "trace": [
                    f"persistent_pool_hit: reused {count}/{count} validated MCQs from SQLite pool "
                    f"(0 FreeLLMAPI calls, saved ~{est_tokens_per_call:,} tokens)"
                ],
                "attempts": 0,
                "cached": True,
                "partial_reused": count,
                "queue_wait_seconds": 0.0,
            }
            quiz_cache.set(cache_key, result_payload)
            return result_payload

    api_key = get_freellmapi_api_key()
    base_url = get_freellmapi_base_url()
    if not api_key or not base_url:
        raise QuizGenerationError(
            "FREELLMAPI_API_KEY or FREELLMAPI_BASE_URL is not configured. Add them to your `.env` file "
            "or select another AI provider / Sample Preview Mode."
        )

    with concurrency_coordinator.acquire(
        user_id=user_id, queue_timeout_seconds=rl_cfg["queue_timeout_seconds"]
    ) as waited_seconds:
        if not _skip_rate_limit:
            allowed, retry_after, reason = rate_limiter.check_and_consume(user_id=user_id)
            if not allowed:
                api_monitor.inc("rate_limited")
                raise RateLimitExceededError(reason, retry_after_seconds=retry_after)

        adapter = FreeLLMAPIChatAdapter(
            model=active_model,
            api_key=api_key,
            base_url=base_url,
            timeout_seconds=get_freellmapi_timeout_seconds(),
        )
        seeded_valid = [
            {
                "question": q["question"],
                "options": list(q["options"]),
                "correct_index": int(q["correct_index"]),
                "explanation": q["explanation"],
                "topic": q["topic"],
                "difficulty": q["difficulty"],
            }
            for q in pooled_questions
        ]
        compiled = build_quiz_graph(adapter)
        final_state = compiled.invoke(
            {
                "source_text": clean_text,
                "difficulty": diff,
                "num_questions": count,
                "topic_focus": clean_topic,
                "valid_questions": seeded_valid,
                "max_retries": int(max_retries),
            }
        )

    if final_state.get("error_message"):
        err_type = final_state.get("error_type", "other")
        if err_type == "quota_exhausted":
            api_monitor.inc("quota_errors")
            raise QuotaExceededError(final_state["error_message"])
        if err_type == "transient":
            api_monitor.inc("transient_errors")
            raise TransientAPIError(final_state["error_message"])
        if err_type == "auth":
            api_monitor.inc("auth_errors")
        else:
            api_monitor.inc("other_errors")
        raise QuizGenerationError(final_state["error_message"])

    questions = final_state.get("final_questions", [])
    if not questions:
        api_monitor.inc("other_errors")
        raise QuizGenerationError(
            f"FreeLLMAPI (`{active_model}`) did not return any valid multiple-choice questions. "
            "Please retry in a moment."
        )

    reused_count = len(seeded_valid)
    trace = list(final_state.get("trace", []))
    if reused_count > 0:
        api_monitor.inc("partial_cache_reused", reused_count)
        api_monitor.inc("estimated_tokens_saved", reused_count * 110)
        trace.insert(
            0,
            f"partial_pool_reuse: reused {reused_count} cached MCQ(s); requested only {count - reused_count} new MCQ(s)",
        )
    if waited_seconds >= 0.05:
        trace.insert(0, f"concurrency_queue: waited {waited_seconds:.2f}s for API slot")

    if db is not None and rl_cfg["persistent_cache_enabled"]:
        db.store_cached_questions(
            content_hash=content_hash,
            difficulty=diff,
            topic_focus_norm=topic_norm,
            source=SOURCE_FREELLMAPI,
            model_name=active_model,
            questions=questions,
        )

    api_monitor.inc("succeeded")
    payload = {
        "questions": questions,
        "model_name": active_model,
        "source": SOURCE_FREELLMAPI,
        "trace": trace,
        "attempts": int(final_state.get("attempt", 1)),
        "cached": False,
        "partial_reused": reused_count,
        "queue_wait_seconds": round(waited_seconds, 2),
    }
    quiz_cache.set(cache_key, payload)
    return payload


# ---------------------------------------------------------------------------
# Background health monitor: probes, reconnects and reports FreeLLMAPI health
# ---------------------------------------------------------------------------
_MONITOR_INTERVAL = 30.0  # seconds between checks while healthy
_MONITOR_FIRST_RETRY = 5.0
_MONITOR_MAX_RETRY = 120.0
_STALE_AFTER = 180.0  # an old "down" result is ignored after this
_MONITOR_LOCK = _threading.Lock()
_MONITOR_STOP = _threading.Event()
_MONITOR_THREAD: Any = None
_HEALTH: Dict[str, Any] = {"status": "unknown", "failures": 0, "checked_at": 0.0}


def check_freellmapi_once() -> float:
    """Probe once, try to reconnect if needed, and return seconds until the next check."""
    if not get_freellmapi_api_key() or not get_freellmapi_base_url():
        with _MONITOR_LOCK:
            _HEALTH.update(status="not_configured", failures=0, checked_at=_time.monotonic())
        return _MONITOR_MAX_RETRY

    available = bool(get_freellmapi_status(timeout=3.0)["available"])
    if not available and is_freellmapi_autostart_enabled():
        # Only launches the desktop app on a local Windows machine; otherwise a no-op.
        if ensure_freellmapi_running(wait_seconds=10.0):
            available = bool(get_freellmapi_status(timeout=3.0)["available"])

    with _MONITOR_LOCK:
        previous = _HEALTH["status"]
        failures = 0 if available else _HEALTH["failures"] + 1
        status = "up" if available else "down"
        _HEALTH.update(status=status, failures=failures, checked_at=_time.monotonic())
    if status != previous:
        _monitor_logger.info("FreeLLMAPI is now %s", status)
    if available:
        return _MONITOR_INTERVAL
    return min(_MONITOR_MAX_RETRY, _MONITOR_FIRST_RETRY * (2 ** min(failures - 1, 6)))


def _monitor_loop() -> None:
    while not _MONITOR_STOP.is_set():
        try:
            delay = check_freellmapi_once()
        except Exception as exc:  # the monitor must never die
            _monitor_logger.warning("FreeLLMAPI check failed: %s", type(exc).__name__)
            delay = _MONITOR_INTERVAL
        _MONITOR_STOP.wait(delay)


def start_freellmapi_monitor() -> None:
    """Start the monitor thread once. Returns immediately."""
    global _MONITOR_THREAD
    with _MONITOR_LOCK:
        if _MONITOR_THREAD is not None and _MONITOR_THREAD.is_alive():
            return
        _MONITOR_STOP.clear()
        _MONITOR_THREAD = _threading.Thread(target=_monitor_loop, name="freellmapi-monitor", daemon=True)
        _MONITOR_THREAD.start()


def stop_freellmapi_monitor() -> None:
    _MONITOR_STOP.set()


def get_freellmapi_health() -> str:
    """Return up | down | not_configured | unknown (no URLs or secrets)."""
    with _MONITOR_LOCK:
        return str(_HEALTH["status"])


def is_freellmapi_known_down() -> bool:
    with _MONITOR_LOCK:
        return _HEALTH["status"] == "down" and _time.monotonic() - _HEALTH["checked_at"] < _STALE_AFTER

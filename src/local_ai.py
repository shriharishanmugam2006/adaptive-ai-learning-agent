"""Free local AI integration via Ollama HTTP API (no paid keys, no heavy torch deps)."""

from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

import httpx
from langchain_core.messages import AIMessage, BaseMessage

from src.api_manager import (
    ConcurrencyLimitError,
    DuplicateRequestError,
    QuizGenerationError,
    quiz_cache,
)
from src.config import get_local_ai_config


class LocalAIUnavailableError(QuizGenerationError):
    """Raised when the local Ollama server or requested model is unavailable."""


class _LocalConcurrencyGuard:
    """Queues simultaneous local AI requests to protect laptop RAM/VRAM."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._max_slots: int = get_local_ai_config()["max_concurrent"]
        self._semaphore = threading.BoundedSemaphore(self._max_slots)
        self._inflight_users: set[str] = set()
        self._waiting: int = 0
        self._active: int = 0
        self._peak: int = 0

    def _sync(self) -> None:
        desired = get_local_ai_config()["max_concurrent"]
        with self._lock:
            if desired != self._max_slots and not self._inflight_users and self._waiting == 0:
                self._max_slots = desired
                self._semaphore = threading.BoundedSemaphore(desired)

    @contextmanager
    def acquire(self, user_id: Optional[int | str] = None, timeout: Optional[float] = None) -> Iterator[float]:
        self._sync()
        user_key = f"u:{user_id}" if user_id is not None else "u:anon"
        wait_limit = float(timeout) if timeout is not None else float(get_local_ai_config()["queue_timeout_seconds"])

        with self._lock:
            if user_id is not None and user_key in self._inflight_users:
                raise DuplicateRequestError(
                    "You already have a Local AI quiz generation running. Please wait for it to finish."
                )
            if user_id is not None:
                self._inflight_users.add(user_key)
            self._waiting += 1
            sem = self._semaphore

        acquired = False
        t0 = time.monotonic()
        try:
            acquired = sem.acquire(timeout=max(0.1, wait_limit))
            waited = time.monotonic() - t0
            if not acquired:
                raise ConcurrencyLimitError(
                    "The local AI model is busy serving other students right now. "
                    "Please retry in a moment or switch to Gemini AI / Sample Preview Mode."
                )
            with self._lock:
                self._waiting = max(0, self._waiting - 1)
                self._active += 1
                self._peak = max(self._peak, self._active)
            try:
                yield waited
            finally:
                with self._lock:
                    self._active = max(0, self._active - 1)
        finally:
            with self._lock:
                if not acquired:
                    self._waiting = max(0, self._waiting - 1)
                if user_id is not None:
                    self._inflight_users.discard(user_key)
            if acquired:
                sem.release()

    def status(self) -> Dict[str, int]:
        with self._lock:
            return {
                "max_concurrent": self._max_slots,
                "active_in_flight": self._active,
                "waiting_requests": self._waiting,
                "peak_in_flight": self._peak,
            }


local_concurrency = _LocalConcurrencyGuard()


def get_local_ai_status(timeout: float = 1.5) -> Dict[str, Any]:
    """Probe the configured Ollama endpoint without raising or blocking the UI."""
    cfg = get_local_ai_config()
    base_url = cfg["base_url"]
    configured_model = cfg["model"]

    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(f"{base_url}/api/tags")
        if resp.status_code != 200:
            return {
                "available": False,
                "base_url": base_url,
                "models": [],
                "selected_model": configured_model,
                "model_installed": False,
                "reason": f"Local AI server returned HTTP {resp.status_code} at {base_url}.",
            }
        data = resp.json()
        models = [
            str(m.get("name", "")).strip()
            for m in data.get("models", [])
            if m.get("name")
        ]
        # Match exact name or tagless base (e.g. qwen2.5:3b vs qwen2.5:3b-instruct)
        model_installed = any(
            m == configured_model or m.split(":", 1)[0] == configured_model.split(":", 1)[0]
            for m in models
        )
        if not models:
            return {
                "available": False,
                "base_url": base_url,
                "models": [],
                "selected_model": configured_model,
                "model_installed": False,
                "reason": f"Ollama is running, but no models are installed yet. Run: ollama pull {configured_model}",
            }
        selected = configured_model if configured_model in models else (
            next(
                (m for m in models if m.split(":", 1)[0] == configured_model.split(":", 1)[0]),
                models[0],
            )
        )
        return {
            "available": True,
            "base_url": base_url,
            "models": models,
            "selected_model": selected,
            "model_installed": model_installed,
            "reason": "",
        }
    except Exception:
        return {
            "available": False,
            "base_url": base_url,
            "models": [],
            "selected_model": configured_model,
            "model_installed": False,
            "reason": (
                f"Ollama is not running at {base_url}. "
                f"To use free local AI on your laptop, install Ollama and run: ollama pull {configured_model}"
            ),
        }


def _to_ollama_messages(messages: List[Any]) -> List[Dict[str, str]]:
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


class OllamaChatAdapter:
    """Minimal LangChain-compatible Ollama adapter for the shared LangGraph pipeline."""

    def __init__(
        self,
        model: str,
        base_url: str = "http://localhost:11434",
        timeout_seconds: int = 120,
        schema: Any = None,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._schema = schema

    def with_structured_output(self, schema: Any) -> "OllamaChatAdapter":
        return OllamaChatAdapter(
            model=self.model,
            base_url=self.base_url,
            timeout_seconds=self.timeout_seconds,
            schema=schema,
        )

    def _post_chat(self, payload: Dict[str, Any]) -> str:
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(f"{self.base_url}/api/chat", json=payload)
        except httpx.ConnectError as exc:
            raise LocalAIUnavailableError(
                f"Could not connect to local Ollama server at {self.base_url}. "
                "Start Ollama and try again."
            ) from exc
        except httpx.TimeoutException as exc:
            raise QuizGenerationError(
                f"Local AI request timed out after {self.timeout_seconds}s. "
                "Try requesting fewer questions or a smaller model (e.g., qwen2.5:3b)."
            ) from exc

        if resp.status_code == 404:
            raise LocalAIUnavailableError(
                f"Local model '{self.model}' was not found in Ollama. Run: ollama pull {self.model}"
            )
        if resp.status_code >= 400:
            raise QuizGenerationError(
                f"Local AI server returned HTTP {resp.status_code}: {resp.text[:240]}"
            )
        data = resp.json()
        return str(data.get("message", {}).get("content", "")).strip()

    def invoke(self, messages: List[Any]) -> Any:
        ollama_msgs = _to_ollama_messages(messages)
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": ollama_msgs,
            "stream": False,
            "options": {"temperature": 0.3},
        }
        if self._schema is not None:
            json_schema = self._schema.model_json_schema()
            payload["format"] = json_schema
            try:
                content = self._post_chat(payload)
            except QuizGenerationError:
                # Fallback to generic JSON mode for older Ollama versions
                payload["format"] = "json"
                content = self._post_chat(payload)
            parsed = json.loads(content)
            return self._schema.model_validate(parsed)

        content = self._post_chat(payload)
        return AIMessage(content=content)


def generate_quiz_with_local_ai(
    document_text: str,
    difficulty: str = "medium",
    num_questions: int = 5,
    topic_focus: str = "",
    max_retries: int = 2,
    model_name: Optional[str] = None,
    user_id: Optional[int | str] = None,
    bypass_cache: bool = False,
    db: Any = None,
) -> Dict[str, Any]:
    """Generate validated MCQs using a free local Ollama model + existing LangGraph pipeline.

    Never returns fake questions when Ollama is unavailable or fails.
    """
    from src.ai_generator import _shuffle_questions, build_quiz_graph
    from src.api_manager import validate_generation_request

    clean_text, diff, count, clean_topic = validate_generation_request(
        document_text=document_text,
        difficulty=difficulty,
        num_questions=num_questions,
        topic_focus=topic_focus,
    )

    cfg = get_local_ai_config()
    status = get_local_ai_status(timeout=2.0)
    if not status["available"]:
        raise LocalAIUnavailableError(status["reason"])

    active_model = (model_name or "").strip() or status["selected_model"]
    cache_key = quiz_cache.build_key(
        document_text=clean_text,
        difficulty=diff,
        num_questions=count,
        topic_focus=clean_topic,
        model_name=f"ollama:{active_model}",
    )
    if not bypass_cache:
        cached = quiz_cache.get(cache_key)
        if cached is not None:
            return {
                "questions": _shuffle_questions(cached["questions"]),
                "model_name": cached["model_name"],
                "provider": "local_ai",
                "trace": [
                    "cache_hit: returned validated quiz from recent Local AI cache"
                ]
                + list(cached.get("trace", [])),
                "attempts": 0,
                "cached": True,
                "queue_wait_seconds": 0.0,
            }

    with local_concurrency.acquire(
        user_id=user_id, timeout=cfg["queue_timeout_seconds"]
    ) as waited:
        adapter = OllamaChatAdapter(
            model=active_model,
            base_url=cfg["base_url"],
            timeout_seconds=cfg["timeout_seconds"],
        )
        compiled = build_quiz_graph(adapter)
        final_state = compiled.invoke(
            {
                "source_text": clean_text,
                "difficulty": diff,
                "num_questions": count,
                "topic_focus": clean_topic,
                "max_retries": int(max_retries),
            }
        )

    if final_state.get("error_message"):
        raise QuizGenerationError(final_state["error_message"])

    questions = final_state.get("final_questions", [])
    if not questions:
        raise QuizGenerationError(
            "The local AI model did not return any valid multiple-choice questions. "
            "Try lowering the question count or choosing a larger model."
        )

    trace = list(final_state.get("trace", []))
    if waited >= 0.05:
        trace.insert(0, f"local_queue: waited {waited:.2f}s for local AI slot")

    payload = {
        "questions": questions,
        "model_name": active_model,
        "provider": "local_ai",
        "trace": trace,
        "attempts": int(final_state.get("attempt", 1)),
        "cached": False,
        "queue_wait_seconds": round(waited, 2),
    }
    quiz_cache.set(cache_key, payload)
    return payload

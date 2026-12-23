"""OpenRouter OpenAI-compatible AI adapter with JSON validation, retries, and caching."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

import httpx
from langchain_core.messages import AIMessage, BaseMessage

from src.api_manager import (
    QuotaExceededError,
    QuizGenerationError,
    RateLimitExceededError,
    TransientAPIError,
    api_monitor,
    concurrency_coordinator,
    invoke_with_backoff,
    quiz_cache,
    rate_limiter,
    validate_generation_request,
)
from src.config import (
    SOURCE_OPENROUTER,
    get_openrouter_api_key,
    get_openrouter_base_url,
    get_openrouter_model,
    get_openrouter_timeout_seconds,
    get_rate_limit_config,
)
from src.document_processor import compute_content_hash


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
    # Extract outermost JSON object if prose surrounds it
    start_obj = text.find("{")
    end_obj = text.rfind("}")
    if start_obj != -1 and end_obj > start_obj:
        return text[start_obj : end_obj + 1]
    return text


def _format_openrouter_http_error(status_code: int, body_text: str, model: str) -> Exception:
    """Map OpenRouter HTTP status codes to clear, safe, typed errors (never leaks API key)."""
    low = (body_text or "").lower()
    if status_code in (401, 403):
        return QuizGenerationError(
            "OpenRouter authentication failed. Please verify `OPENROUTER_API_KEY` in your `.env` file."
        )
    if status_code == 404:
        return QuizGenerationError(
            f"OpenRouter model `{model}` was not found or is unavailable. Check `OPENROUTER_MODEL` in `.env`."
        )
    if status_code == 429:
        if "daily" in low or "per day" in low or "insufficient" in low or "credits" in low:
            return QuotaExceededError(
                f"OpenRouter quota/credits exhausted for `{model}`. "
                "Please wait for quota reset, switch to a free available model, or try again later."
            )
        return TransientAPIError(
            f"429 Rate limit: `{model}` is temporarily rate-limited upstream on OpenRouter. "
            "Please wait a moment and retry."
        )
    if status_code >= 500:
        return TransientAPIError(
            f"OpenRouter returned temporary server error HTTP {status_code}. Please retry shortly."
        )
    # Extract safe error message without dumping full raw metadata
    try:
        parsed = json.loads(body_text)
        msg = str(parsed.get("error", {}).get("message", "")) or body_text[:200]
    except Exception:
        msg = body_text[:200]
    return QuizGenerationError(f"OpenRouter error (HTTP {status_code}): {msg}")


class OpenRouterChatAdapter:
    """LangChain-compatible OpenRouter HTTP client supporting structured Pydantic JSON."""

    def __init__(
        self,
        model: str,
        api_key: str,
        base_url: str = "https://openrouter.ai/api/v1",
        timeout_seconds: int = 60,
        force_ipv4: bool = False,
        schema: Any = None,
    ) -> None:
        self.model = model
        self._api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.force_ipv4 = force_ipv4
        self._schema = schema

    def with_structured_output(self, schema: Any) -> "OpenRouterChatAdapter":
        return OpenRouterChatAdapter(
            model=self.model,
            api_key=self._api_key,
            base_url=self.base_url,
            timeout_seconds=self.timeout_seconds,
            force_ipv4=self.force_ipv4,
            schema=schema,
        )

    def _post_completions(self, payload: Dict[str, Any]) -> str:
        transport = httpx.HTTPTransport(local_address="0.0.0.0") if self.force_ipv4 else None
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:8501",
            "X-Title": "QUIZ AI",
        }
        try:
            with httpx.Client(transport=transport, timeout=self.timeout_seconds) as client:
                resp = client.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise TransientAPIError(
                f"OpenRouter request timed out after {self.timeout_seconds}s. Please try again."
            ) from exc
        except httpx.HTTPError as exc:
            raise TransientAPIError(
                f"Network error contacting OpenRouter: {type(exc).__name__}"
            ) from exc

        if resp.status_code != 200:
            raise _format_openrouter_http_error(resp.status_code, resp.text, self.model)

        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise QuizGenerationError("OpenRouter returned an empty choices list.")
        content = choices[0].get("message", {}).get("content", "")
        if isinstance(content, list):
            content = "\n".join(
                str(part.get("text", "")) if isinstance(part, dict) else str(part)
                for part in content
            )
        cleaned = str(content or "").strip()
        if not cleaned:
            raise QuizGenerationError("OpenRouter returned an empty message.")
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
                # Some free upstream OpenRouter models reject response_format=json_object
                if "response_format" in str(exc).lower() or "json" in str(exc).lower() or "http 400" in str(exc).lower():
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
        # Strip any <think>...</think> blocks from displayed chat replies
        clean_reply = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL | re.IGNORECASE).strip()
        return AIMessage(content=clean_reply or raw_text)

    def stream(self, messages: List[Any]):
        """Yield text chunks from OpenRouter SSE streaming (falls back to non-streaming)."""
        oai_msgs = _to_openai_messages(messages)
        transport = httpx.HTTPTransport(local_address="0.0.0.0") if self.force_ipv4 else None
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:8501",
            "X-Title": "QUIZ AI",
        }
        payload = {
            "model": self.model,
            "messages": oai_msgs,
            "temperature": 0.35,
            "stream": True,
        }
        try:
            with httpx.Client(transport=transport, timeout=self.timeout_seconds) as client:
                with client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                ) as resp:
                    if resp.status_code != 200:
                        body = resp.read().decode("utf-8", errors="ignore")
                        raise _format_openrouter_http_error(resp.status_code, body, self.model)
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
                        # Hide <think>...</think> reasoning tokens across or within chunks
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
                f"OpenRouter stream timed out after {self.timeout_seconds}s. Please try again."
            ) from exc
        except httpx.HTTPError as exc:
            raise TransientAPIError(
                f"Network error contacting OpenRouter: {type(exc).__name__}"
            ) from exc


def generate_quiz_with_openrouter(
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
    """Generate validated MCQs using OpenRouter + existing LangGraph pipeline & caching.

    Never returns fake questions when OpenRouter fails or is rate-limited.
    """
    from src.ai_generator import _shuffle_questions, build_quiz_graph

    clean_text, diff, count, clean_topic = validate_generation_request(
        document_text=document_text,
        difficulty=difficulty,
        num_questions=num_questions,
        topic_focus=topic_focus,
    )

    active_model = (model_name or "").strip() or get_openrouter_model()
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
        model_name=f"openrouter:{active_model}",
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
                "source": SOURCE_OPENROUTER,
                "trace": [
                    f"memory_cache_hit: saved 1 OpenRouter API call (~{est_tokens_per_call:,} tokens)"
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
            source=SOURCE_OPENROUTER,
        )
        if len(pooled_questions) >= count:
            api_monitor.inc("persistent_cache_hits")
            api_monitor.inc("estimated_api_calls_saved")
            api_monitor.inc("estimated_tokens_saved", est_tokens_per_call)
            pool_model = pooled_questions[0].get("model_name") or active_model
            result_payload = {
                "questions": _shuffle_questions(pooled_questions[:count]),
                "model_name": pool_model,
                "source": SOURCE_OPENROUTER,
                "trace": [
                    f"persistent_pool_hit: reused {count}/{count} validated MCQs from SQLite pool "
                    f"(0 OpenRouter API calls, saved ~{est_tokens_per_call:,} tokens)"
                ],
                "attempts": 0,
                "cached": True,
                "partial_reused": count,
                "queue_wait_seconds": 0.0,
            }
            quiz_cache.set(cache_key, result_payload)
            return result_payload

    api_key = get_openrouter_api_key()
    if not api_key:
        raise QuizGenerationError(
            "OPENROUTER_API_KEY is not configured. Add it to your `.env` file "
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

        adapter = OpenRouterChatAdapter(
            model=active_model,
            api_key=api_key,
            base_url=get_openrouter_base_url(),
            timeout_seconds=get_openrouter_timeout_seconds(),
            force_ipv4=bool(rl_cfg.get("force_ipv4")),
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
            f"OpenRouter (`{active_model}`) did not return any valid multiple-choice questions. "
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
            source=SOURCE_OPENROUTER,
            model_name=active_model,
            questions=questions,
        )

    api_monitor.inc("succeeded")
    payload = {
        "questions": questions,
        "model_name": active_model,
        "source": SOURCE_OPENROUTER,
        "trace": trace,
        "attempts": int(final_state.get("attempt", 1)),
        "cached": False,
        "partial_reused": reused_count,
        "queue_wait_seconds": round(waited_seconds, 2),
    }
    quiz_cache.set(cache_key, payload)
    return payload

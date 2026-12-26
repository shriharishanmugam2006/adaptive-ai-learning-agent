"""Adapter bridge reusing existing src.provider_manager (Gemini -> OpenRouter -> FreeLLMAPI -> Ollama)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def get_provider_status(timeout: float = 1.0) -> Dict[str, Any]:
    from src.provider_manager import get_providers_summary

    return get_providers_summary(timeout=timeout)


def generate_mcq_quiz(
    *,
    document_text: str,
    difficulty: str = "medium",
    num_questions: int = 5,
    topic_focus: str = "",
    provider: Optional[str] = None,
    user_id: Optional[str] = None,
) -> Dict[str, Any]:
    from backend.app.evaluator import enrich_quiz_payload
    from src.provider_manager import generate_quiz

    result = generate_quiz(
        document_text=document_text,
        difficulty=difficulty,
        num_questions=num_questions,
        topic_focus=topic_focus,
        provider=provider,
        user_id=user_id,
    )
    if isinstance(result, dict):
        return enrich_quiz_payload(result)
    return result


def answer_chat(
    *,
    question: str,
    selected_docs: List[Dict[str, Any]],
    chat_history: Optional[List[Dict[str, Any]]] = None,
    provider: Optional[str] = None,
    user_id: Optional[str] = None,
) -> Dict[str, Any]:
    from src.studio_ai import answer_document_question

    return answer_document_question(
        question=question,
        selected_docs=selected_docs,
        chat_history=chat_history,
        provider=provider,
        user_id=user_id,
    )


def generate_artifact(
    *,
    artifact_type: str,
    selected_docs: List[Dict[str, Any]],
    user_id: str,
    provider: Optional[str] = None,
    presentation_options: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    from src.studio_ai import generate_studio_artifact

    return generate_studio_artifact(
        artifact_type=artifact_type,
        selected_docs=selected_docs,
        notebook_id=0,
        user_id=user_id,  # type: ignore[arg-type]
        db=None,
        provider=provider,
        bypass_cache=True,
        presentation_options=presentation_options,
    )


def generate_spark(
    *,
    source_text: str,
    source_label: str,
    mode: str = "quick_spark",
    provider: Optional[str] = None,
    user_id: Optional[str] = None,
) -> Dict[str, Any]:
    from src.spark_study_ai import generate_spark_lesson

    return generate_spark_lesson(
        source_text=source_text,
        source_label=source_label,
        mode=mode,
        provider=provider,
        user_id=user_id,
    )

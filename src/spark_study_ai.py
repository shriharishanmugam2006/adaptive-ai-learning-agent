"""Source-grounded Spark Study AI lesson generator (Quick Spark, Study Quest, Deep Focus)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from src.api_manager import QuizGenerationError
from src.document_processor import compress_document_for_prompt
from src.provider_manager import PROVIDER_AUTO, invoke_llm_with_fallback

SPARK_MODES = {
    "quick_spark": {
        "label": "Quick Spark",
        "tagline": "2–5 minute bite-sized micro-lessons, one simple concept at a time.",
        "concept_range": "3 to 4",
    },
    "study_quest": {
        "label": "Study Quest",
        "tagline": "Interactive flip cards, matching challenges, and scenario questions.",
        "concept_range": "4 to 5",
    },
    "deep_focus": {
        "label": "Deep Focus",
        "tagline": "Structured explanations, definitions, worked examples, and revision summary.",
        "concept_range": "5 to 7",
    },
}


class SparkConcept(BaseModel):
    title: str = Field(description="Short, clear concept heading (2-6 words).")
    simple_explanation: str = Field(description="Friendly, concise explanation grounded strictly in the source.")
    deep_explanation: str = Field(default="", description="Detailed explanation or worked example for expansion.")
    example: str = Field(default="", description="Concrete example or analogy tied to the concept.")
    flashcard_front: str = Field(default="", description="Short prompt or term for flip-card review.")
    flashcard_back: str = Field(default="", description="Clear answer for flip-card review.")
    check_question: str = Field(default="", description="One quick knowledge-check or scenario question.")
    check_answer: str = Field(default="", description="Concise answer/explanation for check_question.")
    source_ref: str = Field(default="", description="Exact source filename or slide/page reference from input only.")


class SparkMatchPair(BaseModel):
    term: str = Field(description="Key term from the source.")
    match: str = Field(description="Short matching definition or description.")


class SparkLessonPayload(BaseModel):
    lesson_title: str = Field(description="Engaging lesson title.")
    estimated_minutes: int = Field(default=5, description="Estimated study duration in minutes.")
    concepts: List[SparkConcept] = Field(description="Ordered interactive concept cards.")
    matching_pairs: List[SparkMatchPair] = Field(default_factory=list, description="3 to 5 term/definition pairs for Study Quest.")
    revision_summary: str = Field(default="", description="Short closing summary of key takeaways.")


def generate_spark_lesson(
    source_text: str,
    source_label: str,
    mode: str = "quick_spark",
    provider: Optional[str] = None,
    user_id: Optional[int | str] = None,
) -> Dict[str, Any]:
    """Generate a validated, source-grounded Spark Study lesson via the existing provider manager.

    Never returns fake content when AI providers fail or source text is insufficient.
    """
    clean_text = (source_text or "").strip()
    if len(clean_text) < 80:
        raise QuizGenerationError(
            "Please provide at least 80 characters of study material to generate a Spark Study lesson."
        )

    active_mode = mode if mode in SPARK_MODES else "quick_spark"
    mode_cfg = SPARK_MODES[active_mode]
    compact = compress_document_for_prompt(clean_text, max_chars=9500)
    clean_label = (source_label or "Pasted Notes").strip()

    mode_instructions = {
        "quick_spark": (
            "Optimize for a tired or busy student: very short sentences, friendly tone, "
            "minimal jargon, simple concrete example, and one quick knowledge-check question per concept."
        ),
        "study_quest": (
            "Optimize for active engagement: include crisp flashcard_front/back, scenario-based "
            "check_question/check_answer, AND 3 to 5 matching_pairs (term + concise match)."
        ),
        "deep_focus": (
            "Optimize for thorough revision: include accurate definitions, detailed deep_explanation, "
            "worked example, practice check_question/check_answer, and a strong revision_summary."
        ),
    }[active_mode]

    messages = [
        SystemMessage(
            content=(
                f"You are creating a Lumina Learn Spark Study lesson in **{mode_cfg['label']}** mode. "
                f"Generate {mode_cfg['concept_range']} ordered concepts strictly grounded in the provided study material. "
                f"{mode_instructions} "
                f"Set source_ref to '{clean_label}' only when supported by the source (never fabricate external citations). "
                "Do not invent facts absent from the text."
            )
        ),
        HumanMessage(content=f"Source ({clean_label}):\n{compact}"),
    ]

    wrapped = invoke_llm_with_fallback(
        feature="spark_study",
        call_fn=lambda llm, _m: llm.with_structured_output(SparkLessonPayload).invoke(messages),
        provider=provider or PROVIDER_AUTO,
        user_id=user_id,
    )
    result = wrapped["result"]
    data = result.model_dump() if isinstance(result, SparkLessonPayload) else dict(result)

    # Deduplicate concept titles and sanitize source references
    deduped: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for c in data.get("concepts", []):
        title = str(c.get("title") or "").strip()
        norm = re.sub(r"\s+", " ", title.lower())
        if not title or norm in seen:
            continue
        seen.add(norm)
        ref = str(c.get("source_ref") or "").strip()
        if ref and clean_label.lower() not in ref.lower():
            ref = clean_label
        deduped.append({**c, "title": title, "source_ref": ref or clean_label})

    if not deduped:
        raise QuizGenerationError(
            "Could not extract structured lesson concepts from the AI response. Please try again."
        )

    data["concepts"] = deduped
    data["mode"] = active_mode
    data["source_label"] = clean_label
    return {
        "lesson": data,
        "source_provider": wrapped["source_provider"],
        "model_name": wrapped["model_name"],
        "fallback_used": wrapped["fallback_used"],
    }

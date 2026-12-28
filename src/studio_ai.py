"""Grounded document AI Chat and Learning Studio generator (reuses Gemini / Local AI)."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from src.api_manager import (
    QuizGenerationError,
    api_monitor,
)
from src.document_processor import compress_document_for_prompt
from src.provider_manager import (
    PROVIDER_AUTO,
    build_llm_for_provider,
    get_ordered_provider_candidates,
    invoke_llm_with_fallback,
    log_ai_event,
    stream_llm_with_fallback,
)


class FlashcardItem(BaseModel):
    front: str = Field(description="Concise question, term, or prompt on the front of the card.")
    back: str = Field(description="Accurate, clear answer or definition grounded in the source text.")
    topic: str = Field(description="Short 2-3 word topic tag.")


class FlashcardsPayload(BaseModel):
    flashcards: List[FlashcardItem] = Field(description="List of 6 to 8 concise flashcards.")


class TopicItem(BaseModel):
    title: str = Field(description="Short topic name.")
    importance: str = Field(description="High, Medium, or Core.")
    description: str = Field(description="One-sentence explanation grounded in the sources.")


class TopicsPayload(BaseModel):
    topics: List[TopicItem] = Field(description="List of 5 to 8 key topics.")


class MindMapBranch(BaseModel):
    title: str = Field(description="Main branch / topic name (2-4 words).")
    summary: str = Field(description="Brief 1-sentence explanation.")
    subtopics: List[str] = Field(description="2 to 5 concise subtopics or concepts.")


class MindMapPayload(BaseModel):
    central_topic: str = Field(description="Central concept of the documents.")
    branches: List[MindMapBranch] = Field(description="4 to 6 primary branches.")


class DefinitionItem(BaseModel):
    term: str = Field(description="Important term.")
    definition: str = Field(description="Clear, concise definition grounded in the text.")


class StudyGuidePayload(BaseModel):
    title: str = Field(description="Study guide title.")
    chapter_summary: str = Field(description="Cohesive overview of the material in 1-2 short paragraphs.")
    definitions: List[DefinitionItem] = Field(description="4 to 7 important definitions.")
    key_points: List[str] = Field(description="5 to 8 high-yield bullet points.")
    important_questions: List[str] = Field(description="4 to 6 likely exam/viva questions.")
    simple_explanation: str = Field(description="Easy-to-understand explanation using plain language or an analogy.")


class InfographicStep(BaseModel):
    step_title: str = Field(description="Short step or stage label (2-4 words).")
    detail: str = Field(description="One-sentence explanation of this stage.")


class ComparisonPair(BaseModel):
    concept_a: str = Field(description="First concept name.")
    point_a: str = Field(description="Key trait of first concept.")
    concept_b: str = Field(description="Second concept name.")
    point_b: str = Field(description="Key trait of second concept.")


class InfographicPayload(BaseModel):
    title: str = Field(description="Infographic title.")
    subtitle: str = Field(description="Short takeaway subtitle.")
    core_concepts: List[str] = Field(description="3 to 5 concise concept badges/highlights.")
    process_flow: List[InfographicStep] = Field(description="3 to 5 ordered steps or workflow stages.")
    comparisons: List[ComparisonPair] = Field(description="2 to 3 key comparisons from the text.")


class SlideItem(BaseModel):
    slide_number: int = Field(description="Sequential slide number starting at 1.")
    title: str = Field(description="Clear slide heading.")
    bullets: List[str] = Field(description="3 to 4 crisp bullet points.")
    visual_idea: str = Field(description="Suggested diagram, chart, or visual cue for this slide.")
    speaker_notes: str = Field(description="2 concise sentences the student can say while presenting.")
    layout: str = Field(
        default="concepts",
        description="One of: title, concepts, visual, comparison, process, timeline, diagram, example, summary.",
    )
    key_takeaway: str = Field(
        default="",
        description="One concise memorable takeaway sentence for this slide.",
    )
    concept_details: str = Field(
        default="",
        description="Optional expandable deeper explanation strictly grounded in the sources.",
    )
    quiz_question: str = Field(
        default="",
        description="Optional brief knowledge-check question testing this slide's concept.",
    )
    quiz_answer: str = Field(
        default="",
        description="Concise answer/explanation for quiz_question.",
    )
    source_ref: str = Field(
        default="",
        description="Filename of the provided source supporting this slide (never fabricate).",
    )


class PresentationPayload(BaseModel):
    deck_title: str = Field(description="Presentation title.")
    slides: List[SlideItem] = Field(description="Well-structured study slides with varied layouts.")
    subtitle: str = Field(default="", description="Short presentation subtitle.")
    audience: str = Field(default="", description="Target audience level.")
    style: str = Field(default="", description="Presentation style.")
    depth: str = Field(default="", description="Content depth.")
    language: str = Field(default="English", description="Language used.")
    source_files: List[str] = Field(default_factory=list, description="Exact source filenames used.")


def compute_docs_hash(docs: List[Dict[str, Any]]) -> str:
    """Stable hash representing the exact selected source content set."""
    parts = sorted(
        f"{d.get('id')}:{d.get('sha256_hash', '')}:{d.get('char_count', 0)}"
        for d in docs
    )
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:32]


def _keywords(text: str) -> set[str]:
    stop = {
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
        "have", "has", "had", "not", "but", "into", "about", "what", "which", "when",
        "where", "how", "why", "all", "can", "will", "does", "explain", "tell", "give",
    }
    return {
        tok
        for tok in re.findall(r"[a-z0-9]{3,}", (text or "").lower())
        if tok not in stop
    }


def _select_grounded_context(
    docs: List[Dict[str, Any]], query: str = "", max_chars: int = 9000
) -> Tuple[str, List[Dict[str, str]]]:
    """Select relevant source excerpts and return (formatted_context, references)."""
    if not docs:
        return "", []

    query_kw = _keywords(query)
    chunks: List[Tuple[int, str, str]] = []

    for doc in docs:
        fname = str(doc.get("filename", "Document"))
        raw = str(doc.get("extracted_text", "") or "")
        compact = compress_document_for_prompt(raw, topic_focus=query, max_chars=5500)
        paragraphs = [p.strip() for p in re.split(r"\n{2,}", compact) if len(p.strip()) >= 25]
        if not paragraphs and compact:
            paragraphs = [compact]
        for para in paragraphs:
            score = len(query_kw & _keywords(para)) if query_kw else 1
            chunks.append((score, fname, para))

    if query_kw:
        chunks.sort(key=lambda item: item[0], reverse=True)

    selected_blocks: List[str] = []
    references: List[Dict[str, str]] = []
    seen_ref_keys: set[str] = set()
    used = 0

    for score, fname, para in chunks:
        block = f"[Source: {fname}]\n{para}"
        if used + len(block) + 2 > max_chars:
            if selected_blocks:
                continue
            block = block[:max_chars]
        selected_blocks.append(block)
        used += len(block) + 2
        if len(references) < 4:
            ref_key = f"{fname}:{para[:40]}"
            if ref_key not in seen_ref_keys:
                seen_ref_keys.add(ref_key)
                references.append(
                    {
                        "filename": fname,
                        "excerpt": para[:220] + ("…" if len(para) > 220 else ""),
                    }
                )

    return "\n\n".join(selected_blocks), references


def get_suggested_questions(docs: List[Dict[str, Any]], max_items: int = 4) -> List[str]:
    """Generate clickable zero-API-call suggested questions from uploaded documents."""
    if not docs:
        return []

    headings: List[str] = []
    for doc in docs:
        text = str(doc.get("extracted_text", "") or "")
        for line in text.splitlines():
            clean = line.strip()
            m = re.match(r"^(?:\d+[\.\)]\s+|#+\s*)([A-Za-z][A-Za-z0-9 ,\-/&()]{4,58})$", clean)
            if m:
                title = m.group(1).strip().rstrip(":")
                if title.lower() not in {h.lower() for h in headings}:
                    headings.append(title)

    questions: List[str] = []
    for h in headings[:2]:
        questions.append(f"Explain {h} based on my notes.")
    if len(docs) == 1:
        questions.append(f"Summarize the main takeaways from {docs[0]['filename']}.")
    else:
        questions.append("Compare the key concepts across my selected sources.")
    questions.append("What are the most important exam questions from these sources?")
    return questions[:max_items]


def _extract_text_content(resp: Any) -> str:
    content = resp.content if hasattr(resp, "content") else str(resp)
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
            else:
                parts.append(str(item))
        return "\n".join(parts).strip()
    return str(content).strip()


def _build_llm(
    provider: str, user_id: Optional[int | str]
) -> Tuple[Any, str, str]:
    """Return (llm, provider_source_key, model_name) using centralized provider manager."""
    _, candidates = get_ordered_provider_candidates(mode=provider)
    if not candidates:
        raise QuizGenerationError(
            "No live AI provider is configured. Add `GEMINI_API_KEY` (primary) "
            "or `OPENROUTER_API_KEY` (fallback) to `.env`, or start free Local AI (Ollama)."
        )
    source_key = candidates[0]
    llm, model_name = build_llm_for_provider(source_key)
    return llm, source_key, model_name


def _run_guarded_llm(
    provider_source: str,
    user_id: Optional[int | str],
    fn: Any,
) -> Any:
    """Backwards-compatible wrapper that delegates to centralized provider manager."""
    res = invoke_llm_with_fallback(
        feature="studio_call",
        call_fn=lambda llm, _model: fn(),
        provider={
            "gemini_ai": "gemini",
            "openrouter_ai": "openrouter",
            "freellmapi_ai": "freellmapi",
            "local_ai": "local",
        }.get(provider_source, PROVIDER_AUTO),
        user_id=user_id,
    )
    return res["result"]


def _build_chat_messages(
    question: str,
    selected_docs: List[Dict[str, Any]],
    chat_history: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[Any], List[Dict[str, str]]]:
    """Validate input, select grounded excerpts, and build chat messages."""
    q = (question or "").strip()
    if not q:
        raise QuizGenerationError("Please enter a question.")
    if not selected_docs:
        raise QuizGenerationError(
            "Select at least one document in the Sources panel on the left before asking a question."
        )
    context, refs = _select_grounded_context(selected_docs, query=q, max_chars=9000)
    history_lines: List[str] = []
    for msg in (chat_history or [])[-6:]:
        role = "Student" if msg.get("role") == "user" else "Assistant"
        history_lines.append(f"{role}: {str(msg.get('content', ''))[:360]}")
    hist_block = "\n".join(history_lines) if history_lines else "None."

    system = (
        "You are QUIZ AI, a helpful university study assistant. "
        "Answer clearly, concisely, and accurately, using the provided study sources first. "
        "Do not put source tags or filenames inside the answer; the app lists sources separately. "
        "If the student asks for examples, analogies, a simpler explanation, or something the sources "
        "do not cover, you must help using well-established general knowledge. A real-world example means "
        "an everyday app or business situation, not a code tutorial such as Hello World. Put that part under the heading "
        "'General knowledge (not from your notes)'. Say when you are unsure instead of guessing."
    )
    human = (
        f"Study Sources:\n{context}\n\n"
        f"Recent Conversation:\n{hist_block}\n\n"
        f"Student Question: {q}"
    )
    return [SystemMessage(content=system), HumanMessage(content=human)], refs


def answer_document_question(
    question: str,
    selected_docs: List[Dict[str, Any]],
    chat_history: Optional[List[Dict[str, Any]]] = None,
    provider: Optional[str] = None,
    user_id: Optional[int | str] = None,
) -> Dict[str, Any]:
    """Answer a student's question via centralized provider manager (Gemini -> OpenRouter)."""
    messages, refs = _build_chat_messages(question, selected_docs, chat_history)
    wrapped = invoke_llm_with_fallback(
        feature="ai_chat",
        call_fn=lambda llm, _model: llm.invoke(messages),
        provider=provider,
        user_id=user_id,
    )
    answer = _extract_text_content(wrapped["result"])
    if not answer:
        raise QuizGenerationError("The AI provider returned an empty response. Please try again.")

    return {
        "answer": answer,
        "references": refs,
        "source_provider": wrapped["source_provider"],
        "model_name": wrapped["model_name"],
        "fallback_used": wrapped["fallback_used"],
        "fallback_reason": wrapped["fallback_reason"],
    }


def prepare_chat_request(
    question: str,
    selected_docs: List[Dict[str, Any]],
    chat_history: Optional[List[Dict[str, Any]]] = None,
    provider: Optional[str] = None,
    user_id: Optional[int | str] = None,
) -> Tuple[Any, str, str, List[Any], List[Dict[str, str]]]:
    """Prepare grounded chat messages & primary provider client."""
    messages, refs = _build_chat_messages(question, selected_docs, chat_history)
    llm, source_key, model_name = _build_llm(provider or PROVIDER_AUTO, user_id)
    return llm, source_key, model_name, messages, refs


def stream_chat_with_fallback(
    question: str,
    selected_docs: List[Dict[str, Any]],
    chat_history: Optional[List[Dict[str, Any]]] = None,
    provider: Optional[str] = None,
    user_id: Optional[int | str] = None,
) -> Tuple[Any, Dict[str, Any], List[Dict[str, str]]]:
    """Stream grounded chat tokens via centralized provider manager (Gemini -> OpenRouter)."""
    messages, refs = _build_chat_messages(question, selected_docs, chat_history)
    stream_iter, meta = stream_llm_with_fallback(
        feature="ai_chat",
        messages=messages,
        provider=provider,
        user_id=user_id,
    )
    return stream_iter, meta, refs


def stream_guarded_chat(
    llm: Any,
    source_key: str,
    messages: List[Any],
    user_id: Optional[int | str] = None,
):
    """Stream tokens for an already-constructed LLM client using centralized guards."""
    mode = {
        "gemini_ai": "gemini",
        "openrouter_ai": "openrouter",
        "freellmapi_ai": "freellmapi",
        "local_ai": "local",
    }.get(source_key, PROVIDER_AUTO)
    from src.api_manager import RateLimitExceededError, QuotaExceededError, TransientAPIError, concurrency_coordinator, rate_limiter
    from src.config import get_rate_limit_config
    from src.local_ai import local_concurrency

    if source_key in ("openrouter_ai", "gemini_ai", "freellmapi_ai"):
        rl_cfg = get_rate_limit_config()
        api_monitor.inc("total_requests")
        with concurrency_coordinator.acquire(
            user_id=user_id, queue_timeout_seconds=rl_cfg["queue_timeout_seconds"]
        ):
            allowed, retry_after, reason = rate_limiter.check_and_consume(user_id=user_id)
            if not allowed:
                api_monitor.inc("rate_limited")
                raise RateLimitExceededError(reason, retry_after_seconds=retry_after)
            try:
                for token in llm.stream(messages):
                    yield token
                api_monitor.inc("succeeded")
                log_ai_event(
                    feature="ai_chat",
                    mode=mode,
                    provider=source_key,
                    model=getattr(llm, "model", ""),
                    status="stream_ok",
                    user_id=user_id,
                )
            except QuotaExceededError:
                api_monitor.inc("quota_errors")
                raise
            except TransientAPIError:
                api_monitor.inc("transient_errors")
                raise
    else:
        with local_concurrency.acquire(user_id=user_id):
            for token in llm.stream(messages):
                yield token


def generate_studio_artifact(
    artifact_type: str,
    selected_docs: List[Dict[str, Any]],
    notebook_id: int,
    user_id: int,
    db: Any,
    provider: Optional[str] = None,
    bypass_cache: bool = False,
    presentation_options: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Generate (or load cached) Learning Studio artifact via centralized provider manager."""
    valid_types = (
        "summary",
        "notes",
        "topics",
        "flashcards",
        "mindmap",
        "study_guide",
        "infographic",
        "presentation",
    )
    if artifact_type not in valid_types:
        raise QuizGenerationError(f"Unsupported studio tool: {artifact_type}")
    if not selected_docs:
        raise QuizGenerationError(
            "Select at least one document in the Sources panel on the left first."
        )

    doc_hash = compute_docs_hash(selected_docs)
    if not bypass_cache and db is not None:
        cached = db.get_cached_studio_artifact(user_id, notebook_id, artifact_type, doc_hash)
        if cached is not None:
            api_monitor.inc("persistent_cache_hits")
            api_monitor.inc("estimated_api_calls_saved")
            log_ai_event(
                feature=artifact_type,
                mode=provider or PROVIDER_AUTO,
                provider=str(cached.get("source_provider") or "cache"),
                model=str(cached.get("model_name") or ""),
                status="cached",
                cached=True,
                user_id=user_id,
            )
            return {**cached, "cached": True, "fallback_used": False, "fallback_reason": ""}

    context, _ = _select_grounded_context(selected_docs, query="", max_chars=10000)

    titles = {
        "summary": "Document Summary",
        "notes": "Study Notes",
        "topics": "Important Topics",
        "flashcards": "Flashcards",
        "mindmap": "Mind Map",
        "study_guide": "Study Guide",
        "infographic": "Infographic",
        "presentation": "Presentation Slides",
    }

    if artifact_type == "flashcards":
        messages = [
            SystemMessage(
                content="Create 6 to 8 concise, high-yield study flashcards grounded strictly in the sources."
            ),
            HumanMessage(content=f"Sources:\n{context}\n\nGenerate flashcards matching the schema."),
        ]
        wrapped = invoke_llm_with_fallback(
            feature="flashcards",
            call_fn=lambda llm, _m: llm.with_structured_output(FlashcardsPayload).invoke(messages),
            provider=provider,
            user_id=user_id,
        )
        result = wrapped["result"]
        if isinstance(result, FlashcardsPayload):
            raw_cards = [c.model_dump() for c in result.flashcards]
        elif isinstance(result, dict) and isinstance(result.get("flashcards"), list):
            raw_cards = result["flashcards"]
        else:
            raise QuizGenerationError("Could not parse structured flashcards from AI provider.")
        content_data: Any = [{**c, "status": "unreviewed"} for c in raw_cards]
    elif artifact_type == "mindmap":
        messages = [
            SystemMessage(
                content=(
                    "Create a hierarchical mind map grounded strictly in the sources: "
                    "one central_topic and 4 to 6 primary branches, each with a brief summary and 2 to 5 subtopics."
                )
            ),
            HumanMessage(content=f"Sources:\n{context}"),
        ]
        wrapped = invoke_llm_with_fallback(
            feature="mindmap",
            call_fn=lambda llm, _m: llm.with_structured_output(MindMapPayload).invoke(messages),
            provider=provider,
            user_id=user_id,
        )
        result = wrapped["result"]
        content_data = result.model_dump() if isinstance(result, MindMapPayload) else dict(result)
    elif artifact_type == "study_guide":
        messages = [
            SystemMessage(
                content=(
                    "Create a thorough, student-friendly Study Guide strictly from the sources: "
                    "chapter_summary, important definitions, key_points, important_questions, and a simple_explanation."
                )
            ),
            HumanMessage(content=f"Sources:\n{context}"),
        ]
        wrapped = invoke_llm_with_fallback(
            feature="study_guide",
            call_fn=lambda llm, _m: llm.with_structured_output(StudyGuidePayload).invoke(messages),
            provider=provider,
            user_id=user_id,
        )
        result = wrapped["result"]
        content_data = result.model_dump() if isinstance(result, StudyGuidePayload) else dict(result)
    elif artifact_type == "infographic":
        messages = [
            SystemMessage(
                content=(
                    "Extract structured visual infographic data strictly from the sources: "
                    "core_concepts (3-5 short labels), process_flow (3-5 ordered stages), and comparisons (2-3 concept pairs)."
                )
            ),
            HumanMessage(content=f"Sources:\n{context}"),
        ]
        wrapped = invoke_llm_with_fallback(
            feature="infographic",
            call_fn=lambda llm, _m: llm.with_structured_output(InfographicPayload).invoke(messages),
            provider=provider,
            user_id=user_id,
        )
        result = wrapped["result"]
        content_data = result.model_dump() if isinstance(result, InfographicPayload) else dict(result)
    elif artifact_type == "presentation":
        opts = presentation_options or {}
        num_slides = max(8, min(10, int(opts.get("num_slides") or 9)))
        custom_title = str(opts.get("title") or "").strip()
        audience = str(opts.get("audience") or "Undergraduate").strip()
        style = str(opts.get("style") or "Modern Academic").strip()
        depth = str(opts.get("depth") or "Balanced").strip()
        language = str(opts.get("language") or "English").strip()
        src_names = [str(d.get("filename", "")).strip() for d in selected_docs if d.get("filename")]
        title_hint = f"Use the deck title '{custom_title}'." if custom_title else ""
        src_hint = (
            f"Allowed source filenames for source_ref (never invent others): {', '.join(src_names)}."
            if src_names
            else "Leave source_ref empty if no filename is provided."
        )
        messages = [
            SystemMessage(
                content=(
                    f"Create a clean {num_slides}-slide educational presentation strictly grounded in the sources. "
                    f"Audience: {audience}. Style: {style}. Content depth: {depth}. Language: {language}. "
                    f"{title_hint} "
                    "Use only facts stated in the sources. Cover key concepts, definitions, any examples the sources give, "
                    "and end with a summary. If the sources give no example, do not invent one. "
                    "Keep each bullet under 18 words. Vary slide layout values across: title, concepts, visual, comparison, process, timeline, diagram, example, summary. "
                    "Avoid repetitive layouts and dense walls of text. Keep 3-4 crisp bullets per slide. "
                    "Include a concise key_takeaway, expandable concept_details, speaker_notes, and on at least 2-3 slides "
                    "include a helpful quiz_question and quiz_answer for student knowledge checks. "
                    f"{src_hint} Preserve accurate terminology and do not fabricate facts or citations."
                )
            ),
            HumanMessage(content=f"Sources:\n{context}"),
        ]
        wrapped = invoke_llm_with_fallback(
            feature="presentation",
            call_fn=lambda llm, _m: llm.with_structured_output(PresentationPayload).invoke(messages),
            provider=provider,
            user_id=user_id,
        )
        result = wrapped["result"]
        content_data = result.model_dump() if isinstance(result, PresentationPayload) else dict(result)
        if custom_title:
            content_data["deck_title"] = custom_title
        content_data.setdefault("audience", audience)
        content_data.setdefault("style", style)
        content_data.setdefault("depth", depth)
        content_data.setdefault("language", language)
        content_data["source_files"] = src_names
        # Sanitize any fabricated source_ref not in selected_docs and deduplicate slide titles
        allowed_lower = {n.lower(): n for n in src_names}
        deduped_slides: List[Dict[str, Any]] = []
        seen_titles: set[str] = set()
        for s in content_data.get("slides", []):
            title_norm = re.sub(r"\s+", " ", str(s.get("title") or "").strip().lower())
            if title_norm and title_norm in seen_titles:
                continue
            if title_norm:
                seen_titles.add(title_norm)
            ref = str(s.get("source_ref") or "").strip()
            s["source_ref"] = allowed_lower.get(ref.lower(), "") if ref else ""
            s["slide_number"] = len(deduped_slides) + 1
            deduped_slides.append(s)
        content_data["slides"] = deduped_slides
        if custom_title:
            titles["presentation"] = custom_title
    elif artifact_type == "topics":
        messages = [
            SystemMessage(
                content="Extract 5 to 8 important exam topics from the sources, ranked by importance (Core, High, or Medium)."
            ),
            HumanMessage(content=f"Sources:\n{context}\n\nReturn structured important topics."),
        ]
        wrapped = invoke_llm_with_fallback(
            feature="topics",
            call_fn=lambda llm, _m: llm.with_structured_output(TopicsPayload).invoke(messages),
            provider=provider,
            user_id=user_id,
        )
        result = wrapped["result"]
        if isinstance(result, TopicsPayload):
            content_data = [t.model_dump() for t in result.topics]
        elif isinstance(result, dict) and isinstance(result.get("topics"), list):
            content_data = result["topics"]
        else:
            raise QuizGenerationError("Could not parse structured topics from AI provider.")
    elif artifact_type == "summary":
        messages = [
            SystemMessage(
                content=(
                    "Produce a clean, well-structured executive summary strictly from the sources. "
                    "Use short headings: Overview, Key Takeaways (bullets), and Exam Focus."
                )
            ),
            HumanMessage(content=f"Sources:\n{context}"),
        ]
        wrapped = invoke_llm_with_fallback(
            feature="summary",
            call_fn=lambda llm, _m: llm.invoke(messages),
            provider=provider,
            user_id=user_id,
        )
        content_data = {"markdown": _extract_text_content(wrapped["result"])}
    else:  # notes
        messages = [
            SystemMessage(
                content=(
                    "Create concise, exam-ready Study Notes strictly from the provided sources. "
                    "Use clear Markdown headings, bullet points, key definitions in bold, and formulas if present."
                )
            ),
            HumanMessage(content=f"Sources:\n{context}"),
        ]
        wrapped = invoke_llm_with_fallback(
            feature="notes",
            call_fn=lambda llm, _m: llm.invoke(messages),
            provider=provider,
            user_id=user_id,
        )
        content_data = {"markdown": _extract_text_content(wrapped["result"])}

    source_key = wrapped["source_provider"]
    model_name = wrapped["model_name"]

    art_id = None
    if db is not None:
        art_id = db.save_studio_artifact(
            user_id=user_id,
            notebook_id=notebook_id,
            artifact_type=artifact_type,
            title=titles[artifact_type],
            content=content_data,
            doc_ids_hash=doc_hash,
            source_provider=source_key,
            model_name=model_name,
        )

    return {
        "id": art_id,
        "artifact_type": artifact_type,
        "title": titles[artifact_type],
        "content": content_data,
        "source_provider": source_key,
        "model_name": model_name,
        "cached": False,
        "fallback_used": wrapped["fallback_used"],
        "fallback_reason": wrapped["fallback_reason"],
    }

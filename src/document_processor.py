"""PDF and TXT document validation, text extraction, and preprocessing."""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from src.config import (
    MAX_UPLOAD_SIZE_BYTES,
    MAX_UPLOAD_SIZE_MB,
    MIN_DOCUMENT_CHARS,
    SUPPORTED_EXTENSIONS,
)


@dataclass
class ExtractedDocument:
    filename: str
    file_type: str
    file_size_bytes: int
    page_count: Optional[int]
    text: str
    char_count: int
    word_count: int
    sha256_hash: str
    estimated_read_minutes: int


class DocumentProcessingError(ValueError):
    """Raised when an uploaded document fails validation or extraction."""


def clean_extracted_text(raw_text: str) -> str:
    """Normalize whitespace and strip stray control characters while keeping paragraphs."""
    if not raw_text:
        return ""
    # Replace null bytes and non-printable control characters except \n and \t
    text = raw_text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    # Collapse repeated spaces/tabs on a line
    text = re.sub(r"[ \t]+", " ", text)
    # Trim trailing spaces per line
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(lines)
    # Collapse 3+ blank lines to at most 2 newlines
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def validate_file_metadata(filename: str, size_bytes: int) -> Tuple[bool, str]:
    """Validate file extension and size before extraction."""
    if not filename or not filename.strip():
        return False, "Missing filename."
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        return (
            False,
            f"Unsupported file type '{ext or 'unknown'}'. Please upload a PDF (.pdf) or TXT (.txt) file.",
        )
    if size_bytes <= 0:
        return False, "The uploaded file is empty (0 bytes)."
    if size_bytes > MAX_UPLOAD_SIZE_BYTES:
        return (
            False,
            f"File exceeds the maximum allowed size of {MAX_UPLOAD_SIZE_MB} MB.",
        )
    return True, ""


def _extract_pdf_bytes(data: bytes) -> Tuple[str, int]:
    try:
        reader = PdfReader(io.BytesIO(data))
    except PdfReadError as exc:
        raise DocumentProcessingError(
            "Could not read the PDF file. It may be corrupted or invalid."
        ) from exc
    except Exception as exc:
        raise DocumentProcessingError(f"Failed to open PDF file: {exc}") from exc

    if reader.is_encrypted:
        try:
            decrypted = reader.decrypt("")
            if not decrypted:
                raise DocumentProcessingError(
                    "This PDF is password-protected. Please upload an unlocked PDF."
                )
        except DocumentProcessingError:
            raise
        except Exception as exc:
            raise DocumentProcessingError(
                "This PDF is encrypted and cannot be extracted."
            ) from exc

    num_pages = len(reader.pages)
    if num_pages == 0:
        raise DocumentProcessingError("The uploaded PDF contains 0 pages.")

    chunks = []
    for idx, page in enumerate(reader.pages, start=1):
        try:
            page_text = page.extract_text() or ""
        except Exception:
            page_text = ""
        page_text = page_text.strip()
        if page_text:
            chunks.append(f"--- Page {idx} ---\n{page_text}")

    combined = "\n\n".join(chunks).strip()
    if not combined:
        raise DocumentProcessingError(
            "No selectable text was found in this PDF. It may contain scanned images only."
        )
    return combined, num_pages


def _extract_txt_bytes(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DocumentProcessingError(
        "Unable to decode the TXT file. Please save it as UTF-8 text and try again."
    )


def process_uploaded_bytes(filename: str, data: bytes) -> ExtractedDocument:
    """Validate and extract clean text from PDF or TXT raw bytes."""
    ok, err = validate_file_metadata(filename, len(data))
    if not ok:
        raise DocumentProcessingError(err)

    ext = Path(filename).suffix.lower()
    page_count: Optional[int] = None

    if ext == ".pdf":
        raw_text, page_count = _extract_pdf_bytes(data)
        file_type = "pdf"
    else:
        raw_text = _extract_txt_bytes(data)
        file_type = "txt"

    cleaned = clean_extracted_text(raw_text)
    if len(cleaned) < MIN_DOCUMENT_CHARS:
        raise DocumentProcessingError(
            f"Extracted text is too short ({len(cleaned)} characters). "
            f"Please upload a document with at least {MIN_DOCUMENT_CHARS} characters of study content."
        )

    words = len(cleaned.split())
    read_minutes = max(1, round(words / 200))
    sha256_hash = hashlib.sha256(data).hexdigest()

    return ExtractedDocument(
        filename=Path(filename).name,
        file_type=file_type,
        file_size_bytes=len(data),
        page_count=page_count,
        text=cleaned,
        char_count=len(cleaned),
        word_count=words,
        sha256_hash=sha256_hash,
        estimated_read_minutes=read_minutes,
    )


def compute_content_hash(text: str) -> str:
    """Compute a normalized SHA-256 content hash so renamed duplicate uploads share cache."""
    normalized = " ".join((text or "").lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _tokenize_keywords(text: str) -> set[str]:
    stop = {
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
        "have", "has", "had", "not", "but", "into", "over", "under", "about", "what",
        "which", "when", "where", "how", "why", "all", "any", "can", "will", "key",
    }
    return {
        tok
        for tok in re.findall(r"[a-z0-9]{3,}", (text or "").lower())
        if tok not in stop
    }


def compress_document_for_prompt(
    text: str, topic_focus: str = "", max_chars: int = 12000
) -> str:
    """Reduce unnecessary prompt tokens while preserving informative study content.

    - Strips synthetic `--- Page N ---` markers added during PDF extraction.
    - Deduplicates repeated boilerplate lines (e.g., running PDF headers/footers).
    - When `topic_focus` is given, prioritizes paragraphs matching focus keywords
      while preserving their original document order.
    """
    if not text:
        return ""

    # Strip synthetic page separators and collapse blank lines
    cleaned = re.sub(r"(?m)^---\s*Page\s+\d+\s*---\s*$", "", text)
    lines = [line.strip() for line in cleaned.splitlines()]

    # Remove lines repeated 3+ times (common PDF headers/footers/watermarks)
    freq: dict[str, int] = {}
    for ln in lines:
        if len(ln) >= 6:
            low = ln.lower()
            freq[low] = freq.get(low, 0) + 1

    filtered_lines: list[str] = []
    for ln in lines:
        if len(ln) >= 6 and freq.get(ln.lower(), 0) >= 3:
            continue
        filtered_lines.append(ln)

    compact = re.sub(r"\n{3,}", "\n\n", "\n".join(filtered_lines)).strip()
    if len(compact) <= max_chars:
        return compact

    # Prioritize topic-relevant paragraphs when a topic focus is supplied
    keywords = _tokenize_keywords(topic_focus)
    if keywords:
        paragraphs = [p.strip() for p in re.split(r"\n{2,}", compact) if p.strip()]
        scored = []
        for idx, para in enumerate(paragraphs):
            p_tokens = _tokenize_keywords(para)
            overlap = len(keywords & p_tokens)
            # Slight bonus for earlier introductory paragraphs when scores tie
            scored.append((overlap, -idx, idx, para))
        scored.sort(reverse=True)

        chosen_indices: list[int] = []
        total_len = 0
        for overlap, _, idx, para in scored:
            if total_len + len(para) + 2 > max_chars:
                if chosen_indices:
                    continue
                # Even a single oversized paragraph must be trimmed safely
                return truncate_for_context(para, max_chars=max_chars)
            chosen_indices.append(idx)
            total_len += len(para) + 2

        if chosen_indices:
            chosen_indices.sort()
            return "\n\n".join(paragraphs[i] for i in chosen_indices)

    return truncate_for_context(compact, max_chars=max_chars)


def truncate_for_context(text: str, max_chars: int = 12000) -> str:
    """Trim long documents while preserving beginning, middle, and ending context."""
    text = text.strip()
    if len(text) <= max_chars:
        return text
    # Keep 50% start, 25% middle, 25% end to maximize topic coverage
    head_len = int(max_chars * 0.50)
    mid_len = int(max_chars * 0.25)
    tail_len = max_chars - head_len - mid_len - 80
    mid_start = max(head_len, (len(text) - mid_len) // 2)
    return (
        f"{text[:head_len].rstrip()}\n\n"
        "[... middle excerpt selected ...]\n\n"
        f"{text[mid_start : mid_start + mid_len].strip()}\n\n"
        "[... concluding excerpt selected ...]\n\n"
        f"{text[-tail_len:].lstrip()}"
    )


SPARK_SUPPORTED_EXTENSIONS = (".pdf", ".txt", ".pptx", ".docx")


def _extract_pptx_bytes(data: bytes) -> Tuple[str, int]:
    """Extract slide order, titles, body text, and speaker notes from a PPTX file."""
    from pptx import Presentation

    try:
        prs = Presentation(io.BytesIO(data))
    except Exception as exc:
        raise DocumentProcessingError(
            "Could not read the PowerPoint (.pptx) file. It may be corrupted or invalid."
        ) from exc

    slide_count = len(prs.slides)
    if slide_count == 0:
        raise DocumentProcessingError("The uploaded PowerPoint file contains 0 slides.")

    chunks: list[str] = []
    for idx, slide in enumerate(prs.slides, start=1):
        parts: list[str] = [f"--- Slide {idx} ---"]
        title_txt = ""
        if slide.shapes.title and slide.shapes.title.has_text_frame:
            title_txt = slide.shapes.title.text_frame.text.strip()
            if title_txt:
                parts.append(f"Title: {title_txt}")
        for shape in slide.shapes:
            if shape is slide.shapes.title:
                continue
            if getattr(shape, "has_text_frame", False):
                txt = shape.text_frame.text.strip()
                if txt and txt != title_txt:
                    parts.append(txt)
            elif getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    row_txt = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                    if row_txt:
                        parts.append(row_txt)
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes:
                    parts.append(f"Speaker Notes: {notes}")
        except Exception:
            pass
        if len(parts) > 1:
            chunks.append("\n".join(parts))

    combined = "\n\n".join(chunks).strip()
    if not combined:
        raise DocumentProcessingError(
            "No readable text was found in this PowerPoint file."
        )
    return combined, slide_count


def _extract_docx_bytes(data: bytes) -> str:
    """Extract readable paragraphs, headings, and tables from a DOCX file."""
    from docx import Document

    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        raise DocumentProcessingError(
            "Could not read the Word (.docx) file. It may be corrupted or invalid."
        ) from exc

    parts: list[str] = []
    for p in doc.paragraphs:
        txt = p.text.strip()
        if txt:
            parts.append(txt)
    for table in doc.tables:
        for row in table.rows:
            row_txt = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            if row_txt:
                parts.append(row_txt)

    combined = "\n\n".join(parts).strip()
    if not combined:
        raise DocumentProcessingError("No readable text was found in this Word (.docx) file.")
    return combined


def extract_spark_source_bytes(filename: str, data: bytes) -> ExtractedDocument:
    """Extract clean text from PDF, TXT, PPTX, or DOCX bytes for Spark Study."""
    if not filename or not filename.strip():
        raise DocumentProcessingError("Missing filename.")
    ext = Path(filename).suffix.lower()
    if ext not in SPARK_SUPPORTED_EXTENSIONS:
        raise DocumentProcessingError(
            f"Unsupported file type '{ext or 'unknown'}'. Upload PDF, TXT, PPTX, or DOCX."
        )
    if len(data) <= 0:
        raise DocumentProcessingError("The uploaded file is empty (0 bytes).")
    if len(data) > MAX_UPLOAD_SIZE_BYTES:
        raise DocumentProcessingError(
            f"File exceeds the maximum allowed size of {MAX_UPLOAD_SIZE_MB} MB."
        )

    if ext in (".pdf", ".txt"):
        return process_uploaded_bytes(filename, data)

    page_count: Optional[int] = None
    if ext == ".pptx":
        raw_text, page_count = _extract_pptx_bytes(data)
        file_type = "pptx"
    else:
        raw_text = _extract_docx_bytes(data)
        file_type = "docx"

    cleaned = clean_extracted_text(raw_text)
    if len(cleaned) < MIN_DOCUMENT_CHARS:
        raise DocumentProcessingError(
            f"Extracted text is too short ({len(cleaned)} characters). "
            f"Provide at least {MIN_DOCUMENT_CHARS} characters of study content."
        )
    words = len(cleaned.split())
    return ExtractedDocument(
        filename=Path(filename).name,
        file_type=file_type,
        file_size_bytes=len(data),
        page_count=page_count,
        text=cleaned,
        char_count=len(cleaned),
        word_count=words,
        sha256_hash=hashlib.sha256(data).hexdigest(),
        estimated_read_minutes=max(1, round(words / 200)),
    )

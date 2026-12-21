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


def truncate_for_context(text: str, max_chars: int = 24000) -> str:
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

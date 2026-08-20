"""Reference-document chunking by drug/section monograph headers (not fixed windows)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from app.pipeline.parse import ParsedDocument

logger = logging.getLogger(__name__)

# Header heuristics for monograph-style reference docs
_ALL_CAPS_HEADER = re.compile(r"^[A-Z0-9][A-Z0-9 \-/,().]{1,100}$")
_MARKDOWN_HEADER = re.compile(r"^#{1,3}\s+(.+)$")
_LABELED_HEADER = re.compile(
    r"^(?:Drug|Medication|Monograph|Generic Name|Brand Name)\s*[:\-–]\s*(.+)$",
    re.IGNORECASE,
)
_NUMBERED_DRUG = re.compile(r"^\d{1,2}[.)]\s+([A-Z][A-Za-z0-9\- ]{1,60})$")


@dataclass
class ChunkDraft:
    content: str
    section_label: str
    page_number: int | None
    metadata: dict


def _is_header_line(line: str) -> tuple[bool, str | None]:
    text = line.strip()
    if not text or len(text) < 3:
        return False, None
    if len(text) > 120:
        return False, None

    m = _MARKDOWN_HEADER.match(text)
    if m:
        return True, m.group(1).strip()

    m = _LABELED_HEADER.match(text)
    if m:
        return True, m.group(1).strip()

    m = _NUMBERED_DRUG.match(text)
    if m:
        return True, m.group(1).strip()

    # ALL-CAPS short lines (common in monographs), exclude pure page markers
    if text.startswith("[Page "):
        return False, None
    letters = [c for c in text if c.isalpha()]
    if letters and all(c.isupper() for c in letters) and _ALL_CAPS_HEADER.match(text):
        # Avoid treating sentences that happen to be short caps-only as headers poorly —
        # require mostly caps already satisfied; reject if too many lowercase (already none)
        if len(letters) >= 3:
            return True, text.title() if text.isupper() else text

    # Title Case drug-like single line (few words, no period)
    words = text.split()
    if (
        1 <= len(words) <= 6
        and "." not in text
        and words[0][0].isupper()
        and not text.endswith(":")
        and sum(1 for w in words if w[:1].isupper()) >= max(1, len(words) - 1)
    ):
        # Conservative: only if looks like a drug name (no common sentence starters alone)
        starters = {"the", "a", "an", "patient", "this", "these", "note", "see"}
        if words[0].lower() not in starters:
            return True, text

    return False, None


def chunk_reference_document(parsed: ParsedDocument) -> list[ChunkDraft]:
    """
    Split reference text on section/drug headers.
    Falls back to one chunk per page if no headers are detected.
    """
    chunks: list[ChunkDraft] = []
    current_label = "Introduction"
    current_page: int | None = None
    buffer: list[str] = []

    def flush() -> None:
        nonlocal buffer
        body = "\n".join(buffer).strip()
        if body:
            chunks.append(
                ChunkDraft(
                    content=body,
                    section_label=current_label,
                    page_number=current_page,
                    metadata={"kind": "monograph_section"},
                )
            )
        buffer = []

    for page in parsed.pages:
        for raw_line in page.text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            is_header, label = _is_header_line(line)
            if is_header and label:
                flush()
                current_label = label
                current_page = page.page_number
                buffer.append(line)
            else:
                if current_page is None:
                    current_page = page.page_number
                buffer.append(line)
        # Keep page continuity inside a section; do not force flush on page boundary

    flush()

    if not chunks:
        # Fallback: page-level chunks
        for page in parsed.pages:
            text = page.text.strip()
            if text:
                chunks.append(
                    ChunkDraft(
                        content=text,
                        section_label=f"Page {page.page_number}",
                        page_number=page.page_number,
                        metadata={"kind": "page_fallback"},
                    )
                )

    logger.info(
        "Chunked reference into %d sections (filename=%s)",
        len(chunks),
        parsed.filename,
    )
    return chunks

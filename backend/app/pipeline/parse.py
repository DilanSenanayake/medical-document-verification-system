"""Document text extraction with page/section provenance."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from docx import Document as DocxDocument
from docx.oxml.ns import qn
from pypdf import PdfReader

logger = logging.getLogger(__name__)


@dataclass
class PageText:
    page_number: int
    text: str


@dataclass
class ParsedDocument:
    filename: str
    pages: list[PageText] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        parts: list[str] = []
        for page in self.pages:
            body = page.text.strip()
            if not body:
                continue
            parts.append(f"[Page {page.page_number}]\n{body}")
        return "\n\n".join(parts).strip()

    def to_dict(self) -> dict:
        return {
            "filename": self.filename,
            "pages": [asdict(p) for p in self.pages],
            "full_text": self.full_text,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ParsedDocument":
        return cls(
            filename=data.get("filename", ""),
            pages=[PageText(**p) for p in data.get("pages", [])],
        )


def parse_document(path: str | Path) -> ParsedDocument:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Document not found: {path}")

    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _parse_pdf(path)
    if suffix == ".docx":
        return _parse_docx(path)
    raise ValueError(f"Unsupported document type: {suffix}")


def _parse_pdf(path: Path) -> ParsedDocument:
    reader = PdfReader(str(path))
    pages: list[PageText] = []
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        pages.append(PageText(page_number=i, text=text))
    if not any(p.text for p in pages):
        raise ValueError(f"No extractable text in PDF: {path.name}")
    return ParsedDocument(filename=path.name, pages=pages)


def _parse_docx(path: Path) -> ParsedDocument:
    """
    Split DOCX on hard page breaks when present; otherwise treat as a single page.
    Paragraphs are preserved for provenance.
    """
    doc = DocxDocument(str(path))
    pages: list[PageText] = []
    current_parts: list[str] = []
    page_number = 1

    def flush() -> None:
        nonlocal page_number, current_parts
        text = "\n".join(current_parts).strip()
        if text:
            pages.append(PageText(page_number=page_number, text=text))
            page_number += 1
        current_parts = []

    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            current_parts.append(text)

        # Detect explicit page breaks in the paragraph's XML
        for br in para._p.findall(".//" + qn("w:br")):
            if br.get(qn("w:type")) == "page":
                flush()

    flush()

    if not pages:
        # Fallback: concatenate all runs if paragraphs were empty but body exists
        raw = "\n".join(p.text for p in doc.paragraphs if p.text.strip()).strip()
        if not raw:
            raise ValueError(f"No extractable text in DOCX: {path.name}")
        pages = [PageText(page_number=1, text=raw)]

    return ParsedDocument(filename=path.name, pages=pages)


def save_parsed(parsed: ParsedDocument, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(parsed.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")


def load_parsed(path: Path) -> ParsedDocument:
    data = json.loads(path.read_text(encoding="utf-8"))
    return ParsedDocument.from_dict(data)


def normalize_for_match(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def excerpt_in_source(excerpt: str, source: str, min_ratio: float = 0.6) -> bool:
    """
    Grounding check: excerpt should appear in source (substring) or share
    enough contiguous tokens (simple similarity for minor LLM paraphrase).
    """
    if not excerpt or not source:
        return False
    ex = normalize_for_match(excerpt)
    src = normalize_for_match(source)
    if ex in src:
        return True
    # Token overlap fallback for light rephrasing
    ex_tokens = ex.split()
    if len(ex_tokens) < 4:
        return False
    window = max(4, len(ex_tokens) // 2)
    for i in range(0, len(ex_tokens) - window + 1):
        chunk = " ".join(ex_tokens[i : i + window])
        if chunk in src:
            return True
    # Character-level containment ratio of longest common substring is overkill;
    # require at least min_ratio of excerpt words present in source.
    src_set = set(src.split())
    hits = sum(1 for t in ex_tokens if t in src_set)
    return (hits / len(ex_tokens)) >= min_ratio

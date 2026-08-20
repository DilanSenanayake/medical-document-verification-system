"""Primary-document summary generation."""

from __future__ import annotations

import logging

from app.pipeline.llm import chat_completion
from app.pipeline.parse import ParsedDocument

logger = logging.getLogger(__name__)

# Target: ~150–250 words, plain language for a non-specialist reader.
SUMMARY_SYSTEM = """You are a clinical documentation assistant.
Write a plain-language summary of the primary medical document for a patient or caregiver.

Requirements:
- Length: approximately 150–250 words (one short section, not a bullet list).
- Tone: clear, neutral, non-alarmist; no jargon unless you briefly explain it.
- Only include information present in the document. Do not invent diagnoses, advice, or follow-up plans.
- Do not prescribe or recommend actions beyond what the document already states.
- Output plain text only (no markdown headings)."""


def generate_summary(parsed: ParsedDocument) -> str:
    text = parsed.full_text
    if not text:
        raise ValueError("Cannot summarize empty document")
    user = f"Summarize the following document:\n\n{text}"
    summary = chat_completion(SUMMARY_SYSTEM, user, temperature=0.2)
    if not summary.strip():
        raise ValueError("LLM returned an empty summary")
    logger.info("Generated summary (%d chars) for %s", len(summary), parsed.filename)
    return summary.strip()

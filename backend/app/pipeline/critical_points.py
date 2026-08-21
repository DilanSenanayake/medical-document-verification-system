"""Critical points extraction with source grounding."""

from __future__ import annotations

import logging

from pydantic import ValidationError

from app.pipeline.llm import LLMError, chat_completion, extract_json_payload
from app.pipeline.parse import ParsedDocument, excerpt_in_source
from app.schemas.extraction import CriticalPointItem, CriticalPointsResult

logger = logging.getLogger(__name__)

CRITICAL_POINTS_SYSTEM = """You extract critical points a patient should notice from a medical document.

Definition of "critical": items the patient must not miss — timing of a dose, duration limits,
side effects to report immediately, follow-up appointments, or other explicit safety/adherence
instructions written in the document.

Ranking (return in this priority order):
1. Immediate safety (e.g. report bleeding, allergic reaction, stop/hold instructions)
2. Timing / administration constraints (with food, morning vs evening, INR monitoring)
3. Duration limits and stop dates
4. Follow-up appointments and lab checks
Cap at ~8 points; prefer fewer high-priority items over a long checklist.

Rules (hallucination control — mandatory):
- Only surface points that are explicitly present in the source text.
- Do NOT add clinical advice, warnings, or recommendations that are not written in the document.
- Do NOT infer or invent risks, interactions, or follow-up steps.
- For each point, copy a short source_excerpt that appears verbatim (or nearly verbatim) in the document.

Return JSON only in this shape:
{
  "points": [
    {"text": "...", "source_excerpt": "..."}
  ]
}
If there are no critical points, return {"points": []}."""


def extract_critical_points(parsed: ParsedDocument) -> list[CriticalPointItem]:
    text = parsed.full_text
    if not text:
        raise ValueError("Cannot extract critical points from empty document")

    user = f"Document:\n\n{text}\n\nReturn the JSON object now."
    raw = chat_completion(CRITICAL_POINTS_SYSTEM, user, temperature=0.1)

    try:
        payload = extract_json_payload(raw)
        result = CriticalPointsResult.model_validate(payload)
    except (ValidationError, ValueError, TypeError) as exc:
        # One retry with validation feedback
        logger.warning("Critical points validation failed; retrying once: %s", exc)
        retry_user = (
            f"Document:\n\n{text}\n\n"
            f"Your previous output failed validation: {exc}\n"
            "Return corrected JSON only matching the required schema."
        )
        raw = chat_completion(CRITICAL_POINTS_SYSTEM, retry_user, temperature=0.0)
        try:
            payload = extract_json_payload(raw)
            result = CriticalPointsResult.model_validate(payload)
        except (ValidationError, ValueError, TypeError) as exc2:
            raise LLMError(f"Critical points extraction failed validation: {exc2}") from exc2

    grounded: list[CriticalPointItem] = []
    for point in result.points:
        if excerpt_in_source(point.source_excerpt, text):
            grounded.append(point)
        else:
            logger.warning(
                "Dropping ungrounded critical point (excerpt not in source): %s",
                point.text[:80],
            )

    return grounded

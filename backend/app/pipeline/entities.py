"""Structured medication entity extraction with Pydantic validation + one retry."""

from __future__ import annotations

import logging

from pydantic import ValidationError

from app.pipeline.llm import LLMError, chat_completion, extract_json_payload
from app.pipeline.parse import ParsedDocument
from app.schemas.extraction import MedicationEntity, MedicationExtractionResult

logger = logging.getLogger(__name__)

ENTITY_SYSTEM = """You extract prescribed medications from a clinical / primary medical document.

Return JSON only:
{
  "medications": [
    {
      "drug_name": "string (required)",
      "dose": "string or null",
      "unit": "string or null (e.g. mg, mcg, mL)",
      "route": "string or null (e.g. oral, IV, topical)",
      "frequency": "string or null",
      "duration": "string or null",
      "indication": "string or null",
      "source_page": integer or null
    }
  ]
}

Rules:
- Only include medications explicitly mentioned in the document.
- Use source_page from the [Page N] markers when available.
- If a field is not stated, use null (do not invent values).
- drug_name is required and must not be empty.
- Return {"medications": []} if none are found."""


def extract_medications(parsed: ParsedDocument) -> list[MedicationEntity]:
    text = parsed.full_text
    if not text:
        raise ValueError("Cannot extract entities from empty document")

    user = f"Document:\n\n{text}\n\nReturn the JSON object now."
    raw = chat_completion(ENTITY_SYSTEM, user, temperature=0.1)

    try:
        return _validate_medications(raw)
    except (ValidationError, ValueError, TypeError) as exc:
        logger.warning("Entity extraction validation failed; retrying once: %s", exc)
        retry_user = (
            f"Document:\n\n{text}\n\n"
            f"Your previous output failed validation: {exc}\n"
            "Return corrected JSON only. Every medication must include drug_name; "
            "other fields may be null."
        )
        raw = chat_completion(ENTITY_SYSTEM, retry_user, temperature=0.0)
        try:
            return _validate_medications(raw)
        except (ValidationError, ValueError, TypeError) as exc2:
            # Fail the stage explicitly — do not swallow
            raise LLMError(
                f"Entity extraction failed schema validation after retry: {exc2}"
            ) from exc2


def _validate_medications(raw: str) -> list[MedicationEntity]:
    payload = extract_json_payload(raw)
    # Allow bare list as a convenience
    if isinstance(payload, list):
        payload = {"medications": payload}
    result = MedicationExtractionResult.model_validate(payload)
    return result.medications

"""Per-entity RAG verification against reference monographs."""

from __future__ import annotations

import logging
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.models.entity import ExtractedEntity
from app.models.verification import Verification, VerificationStatus
from app.pipeline.llm import LLMError, chat_completion, extract_json_payload
from app.pipeline.retrieve import (
    RETRIEVAL_RELEVANCE_THRESHOLD,
    RetrievedChunk,
    filter_by_threshold,
    retrieve_chunks_for_entity,
)

logger = logging.getLogger(__name__)

# Re-export for README / imports
__all__ = [
    "RETRIEVAL_RELEVANCE_THRESHOLD",
    "verify_entities_for_job",
]


class VerificationLLMResult(BaseModel):
    status: Literal["supported", "contradicted", "unsupported"]
    explanation: str = Field(..., min_length=1)
    conflicting_parameters: list[str] = Field(default_factory=list)
    cited_chunk_index: Optional[int] = None
    confidence: Optional[float] = None


VERIFY_SYSTEM = """You are a clinical reference checker. Compare ONE prescribed medication
against retrieved reference monograph passages.

Classify as exactly one of:
- supported: dose, frequency, duration, route, and timing are consistent with the reference
- contradicted: the drug is discussed but one or more parameters conflict with the reference
- unsupported: the passages do not contain enough information to judge this prescription

Rules:
- Do NOT classify supported merely because the drug name appears.
- Compare dose, unit, route, frequency, duration, and timing/indication when present.
- If contradicted, list the conflicting parameter names in conflicting_parameters
  (e.g. ["dose", "frequency"]).
- cited_chunk_index is a 0-based index into the provided passages (or null).
- Output JSON only:
{
  "status": "supported|contradicted|unsupported",
  "explanation": "...",
  "conflicting_parameters": ["dose"],
  "cited_chunk_index": 0,
  "confidence": 0.0
}"""


def _entity_blob(entity: ExtractedEntity) -> str:
    return (
        f"drug_name={entity.drug_name}\n"
        f"dose={entity.dose}\n"
        f"unit={entity.unit}\n"
        f"route={entity.route}\n"
        f"frequency={entity.frequency}\n"
        f"duration={entity.duration}\n"
        f"indication={entity.indication}\n"
        f"source_page={entity.source_page}"
    )


def _passages_blob(retrieved: list[RetrievedChunk]) -> str:
    parts: list[str] = []
    for i, item in enumerate(retrieved):
        c = item.chunk
        parts.append(
            f"[{i}] section={c.section_label!r} page={c.page_number} "
            f"similarity={item.similarity:.3f}\n{c.content}"
        )
    return "\n\n".join(parts)


def _llm_verify(entity: ExtractedEntity, retrieved: list[RetrievedChunk]) -> VerificationLLMResult:
    user = (
        f"Prescribed medication:\n{_entity_blob(entity)}\n\n"
        f"Reference passages:\n{_passages_blob(retrieved)}\n\n"
        "Return JSON now."
    )
    raw = chat_completion(VERIFY_SYSTEM, user, temperature=0.0)
    try:
        return VerificationLLMResult.model_validate(extract_json_payload(raw))
    except (ValidationError, ValueError, TypeError) as exc:
        logger.warning("Verification JSON invalid; retrying once: %s", exc)
        retry = (
            f"{user}\n\nPrevious output failed validation: {exc}\n"
            "Return corrected JSON only."
        )
        raw = chat_completion(VERIFY_SYSTEM, retry, temperature=0.0)
        try:
            return VerificationLLMResult.model_validate(extract_json_payload(raw))
        except (ValidationError, ValueError, TypeError) as exc2:
            raise LLMError(f"Verification LLM output invalid after retry: {exc2}") from exc2


def verify_one_entity(
    db: Session,
    entity: ExtractedEntity,
    reference_document_id: uuid.UUID,
) -> Verification:
    retrieved = retrieve_chunks_for_entity(
        db,
        reference_document_id=reference_document_id,
        drug_name=entity.drug_name,
        dose=entity.dose,
        unit=entity.unit,
        route=entity.route,
        frequency=entity.frequency,
        duration=entity.duration,
        indication=entity.indication,
    )
    relevant = filter_by_threshold(retrieved, RETRIEVAL_RELEVANCE_THRESHOLD)

    if not relevant:
        best = retrieved[0].similarity if retrieved else 0.0
        explanation = (
            "No supporting passage found above the relevance threshold "
            f"({RETRIEVAL_RELEVANCE_THRESHOLD:.2f}). "
            f"Best cosine similarity was {best:.3f}. "
            "Marked unsupported rather than guessing."
        )
        return Verification(
            id=uuid.uuid4(),
            entity_id=entity.id,
            status=VerificationStatus.unsupported,
            explanation=explanation,
            cited_chunk_id=None,
            confidence=best if retrieved else 0.0,
        )

    result = _llm_verify(entity, relevant)
    cited_id = None
    if result.cited_chunk_index is not None and 0 <= result.cited_chunk_index < len(relevant):
        cited_id = relevant[result.cited_chunk_index].chunk.id
    else:
        cited_id = relevant[0].chunk.id

    status = VerificationStatus(result.status)
    explanation = result.explanation
    if status == VerificationStatus.contradicted and result.conflicting_parameters:
        explanation = (
            f"{explanation} Conflicting parameters: "
            + ", ".join(result.conflicting_parameters)
            + "."
        )

    return Verification(
        id=uuid.uuid4(),
        entity_id=entity.id,
        status=status,
        explanation=explanation,
        cited_chunk_id=cited_id,
        confidence=result.confidence if result.confidence is not None else relevant[0].similarity,
    )


def verify_entities_for_job(
    db: Session,
    *,
    job_id: uuid.UUID,
    reference_document_id: uuid.UUID,
) -> int:
    entities = (
        db.query(ExtractedEntity).filter(ExtractedEntity.job_id == job_id).all()
    )
    # Clear prior verifications for these entities
    entity_ids = [e.id for e in entities]
    if entity_ids:
        db.query(Verification).filter(Verification.entity_id.in_(entity_ids)).delete(
            synchronize_session=False
        )
        db.commit()

    count = 0
    for entity in entities:
        verification = verify_one_entity(db, entity, reference_document_id)
        db.add(verification)
        db.commit()
        count += 1
        logger.info(
            "verified job_id=%s drug=%s status=%s",
            job_id,
            entity.drug_name,
            verification.status.value,
        )
    return count

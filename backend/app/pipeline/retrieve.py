"""pgvector top-k retrieval for medication verification."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.reference_chunk import ReferenceChunk
from app.pipeline.embed import embed_query

logger = logging.getLogger(__name__)

RETRIEVAL_TOP_K = 3

# Cosine similarity = 1 - cosine_distance. Below this, we refuse to let the LLM guess.
# 0.45 is intentionally moderate for bge-small local embeddings (typically lower absolute
# scores than OpenAI text-embedding-3-small). Chosen so clearly related monographs pass
# while unrelated noise is filtered; tune upward if false supports appear.
RETRIEVAL_RELEVANCE_THRESHOLD = 0.45


@dataclass
class RetrievedChunk:
    chunk: ReferenceChunk
    similarity: float


def entity_query_text(
    *,
    drug_name: str,
    dose: str | None,
    unit: str | None,
    route: str | None,
    frequency: str | None,
    duration: str | None,
    indication: str | None,
) -> str:
    parts = [drug_name]
    if dose or unit:
        parts.append(" ".join(x for x in [dose, unit] if x))
    if route:
        parts.append(f"route {route}")
    if frequency:
        parts.append(f"frequency {frequency}")
    if duration:
        parts.append(f"duration {duration}")
    if indication:
        parts.append(f"indication {indication}")
    return " | ".join(parts)


def retrieve_chunks_for_entity(
    db: Session,
    *,
    reference_document_id: uuid.UUID,
    drug_name: str,
    dose: str | None = None,
    unit: str | None = None,
    route: str | None = None,
    frequency: str | None = None,
    duration: str | None = None,
    indication: str | None = None,
    top_k: int = RETRIEVAL_TOP_K,
) -> list[RetrievedChunk]:
    query = entity_query_text(
        drug_name=drug_name,
        dose=dose,
        unit=unit,
        route=route,
        frequency=frequency,
        duration=duration,
        indication=indication,
    )
    query_vec = embed_query(query)

    distance = ReferenceChunk.embedding.cosine_distance(query_vec)
    rows = db.execute(
        select(ReferenceChunk, distance.label("distance"))
        .where(
            ReferenceChunk.reference_document_id == reference_document_id,
            ReferenceChunk.embedding.is_not(None),
        )
        .order_by(distance)
        .limit(top_k)
    ).all()

    results: list[RetrievedChunk] = []
    for chunk, dist in rows:
        similarity = 1.0 - float(dist)
        results.append(RetrievedChunk(chunk=chunk, similarity=similarity))

    logger.info(
        "retrieve drug=%s top_k=%d best_sim=%.3f",
        drug_name,
        len(results),
        results[0].similarity if results else -1.0,
    )
    return results


def filter_by_threshold(
    retrieved: list[RetrievedChunk],
    threshold: float = RETRIEVAL_RELEVANCE_THRESHOLD,
) -> list[RetrievedChunk]:
    return [r for r in retrieved if r.similarity >= threshold]

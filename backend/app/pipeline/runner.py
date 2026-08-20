"""Per-stage pipeline runners used by the Celery worker."""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.entity import ExtractedEntity
from app.models.job import Job
from app.models.reference_chunk import ReferenceChunk
from app.models.summary import CriticalPoint, Summary
from app.pipeline.chunk import chunk_reference_document
from app.pipeline.critical_points import extract_critical_points
from app.pipeline.embed import embed_texts
from app.pipeline.entities import extract_medications
from app.pipeline.parse import ParsedDocument, load_parsed, parse_document, save_parsed
from app.pipeline.summarize import generate_summary
from app.pipeline.verify import verify_entities_for_job

logger = logging.getLogger(__name__)


@dataclass
class PipelineContext:
    job_id: uuid.UUID
    primary_path: str
    reference_path: str
    primary_document_id: uuid.UUID
    reference_document_id: uuid.UUID
    reference_content_hash: str
    parsed_primary: ParsedDocument | None = None
    parsed_cache_path: Path | None = None
    extras: dict = field(default_factory=dict)


def build_context(db: Session, job: Job) -> PipelineContext:
    primary = db.get(Document, job.primary_document_id)
    reference = db.get(Document, job.reference_document_id)
    if primary is None or reference is None:
        raise RuntimeError("Job documents missing")

    cache = Path(primary.storage_path).parent / "parsed_primary.json"
    parsed = None
    if cache.exists():
        try:
            parsed = load_parsed(cache)
        except Exception:
            logger.warning("Could not load parsed cache at %s", cache)

    return PipelineContext(
        job_id=job.id,
        primary_path=primary.storage_path,
        reference_path=reference.storage_path,
        primary_document_id=primary.id,
        reference_document_id=reference.id,
        reference_content_hash=reference.content_hash,
        parsed_primary=parsed,
        parsed_cache_path=cache,
    )


def run_stage(db: Session, stage_name: str, ctx: PipelineContext, fail_stage: str | None) -> None:
    if fail_stage and fail_stage == stage_name:
        raise RuntimeError(f"Artificial failure at stage '{stage_name}' (FAIL_STAGE env)")

    handlers = {
        "parsed": _stage_parsed,
        "chunked": _stage_chunked,
        "embedded": _stage_embedded,
        "summarized": _stage_summarized,
        "key points extracted": _stage_critical_points,
        "entities extracted": _stage_entities,
        "verified": _stage_verified,
        "done": _stage_stub,
    }
    handler = handlers.get(stage_name)
    if handler is None:
        raise RuntimeError(f"Unknown stage: {stage_name}")
    handler(db, ctx)


def _stage_stub(db: Session, ctx: PipelineContext) -> None:
    time.sleep(0.2)


def _stage_parsed(db: Session, ctx: PipelineContext) -> None:
    parsed = parse_document(ctx.primary_path)
    ctx.parsed_primary = parsed
    if ctx.parsed_cache_path:
        save_parsed(parsed, ctx.parsed_cache_path)
    logger.info(
        "Parsed primary job_id=%s pages=%d chars=%d",
        ctx.job_id,
        len(parsed.pages),
        len(parsed.full_text),
    )


def _require_parsed(ctx: PipelineContext) -> ParsedDocument:
    if ctx.parsed_primary is None:
        if ctx.parsed_cache_path and ctx.parsed_cache_path.exists():
            ctx.parsed_primary = load_parsed(ctx.parsed_cache_path)
        else:
            ctx.parsed_primary = parse_document(ctx.primary_path)
    return ctx.parsed_primary


def _reference_already_chunked(db: Session, reference_document_id: uuid.UUID) -> bool:
    row = db.execute(
        select(ReferenceChunk.id).where(
            ReferenceChunk.reference_document_id == reference_document_id
        ).limit(1)
    ).first()
    return row is not None


def _copy_chunks_from_hash_cache(db: Session, ctx: PipelineContext) -> bool:
    """Reuse chunks from another document with the same content_hash (cache)."""
    from app.models.document import DocumentKind

    siblings = db.execute(
        select(Document.id).where(
            Document.content_hash == ctx.reference_content_hash,
            Document.kind == DocumentKind.reference,
            Document.id != ctx.reference_document_id,
        )
    ).scalars().all()

    for sibling_id in siblings:
        source_chunks = (
            db.execute(
                select(ReferenceChunk).where(ReferenceChunk.reference_document_id == sibling_id)
            )
            .scalars()
            .all()
        )
        if not source_chunks:
            continue
        if not any(c.embedding is not None for c in source_chunks):
            continue
        for src in source_chunks:
            db.add(
                ReferenceChunk(
                    id=uuid.uuid4(),
                    reference_document_id=ctx.reference_document_id,
                    content=src.content,
                    embedding=src.embedding,
                    section_label=src.section_label,
                    page_number=src.page_number,
                    metadata_=src.metadata_,
                )
            )
        db.commit()
        logger.info(
            "Reused %d cached chunks from content_hash=%s onto doc=%s",
            len(source_chunks),
            ctx.reference_content_hash[:12],
            ctx.reference_document_id,
        )
        return True
    return False


def _stage_chunked(db: Session, ctx: PipelineContext) -> None:
    if _reference_already_chunked(db, ctx.reference_document_id):
        logger.info("Chunk cache hit for reference_document_id=%s", ctx.reference_document_id)
        return

    if _copy_chunks_from_hash_cache(db, ctx):
        return

    parsed_ref = parse_document(ctx.reference_path)
    drafts = chunk_reference_document(parsed_ref)
    for draft in drafts:
        db.add(
            ReferenceChunk(
                id=uuid.uuid4(),
                reference_document_id=ctx.reference_document_id,
                content=draft.content,
                embedding=None,
                section_label=draft.section_label,
                page_number=draft.page_number,
                metadata_=draft.metadata,
            )
        )
    db.commit()
    logger.info(
        "Stored %d reference chunks for doc=%s",
        len(drafts),
        ctx.reference_document_id,
    )


def _stage_embedded(db: Session, ctx: PipelineContext) -> None:
    chunks = (
        db.execute(
            select(ReferenceChunk).where(
                ReferenceChunk.reference_document_id == ctx.reference_document_id
            )
        )
        .scalars()
        .all()
    )
    if not chunks:
        raise RuntimeError("No reference chunks to embed — chunked stage produced nothing")

    pending = [c for c in chunks if c.embedding is None]
    if not pending:
        logger.info("Embed cache hit for reference_document_id=%s", ctx.reference_document_id)
        return

    vectors = embed_texts([c.content for c in pending])
    for chunk, vec in zip(pending, vectors):
        chunk.embedding = vec
    db.commit()
    logger.info(
        "Embedded %d/%d chunks for doc=%s",
        len(pending),
        len(chunks),
        ctx.reference_document_id,
    )


def _stage_summarized(db: Session, ctx: PipelineContext) -> None:
    parsed = _require_parsed(ctx)
    logger.info("journey=extract job_id=%s step=summarize chars=%d", ctx.job_id, len(parsed.full_text))
    summary_text = generate_summary(parsed)
    db.query(Summary).filter(Summary.job_id == ctx.job_id).delete()
    db.add(Summary(id=uuid.uuid4(), job_id=ctx.job_id, summary_text=summary_text))
    db.commit()


def _stage_critical_points(db: Session, ctx: PipelineContext) -> None:
    parsed = _require_parsed(ctx)
    logger.info("journey=extract job_id=%s step=critical_points", ctx.job_id)
    points = extract_critical_points(parsed)
    db.query(CriticalPoint).filter(CriticalPoint.job_id == ctx.job_id).delete()
    for point in points:
        db.add(
            CriticalPoint(
                id=uuid.uuid4(),
                job_id=ctx.job_id,
                text=point.text,
                source_excerpt=point.source_excerpt,
            )
        )
    db.commit()
    logger.info("Stored %d critical points for job_id=%s", len(points), ctx.job_id)


def _stage_entities(db: Session, ctx: PipelineContext) -> None:
    parsed = _require_parsed(ctx)
    logger.info("journey=extract job_id=%s step=entities", ctx.job_id)
    meds = extract_medications(parsed)
    db.query(ExtractedEntity).filter(ExtractedEntity.job_id == ctx.job_id).delete()
    for med in meds:
        db.add(
            ExtractedEntity(
                id=uuid.uuid4(),
                job_id=ctx.job_id,
                drug_name=med.drug_name,
                dose=med.dose,
                unit=med.unit,
                route=med.route,
                frequency=med.frequency,
                duration=med.duration,
                indication=med.indication,
                source_page=med.source_page,
            )
        )
    db.commit()
    logger.info("Stored %d entities for job_id=%s", len(meds), ctx.job_id)


def _stage_verified(db: Session, ctx: PipelineContext) -> None:
    logger.info(
        "journey=retrieve_verify job_id=%s reference_doc=%s",
        ctx.job_id,
        ctx.reference_document_id,
    )
    count = verify_entities_for_job(
        db,
        job_id=ctx.job_id,
        reference_document_id=ctx.reference_document_id,
    )
    logger.info("Verification complete job_id=%s entities=%d", ctx.job_id, count)

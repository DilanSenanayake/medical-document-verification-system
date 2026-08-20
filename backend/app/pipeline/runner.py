"""Per-stage pipeline runners used by the Celery worker."""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.entity import ExtractedEntity
from app.models.job import Job
from app.models.summary import CriticalPoint, Summary
from app.pipeline.critical_points import extract_critical_points
from app.pipeline.entities import extract_medications
from app.pipeline.parse import ParsedDocument, load_parsed, parse_document, save_parsed
from app.pipeline.summarize import generate_summary

logger = logging.getLogger(__name__)


@dataclass
class PipelineContext:
    job_id: uuid.UUID
    primary_path: str
    reference_path: str
    parsed_primary: ParsedDocument | None = None
    parsed_cache_path: Path | None = None
    # reserved for Step 4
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
        parsed_primary=parsed,
        parsed_cache_path=cache,
    )


def run_stage(db: Session, stage_name: str, ctx: PipelineContext, fail_stage: str | None) -> None:
    if fail_stage and fail_stage == stage_name:
        raise RuntimeError(f"Artificial failure at stage '{stage_name}' (FAIL_STAGE env)")

    handlers = {
        "parsed": _stage_parsed,
        "chunked": _stage_stub,
        "embedded": _stage_stub,
        "summarized": _stage_summarized,
        "key points extracted": _stage_critical_points,
        "entities extracted": _stage_entities,
        "verified": _stage_stub,
        "done": _stage_stub,
    }
    handler = handlers.get(stage_name)
    if handler is None:
        raise RuntimeError(f"Unknown stage: {stage_name}")
    handler(db, ctx)


def _stage_stub(db: Session, ctx: PipelineContext) -> None:
    time.sleep(0.3)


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


def _stage_summarized(db: Session, ctx: PipelineContext) -> None:
    parsed = _require_parsed(ctx)
    summary_text = generate_summary(parsed)
    # Replace any prior summary for this job (re-runs)
    db.query(Summary).filter(Summary.job_id == ctx.job_id).delete()
    db.add(Summary(id=uuid.uuid4(), job_id=ctx.job_id, summary_text=summary_text))
    db.commit()


def _stage_critical_points(db: Session, ctx: PipelineContext) -> None:
    parsed = _require_parsed(ctx)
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

"""
Job routes — snapshot + SSE stream. Ownership enforced via user_id filter.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import AsyncGenerator, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user
from app.core.security import decode_access_token
from app.db.session import AsyncSessionLocal, get_db
from app.models.document import Document
from app.models.entity import ExtractedEntity
from app.models.job import Job, JobStatus
from app.models.reference_chunk import ReferenceChunk
from app.models.summary import CriticalPoint, Summary
from app.models.user import User
from app.models.verification import Verification
from app.pipeline.stages import PIPELINE_STAGES
from app.schemas.jobs import (
    CriticalPointBrief,
    DocumentBrief,
    EntityBrief,
    JobResponse,
    StageResponse,
    SummaryBrief,
    VerificationBrief,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/jobs", tags=["jobs"])

SSE_POLL_INTERVAL_SECONDS = 0.5
TERMINAL_STATUSES = {JobStatus.done, JobStatus.failed}

_optional_bearer = HTTPBearer(auto_error=False)


async def get_current_user_optional(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_optional_bearer),
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    if credentials is None:
        return None
    user_id_str = decode_access_token(credentials.credentials)
    if not user_id_str:
        return None
    try:
        user_id = uuid.UUID(user_id_str)
    except ValueError:
        return None
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


def _sort_stages(stages) -> list:
    order = {name: i for i, name in enumerate(PIPELINE_STAGES)}
    return sorted(stages, key=lambda s: order.get(s.stage_name, 999))


async def _load_job_for_user(db: AsyncSession, job_id: uuid.UUID, user_id: uuid.UUID) -> Optional[Job]:
    result = await db.execute(
        select(Job)
        .where(Job.id == job_id, Job.user_id == user_id)
        .options(selectinload(Job.stages))
    )
    return result.scalar_one_or_none()


async def _build_job_response(db: AsyncSession, job: Job) -> JobResponse:
    from pathlib import Path

    from app.pipeline.parse import load_parsed, parse_document

    primary = await db.get(Document, job.primary_document_id)
    reference = await db.get(Document, job.reference_document_id)
    stages = _sort_stages(job.stages or [])

    summary_row = (
        await db.execute(select(Summary).where(Summary.job_id == job.id))
    ).scalar_one_or_none()
    points = (
        await db.execute(select(CriticalPoint).where(CriticalPoint.job_id == job.id))
    ).scalars().all()
    entities = (
        await db.execute(select(ExtractedEntity).where(ExtractedEntity.job_id == job.id))
    ).scalars().all()

    entity_briefs: list[EntityBrief] = []
    for e in entities:
        ver = (
            await db.execute(select(Verification).where(Verification.entity_id == e.id))
        ).scalar_one_or_none()
        v_brief = None
        if ver:
            passage = None
            section = None
            page_num = None
            if ver.cited_chunk_id:
                chunk = await db.get(ReferenceChunk, ver.cited_chunk_id)
                if chunk:
                    passage = chunk.content
                    section = chunk.section_label
                    page_num = chunk.page_number
            v_brief = VerificationBrief(
                id=ver.id,
                status=ver.status.value if hasattr(ver.status, "value") else str(ver.status),
                explanation=ver.explanation,
                confidence=ver.confidence,
                cited_chunk_id=ver.cited_chunk_id,
                cited_passage=passage,
                cited_section_label=section,
                cited_page_number=page_num,
            )
        entity_briefs.append(
            EntityBrief(
                id=e.id,
                drug_name=e.drug_name,
                dose=e.dose,
                unit=e.unit,
                route=e.route,
                frequency=e.frequency,
                duration=e.duration,
                indication=e.indication,
                source_page=e.source_page,
                verification=v_brief,
            )
        )

    primary_text: str | None = None
    if primary:
        cache = Path(primary.storage_path).parent / "parsed_primary.json"
        try:
            if cache.exists():
                primary_text = load_parsed(cache).full_text
            elif Path(primary.storage_path).exists():
                primary_text = parse_document(primary.storage_path).full_text
        except Exception:
            logger.warning("Could not load primary text for job_id=%s", job.id)

    return JobResponse(
        id=job.id,
        status=job.status.value if hasattr(job.status, "value") else str(job.status),
        created_at=job.created_at,
        primary_document=DocumentBrief(
            id=primary.id,
            filename=primary.filename,
            kind=primary.kind.value if hasattr(primary.kind, "value") else str(primary.kind),
        )
        if primary
        else None,
        reference_document=DocumentBrief(
            id=reference.id,
            filename=reference.filename,
            kind=reference.kind.value if hasattr(reference.kind, "value") else str(reference.kind),
        )
        if reference
        else None,
        stages=[
            StageResponse(
                id=s.id,
                stage_name=s.stage_name,
                status=s.status.value if hasattr(s.status, "value") else str(s.status),
                started_at=s.started_at,
                finished_at=s.finished_at,
                error_message=s.error_message,
            )
            for s in stages
        ],
        summary=SummaryBrief(summary_text=summary_row.summary_text) if summary_row else None,
        critical_points=[CriticalPointBrief.model_validate(p) for p in points],
        entities=entity_briefs,
        primary_text=primary_text,
    )


async def _resolve_user_for_stream(token: Optional[str], db: AsyncSession) -> User:
    """EventSource cannot set Authorization headers — accept ?token= as well."""
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing token")
    user_id_str = decode_access_token(token)
    if not user_id_str:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    try:
        user_id = uuid.UUID(user_id_str)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token subject")
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user


@router.get("/{job_id}", response_model=JobResponse)
async def get_job(
    job_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JobResponse:
    """Full job status snapshot (DB-backed — safe across page refresh)."""
    job = await _load_job_for_user(db, job_id, current_user.id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return await _build_job_response(db, job)


@router.get("/{job_id}/stream")
async def stream_job(
    job_id: uuid.UUID,
    token: Optional[str] = Query(None, description="JWT for EventSource clients"),
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """
    SSE stream of job stage updates. Polls DB every 0.5s until job reaches done/failed.
    Auth via Bearer header OR ?token= query (EventSource cannot set headers).
    """
    user = current_user
    if user is None:
        user = await _resolve_user_for_stream(token, db)

    job = await _load_job_for_user(db, job_id, user.id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    user_id = user.id

    async def event_generator() -> AsyncGenerator[str, None]:
        last_payload: Optional[str] = None
        while True:
            async with AsyncSessionLocal() as session:
                job_row = await _load_job_for_user(session, job_id, user_id)
                if job_row is None:
                    yield f"event: error\ndata: {json.dumps({'detail': 'Job not found'})}\n\n"
                    break

                response = await _build_job_response(session, job_row)
                payload = response.model_dump_json()

                if payload != last_payload:
                    yield f"event: job\ndata: {payload}\n\n"
                    last_payload = payload

                if job_row.status in TERMINAL_STATUSES:
                    yield f"event: complete\ndata: {payload}\n\n"
                    break

            await asyncio.sleep(SSE_POLL_INTERVAL_SECONDS)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

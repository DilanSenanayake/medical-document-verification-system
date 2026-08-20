"""Document upload — creates documents + job + stages atomically, then enqueues Celery."""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.document import Document, DocumentKind
from app.models.job import Job, JobStage, JobStatus, StageStatus
from app.models.user import User
from app.pipeline.stages import PIPELINE_STAGES
from app.schemas.jobs import UploadResponse
from app.worker.tasks import process_job

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])

ALLOWED_EXTENSIONS = {".pdf", ".docx"}
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/octet-stream",  # browsers sometimes send this for docx
}


def _validate_file(file: UploadFile, label: str) -> str:
    if not file.filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{label}: missing filename")
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{label}: only PDF and DOCX are allowed (got {ext or 'unknown'})",
        )
    if file.content_type and file.content_type not in ALLOWED_CONTENT_TYPES:
        # Soft check — extension is authoritative; warn via log only if weird type
        logger.warning("%s content_type=%s for %s", label, file.content_type, file.filename)
    return ext


async def _read_and_hash(file: UploadFile) -> tuple[bytes, str]:
    data = await file.read()
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{file.filename}: empty file")
    digest = hashlib.sha256(data).hexdigest()
    return data, digest


def _write_file(data: bytes, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_documents(
    primary: UploadFile = File(..., description="Primary document (PDF or DOCX)"),
    reference: UploadFile = File(..., description="Reference document (PDF or DOCX)"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UploadResponse:
    """
    Accept primary + reference files, persist documents + job + stages in one DB
    transaction, enqueue Celery, return job_id immediately (never blocks on pipeline).
    """
    _validate_file(primary, "primary")
    _validate_file(reference, "reference")

    primary_bytes, primary_hash = await _read_and_hash(primary)
    reference_bytes, reference_hash = await _read_and_hash(reference)

    job_id = uuid.uuid4()
    primary_id = uuid.uuid4()
    reference_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    upload_root = Path(settings.UPLOAD_DIR) / str(current_user.id) / str(job_id)
    primary_name = Path(primary.filename or "primary").name
    reference_name = Path(reference.filename or "reference").name
    primary_path = upload_root / f"primary_{primary_name}"
    reference_path = upload_root / f"reference_{reference_name}"

    written_paths: list[Path] = []
    try:
        _write_file(primary_bytes, primary_path)
        written_paths.append(primary_path)
        _write_file(reference_bytes, reference_path)
        written_paths.append(reference_path)

        # --- Single DB transaction: documents + job + stages ---
        primary_doc = Document(
            id=primary_id,
            user_id=current_user.id,
            kind=DocumentKind.primary,
            filename=primary_name,
            storage_path=str(primary_path),
            content_hash=primary_hash,
            uploaded_at=now,
        )
        reference_doc = Document(
            id=reference_id,
            user_id=current_user.id,
            kind=DocumentKind.reference,
            filename=reference_name,
            storage_path=str(reference_path),
            content_hash=reference_hash,
            uploaded_at=now,
        )
        job = Job(
            id=job_id,
            user_id=current_user.id,
            primary_document_id=primary_id,
            reference_document_id=reference_id,
            status=JobStatus.pending,
            created_at=now,
        )
        stages = [
            JobStage(
                id=uuid.uuid4(),
                job_id=job_id,
                stage_name=name,
                status=StageStatus.pending,
            )
            for name in PIPELINE_STAGES
        ]

        db.add_all([primary_doc, reference_doc, job, *stages])
        await db.commit()
    except Exception:
        await db.rollback()
        for path in written_paths:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        logger.exception("Upload transaction failed for user=%s", current_user.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to persist upload; rolled back",
        )

    # Enqueue AFTER commit so the worker never sees a missing job row
    try:
        process_job.delay(str(job_id))
    except Exception as exc:
        logger.exception("Celery enqueue failed for job_id=%s", job_id)
        # Mark job failed so it doesn't hang in pending
        from sqlalchemy import select

        result = await db.execute(select(Job).where(Job.id == job_id))
        failed_job = result.scalar_one()
        failed_job.status = JobStatus.failed
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Job persisted but worker enqueue failed: {exc}",
        )

    logger.info(
        "journey=ingest job_id=%s user_id=%s primary=%s reference=%s",
        job_id,
        current_user.id,
        primary_name,
        reference_name,
    )
    return UploadResponse(job_id=job_id)

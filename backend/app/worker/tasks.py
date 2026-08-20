"""
Celery pipeline — advances a job through all stages (parse → RAG verify).
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.sync_session import SyncSessionLocal
from app.models.job import Job, JobStage, JobStatus, StageStatus
from app.pipeline.runner import build_context, run_stage
from app.pipeline.stages import PIPELINE_STAGES
from app.worker.celery_app import celery_app

logger = logging.getLogger(__name__)

FAIL_STAGE = os.getenv("FAIL_STAGE", "").strip() or None


def _now() -> datetime:
    return datetime.now(timezone.utc)


@celery_app.task(name="process_job", bind=True, max_retries=0)
def process_job(self, job_id: str) -> dict:
    """
    Advance job through PIPELINE_STAGES in order.
    Traceable log line at each stage boundary for ingest → extract → retrieve → verify.
    """
    jid = uuid.UUID(job_id)
    logger.info("journey=start job_id=%s", job_id)

    with SyncSessionLocal() as db:
        job = db.execute(select(Job).where(Job.id == jid)).scalar_one_or_none()
        if job is None:
            logger.error("journey=abort job_id=%s reason=not_found", job_id)
            return {"job_id": job_id, "status": "not_found"}

        job.status = JobStatus.running
        db.commit()

        try:
            ctx = build_context(db, job)
            logger.info(
                "journey=ingest job_id=%s primary_doc=%s reference_doc=%s",
                job_id,
                ctx.primary_document_id,
                ctx.reference_document_id,
            )
        except Exception as exc:
            job.status = JobStatus.failed
            db.commit()
            logger.exception("journey=abort job_id=%s reason=context_failed", job_id)
            return {"job_id": job_id, "status": "failed", "error": str(exc)}

        for stage_name in PIPELINE_STAGES:
            stage = db.execute(
                select(JobStage).where(JobStage.job_id == jid, JobStage.stage_name == stage_name)
            ).scalar_one_or_none()

            if stage is None:
                logger.error(
                    "journey=abort job_id=%s reason=missing_stage stage=%s",
                    job_id,
                    stage_name,
                )
                job.status = JobStatus.failed
                db.commit()
                return {"job_id": job_id, "status": "failed", "error": "missing_stage"}

            started = _now()
            stage.status = StageStatus.running
            stage.started_at = started
            stage.error_message = None
            db.commit()

            logger.info("stage_start job_id=%s stage=%s", job_id, stage_name)

            try:
                run_stage(db, stage_name, ctx, FAIL_STAGE)
            except Exception as exc:
                finished = _now()
                duration = (finished - started).total_seconds()
                stage.status = StageStatus.failed
                stage.finished_at = finished
                stage.error_message = str(exc)[:2000]
                job.status = JobStatus.failed
                db.commit()
                logger.error(
                    "stage_end job_id=%s stage=%s duration=%.3fs outcome=failed error=%s",
                    job_id,
                    stage_name,
                    duration,
                    exc,
                )
                return {"job_id": job_id, "status": "failed", "failed_stage": stage_name}

            finished = _now()
            duration = (finished - started).total_seconds()
            stage.status = StageStatus.done
            stage.finished_at = finished
            db.commit()
            logger.info(
                "stage_end job_id=%s stage=%s duration=%.3fs outcome=done",
                job_id,
                stage_name,
                duration,
            )

        job.status = JobStatus.done
        db.commit()
        logger.info("journey=complete job_id=%s status=done", job_id)
        return {"job_id": job_id, "status": "done"}

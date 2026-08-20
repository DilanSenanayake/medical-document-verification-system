"""
Celery pipeline — advances a job through all stub stages.
Real GenAI/RAG logic replaces stubs in Steps 3–4.
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.sync_session import SyncSessionLocal
from app.models.job import Job, JobStage, JobStatus, StageStatus
from app.pipeline.stages import PIPELINE_STAGES
from app.worker.celery_app import celery_app

logger = logging.getLogger(__name__)

# Artificial per-stage delay so SSE progress is visible in the browser
STUB_STAGE_SLEEP_SECONDS = float(os.getenv("STUB_STAGE_SLEEP_SECONDS", "0.8"))

# Set FAIL_STAGE=<stage_name> to force that stage to fail (acceptance testing)
FAIL_STAGE = os.getenv("FAIL_STAGE", "").strip() or None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _run_stub_work(stage_name: str) -> None:
    """No-op placeholder for real stage logic. Optionally fails for testing."""
    if FAIL_STAGE and FAIL_STAGE == stage_name:
        raise RuntimeError(f"Artificial failure at stage '{stage_name}' (FAIL_STAGE env)")
    time.sleep(STUB_STAGE_SLEEP_SECONDS)


@celery_app.task(name="process_job", bind=True, max_retries=0)
def process_job(self, job_id: str) -> dict:
    """
    Advance job through PIPELINE_STAGES in order.
    Each stage: pending → running → done|failed.
    On failure: mark stage + job failed and stop (never leave job hung in running).
    """
    jid = uuid.UUID(job_id)
    logger.info("process_job start job_id=%s", job_id)

    with SyncSessionLocal() as db:
        job = db.execute(select(Job).where(Job.id == jid)).scalar_one_or_none()
        if job is None:
            logger.error("process_job: job not found job_id=%s", job_id)
            return {"job_id": job_id, "status": "not_found"}

        job.status = JobStatus.running
        db.commit()

        for stage_name in PIPELINE_STAGES:
            stage = db.execute(
                select(JobStage).where(JobStage.job_id == jid, JobStage.stage_name == stage_name)
            ).scalar_one_or_none()

            if stage is None:
                logger.error("Missing stage row job_id=%s stage=%s", job_id, stage_name)
                job.status = JobStatus.failed
                db.commit()
                return {"job_id": job_id, "status": "failed", "error": "missing_stage"}

            started = _now()
            stage.status = StageStatus.running
            stage.started_at = started
            stage.error_message = None
            db.commit()

            logger.info(
                "stage_start job_id=%s stage=%s",
                job_id,
                stage_name,
            )

            try:
                _run_stub_work(stage_name)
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
        logger.info("process_job complete job_id=%s status=done", job_id)
        return {"job_id": job_id, "status": "done"}

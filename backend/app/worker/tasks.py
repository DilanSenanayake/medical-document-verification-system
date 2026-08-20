"""
Celery tasks — stub implementations for Step 1.
Real logic is added in Steps 2-4.
"""
import logging

from app.worker.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="process_job")
def process_job(job_id: str) -> dict:
    """Stub pipeline task. Real stage logic added in Step 2."""
    logger.info("process_job called for job_id=%s (stub)", job_id)
    return {"job_id": job_id, "status": "stub"}

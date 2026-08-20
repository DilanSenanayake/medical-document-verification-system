import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class StageResponse(BaseModel):
    id: uuid.UUID
    stage_name: str
    status: str
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    error_message: Optional[str] = None

    model_config = {"from_attributes": True}


class DocumentBrief(BaseModel):
    id: uuid.UUID
    filename: str
    kind: str

    model_config = {"from_attributes": True}


class JobResponse(BaseModel):
    id: uuid.UUID
    status: str
    created_at: datetime
    primary_document: Optional[DocumentBrief] = None
    reference_document: Optional[DocumentBrief] = None
    stages: list[StageResponse] = []


class UploadResponse(BaseModel):
    job_id: uuid.UUID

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


class SummaryBrief(BaseModel):
    summary_text: str


class CriticalPointBrief(BaseModel):
    id: uuid.UUID
    text: str
    source_excerpt: str

    model_config = {"from_attributes": True}


class VerificationBrief(BaseModel):
    id: uuid.UUID
    status: str
    explanation: str
    confidence: Optional[float] = None
    cited_chunk_id: Optional[uuid.UUID] = None
    cited_passage: Optional[str] = None
    cited_section_label: Optional[str] = None
    cited_page_number: Optional[int] = None

    model_config = {"from_attributes": True}


class EntityBrief(BaseModel):
    id: uuid.UUID
    drug_name: str
    dose: Optional[str] = None
    unit: Optional[str] = None
    route: Optional[str] = None
    frequency: Optional[str] = None
    duration: Optional[str] = None
    indication: Optional[str] = None
    source_page: Optional[int] = None
    verification: Optional[VerificationBrief] = None

    model_config = {"from_attributes": True}


class JobResponse(BaseModel):
    id: uuid.UUID
    status: str
    created_at: datetime
    primary_document: Optional[DocumentBrief] = None
    reference_document: Optional[DocumentBrief] = None
    stages: list[StageResponse] = []
    summary: Optional[SummaryBrief] = None
    critical_points: list[CriticalPointBrief] = []
    entities: list[EntityBrief] = []
    # Extracted primary text for the document review pane (DOCX/PDF tradeoff: text, not PDF.js)
    primary_text: Optional[str] = None


class UploadResponse(BaseModel):
    job_id: uuid.UUID

"""Pydantic schemas for LLM structured extraction."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, field_validator


class MedicationEntity(BaseModel):
    drug_name: str = Field(..., min_length=1)
    dose: Optional[str] = None
    unit: Optional[str] = None
    route: Optional[str] = None
    frequency: Optional[str] = None
    duration: Optional[str] = None
    indication: Optional[str] = None
    source_page: Optional[int] = None

    @field_validator("drug_name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("drug_name cannot be empty")
        return v


class MedicationExtractionResult(BaseModel):
    medications: list[MedicationEntity]


class CriticalPointItem(BaseModel):
    text: str = Field(..., min_length=1)
    source_excerpt: str = Field(..., min_length=1)


class CriticalPointsResult(BaseModel):
    points: list[CriticalPointItem]

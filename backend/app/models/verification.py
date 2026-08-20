import uuid

from sqlalchemy import String, Float, Text, ForeignKey, Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship
import enum

from app.db.base import Base


class VerificationStatus(str, enum.Enum):
    supported = "supported"
    contradicted = "contradicted"
    unsupported = "unsupported"


class Verification(Base):
    __tablename__ = "verifications"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("extracted_entities.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    status: Mapped[VerificationStatus] = mapped_column(SAEnum(VerificationStatus), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    cited_chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("reference_chunks.id", ondelete="SET NULL"), nullable=True
    )
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    entity: Mapped["ExtractedEntity"] = relationship(back_populates="verification")
    cited_chunk: Mapped["ReferenceChunk | None"] = relationship(back_populates="verifications")

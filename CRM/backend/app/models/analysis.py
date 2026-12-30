from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, new_uuid


class ComplaintAnalysis(Base):
    __tablename__ = "complaint_analysis"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    complaint_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("complaints.id", ondelete="CASCADE"), index=True
    )
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_version: Mapped[str | None] = mapped_column(String(80))
    category: Mapped[str | None] = mapped_column(String(80))
    language: Mapped[str | None] = mapped_column(String(40))
    priority: Mapped[str | None] = mapped_column(String(30))
    confidence: Mapped[float | None] = mapped_column(Float)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    result_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class DuplicateRelationship(Base):
    __tablename__ = "duplicate_relationships"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    canonical_complaint_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("complaints.id", ondelete="CASCADE"), index=True
    )
    candidate_complaint_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("complaints.id", ondelete="CASCADE"), index=True
    )
    text_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    image_score: Mapped[float | None] = mapped_column(Float)
    location_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    fused_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    tier: Mapped[str] = mapped_column(String(20), default="NONE", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="flagged", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

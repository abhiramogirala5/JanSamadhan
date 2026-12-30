from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, new_uuid


class EnrichmentJob(Base):
    """Postgres outbox table for async non-LLM ML enrichment & duplicate fusion."""

    __tablename__ = "enrichment_jobs"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    complaint_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("complaints.id", ondelete="CASCADE"), index=True
    )
    job_type: Mapped[str] = mapped_column(
        String(64), default="enrich_complaint", nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(30), default="pending", index=True, nullable=False
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

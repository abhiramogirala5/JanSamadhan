from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Complaint(Base):
    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str | None] = mapped_column(String(240))
    description: Mapped[str] = mapped_column(Text, nullable=False)
    audio_transcript: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(64), index=True)
    priority: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    address_text: Mapped[str | None] = mapped_column(String(500))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    state_id: Mapped[int | None] = mapped_column(Integer)
    district_id: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default="submitted", index=True)
    assigned_department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id")
    )
    assigned_officer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # SLA & escalation tracking
    sla_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sla_breached: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    escalation_level: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    escalated_to: Mapped[str | None] = mapped_column(String(80))
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Idempotency, async triage state, and manual override guard
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True, index=True)
    triage_status: Mapped[str] = mapped_column(
        String(30), default="pending", index=True, nullable=False
    )
    manual_override: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Duplicate tracking & review flags
    parent_complaint_id: Mapped[int | None] = mapped_column(ForeignKey("complaints.id"))
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_score: Mapped[float | None] = mapped_column(Float)
    requires_manual_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Visibility & social
    is_anonymous: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    upvote_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    attachments = relationship(
        "Attachment", back_populates="complaint", cascade="all, delete-orphan"
    )

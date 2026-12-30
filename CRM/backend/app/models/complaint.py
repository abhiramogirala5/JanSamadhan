from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, new_uuid


class Complaint(Base):
    __tablename__ = "complaints"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    # Column-aliased to match live Supabase schema (`ticket_number`, `citizen_id`, `address`, `department_id`)
    public_id: Mapped[str] = mapped_column(
        "ticket_number", Text, unique=True, index=True, nullable=False
    )
    user_id: Mapped[str | None] = mapped_column(
        "citizen_id", Uuid(as_uuid=False), ForeignKey("users.id"), nullable=True
    )
    title: Mapped[str | None] = mapped_column(String(240))
    description: Mapped[str] = mapped_column(Text, nullable=False)
    audio_transcript: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(64), index=True)
    sub_category: Mapped[str | None] = mapped_column(String(50))
    nlp_category: Mapped[str | None] = mapped_column(String(50))
    nlp_confidence: Mapped[float | None] = mapped_column(Float)
    sentiment: Mapped[str | None] = mapped_column(String(20))
    priority: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    address_text: Mapped[str | None] = mapped_column("address", String(500))
    landmark: Mapped[str | None] = mapped_column(String(120))
    pincode: Mapped[str | None] = mapped_column(String(16))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)

    # 7-level location hierarchy (live Supabase UUID FKs)
    state_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("states.id")
    )
    district_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("districts.id")
    )
    corporation_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("corporations.id")
    )
    municipality_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("municipalities.id")
    )
    taluka_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("talukas.id")
    )
    mandal_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("mandals.id")
    )
    gram_panchayat_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("gram_panchayats.id")
    )

    images: Mapped[list | dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(50), default="submitted", index=True)
    assigned_department_id: Mapped[str | None] = mapped_column(
        "department_id", Uuid(as_uuid=False), ForeignKey("departments.id")
    )
    assigned_officer_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("users.id")
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # SLA & escalation tracking
    sla_hours_allotted: Mapped[int | None] = mapped_column(Integer, default=72)
    sla_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sla_breached: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    escalation_level: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    escalated_to: Mapped[str | None] = mapped_column(String(80))
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Additive hardening columns: idempotency, async triage state, manual override guard
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True, index=True)
    triage_status: Mapped[str] = mapped_column(
        String(30), default="pending", index=True, nullable=False
    )
    manual_override: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Duplicate tracking & review flags
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    parent_complaint_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("complaints.id")
    )
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    clip_embedding: Mapped[list | dict | None] = mapped_column(JSON)
    duplicate_score: Mapped[float | None] = mapped_column(Float)
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    requires_manual_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Visibility & social
    is_anonymous: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    upvote_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    comment_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    view_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    attachments = relationship(
        "Attachment", back_populates="complaint", cascade="all, delete-orphan"
    )

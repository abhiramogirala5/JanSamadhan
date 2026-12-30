from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, new_uuid


class ComplaintStatusHistory(Base):
    """Mapped directly to the live Supabase `complaint_timeline` table (331 existing rows)."""

    __tablename__ = "complaint_timeline"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    complaint_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("complaints.id", ondelete="CASCADE"), index=True
    )
    old_status: Mapped[str | None] = mapped_column("old_value", Text)
    new_status: Mapped[str] = mapped_column("new_value", Text, nullable=False)
    changed_by_user_id: Mapped[str | None] = mapped_column(
        "actor_id", Uuid(as_uuid=False), ForeignKey("users.id"), index=True
    )
    actor_role: Mapped[str | None] = mapped_column(String(50))
    action: Mapped[str | None] = mapped_column(Text, default="status_change")
    note: Mapped[str | None] = mapped_column("notes", Text)
    changed_at: Mapped[datetime] = mapped_column(
        "created_at", DateTime(timezone=True), server_default=func.now()
    )

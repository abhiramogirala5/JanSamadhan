from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, new_uuid


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), unique=True)
    phone: Mapped[str | None] = mapped_column(String(20), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(30), default="citizen", nullable=False)
    department_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("departments.id")
    )
    employee_id: Mapped[str | None] = mapped_column(String(64))
    state_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    district_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    corporation_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("corporations.id")
    )
    municipality_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("municipalities.id")
    )
    taluka_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("talukas.id")
    )
    mandal_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    gram_panchayat_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("gram_panchayats.id")
    )
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    address: Mapped[str | None] = mapped_column(String(500))
    pincode: Mapped[str | None] = mapped_column(String(16))
    preferred_language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    points: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    badge_level: Mapped[str] = mapped_column(String(40), default="newcomer", nullable=False)
    govt_points: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    govt_badge: Mapped[str] = mapped_column(String(40), default="new_officer", nullable=False)
    complaints_resolved: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

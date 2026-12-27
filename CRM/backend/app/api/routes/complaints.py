from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, get_optional_user, require_roles
from app.core.constants import ALLOWED_STATUSES, ALLOWED_STATUS_TRANSITIONS, CITIZEN_DELETE_REASONS
from app.models.complaint import Complaint
from app.models.department import Department
from app.models.status_history import ComplaintStatusHistory
from app.models.user import User
from app.schemas.complaint import (
    ComplaintCreate,
    ComplaintRead,
    ComplaintStatusUpdate,
    ComplaintUpdate,
)
from app.workers.enrichment_worker import enqueue_enrichment_job

router = APIRouter(prefix="/complaints", tags=["Complaints"])


class AssignComplaintRequest(BaseModel):
    department_id: int | None = None
    officer_id: int | None = None


class DeleteComplaintRequest(BaseModel):
    reason_code: str | None = None
    note: str | None = None


@router.post("", response_model=ComplaintRead, status_code=status.HTTP_201_CREATED)
def create_complaint(payload: ComplaintCreate, db: Session = Depends(get_db)):
    if payload.idempotency_key:
        existing = db.scalar(
            select(Complaint).where(Complaint.idempotency_key == payload.idempotency_key)
        )
        if existing is not None:
            return existing

    complaint = Complaint(
        public_id=f"JAN-{uuid4().hex[:10].upper()}",
        description=payload.description,
        address_text=payload.address_text,
        latitude=payload.latitude,
        longitude=payload.longitude,
        idempotency_key=payload.idempotency_key,
        status="submitted",
        triage_status="pending",
    )
    db.add(complaint)
    db.flush()
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.id,
            old_status=None,
            new_status="submitted",
            note="Complaint submitted",
        )
    )
    enqueue_enrichment_job(db, complaint.id)
    db.commit()
    db.refresh(complaint)
    return complaint


@router.get("", response_model=list[ComplaintRead])
def list_complaints(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Complaint).order_by(Complaint.created_at.desc())
    if status_filter:
        if status_filter not in ALLOWED_STATUSES:
            raise HTTPException(400, "Invalid status filter")
        stmt = stmt.where(Complaint.status == status_filter)
    return list(db.scalars(stmt.limit(limit).offset(offset)).all())


@router.get("/my", response_model=list[ComplaintRead])
def my_complaints(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Complaint)
        .where(Complaint.user_id == user.id)
        .order_by(Complaint.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(stmt).all())


@router.get("/delete-reasons")
def get_citizen_delete_reasons():
    return {"reasons": CITIZEN_DELETE_REASONS}


@router.get("/hotspots")
def get_hotspots(
    category: str | None = None,
    db: Session = Depends(get_db),
):
    stmt = select(Complaint).where(
        Complaint.latitude.is_not(None),
        Complaint.longitude.is_not(None),
    )
    if category:
        stmt = stmt.where(Complaint.category == category)
    rows = list(db.scalars(stmt).all())
    return {
        "hotspots": [
            {
                "public_id": c.public_id,
                "latitude": c.latitude,
                "longitude": c.longitude,
                "category": c.category,
                "priority": c.priority,
                "status": c.status,
                "duplicate_count": c.duplicate_count,
            }
            for c in rows
        ]
    }


@router.get("/dashboard")
def get_dashboard_stats(
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    stmt = select(Complaint)
    if user and user.role == "citizen":
        stmt = stmt.where(Complaint.user_id == user.id)
    elif user and user.role == "officer" and user.department_id:
        stmt = stmt.where(Complaint.assigned_department_id == user.department_id)

    sub = stmt.subquery()
    total = int(db.scalar(select(func.count()).select_from(sub)) or 0)
    resolved = int(
        db.scalar(select(func.count()).select_from(sub).where(sub.c.status == "resolved")) or 0
    )
    in_progress = int(
        db.scalar(select(func.count()).select_from(sub).where(sub.c.status == "in_progress")) or 0
    )
    escalated = int(
        db.scalar(select(func.count()).select_from(sub).where(sub.c.status == "escalated")) or 0
    )
    return {
        "total": total,
        "resolved": resolved,
        "in_progress": in_progress,
        "escalated": escalated,
    }


@router.get("/{public_id}", response_model=ComplaintRead)
def get_complaint(public_id: str, db: Session = Depends(get_db)):
    item = db.scalar(select(Complaint).where(Complaint.public_id == public_id))
    if item is None:
        raise HTTPException(404, "Complaint not found")
    return item


@router.patch("/{public_id}", response_model=ComplaintRead)
def update_complaint(
    public_id: str,
    payload: ComplaintUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = db.scalar(select(Complaint).where(Complaint.public_id == public_id))
    if item is None:
        raise HTTPException(404, "Complaint not found")
    if user.role not in {"admin", "super_admin"} and item.user_id != user.id:
        raise HTTPException(403, "You can only edit your own complaints")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(item, key, value)
    db.commit()
    db.refresh(item)
    return item


@router.patch("/{public_id}/status", response_model=ComplaintRead)
@router.put("/{public_id}/status", response_model=ComplaintRead)
def change_status(
    public_id: str,
    payload: ComplaintStatusUpdate,
    actor: User = Depends(require_roles("officer", "admin", "super_admin")),
    db: Session = Depends(get_db),
):
    item = db.scalar(select(Complaint).where(Complaint.public_id == public_id))
    if item is None:
        raise HTTPException(404, "Complaint not found")

    if (
        actor.role == "officer"
        and item.assigned_department_id is not None
        and actor.department_id != item.assigned_department_id
    ):
        raise HTTPException(403, "Officers can only update complaints in their own department")

    old_status = item.status
    allowed_next = ALLOWED_STATUS_TRANSITIONS.get(old_status, set())
    if payload.status != old_status and payload.status not in allowed_next:
        raise HTTPException(
            409,
            f"Invalid status transition: '{old_status}' -> '{payload.status}'",
        )

    item.status = payload.status
    history = ComplaintStatusHistory(
        complaint_id=item.id,
        old_status=old_status,
        new_status=payload.status,
        changed_by_user_id=actor.id,
        note=payload.note,
    )
    db.add(history)
    db.commit()
    db.refresh(item)
    return item


@router.post("/{public_id}/assign", response_model=ComplaintRead)
def assign_complaint(
    public_id: str,
    payload: AssignComplaintRequest,
    admin: User = Depends(require_roles("admin", "super_admin")),
    db: Session = Depends(get_db),
):
    item = db.scalar(select(Complaint).where(Complaint.public_id == public_id))
    if item is None:
        raise HTTPException(404, "Complaint not found")
    if payload.department_id is not None:
        if not db.get(Department, payload.department_id):
            raise HTTPException(404, "Department not found")
        item.assigned_department_id = payload.department_id
    if payload.officer_id is not None:
        officer = db.get(User, payload.officer_id)
        if not officer or officer.role != "officer":
            raise HTTPException(404, "Officer not found")
        item.assigned_officer_id = officer.id
    old_status = item.status
    item.status = "assigned"
    item.manual_override = True
    db.add(
        ComplaintStatusHistory(
            complaint_id=item.id,
            old_status=old_status,
            new_status="assigned",
            changed_by_user_id=admin.id,
            note="Manually assigned by admin",
        )
    )
    db.commit()
    db.refresh(item)
    return item


@router.delete("/{public_id}")
def delete_complaint_by_citizen(
    public_id: str,
    payload: DeleteComplaintRequest | None = None,
    user: User = Depends(require_roles("citizen")),
    db: Session = Depends(get_db),
):
    item = db.scalar(select(Complaint).where(Complaint.public_id == public_id))
    if item is None:
        raise HTTPException(404, "Complaint not found")
    if item.user_id != user.id:
        raise HTTPException(403, "You can only delete your own complaints")
    db.delete(item)
    db.commit()
    return {"message": "Complaint deleted", "reason_code": payload.reason_code if payload else None}

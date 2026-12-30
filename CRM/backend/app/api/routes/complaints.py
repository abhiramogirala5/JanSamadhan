import math
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import find_complaint, get_current_user, get_db, get_optional_user, require_roles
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
from app.services.rules import (
    classify_rules,
    compute_sla_deadline,
    generate_template_title,
    route_department,
)
from app.workers.enrichment_worker import enqueue_enrichment_job

router = APIRouter(prefix="/complaints", tags=["Complaints"])


class AssignComplaintRequest(BaseModel):
    department_id: str | None = None
    officer_id: str | None = None


class DeleteComplaintRequest(BaseModel):
    reason_code: str | None = None
    note: str | None = None


@router.post("", status_code=status.HTTP_201_CREATED)
def create_complaint(
    request: Request,
    payload: ComplaintCreate,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    is_v1 = request.url.path.startswith("/api/v1/")
    if payload.idempotency_key:
        existing = db.scalar(
            select(Complaint).where(Complaint.idempotency_key == payload.idempotency_key)
        )
        if existing is not None:
            if is_v1:
                return ComplaintRead.model_validate(existing)
            card = _serialize_complaint_card(existing)
            return {**card, "complaint": card, "auto_detection": None}

    rule_res = classify_rules(f"{payload.title or ''} {payload.description}".strip())
    category = payload.category or rule_res["category"]
    priority = payload.priority or rule_res["priority"]
    title = (payload.title or "").strip() or generate_template_title(
        payload.description, category=category, priority=priority
    )
    routing = route_department(category)
    sla_hours, sla_deadline = compute_sla_deadline(category, priority)
    dept = db.scalar(select(Department).where(Department.code == routing["department_code"]))

    complaint = Complaint(
        public_id=f"JAN-{uuid4().hex[:10].upper()}",
        user_id=user.id if user else None,
        title=title[:240],
        description=payload.description,
        audio_transcript=payload.audio_transcript,
        category=category,
        priority=priority,
        address_text=payload.address_text or payload.address,
        landmark=payload.landmark,
        pincode=payload.pincode,
        latitude=payload.latitude,
        longitude=payload.longitude,
        state_id=payload.state_id or None,
        district_id=payload.district_id or None,
        corporation_id=payload.corporation_id or None,
        municipality_id=payload.municipality_id or None,
        taluka_id=payload.taluka_id or None,
        mandal_id=payload.mandal_id or None,
        gram_panchayat_id=payload.gram_panchayat_id or None,
        images=payload.images,
        is_anonymous=payload.is_anonymous,
        is_public=payload.is_public,
        assigned_department_id=dept.id if dept else None,
        sla_hours_allotted=sla_hours,
        sla_deadline=sla_deadline,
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
            changed_by_user_id=user.id if user else None,
            note="Complaint submitted",
        )
    )
    enqueue_enrichment_job(db, complaint.id)
    db.commit()
    db.refresh(complaint)

    if is_v1:
        return ComplaintRead.model_validate(complaint)

    card = _serialize_complaint_card(complaint)
    return {
        **card,
        "complaint": card,
        "auto_detection": {
            "category": category,
            "priority": priority,
            "department": routing["department_name"],
            "department_code": routing["department_code"],
            "slaHours": sla_hours,
        },
    }


def _serialize_complaint_card(c: Complaint) -> dict:
    return {
        "id": c.id,
        "public_id": c.public_id,
        "ticket_number": c.public_id,
        "title": c.title,
        "description": c.description,
        "category": c.category,
        "priority": c.priority,
        "status": c.status,
        "address": c.address_text,
        "address_text": c.address_text,
        "latitude": c.latitude,
        "longitude": c.longitude,
        "upvote_count": c.upvote_count or 0,
        "comment_count": c.comment_count or 0,
        "view_count": c.view_count or 0,
        "duplicate_count": c.duplicate_count or 0,
        "is_anonymous": bool(c.is_anonymous),
        "is_public": bool(c.is_public),
        "images": c.images or [],
        "triage_status": c.triage_status,
        "manual_override": bool(c.manual_override),
        "assigned_department_id": c.assigned_department_id,
        "created_at": c.created_at,
        "updated_at": c.updated_at,
    }


@router.get("")
def list_complaints(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    category: str | None = None,
    priority: str | None = None,
    search: str | None = None,
    is_public: bool | None = None,
    sort_by: str = Query(default="created_at", alias="sortBy"),
    sort_order: str = Query(default="desc", alias="sortOrder"),
    page: int | None = Query(default=None, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Complaint)
    if status_filter:
        if status_filter not in ALLOWED_STATUSES and status_filter != "pending":
            raise HTTPException(400, "Invalid status filter")
        stmt = stmt.where(Complaint.status == status_filter)
    if category:
        stmt = stmt.where(Complaint.category == category)
    if priority:
        stmt = stmt.where(Complaint.priority == priority)
    if is_public is not None:
        stmt = stmt.where(Complaint.is_public.is_(is_public))
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Complaint.title.ilike(pattern),
                Complaint.description.ilike(pattern),
                Complaint.public_id.ilike(pattern),
                Complaint.address_text.ilike(pattern),
            )
        )

    sort_col = {
        "created_at": Complaint.created_at,
        "upvote_count": Complaint.upvote_count,
        "priority": Complaint.priority,
        "status": Complaint.status,
    }.get(sort_by, Complaint.created_at)
    stmt = stmt.order_by(sort_col.asc() if sort_order.lower() == "asc" else sort_col.desc())

    # Versioned /api/v1/complaints without ?page keeps the original list contract
    wants_envelope = page is not None or not request.url.path.startswith("/api/v1/")
    if not wants_envelope:
        rows = list(db.scalars(stmt.limit(limit).offset(offset)).all())
        return [ComplaintRead.model_validate(r) for r in rows]

    eff_page = page or (offset // limit) + 1
    eff_offset = (eff_page - 1) * limit
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(db.scalars(stmt.limit(limit).offset(eff_offset)).all())
    return {
        "complaints": [_serialize_complaint_card(r) for r in rows],
        "pagination": {
            "page": eff_page,
            "limit": limit,
            "total": total,
            "totalPages": max(1, math.ceil(total / limit)) if total else 1,
        },
    }


@router.get("/my")
def my_complaints(
    request: Request,
    page: int | None = Query(default=None, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Complaint)
        .where(Complaint.user_id == user.id)
        .order_by(Complaint.created_at.desc())
    )
    wants_envelope = page is not None or not request.url.path.startswith("/api/v1/")
    if not wants_envelope:
        rows = list(db.scalars(stmt.limit(limit).offset(offset)).all())
        return [ComplaintRead.model_validate(r) for r in rows]

    eff_page = page or (offset // limit) + 1
    eff_offset = (eff_page - 1) * limit
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(db.scalars(stmt.limit(limit).offset(eff_offset)).all())
    return {
        "complaints": [_serialize_complaint_card(r) for r in rows],
        "pagination": {
            "page": eff_page,
            "limit": limit,
            "total": total,
            "totalPages": max(1, math.ceil(total / limit)) if total else 1,
        },
    }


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


@router.get("/{public_id}")
def get_complaint(public_id: str, request: Request, db: Session = Depends(get_db)):
    item = find_complaint(db, public_id)
    if item is None:
        raise HTTPException(404, "Complaint not found")
    if request.url.path.startswith("/api/v1/"):
        return ComplaintRead.model_validate(item)

    from app.models.social import ComplaintComment

    dept = db.get(Department, item.assigned_department_id) if item.assigned_department_id else None
    citizen = db.get(User, item.user_id) if item.user_id else None
    card = _serialize_complaint_card(item)
    card["departments"] = (
        {"id": dept.id, "name": dept.name, "code": dept.code} if dept else None
    )
    card["users"] = (
        {"id": citizen.id, "full_name": citizen.full_name} if citizen else None
    )
    timeline_rows = list(
        db.scalars(
            select(ComplaintStatusHistory)
            .where(ComplaintStatusHistory.complaint_id == item.id)
            .order_by(ComplaintStatusHistory.changed_at.asc())
        ).all()
    )
    comment_rows = list(
        db.scalars(
            select(ComplaintComment)
            .where(ComplaintComment.complaint_id == item.id)
            .order_by(ComplaintComment.created_at.asc())
        ).all()
    )
    return {
        **card,
        "complaint": card,
        "timeline": [
            {
                "id": t.id,
                "action": t.action or "status_change",
                "old_value": t.old_status,
                "new_value": t.new_status,
                "notes": t.note,
                "actor_role": t.actor_role,
                "created_at": t.changed_at,
            }
            for t in timeline_rows
        ],
        "comments": [
            {
                "id": cm.id,
                "text": cm.content,
                "content": cm.content,
                "user_id": cm.user_id,
                "author_name": (cu.full_name if (cu := db.get(User, cm.user_id)) else "Citizen")
                if cm.user_id
                else "Citizen",
                "users": (
                    {"id": cu.id, "full_name": cu.full_name, "role": cu.role}
                    if cm.user_id and (cu := db.get(User, cm.user_id))
                    else None
                ),
                "created_at": cm.created_at,
            }
            for cm in comment_rows
        ],
        "linkedComplaints": [],
    }


@router.patch("/{public_id}", response_model=ComplaintRead)
def update_complaint(
    public_id: str,
    payload: ComplaintUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = find_complaint(db, public_id)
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
    item = find_complaint(db, public_id)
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
    item = find_complaint(db, public_id)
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
    item = find_complaint(db, public_id)
    if item is None:
        raise HTTPException(404, "Complaint not found")
    if item.user_id != user.id:
        raise HTTPException(403, "You can only delete your own complaints")
    db.delete(item)
    db.commit()
    return {"message": "Complaint deleted", "reason_code": payload.reason_code if payload else None}

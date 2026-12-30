from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, require_roles
from app.core.security import hash_password
from app.models.complaint import Complaint
from app.models.department import Department
from app.models.user import User
from app.services.geocoding import forward_geocode

router = APIRouter(prefix="/admin", tags=["Admin"])
admin_only = require_roles("admin", "super_admin")


class CreateOfficerRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    phone: str | None = None
    department_id: str
    employee_id: str | None = None
    state_id: str | None = None
    district_id: str | None = None


class AssignDeptRequest(BaseModel):
    department_id: str


@router.get("/users")
def get_all_users(
    role: str | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    is_active: bool | None = None,
    _admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    stmt = select(User)
    if role:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if search:
        pattern = f"%{search}%"
        stmt = stmt.where(User.full_name.ilike(pattern) | User.email.ilike(pattern))

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(User.created_at.desc()).offset((page - 1) * limit).limit(limit)
        ).all()
    )
    return {
        "users": [
            {
                "id": u.id,
                "email": u.email,
                "full_name": u.full_name,
                "phone": u.phone,
                "role": u.role,
                "is_active": u.is_active,
                "is_verified": u.is_verified,
                "department_id": u.department_id,
                "employee_id": u.employee_id,
                "points": u.points,
                "govt_points": u.govt_points,
                "complaints_resolved": u.complaints_resolved,
            }
            for u in rows
        ],
        "pagination": {"page": page, "limit": limit, "total": total},
    }


@router.post("/officers", status_code=status.HTTP_201_CREATED)
def create_officer(
    payload: CreateOfficerRequest,
    _admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "Email already registered")
    if not db.get(Department, payload.department_id):
        raise HTTPException(404, "Department not found")

    officer = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        phone=payload.phone,
        role="officer",
        department_id=payload.department_id,
        employee_id=payload.employee_id,
        state_id=payload.state_id,
        district_id=payload.district_id,
        is_active=True,
        is_verified=True,
    )
    db.add(officer)
    db.commit()
    db.refresh(officer)
    return {
        "message": "Officer account created",
        "officer": {
            "id": officer.id,
            "email": officer.email,
            "full_name": officer.full_name,
            "role": officer.role,
            "department_id": officer.department_id,
        },
    }


@router.put("/users/{user_id}/toggle-status")
def toggle_user_status(
    user_id: str,
    _admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    user.is_active = not user.is_active
    db.commit()
    state = "activated" if user.is_active else "deactivated"
    return {"message": f"{user.full_name} {state}", "is_active": user.is_active}


@router.put("/users/{user_id}/department")
def assign_officer_dept(
    user_id: str,
    payload: AssignDeptRequest,
    _admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user or user.role != "officer":
        raise HTTPException(404, "Officer not found")
    if not db.get(Department, payload.department_id):
        raise HTTPException(404, "Department not found")
    user.department_id = payload.department_id
    db.commit()
    return {"message": "Department assigned"}


@router.get("/departments")
def admin_list_departments(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    depts = list(db.scalars(select(Department).order_by(Department.name)).all())
    return {
        "departments": [
            {
                "id": d.id,
                "code": d.code,
                "name": d.name,
                "jurisdiction": d.jurisdiction,
                "sla_hours": d.sla_hours,
                "is_active": d.is_active,
            }
            for d in depts
        ]
    }


@router.get("/stats")
def system_stats(
    _admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    citizens = int(db.scalar(select(func.count(User.id)).where(User.role == "citizen")) or 0)
    officers = int(db.scalar(select(func.count(User.id)).where(User.role == "officer")) or 0)
    total_complaints = int(db.scalar(select(func.count(Complaint.id))) or 0)
    resolved = int(
        db.scalar(select(func.count(Complaint.id)).where(Complaint.status == "resolved")) or 0
    )
    escalated = int(
        db.scalar(select(func.count(Complaint.id)).where(Complaint.status == "escalated")) or 0
    )
    return {
        "citizens": citizens,
        "officers": officers,
        "total_complaints": total_complaints,
        "resolved_complaints": resolved,
        "escalated_complaints": escalated,
    }


@router.get("/escalated")
def get_escalated(
    _admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    rows = list(
        db.scalars(
            select(Complaint)
            .where(Complaint.status == "escalated")
            .order_by(Complaint.escalated_at.desc())
        ).all()
    )
    return {
        "complaints": [
            {
                "id": c.id,
                "public_id": c.public_id,
                "title": c.title,
                "priority": c.priority,
                "escalation_level": c.escalation_level,
                "escalated_to": c.escalated_to,
                "sla_deadline": c.sla_deadline,
            }
            for c in rows
        ]
    }


@router.delete("/complaints/{public_id}")
def admin_delete_complaint(
    public_id: str,
    _admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    item = db.scalar(select(Complaint).where(Complaint.public_id == public_id))
    if not item:
        raise HTTPException(404, "Complaint not found")
    db.delete(item)
    db.commit()
    return {"message": "Complaint deleted"}


@router.post("/geocode-complaints")
def geocode_existing_complaints(
    _admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    missing = list(
        db.scalars(
            select(Complaint).where(
                Complaint.address_text.is_not(None),
                Complaint.latitude.is_(None),
            )
        ).all()
    )
    updated = 0
    for c in missing:
        result = forward_geocode(c.address_text or "")
        if result:
            c.latitude = result["latitude"]
            c.longitude = result["longitude"]
            updated += 1
    if updated:
        db.commit()
    return {"checked": len(missing), "updated": updated}

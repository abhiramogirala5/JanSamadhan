from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import find_complaint, get_current_user, get_db
from app.models.complaint import Complaint
from app.models.department import Department
from app.models.social import ComplaintComment, ComplaintUpvote, DeptPerformance
from app.models.user import User
from app.services.gamification import POINTS, add_citizen_points

router = APIRouter(tags=["Social & Leaderboards"])


class CommentCreate(BaseModel):
    content: str | None = None
    text: str | None = None

    @model_validator(mode="after")
    def require_body(self):
        body = (self.content or self.text or "").strip()
        if not body:
            raise ValueError("Comment text is required")
        if len(body) > 2000:
            raise ValueError("Comment must be at most 2000 characters")
        self.content = body
        return self


@router.post("/complaints/{public_id}/upvote")
def toggle_upvote(
    public_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    complaint = find_complaint(db, public_id)
    if not complaint:
        raise HTTPException(404, "Complaint not found")

    existing = db.scalar(
        select(ComplaintUpvote).where(
            ComplaintUpvote.complaint_id == complaint.id,
            ComplaintUpvote.user_id == user.id,
        )
    )
    if existing:
        db.delete(existing)
        complaint.upvote_count = max(0, (complaint.upvote_count or 0) - 1)
        db.commit()
        return {"upvoted": False, "upvote_count": complaint.upvote_count}

    db.add(ComplaintUpvote(complaint_id=complaint.id, user_id=user.id))
    complaint.upvote_count = (complaint.upvote_count or 0) + 1
    db.commit()
    if complaint.user_id and complaint.user_id != user.id:
        add_citizen_points(db, complaint.user_id, POINTS["UPVOTE_RECEIVED"])
    return {"upvoted": True, "upvote_count": complaint.upvote_count}


@router.post("/complaints/{public_id}/comments", status_code=201)
def add_comment(
    public_id: str,
    payload: CommentCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    complaint = find_complaint(db, public_id)
    if not complaint:
        raise HTTPException(404, "Complaint not found")

    comment = ComplaintComment(
        complaint_id=complaint.id,
        user_id=user.id,
        content=(payload.content or "").strip(),
    )
    db.add(comment)
    complaint.comment_count = (complaint.comment_count or 0) + 1
    db.commit()
    db.refresh(comment)
    return {
        "comment": {
            "id": comment.id,
            "complaint_id": complaint.id,
            "user_id": user.id,
            "author_name": user.full_name,
            "users": {"id": user.id, "full_name": user.full_name, "role": user.role},
            "text": comment.content,
            "content": comment.content,
            "created_at": comment.created_at,
        }
    }


@router.get("/leaderboard/citizens")
def citizen_leaderboard(limit: int = Query(default=20, ge=1, le=100), db: Session = Depends(get_db)):
    users = list(
        db.scalars(
            select(User)
            .where(User.role == "citizen", User.is_active.is_(True))
            .order_by(User.points.desc())
            .limit(limit)
        ).all()
    )
    return {
        "leaderboard": [
            {"user_id": u.id, "full_name": u.full_name, "points": u.points, "badge": u.badge_level}
            for u in users
        ]
    }


@router.get("/leaderboard/officers")
def officer_leaderboard(
    department_id: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    stmt = select(User).where(User.role == "officer", User.is_active.is_(True))
    if department_id:
        stmt = stmt.where(User.department_id == department_id)
    users = list(db.scalars(stmt.order_by(User.govt_points.desc()).limit(limit)).all())
    return {
        "leaderboard": [
            {
                "id": u.id,
                "full_name": u.full_name,
                "govt_points": u.govt_points,
                "govt_badge": u.govt_badge,
                "complaints_resolved": u.complaints_resolved,
                "department_id": u.department_id,
            }
            for u in users
        ]
    }


@router.get("/leaderboard/departments")
def dept_leaderboard(limit: int = Query(default=20, ge=1, le=100), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    rows = db.execute(
        select(DeptPerformance, Department)
        .join(Department, DeptPerformance.department_id == Department.id)
        .where(
            DeptPerformance.period_month == now.month,
            DeptPerformance.period_year == now.year,
        )
        .order_by(DeptPerformance.points_earned.desc())
        .limit(limit)
    ).all()
    return {
        "leaderboard": [
            {
                "department_id": dept.id,
                "name": dept.name,
                "code": dept.code,
                "complaints_resolved": perf.complaints_resolved,
                "points_earned": perf.points_earned,
            }
            for perf, dept in rows
        ]
    }


@router.get("/leaderboard/area")
def area_leaderboard():
    return {"leaderboard": []}


@router.get("/leaderboard/district")
def district_leaderboard():
    return {"leaderboard": []}

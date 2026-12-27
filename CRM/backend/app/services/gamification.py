"""Gamification & leaderboard service (fixes Express dept_performance increment bug)."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.social import DeptPerformance
from app.models.user import User

POINTS = {
    "COMPLAINT_FILED": 10,
    "COMPLAINT_RESOLVED": 5,
    "UPVOTE_RECEIVED": 2,
    "DUPLICATE_VERIFIED": 3,
    "COMPLAINT_RESOLVED_OFFICER": 15,
}

CITIZEN_BADGES = [
    (0, "newcomer"),
    (50, "contributor"),
    (150, "active_citizen"),
    (400, "champion"),
    (1000, "civic_hero"),
]

GOVT_BADGES = [
    (0, "new_officer"),
    (100, "active_officer"),
    (300, "efficient_officer"),
    (700, "star_officer"),
    (1500, "excellence_award"),
]

PRIORITY_PTS = {"critical": 25, "high": 20, "medium": 15, "low": 10}


def compute_badge(points: int, table: list[tuple[int, str]]) -> str:
    badge = table[0][1]
    for min_pts, label in table:
        if points >= min_pts:
            badge = label
    return badge


def add_citizen_points(db: Session, user_id: int, pts: int) -> User | None:
    user = db.get(User, user_id)
    if not user:
        return None
    user.points = (user.points or 0) + pts
    user.badge_level = compute_badge(user.points, CITIZEN_BADGES)
    db.commit()
    db.refresh(user)
    return user


def add_officer_points(
    db: Session, officer_id: int, dept_id: int | None, priority: str, within_sla: bool
) -> User | None:
    user = db.get(User, officer_id)
    if not user:
        return None
    pts = PRIORITY_PTS.get(priority, 10) + (10 if within_sla else 0)
    user.govt_points = (user.govt_points or 0) + pts
    user.govt_badge = compute_badge(user.govt_points, GOVT_BADGES)
    user.complaints_resolved = (user.complaints_resolved or 0) + 1

    if dept_id:
        now = datetime.now(timezone.utc)
        perf = db.scalar(
            select(DeptPerformance).where(
                DeptPerformance.department_id == dept_id,
                DeptPerformance.period_month == now.month,
                DeptPerformance.period_year == now.year,
            )
        )
        if perf is None:
            perf = DeptPerformance(
                department_id=dept_id,
                period_month=now.month,
                period_year=now.year,
                complaints_resolved=1,
                points_earned=pts,
            )
            db.add(perf)
        else:
            perf.complaints_resolved += 1
            perf.points_earned += pts

    db.commit()
    db.refresh(user)
    return user

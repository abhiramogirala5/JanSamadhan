"""Auto-assignment, SLA escalation, and DB-backed duplicate detection."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DUPLICATE_SEARCH_DAYS, DUPLICATE_SEARCH_RADIUS_M
from app.models.analysis import DuplicateRelationship
from app.models.complaint import Complaint
from app.models.status_history import ComplaintStatusHistory
from app.models.user import User
from app.services.fusion import fuse_duplicate_score, location_similarity
from app.services.rules import jaccard_similarity

ESCALATION_TO = {
    1: "Department Head",
    2: "District Officer",
    3: "Commissioner",
}
PRIORITY_UPGRADE = {
    "low": "medium",
    "medium": "high",
    "high": "critical",
    "critical": "critical",
}
DUP_PRIORITY_THRESHOLDS = [(10, "critical"), (5, "high"), (3, "medium")]


def auto_assign_officer(db: Session, complaint: Complaint) -> User | None:
    """Assign an active officer matching (department_id, district_id), with dept fallback."""
    if not complaint.assigned_department_id:
        return None

    officer = None
    if complaint.district_id:
        officer = db.scalar(
            select(User)
            .where(
                User.role == "officer",
                User.department_id == complaint.assigned_department_id,
                User.district_id == complaint.district_id,
                User.is_active.is_(True),
            )
            .limit(1)
        )
    if officer is None:
        officer = db.scalar(
            select(User)
            .where(
                User.role == "officer",
                User.department_id == complaint.assigned_department_id,
                User.is_active.is_(True),
            )
            .limit(1)
        )
    if officer is None:
        return None

    old_status = complaint.status
    complaint.assigned_officer_id = officer.id
    complaint.assigned_at = datetime.now(timezone.utc)
    if complaint.status == "submitted":
        complaint.status = "assigned"
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.id,
            old_status=old_status,
            new_status=complaint.status,
            note=f"Auto-assigned to officer {officer.full_name}",
        )
    )
    db.commit()
    db.refresh(complaint)
    return officer


def run_escalation(db: Session, now: datetime | None = None) -> list[Complaint]:
    """Escalate overdue complaints (Levels 1 -> 2 -> 3) and record history."""
    current = now or datetime.now(timezone.utc)
    overdue = list(
        db.scalars(
            select(Complaint).where(
                Complaint.status.in_(["submitted", "under_review", "assigned", "in_progress"]),
                Complaint.sla_deadline.is_not(None),
                Complaint.sla_deadline < current,
            )
        ).all()
    )
    escalated: list[Complaint] = []
    for c in overdue:
        old_status = c.status
        lvl = min((c.escalation_level or 0) + 1, 3)
        c.status = "escalated"
        c.priority = PRIORITY_UPGRADE.get(c.priority or "medium", "high")
        c.sla_breached = True
        c.escalation_level = lvl
        c.escalated_to = ESCALATION_TO[lvl]
        c.escalated_at = current
        c.sla_deadline = current + timedelta(hours=24)

        db.add(
            ComplaintStatusHistory(
                complaint_id=c.id,
                old_status=old_status,
                new_status="escalated",
                note=f"SLA breached. Escalated to {ESCALATION_TO[lvl]} (Level {lvl}).",
            )
        )
        escalated.append(c)

    if escalated:
        db.commit()
    return escalated


def find_and_link_duplicates(
    db: Session,
    complaint: Complaint,
    text_similarities: dict[int, float] | None = None,
    image_similarities: dict[int, float] | None = None,
) -> dict:
    """Find probable duplicates within 500m & 30 days, link parent, upgrade priority."""
    if complaint.latitude is None or complaint.longitude is None:
        return {"is_duplicate": False, "tier": "NONE", "parent_id": None, "combined_score": 0.0}

    since = datetime.now(timezone.utc) - timedelta(days=DUPLICATE_SEARCH_DAYS)
    delta = DUPLICATE_SEARCH_RADIUS_M / 111_000.0

    stmt = select(Complaint).where(
        Complaint.id != complaint.id,
        Complaint.status != "rejected",
        Complaint.created_at >= since,
        Complaint.latitude.is_not(None),
        Complaint.longitude.is_not(None),
        Complaint.latitude >= complaint.latitude - delta,
        Complaint.latitude <= complaint.latitude + delta,
        Complaint.longitude >= complaint.longitude - delta,
        Complaint.longitude <= complaint.longitude + delta,
    )
    if complaint.category:
        stmt = stmt.where(Complaint.category == complaint.category)

    candidates = list(db.scalars(stmt).all())
    best = None
    best_cand = None

    for cand in candidates:
        loc_sim = location_similarity(
            complaint.latitude, complaint.longitude, cand.latitude, cand.longitude
        )
        if loc_sim <= 0:
            continue
        txt_sim = (
            text_similarities[cand.id]
            if text_similarities and cand.id in text_similarities
            else jaccard_similarity(
                f"{complaint.title or ''} {complaint.description}",
                f"{cand.title or ''} {cand.description}",
            )
        )
        img_sim = image_similarities.get(cand.id) if image_similarities else None
        fused = fuse_duplicate_score(txt_sim, loc_sim, image_similarity=img_sim)
        if best is None or fused["combined_score"] > best["combined_score"]:
            best = fused
            best_cand = cand

    if not best or not best_cand:
        return {"is_duplicate": False, "tier": "NONE", "parent_id": None, "combined_score": 0.0}

    complaint.duplicate_score = best["combined_score"]
    canonical_id = best_cand.parent_complaint_id or best_cand.id
    if canonical_id == complaint.id:
        return {"is_duplicate": False, "tier": "NONE", "parent_id": None, "combined_score": 0.0}

    # Always record an auditable relationship row for POSSIBLE / PROBABLE / HIGH matches
    if best.get("tier") and best["tier"] != "NONE":
        db.add(
            DuplicateRelationship(
                canonical_complaint_id=canonical_id,
                candidate_complaint_id=complaint.id,
                text_score=float(best.get("text_score", 0.0)),
                image_score=best.get("image_score"),
                location_score=float(best.get("location_score", 0.0)),
                fused_score=float(best.get("combined_score", 0.0)),
                tier=str(best["tier"]),
                status="linked" if best["is_duplicate"] else "flagged",
            )
        )

    if best["is_duplicate"]:
        complaint.parent_complaint_id = canonical_id
        parent = db.get(Complaint, canonical_id)
        if parent:
            parent.duplicate_count = (parent.duplicate_count or 0) + 1
            for threshold, new_prio in DUP_PRIORITY_THRESHOLDS:
                if parent.duplicate_count >= threshold:
                    parent.priority = PRIORITY_UPGRADE.get(parent.priority or "medium", new_prio)
                    if parent.priority != new_prio and threshold >= 5:
                        parent.priority = new_prio
                    break
        db.commit()
        db.refresh(complaint)
        return {**best, "parent_id": canonical_id}

    db.commit()
    return {**best, "parent_id": None}

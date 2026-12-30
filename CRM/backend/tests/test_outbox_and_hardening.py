from datetime import datetime, timezone

from sqlalchemy import select

from app.core.security import hash_password
from app.models.analysis import ComplaintAnalysis, DuplicateRelationship
from app.models.complaint import Complaint
from app.models.department import Department
from app.models.outbox import EnrichmentJob
from app.models.status_history import ComplaintStatusHistory
from app.models.user import User
from app.workers.enrichment_worker import process_pending_jobs


def test_idempotency_and_outbox_enqueue_on_create(client, db_session):
    payload = {
        "description": "Large pothole on main road causing traffic jams near metro.",
        "latitude": 17.4200,
        "longitude": 78.4100,
        "idempotency_key": "req-abc-123",
    }
    r1 = client.post("/api/complaints", json=payload)
    r2 = client.post("/api/complaints", json=payload)
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.json()["public_id"] == r2.json()["public_id"]
    assert r1.json()["triage_status"] == "pending"

    # Exactly one complaint, one submitted history row, and one outbox job
    complaints = db_session.scalars(select(Complaint)).all()
    assert len(complaints) == 1
    history = db_session.scalars(
        select(ComplaintStatusHistory).where(ComplaintStatusHistory.complaint_id == complaints[0].id)
    ).all()
    assert len(history) == 1
    assert history[0].new_status == "submitted"
    jobs = db_session.scalars(select(EnrichmentJob)).all()
    assert len(jobs) == 1
    assert jobs[0].status == "pending"


def test_worker_enriches_routes_logs_analysis_and_links_duplicate(client, db_session, monkeypatch):
    dept = Department(code="GHMC", name="GHMC", is_active=True)
    db_session.add(dept)
    db_session.commit()

    monkeypatch.setattr(
        "app.workers.enrichment_worker.call_text_classify",
        lambda _text: {
            "model_name": "text-intelligence",
            "model_version": "test-v1",
            "available": False,
            "latency_ms": 4,
            "data": None,
            "error": "offline",
        },
    )

    # First complaint
    r1 = client.post(
        "/api/complaints",
        json={
            "description": "Huge pothole on Banjara Hills road damaging cars daily.",
            "latitude": 17.4200,
            "longitude": 78.4100,
        },
    )
    assert r1.status_code == 201

    # Second near-identical complaint within 500m
    r2 = client.post(
        "/api/complaints",
        json={
            "description": "Huge pothole on Banjara Hills road damaging cars daily.",
            "latitude": 17.4201,
            "longitude": 78.4101,
        },
    )
    assert r2.status_code == 201

    results = process_pending_jobs(db_session, limit=10)
    assert len(results) == 2
    assert all(res["status"] == "completed" for res in results)

    c1 = db_session.scalar(select(Complaint).where(Complaint.public_id == r1.json()["public_id"]))
    c2 = db_session.scalar(select(Complaint).where(Complaint.public_id == r2.json()["public_id"]))
    assert c1.triage_status == "completed"
    assert c1.category == "roads"
    assert c1.assigned_department_id == dept.id
    assert c1.title is not None
    assert c1.sla_deadline is not None

    # P3 run logged with latency_ms
    runs = db_session.scalars(select(ComplaintAnalysis)).all()
    assert len(runs) == 2
    assert runs[0].latency_ms == 4

    # Auditable duplicate_relationships row written
    links = db_session.scalars(select(DuplicateRelationship)).all()
    assert len(links) == 1
    assert {links[0].canonical_complaint_id, links[0].candidate_complaint_id} == {c1.id, c2.id}
    assert links[0].status == "linked"


def test_worker_respects_manual_override(client, db_session, monkeypatch):
    dept = Department(code="HMWSSB", name="HMWSSB", is_active=True)
    admin = User(
        full_name="Admin User",
        email="admin_override@example.com",
        password_hash=hash_password("adminpass"),
        role="admin",
        is_active=True,
    )
    db_session.add_all([dept, admin])
    db_session.commit()

    token = client.post(
        "/api/auth/login",
        json={"email": "admin_override@example.com", "password": "adminpass"},
    ).json()["token"]

    created = client.post(
        "/api/complaints",
        json={"description": "Massive pothole near signal causing accidents."},
    ).json()

    # Admin manually assigns before worker runs
    assign_res = client.post(
        f"/api/complaints/{created['public_id']}/assign",
        headers={"Authorization": f"Bearer {token}"},
        json={"department_id": dept.id},
    )
    assert assign_res.status_code == 200
    assert assign_res.json()["manual_override"] is True

    # Worker must skip overriding fields
    monkeypatch.setattr(
        "app.workers.enrichment_worker.call_text_classify",
        lambda _text: (_ for _ in ()).throw(AssertionError("Should not call ML on manual override")),
    )
    results = process_pending_jobs(db_session, limit=10)
    assert results[0]["status"] == "skipped_override"

    c = db_session.scalar(select(Complaint).where(Complaint.public_id == created["public_id"]))
    assert c.assigned_department_id == dept.id
    assert c.triage_status == "skipped_override"

    # Status history recorded admin actor ID
    hist = db_session.scalars(
        select(ComplaintStatusHistory).where(
            ComplaintStatusHistory.complaint_id == c.id,
            ComplaintStatusHistory.changed_by_user_id.is_not(None),
        )
    ).first()
    assert hist is not None
    assert hist.changed_by_user_id == admin.id


def test_worker_retries_then_fails_after_max_attempts(db_session, monkeypatch):
    c = Complaint(
        public_id="JAN-FAIL1",
        description="Street light broken near temple road since last week.",
        status="submitted",
        triage_status="pending",
    )
    db_session.add(c)
    db_session.flush()
    job = EnrichmentJob(
        complaint_id=c.id,
        status="pending",
        max_attempts=2,
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(job)
    db_session.commit()

    def boom(_text):
        raise RuntimeError("transient error")

    monkeypatch.setattr("app.workers.enrichment_worker.call_text_classify", boom)

    res1 = process_pending_jobs(db_session, limit=10)
    assert res1[0]["status"] == "pending"  # retry scheduled

    res2 = process_pending_jobs(db_session, limit=10)
    assert res2[0]["status"] == "failed"  # exhausted max_attempts
    db_session.refresh(c)
    assert c.triage_status == "failed"

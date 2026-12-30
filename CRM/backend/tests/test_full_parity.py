from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.security import hash_password
from app.models.complaint import Complaint
from app.models.department import Department
from app.models.social import DeptPerformance, District, State
from app.models.status_history import ComplaintStatusHistory
from app.models.user import User
from app.services.assignment_and_sla import (
    auto_assign_officer,
    find_and_link_duplicates,
    run_escalation,
)
from app.services.gamification import add_officer_points
from app.services.notifications import create_notification


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_auth_register_login_profile_and_password(client):
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Asha Citizen",
            "email": "asha@example.com",
            "password": "password123",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["token"]
    assert reg.json()["user"]["role"] == "citizen"

    # Duplicate email rejected
    assert (
        client.post(
            "/api/auth/register",
            json={"full_name": "Asha", "email": "asha@example.com", "password": "password123"},
        ).status_code
        == 409
    )

    # Bad login rejected
    assert (
        client.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong"}).status_code
        == 401
    )

    # Good login
    login = client.post(
        "/api/auth/login", json={"email": "asha@example.com", "password": "password123"}
    )
    assert login.status_code == 200

    # Profile read & update
    prof = client.get("/api/auth/profile", headers=_auth_headers(token))
    assert prof.status_code == 200
    assert prof.json()["user"]["email"] == "asha@example.com"

    upd = client.put(
        "/api/auth/profile",
        headers=_auth_headers(token),
        json={"full_name": "Asha Updated", "pincode": "500001"},
    )
    assert upd.status_code == 200
    assert upd.json()["user"]["full_name"] == "Asha Updated"

    # Change password
    ch = client.put(
        "/api/auth/change-password",
        headers=_auth_headers(token),
        json={"current_password": "password123", "new_password": "newpassword456"},
    )
    assert ch.status_code == 200
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "asha@example.com", "password": "newpassword456"},
        ).status_code
        == 200
    )

    # Citizen cannot hit admin routes (RBAC)
    assert client.get("/api/admin/stats", headers=_auth_headers(token)).status_code == 403


def test_admin_flow_and_officer_creation(client, db_session):
    dept = Department(code="GHMC", name="GHMC", is_active=True)
    db_session.add(dept)
    db_session.commit()

    admin = User(
        full_name="Super Admin",
        email="admin@example.com",
        password_hash=hash_password("adminpass"),
        role="admin",
        is_active=True,
    )
    db_session.add(admin)
    db_session.commit()

    token = client.post(
        "/api/auth/login", json={"email": "admin@example.com", "password": "adminpass"}
    ).json()["token"]
    headers = _auth_headers(token)

    officer_res = client.post(
        "/api/admin/officers",
        headers=headers,
        json={
            "full_name": "Ramana JE",
            "email": "ramana@ghmc.gov.in",
            "password": "officerpass",
            "department_id": dept.id,
        },
    )
    assert officer_res.status_code == 201
    officer_id = officer_res.json()["officer"]["id"]

    users_res = client.get("/api/admin/users?role=officer", headers=headers)
    assert users_res.status_code == 200
    assert users_res.json()["pagination"]["total"] == 1

    toggle = client.put(f"/api/admin/users/{officer_id}/toggle-status", headers=headers)
    assert toggle.status_code == 200
    assert toggle.json()["is_active"] is False

    stats = client.get("/api/admin/stats", headers=headers)
    assert stats.status_code == 200
    assert stats.json()["officers"] == 1


def test_auto_assign_escalation_and_duplicates(db_session):
    dept = Department(code="HMWSSB", name="HMWSSB", is_active=True)
    db_session.add(dept)
    db_session.commit()

    from app.models.social import District, State

    st = State(name="Telangana-Test")
    db_session.add(st)
    db_session.flush()
    dist = District(state_id=st.id, name="Hyderabad-Test")
    db_session.add(dist)
    db_session.flush()
    test_district_id = dist.id
    officer = User(
        full_name="Suresh AE",
        email="suresh@hmwssb.gov.in",
        role="officer",
        department_id=dept.id,
        district_id=test_district_id,
        is_active=True,
    )
    db_session.add(officer)
    db_session.commit()

    c1 = Complaint(
        public_id="JAN-PARENT1",
        title="Pipe leak",
        description="Severe water pipe leak near metro pillar 42",
        category="water_supply",
        priority="medium",
        latitude=17.4200,
        longitude=78.4100,
        assigned_department_id=dept.id,
        district_id=test_district_id,
        sla_deadline=datetime.now(timezone.utc) - timedelta(hours=2),
        status="submitted",
    )
    db_session.add(c1)
    db_session.commit()

    assigned = auto_assign_officer(db_session, c1)
    assert assigned is not None and assigned.id == officer.id
    assert c1.status == "assigned"

    # Overdue escalation
    escalated = run_escalation(db_session)
    assert len(escalated) == 1
    assert c1.status == "escalated"
    assert c1.escalation_level == 1
    assert c1.priority == "high"

    # Duplicate linking within 500m
    c2 = Complaint(
        public_id="JAN-DUP1",
        title="Pipe leak",
        description="Severe water pipe leak near metro pillar 42",
        category="water_supply",
        priority="medium",
        latitude=17.4202,
        longitude=78.4101,
        status="submitted",
    )
    db_session.add(c2)
    db_session.commit()

    dup_res = find_and_link_duplicates(db_session, c2)
    assert dup_res["is_duplicate"] is True
    assert dup_res["parent_id"] == c1.id
    db_session.refresh(c1)
    assert c1.duplicate_count == 1

    history = list(
        db_session.scalars(
            select(ComplaintStatusHistory).where(ComplaintStatusHistory.complaint_id == c1.id)
        ).all()
    )
    assert len(history) == 2


def test_gamification_dept_performance_increments(db_session):
    dept = Department(code="TSSPDCL", name="TSSPDCL", is_active=True)
    db_session.add(dept)
    db_session.commit()

    officer = User(full_name="Venkat", email="v@t.gov.in", role="officer", department_id=dept.id)
    db_session.add(officer)
    db_session.commit()

    add_officer_points(db_session, officer.id, dept.id, "high", within_sla=True)
    add_officer_points(db_session, officer.id, dept.id, "low", within_sla=False)

    perf = db_session.scalar(
        select(DeptPerformance).where(DeptPerformance.department_id == dept.id)
    )
    assert perf is not None
    assert perf.complaints_resolved == 2  # fixed Express hardcoded-1 bug!
    assert perf.points_earned == (20 + 10) + 10


def test_location_social_notifications_image_and_hotspots(client, db_session, monkeypatch):
    # Seed location
    st = State(name="Telangana")
    db_session.add(st)
    db_session.commit()
    dist = District(state_id=st.id, name="Hyderabad")
    db_session.add(dist)
    db_session.commit()

    assert client.get("/api/location/states").json()["states"][0]["name"] == "Telangana"
    assert client.get(f"/api/location/districts/{st.id}").json()["districts"][0]["name"] == "Hyderabad"

    # Register citizen
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "Kiran", "email": "kiran@example.com", "password": "password123"},
    ).json()
    headers = _auth_headers(reg["token"])
    user_id = reg["user"]["id"]

    # Create complaint with GPS
    c = client.post(
        "/api/complaints",
        json={
            "description": "Large open drain near school gate creating hazard.",
            "latitude": 17.385,
            "longitude": 78.4867,
        },
    ).json()
    public_id = c["public_id"]

    # Hotspots & dashboard
    assert len(client.get("/api/complaints/hotspots").json()["hotspots"]) == 1
    assert client.get("/api/complaints/dashboard").json()["total"] == 1

    # Upvote toggle + comment
    up1 = client.post(f"/api/complaints/{public_id}/upvote", headers=headers)
    assert up1.status_code == 200 and up1.json()["upvote_count"] == 1
    up2 = client.post(f"/api/complaints/{public_id}/upvote", headers=headers)
    assert up2.status_code == 200 and up2.json()["upvote_count"] == 0

    cmt = client.post(
        f"/api/complaints/{public_id}/comments",
        headers=headers,
        json={"content": "I saw this too today morning."},
    )
    assert cmt.status_code == 201

    # Notifications CRUD
    n = create_notification(db_session, user_id, "Update", "Your complaint was updated")
    listed = client.get("/api/notifications", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["unreadCount"] == 1

    marked = client.put("/api/notifications/read", headers=headers, json={"ids": [n.id]})
    assert marked.status_code == 200 and marked.json()["unreadCount"] == 0

    prefs = client.put(
        "/api/notifications/preferences",
        headers=headers,
        json={"sms_enabled": True},
    )
    assert prefs.status_code == 200 and prefs.json()["preferences"]["sms_enabled"] is True

    deleted = client.delete(f"/api/notifications/{n.id}", headers=headers)
    assert deleted.status_code == 200

    # Image analyze with offline CLIP stubbed
    monkeypatch.setattr(
        "app.api.routes.image.call_clip_relevance",
        lambda _data: {"model_name": "clip-vit-b32", "available": False, "latency_ms": 1, "data": None, "error": "offline"},
    )
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    img_res = client.post(
        "/api/image/analyze",
        files={"image": ("test.png", png, "image/png")},
        data={"category": "roads"},
    )
    assert img_res.status_code == 200
    assert img_res.json()["local_analysis"]["detected_format"] == "image/png"
    assert img_res.json()["local_analysis"]["header_matches_magic"] is True

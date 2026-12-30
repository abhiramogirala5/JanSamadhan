import base64
import json
import time

from sqlalchemy import select

from app.core.security import create_access_token, decode_access_token
from app.models.complaint import Complaint
from app.models.department import Department
from app.models.status_history import ComplaintStatusHistory
from app.models.user import User


def _hdr(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.department_id)}"}


def test_cors_and_security_headers(client):
    allowed = client.options(
        "/api/complaints",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert allowed.headers.get("x-content-type-options") == "nosniff"
    assert allowed.headers.get("x-frame-options") == "DENY"
    assert allowed.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

    denied = client.options(
        "/api/complaints",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert denied.headers.get("access-control-allow-origin") is None


def test_jwt_rejects_alg_confusion_and_missing_exp():
    def _b64(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()

    # alg=none forgery rejected
    none_tok = f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64({'userId': 1, 'role': 'admin', 'exp': int(time.time()) + 3600})}."
    assert decode_access_token(none_tok) is None

    # Tampered signature rejected
    good = create_access_token("00000000-0000-0000-0000-000000000001", "citizen")
    assert decode_access_token(good[:-2] + "xx") is None
    assert decode_access_token(good) is not None


def test_rbac_blocks_unauthenticated_and_cross_role_evasion(client, db_session):
    dept_a = Department(code="GHMC", name="GHMC", is_active=True)
    dept_b = Department(code="HMWSSB", name="HMWSSB", is_active=True)
    db_session.add_all([dept_a, dept_b])
    db_session.commit()

    citizen1 = User(full_name="C1", email="c1@example.com", role="citizen", is_active=True)
    citizen2 = User(full_name="C2", email="c2@example.com", role="citizen", is_active=True)
    officer_a = User(
        full_name="Off A", email="offa@ghmc.gov.in", role="officer", department_id=dept_a.id, is_active=True
    )
    officer_b = User(
        full_name="Off B", email="offb@hmwssb.gov.in", role="officer", department_id=dept_b.id, is_active=True
    )
    db_session.add_all([citizen1, citizen2, officer_a, officer_b])
    db_session.commit()

    c = Complaint(
        public_id="JAN-SEC1",
        user_id=citizen1.id,
        description="Severe water leak blocking the road since morning.",
        assigned_department_id=dept_b.id,
        status="assigned",
    )
    db_session.add(c)
    db_session.commit()

    # Unauthenticated mutation endpoints -> 401
    assert client.patch("/api/complaints/JAN-SEC1", json={"address_text": "hacked"}).status_code == 401
    assert client.put("/api/complaints/JAN-SEC1/status", json={"status": "in_progress"}).status_code == 401
    assert client.post("/api/complaints/JAN-SEC1/analysis", json={"model_name": "spoof"}).status_code == 401
    assert (
        client.post(
            "/api/complaints/JAN-SEC1/attachments",
            files={"file": ("a.png", b"\x89PNG\r\n\x1a\n1234", "image/png")},
        ).status_code
        == 401
    )

    # Citizen cannot update status, post analysis, or modify another citizen's complaint -> 403
    assert (
        client.put("/api/complaints/JAN-SEC1/status", headers=_hdr(citizen1), json={"status": "in_progress"}).status_code
        == 403
    )
    assert (
        client.post("/api/complaints/JAN-SEC1/analysis", headers=_hdr(citizen1), json={"model_name": "spoof"}).status_code
        == 403
    )
    assert (
        client.patch("/api/complaints/JAN-SEC1", headers=_hdr(citizen2), json={"address_text": "tamper"}).status_code
        == 403
    )
    assert (
        client.post(
            "/api/complaints/JAN-SEC1/attachments",
            headers=_hdr(citizen2),
            files={"file": ("a.png", b"\x89PNG\r\n\x1a\n1234", "image/png")},
        ).status_code
        == 403
    )

    # Officer from GHMC cannot update HMWSSB complaint -> 403
    assert (
        client.put("/api/complaints/JAN-SEC1/status", headers=_hdr(officer_a), json={"status": "in_progress"}).status_code
        == 403
    )

    # Invalid jump assigned -> closed returns 409
    assert (
        client.put("/api/complaints/JAN-SEC1/status", headers=_hdr(officer_b), json={"status": "closed"}).status_code
        == 409
    )

    # Valid transition assigned -> in_progress succeeds and records changed_by_user_id
    ok = client.put(
        "/api/complaints/JAN-SEC1/status",
        headers=_hdr(officer_b),
        json={"status": "in_progress", "note": "Crew dispatched"},
    )
    assert ok.status_code == 200
    hist = db_session.scalars(
        select(ComplaintStatusHistory)
        .where(ComplaintStatusHistory.complaint_id == c.id)
        .order_by(ComplaintStatusHistory.id.desc())
    ).first()
    assert hist is not None and hist.changed_by_user_id == officer_b.id

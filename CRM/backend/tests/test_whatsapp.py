from sqlalchemy import select

from app.api.routes import whatsapp as wa_route
from app.models.complaint import Complaint
from app.models.department import Department
from app.models.social import District, State
from app.models.status_history import ComplaintStatusHistory
from app.models.user import User
from app.services.whatsapp import notify_status_change, send_whatsapp, strip_to_indian_phone, to_e164_india


def _post_wa(client, phone: str, body: str = "", lat: str | None = None, lon: str | None = None):
    data = {"From": f"whatsapp:+91{phone}", "Body": body}
    if lat is not None and lon is not None:
        data["Latitude"] = lat
        data["Longitude"] = lon
    return client.post("/api/webhook/whatsapp", data=data)


def test_phone_normalization_and_unconfigured_noop():
    assert strip_to_indian_phone("whatsapp:+919876543210") == "9876543210"
    assert to_e164_india("9876543210") == "+919876543210"
    assert send_whatsapp("9876543210", "hello") is False
    assert notify_status_change("9876543210", "JAN-123", "resolved", title="Leak") is False


def test_whatsapp_full_manual_filing_and_status(client, db_session, monkeypatch):
    wa_route._sessions.clear()
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(wa_route, "send_whatsapp", lambda phone, msg: (sent.append((phone, msg)), True)[1])
    monkeypatch.setattr(
        wa_route,
        "call_text_classify",
        lambda _text: {"model_name": "text-intel", "available": False, "latency_ms": 1, "data": None, "error": "offline"},
    )

    # Unregistered number
    res = _post_wa(client, "9999999999", "hi")
    assert res.status_code == 200 and "<Response></Response>" in res.text
    assert "register" in sent[-1][1].lower()

    # Seed citizen, state, district, dept, officer
    st = State(name="Telangana")
    db_session.add(st)
    db_session.flush()
    dist = District(state_id=st.id, name="Hyderabad")
    dept = Department(code="HMWSSB", name="HMWSSB", is_active=True)
    db_session.add_all([dist, dept])
    db_session.flush()
    citizen = User(full_name="Meera", email="meera@example.com", phone="9876543210", role="citizen", is_active=True)
    officer = User(
        full_name="Rao AE",
        email="rao@hmwssb.gov.in",
        role="officer",
        department_id=dept.id,
        district_id=dist.id,
        is_active=True,
    )
    db_session.add_all([citizen, officer])
    db_session.commit()

    # Help
    _post_wa(client, "9876543210", "help")
    assert "Meera" in sent[-1][1]

    # Step 1: Complaint text
    _post_wa(client, "9876543210", "No water supply in our street for three days.")
    assert "Category detected" in sent[-1][1]

    # Step 2: Manual location
    _post_wa(client, "9876543210", "1")
    assert "Telangana" in sent[-1][1]

    # Step 3: Select state 1
    _post_wa(client, "9876543210", "1")
    assert "Hyderabad" in sent[-1][1]

    # Step 4: Select district 1 -> preview
    _post_wa(client, "9876543210", "1")
    assert "Complaint Preview" in sent[-1][1]
    assert "HMWSSB" in sent[-1][1]

    # Step 5: Confirm YES
    _post_wa(client, "9876543210", "YES")
    assert "Complaint Filed Successfully" in sent[-1][1]

    complaint = db_session.scalar(select(Complaint).where(Complaint.user_id == citizen.id))
    assert complaint is not None
    assert complaint.assigned_officer_id == officer.id
    assert complaint.status == "assigned"

    history = db_session.scalars(
        select(ComplaintStatusHistory).where(ComplaintStatusHistory.complaint_id == complaint.id)
    ).all()
    assert len(history) >= 1

    # Status command
    _post_wa(client, "9876543210", "status")
    assert complaint.public_id in sent[-1][1]


def test_whatsapp_gps_location_and_cancel(client, db_session, monkeypatch):
    wa_route._sessions.clear()
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(wa_route, "send_whatsapp", lambda phone, msg: (sent.append((phone, msg)), True)[1])
    monkeypatch.setattr(
        wa_route,
        "call_text_classify",
        lambda _text: {"model_name": "text-intel", "available": False, "latency_ms": 1, "data": None, "error": "offline"},
    )
    monkeypatch.setattr(
        wa_route,
        "reverse_geocode",
        lambda _lat, _lon: {"state": "Telangana State", "district": "Hyderabad"},
    )

    st = State(name="Telangana")
    db_session.add(st)
    db_session.flush()
    db_session.add(District(state_id=st.id, name="Hyderabad"))
    db_session.add(User(full_name="Ravi", email="ravi@example.com", phone="9123456789", role="citizen", is_active=True))
    db_session.commit()

    _post_wa(client, "9123456789", "Big pothole on the main road near bus stop.")
    _post_wa(client, "9123456789", "2")
    _post_wa(client, "9123456789", "", lat="17.3850", lon="78.4867")
    assert "Complaint Preview" in sent[-1][1]
    assert "Hyderabad, Telangana" in sent[-1][1]

    _post_wa(client, "9123456789", "cancel")
    assert "Cancelled" in sent[-1][1]
    assert wa_route._get_session("9123456789") is None

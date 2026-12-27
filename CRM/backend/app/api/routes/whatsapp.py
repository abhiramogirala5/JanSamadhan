"""Twilio WhatsApp webhook route (non-LLM, deterministic state machine)."""
import time
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import settings
from app.models.complaint import Complaint
from app.models.department import Department
from app.models.social import District, State
from app.models.status_history import ComplaintStatusHistory
from app.models.user import User
from app.services.assignment_and_sla import auto_assign_officer
from app.services.fusion import fuse_classification
from app.services.geocoding import reverse_geocode
from app.services.ml_gateway import call_text_classify
from app.services.rules import (
    classify_rules,
    compute_sla_deadline,
    generate_template_title,
    route_department,
)
from app.services.whatsapp import send_whatsapp, strip_to_indian_phone

router = APIRouter(prefix="/webhook", tags=["whatsapp"])

# In-memory multi-step session store (suitable for single-worker demo).
_SESSION_TTL_SECONDS = 15 * 60
_sessions: dict[str, dict[str, Any]] = {}

PRIORITY_EMOJI = {"critical": "🚨", "high": "🔴", "medium": "🟡", "low": "🟢"}
STATUS_EMOJI = {
    "submitted": "⏳",
    "assigned": "📌",
    "under_review": "👀",
    "in_progress": "🔧",
    "resolved": "✅",
    "rejected": "❌",
    "escalated": "🔺",
}


def _get_session(phone: str) -> dict[str, Any] | None:
    sess = _sessions.get(phone)
    if not sess:
        return None
    if time.time() > sess["expires_at"]:
        _sessions.pop(phone, None)
        return None
    return sess


def _set_session(phone: str, step: str, data: dict[str, Any]) -> None:
    _sessions[phone] = {"step": step, "data": data, "expires_at": time.time() + _SESSION_TTL_SECONDS}


def _clear_session(phone: str) -> None:
    _sessions.pop(phone, None)


def _xml_ok() -> Response:
    return Response(content="<Response></Response>", media_type="text/xml")


def _parse_float(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _classify_complaint(text: str) -> dict[str, Any]:
    rule_result = classify_rules(text)
    p3_result = call_text_classify(text)
    fused = fuse_classification(rule_result, p3_result=p3_result)
    routing = route_department(fused["category"])
    sla_hours, sla_deadline = compute_sla_deadline(fused["category"], fused["priority"])
    return {
        "category": fused["category"],
        "priority": fused["priority"],
        "confidence": fused.get("category_confidence", rule_result.get("confidence", 0.0)),
        "requires_review": fused.get("requires_review", False),
        "dept_code": routing["department_code"],
        "dept_name": routing["department_name"],
        "sla_hours": sla_hours,
        "sla_deadline": sla_deadline,
    }


def _supported_states(db: Session) -> list[dict[str, Any]]:
    rows = db.scalars(select(State).order_by(State.name)).all()
    if rows:
        return [{"num": str(i + 1), "id": r.id, "name": r.name} for i, r in enumerate(rows)]
    return [{"num": "1", "id": None, "name": "Telangana"}]


def _state_list_text(states: list[dict[str, Any]]) -> str:
    return "\n".join(f"*{s['num']}.* {s['name']}" for s in states)


def _send_status_summary(db: Session, phone: str, user: User) -> None:
    complaints = db.scalars(
        select(Complaint)
        .where(Complaint.user_id == user.id)
        .order_by(Complaint.created_at.desc())
        .limit(5)
    ).all()
    if not complaints:
        send_whatsapp(
            phone,
            "You haven't filed any complaints yet.\n\nJust describe your problem and I'll file one for you!",
        )
        return

    lines = [
        f"{STATUS_EMOJI.get(c.status, '📋')} *{c.public_id}* — {c.status.replace('_', ' ')}\n"
        f"   {(c.title or c.description)[:50]}"
        for c in complaints
    ]
    send_whatsapp(
        phone,
        f"*Your Recent Complaints*\n\n" + "\n\n".join(lines) + f"\n\nFull details: {settings.frontend_url}",
    )


def _proceed_to_confirmation(
    db: Session,
    phone: str,
    data: dict[str, Any],
    state: dict[str, Any],
    district: dict[str, Any] | None,
) -> None:
    result = data["result"]
    dept = db.scalar(select(Department).where(Department.code == result["dept_code"]))
    dept_name = dept.name if dept else result["dept_name"]
    dept_id = dept.id if dept else None

    _set_session(
        phone,
        "awaiting_confirmation",
        {
            **data,
            "state": state,
            "district": district,
            "dept_id": dept_id,
            "dept_name": dept_name,
        },
    )
    emoji = PRIORITY_EMOJI.get(result["priority"], "🟡")
    loc = f"{district['name']}, {state['name']}" if district else state["name"]
    send_whatsapp(
        phone,
        f"*Complaint Preview*\n\n"
        f"Category: {result['category'].replace('_', ' ')}\n"
        f"Department: {dept_name}\n"
        f"{emoji} Priority: {result['priority']}\n"
        f"Location: {loc}\n"
        f"SLA: {result['sla_hours']} hours\n\n"
        f"Reply *YES* to file this complaint\nReply *NO* to cancel",
    )


def _handle_gps_location(
    db: Session,
    phone: str,
    session: dict[str, Any],
    latitude: float,
    longitude: float,
) -> None:
    geo = reverse_geocode(latitude, longitude)
    states = _supported_states(db)
    raw_state = (geo.get("state") or "").strip()
    if not raw_state:
        _set_session(phone, "awaiting_state", session["data"])
        send_whatsapp(
            phone,
            f"Couldn't detect your state from that location. Please select manually:\n\n{_state_list_text(states)}",
        )
        return

    norm = raw_state.lower().replace(" state", "").strip()
    matched_state = next(
        (s for s in states if norm in s["name"].lower() or s["name"].lower() in norm),
        None,
    )
    if not matched_state:
        _set_session(phone, "awaiting_state", session["data"])
        send_whatsapp(
            phone,
            f"Your location ({raw_state}) isn't supported yet. Please select:\n\n{_state_list_text(states)}",
        )
        return

    matched_district = None
    geo_dist = (geo.get("district") or "").lower().strip()
    if matched_state["id"] is not None and geo_dist:
        districts = db.scalars(
            select(District).where(District.state_id == matched_state["id"]).order_by(District.name).limit(20)
        ).all()
        for d in districts:
            if geo_dist in d.name.lower() or d.name.lower() in geo_dist:
                matched_district = {"id": d.id, "name": d.name}
                break

    data = {**session["data"], "latitude": latitude, "longitude": longitude}
    _proceed_to_confirmation(db, phone, data, matched_state, matched_district)


def _file_complaint(db: Session, phone: str, user: User, data: dict[str, Any]) -> None:
    _clear_session(phone)
    result = data["result"]
    state = data.get("state") or {}
    district = data.get("district")
    ticket = f"JAN-{uuid4().hex[:10].upper()}"
    title = generate_template_title(data["text"], result["category"], result["priority"])

    complaint = Complaint(
        public_id=ticket,
        user_id=user.id,
        title=title,
        description=data["text"],
        category=result["category"],
        priority=result["priority"],
        status="submitted",
        assigned_department_id=data.get("dept_id"),
        state_id=state.get("id"),
        district_id=district.get("id") if district else None,
        latitude=data.get("latitude"),
        longitude=data.get("longitude"),
        sla_deadline=result["sla_deadline"],
        is_public=True,
        is_anonymous=False,
    )
    db.add(complaint)
    db.flush()

    loc = f"{district['name']}, {state.get('name', '')}" if district else state.get("name", "")
    review_tag = " [REQUIRES_REVIEW]" if result.get("requires_review") else ""
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.id,
            old_status=None,
            new_status="submitted",
            changed_by_user_id=user.id,
            note=f"Filed via WhatsApp. Category: {result['category']}. Routed to {data['dept_name']}. Location: {loc}.{review_tag}",
        )
    )
    db.commit()
    db.refresh(complaint)

    # Auto-assign matching officer if department exists
    auto_assign_officer(db, complaint)

    send_whatsapp(
        phone,
        f"*Complaint Filed Successfully!*\n\n"
        f"Ticket: *{ticket}*\n"
        f"Issue: {title}\n"
        f"Department: {data['dept_name']}\n"
        f"Location: {loc}\n"
        f"Expected resolution: {result['sla_hours']}h\n\n"
        f"Track online: {settings.frontend_url}",
    )


@router.post("/whatsapp")
async def whatsapp_webhook(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    from_raw = str(form.get("From", ""))
    body = str(form.get("Body", "")).strip()
    latitude = _parse_float(form.get("Latitude"))
    longitude = _parse_float(form.get("Longitude"))
    is_location_share = latitude is not None and longitude is not None

    phone = strip_to_indian_phone(from_raw)
    if not phone or (not body and not is_location_share):
        return _xml_ok()

    user = db.scalar(select(User).where(User.phone == phone, User.role == "citizen"))
    if not user:
        send_whatsapp(
            phone,
            f"*JanSamadhan*\n\nHi! We couldn't find an account linked to this number.\n\n"
            f"Please register first at:\n{settings.frontend_url}/register",
        )
        return _xml_ok()

    session = _get_session(phone)
    msg = body.lower().strip()

    if msg in {"cancel", "quit", "exit"}:
        _clear_session(phone)
        send_whatsapp(phone, "Cancelled. Type *HELP* to start again.")
        return _xml_ok()

    if msg in {"status", "my complaints", "check"}:
        _send_status_summary(db, phone, user)
        return _xml_ok()

    if not session and msg in {"help", "hi", "hello", "start", "menu"}:
        send_whatsapp(
            phone,
            f"*JanSamadhan — WhatsApp Bot*\n\nHello {user.full_name}!\n\n"
            f"- Type your *complaint* in plain language to file one\n"
            f"- Type *STATUS* to check your complaints\n"
            f"- Type *CANCEL* anytime to stop",
        )
        return _xml_ok()

    if session:
        step = session["step"]
        if step == "awaiting_location_choice":
            if msg == "1":
                states = _supported_states(db)
                _set_session(phone, "awaiting_state", session["data"])
                send_whatsapp(phone, f"Which *state* is this complaint from?\n\n{_state_list_text(states)}")
            elif msg == "2":
                _set_session(phone, "awaiting_location_share", session["data"])
                send_whatsapp(
                    phone,
                    "Please share your current location in WhatsApp, or reply *1* to select manually.",
                )
            else:
                send_whatsapp(phone, "Please reply with *1* (manual) or *2* (share location).")
            return _xml_ok()

        if step == "awaiting_state":
            if is_location_share:
                _handle_gps_location(db, phone, session, latitude, longitude)
                return _xml_ok()
            states = _supported_states(db)
            matched = next(
                (s for s in states if s["num"] == body or s["name"].lower() == msg),
                None,
            )
            if not matched:
                send_whatsapp(phone, f"Please reply with a valid number:\n\n{_state_list_text(states)}")
                return _xml_ok()
            if matched["id"] is None:
                _proceed_to_confirmation(db, phone, session["data"], matched, None)
                return _xml_ok()
            districts = db.scalars(
                select(District).where(District.state_id == matched["id"]).order_by(District.name).limit(20)
            ).all()
            if not districts:
                _proceed_to_confirmation(db, phone, session["data"], matched, None)
                return _xml_ok()
            dist_list = [{"id": d.id, "name": d.name} for d in districts]
            _set_session(phone, "awaiting_district", {**session["data"], "state": matched, "districts": dist_list})
            formatted = "\n".join(f"*{i + 1}.* {d['name']}" for i, d in enumerate(dist_list))
            send_whatsapp(phone, f"Select your district in {matched['name']}:\n\n{formatted}")
            return _xml_ok()

        if step == "awaiting_district":
            districts = session["data"]["districts"]
            try:
                idx = int(body) - 1
            except ValueError:
                idx = -1
            if idx < 0 or idx >= len(districts):
                formatted = "\n".join(f"*{i + 1}.* {d['name']}" for i, d in enumerate(districts))
                send_whatsapp(phone, f"Please reply with a valid number:\n\n{formatted}")
                return _xml_ok()
            _proceed_to_confirmation(db, phone, session["data"], session["data"]["state"], districts[idx])
            return _xml_ok()

        if step == "awaiting_location_share":
            if is_location_share:
                _handle_gps_location(db, phone, session, latitude, longitude)
            elif msg == "1":
                states = _supported_states(db)
                _set_session(phone, "awaiting_state", session["data"])
                send_whatsapp(phone, f"Which *state* is this complaint from?\n\n{_state_list_text(states)}")
            else:
                send_whatsapp(phone, "Please share your location or reply *1* to select manually.")
            return _xml_ok()

        if step == "awaiting_confirmation":
            if msg in {"yes", "y", "haan", "ha"}:
                _file_complaint(db, phone, user, session["data"])
            elif msg in {"no", "n", "nahi", "nope"}:
                _clear_session(phone)
                send_whatsapp(phone, "Complaint cancelled. Text us anytime to file a new one.")
            else:
                send_whatsapp(phone, "Please reply *YES* to confirm or *NO* to cancel.")
            return _xml_ok()

    if len(body) < 10:
        send_whatsapp(phone, "Please describe your problem in a bit more detail so I can file it correctly.")
        return _xml_ok()

    result = _classify_complaint(body)
    _set_session(phone, "awaiting_location_choice", {"text": body, "result": result})
    emoji = PRIORITY_EMOJI.get(result["priority"], "🟡")
    send_whatsapp(
        phone,
        f"*JanSamadhan*\n\nGot it! I've understood your complaint.\n\n"
        f"Category detected: {result['category'].replace('_', ' ')}\n"
        f"{emoji} Priority: {result['priority']}\n\n"
        f"How would you like to provide your location?\n"
        f"*1.* Select state & district manually\n"
        f"*2.* Share my current location",
    )
    return _xml_ok()

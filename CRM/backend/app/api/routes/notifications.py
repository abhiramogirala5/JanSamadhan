import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.security import decode_access_token
from app.models.social import Notification, NotificationPreference
from app.models.user import User
from app.services.notifications import emit_event, subscribe, unsubscribe

router = APIRouter(prefix="/notifications", tags=["Notifications"])


class MarkReadRequest(BaseModel):
    ids: list[int] | None = None
    all: bool = False


class PreferencesRequest(BaseModel):
    in_app_enabled: bool | None = None
    email_enabled: bool | None = None
    sms_enabled: bool | None = None


def _unread_count(db: Session, user_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )


@router.get("")
def get_notifications(
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    rows = list(db.scalars(stmt.order_by(Notification.created_at.desc()).limit(limit)).all())
    return {
        "notifications": [
            {
                "id": n.id,
                "type": n.type,
                "title": n.title,
                "message": n.message,
                "complaint_id": n.complaint_id,
                "is_read": n.is_read,
                "created_at": n.created_at,
            }
            for n in rows
        ],
        "unreadCount": _unread_count(db, user.id),
    }


@router.put("/read")
def mark_read(
    payload: MarkReadRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if not payload.all and payload.ids:
        stmt = stmt.where(Notification.id.in_(payload.ids))
    for n in db.scalars(stmt).all():
        n.is_read = True
    db.commit()
    count = _unread_count(db, user.id)
    emit_event(user.id, "unread_count", {"unreadCount": count})
    return {"message": "Marked as read", "unreadCount": count}


@router.put("/preferences")
def update_preferences(
    payload: PreferencesRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pref = db.scalar(
        select(NotificationPreference).where(NotificationPreference.user_id == user.id)
    )
    if pref is None:
        pref = NotificationPreference(user_id=user.id)
        db.add(pref)
    for key, val in payload.model_dump(exclude_none=True).items():
        setattr(pref, key, val)
    db.commit()
    db.refresh(pref)
    return {
        "preferences": {
            "in_app_enabled": pref.in_app_enabled,
            "email_enabled": pref.email_enabled,
            "sms_enabled": pref.sms_enabled,
        }
    }


@router.delete("")
def clear_notifications(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.execute(delete(Notification).where(Notification.user_id == user.id))
    db.commit()
    emit_event(user.id, "cleared", {"success": True, "unreadCount": 0})
    return {"message": "All notifications cleared", "unreadCount": 0}


@router.delete("/{notification_id}")
def delete_notification(
    notification_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    note = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user.id,
        )
    )
    if not note:
        raise HTTPException(404, "Notification not found")
    db.delete(note)
    db.commit()
    count = _unread_count(db, user.id)
    emit_event(user.id, "unread_count", {"unreadCount": count})
    return {"message": "Deleted", "unreadCount": count}


@router.get("/stream")
async def stream_notifications(
    request: Request,
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    raw_token = token
    if not raw_token:
        header = request.headers.get("Authorization") or ""
        if header.startswith("Bearer "):
            raw_token = header[7:].strip()

    decoded = decode_access_token(raw_token) if raw_token else None
    if not decoded or "userId" not in decoded:
        raise HTTPException(401, "Unauthorized SSE connection")

    user_id = int(decoded["userId"])
    queue = subscribe(user_id)

    async def event_gen():
        try:
            yield f"event: connected\ndata: {json.dumps({'ok': True})}\n\n"
            while not await request.is_disconnected():
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: {item['event']}\ndata: {json.dumps(item['data'])}\n\n"
                except TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            unsubscribe(user_id, queue)

    return StreamingResponse(event_gen(), media_type="text/event-stream")

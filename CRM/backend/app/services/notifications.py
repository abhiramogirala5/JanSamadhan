"""Postgres-backed notification store + lightweight in-memory SSE hub."""

import asyncio
from collections import defaultdict

from sqlalchemy.orm import Session

from app.models.social import Notification

_subscribers: dict[int, set[asyncio.Queue]] = defaultdict(set)


def subscribe(user_id: int) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue()
    _subscribers[user_id].add(q)
    return q


def unsubscribe(user_id: int, q: asyncio.Queue) -> None:
    queues = _subscribers.get(user_id)
    if queues:
        queues.discard(q)
        if not queues:
            _subscribers.pop(user_id, None)


def emit_event(user_id: int, event: str, payload: dict) -> None:
    for q in list(_subscribers.get(user_id, ())):
        try:
            q.put_nowait({"event": event, "data": payload})
        except asyncio.QueueFull:
            pass


def create_notification(
    db: Session,
    user_id: int,
    title: str,
    message: str,
    ntype: str = "info",
    complaint_id: int | None = None,
) -> Notification:
    note = Notification(
        user_id=user_id,
        type=ntype,
        title=title,
        message=message,
        complaint_id=complaint_id,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    emit_event(
        user_id,
        "notification",
        {"id": note.id, "type": note.type, "title": note.title, "message": note.message},
    )
    return note

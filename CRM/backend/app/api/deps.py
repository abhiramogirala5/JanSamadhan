import uuid as _uuid
from collections.abc import Generator

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.database.session import SessionLocal
from app.models.complaint import Complaint
from app.models.user import User


def find_complaint(db: Session, identifier: str) -> Complaint | None:
    """Look up a complaint by ticket number (`public_id`) or UUID primary key (`id`)."""
    item = db.scalar(select(Complaint).where(Complaint.public_id == identifier))
    if item is not None:
        return item
    try:
        _uuid.UUID(identifier)
        return db.get(Complaint, identifier)
    except ValueError:
        return None


def get_db() -> Generator[Session, None, None]:
    if SessionLocal is None:
        raise HTTPException(
            status_code=503,
            detail="DATABASE_URL is not configured in backend/.env",
        )
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _extract_bearer(request: Request) -> str | None:
    header = request.headers.get("Authorization") or ""
    if header.startswith("Bearer "):
        return header[7:].strip()
    return None


def get_optional_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User | None:
    token = _extract_bearer(request)
    if not token:
        return None
    payload = decode_access_token(token)
    if not payload or "userId" not in payload:
        return None
    user = db.get(User, str(payload["userId"]))
    if not user or not user.is_active:
        return None
    return user


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user


def require_roles(*roles: str):
    def _check(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user

    return _check

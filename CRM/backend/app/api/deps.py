from collections.abc import Generator

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.database.session import SessionLocal
from app.models.user import User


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
    user = db.get(User, int(payload["userId"]))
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

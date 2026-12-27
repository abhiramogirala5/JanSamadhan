from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.core.security import create_access_token
from app.models.attachment import Attachment
from app.models.user import User


def _auth_headers(db_session, role: str = "admin") -> dict[str, str]:
    user = User(full_name="Test Actor", email=f"{role}_att@example.com", role=role, is_active=True)
    db_session.add(user)
    db_session.commit()
    token = create_access_token(user.id, user.role, user.department_id)
    return {"Authorization": f"Bearer {token}"}


def _create_complaint(client) -> str:
    res = client.post(
        "/api/v1/complaints",
        json={"description": "Broken streetlight on 3rd cross lane causing darkness."},
    )
    assert res.status_code == 201
    return res.json()["public_id"]


def test_upload_valid_image_attachment(client, db_session):
    headers = _auth_headers(db_session)
    public_id = _create_complaint(client)
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

    res = client.post(
        f"/api/v1/complaints/{public_id}/attachments",
        headers=headers,
        files={"file": ("evidence.png", png_bytes, "image/png")},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["complaint_id"] == public_id
    assert body["stored_name"].endswith(".png")
    assert body["size_bytes"] == len(png_bytes)

    stored_path = Path(settings.upload_dir) / body["stored_name"]
    assert stored_path.exists()
    assert stored_path.read_bytes() == png_bytes

    record = db_session.scalar(
        select(Attachment).where(Attachment.id == body["attachment_id"])
    )
    assert record is not None
    assert record.original_name == "evidence.png"
    assert record.content_type == "image/png"


def test_upload_rejects_unsupported_type(client, db_session):
    headers = _auth_headers(db_session)
    public_id = _create_complaint(client)
    res = client.post(
        f"/api/v1/complaints/{public_id}/attachments",
        headers=headers,
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert res.status_code == 415


def test_upload_rejects_empty_file(client, db_session):
    headers = _auth_headers(db_session)
    public_id = _create_complaint(client)
    res = client.post(
        f"/api/v1/complaints/{public_id}/attachments",
        headers=headers,
        files={"file": ("empty.jpg", b"", "image/jpeg")},
    )
    assert res.status_code == 400


def test_upload_rejects_oversized_file(client, db_session, monkeypatch):
    headers = _auth_headers(db_session)
    monkeypatch.setattr(settings, "max_upload_mb", 1)
    public_id = _create_complaint(client)
    oversized = b"\xff\xd8\xff" + b"\x00" * (1024 * 1024)
    res = client.post(
        f"/api/v1/complaints/{public_id}/attachments",
        headers=headers,
        files={"file": ("big.jpg", oversized, "image/jpeg")},
    )
    assert res.status_code == 413


def test_upload_unknown_complaint_returns_404(client, db_session):
    headers = _auth_headers(db_session)
    res = client.post(
        "/api/v1/complaints/JAN-UNKNOWN/attachments",
        headers=headers,
        files={"file": ("photo.png", b"\x89PNG\r\n\x1a\n1234", "image/png")},
    )
    assert res.status_code == 404

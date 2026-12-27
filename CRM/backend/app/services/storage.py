import hashlib
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile

from app.core.config import settings

ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}


def detect_image_format(data: bytes) -> str | None:
    """Inspect magic bytes instead of trusting client MIME header alone."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def analyze_image_locally(data: bytes, content_type: str | None = None) -> dict:
    """Fast local image inspection (no LLM)."""
    detected = detect_image_format(data)
    features = []
    if detected:
        features.append(f"magic_{detected.split('/')[1]}")
    if content_type:
        features.append(f"header_{content_type}")
    return {
        "size_bytes": len(data),
        "sha256": sha256_hex(data),
        "detected_format": detected,
        "header_matches_magic": (detected == content_type) if (detected and content_type) else None,
        "detected_features": features,
    }


async def save_image(file: UploadFile) -> tuple[str, int]:
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(415, "Only JPEG, PNG and WEBP images are allowed")

    data = await file.read()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if not data:
        raise HTTPException(400, "Empty file")
    if len(data) > max_bytes:
        raise HTTPException(413, "File exceeds upload size limit")

    suffix = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
    }[file.content_type]

    folder = Path(settings.upload_dir)
    folder.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid4().hex}{suffix}"
    (folder / stored_name).write_bytes(data)
    return stored_name, len(data)

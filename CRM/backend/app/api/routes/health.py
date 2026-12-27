from datetime import datetime, timezone

from fastapi import APIRouter

router = APIRouter(tags=["Health"])


@router.get("/health")
def health():
    return {
        "status": "ok",
        "service": "Jansamadhan API",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

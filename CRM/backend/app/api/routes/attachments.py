from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.attachment import Attachment
from app.models.complaint import Complaint
from app.models.user import User
from app.services.storage import save_image

router = APIRouter(prefix="/complaints", tags=["Attachments"])


@router.post("/{public_id}/attachments", status_code=201)
async def upload_attachment(
    public_id: str,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    complaint = db.scalar(
        select(Complaint).where(Complaint.public_id == public_id)
    )
    if complaint is None:
        raise HTTPException(404, "Complaint not found")
    if (
        user.role == "citizen"
        and complaint.user_id is not None
        and complaint.user_id != user.id
    ):
        raise HTTPException(403, "You can only attach files to your own complaints")

    stored_name, size = await save_image(file)
    record = Attachment(
        complaint_id=complaint.id,
        stored_name=stored_name,
        original_name=file.filename or "upload",
        content_type=file.content_type or "application/octet-stream",
        size_bytes=size,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return {
        "attachment_id": record.id,
        "complaint_id": public_id,
        "stored_name": record.stored_name,
        "size_bytes": record.size_bytes,
    }

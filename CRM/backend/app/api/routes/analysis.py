from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_roles
from app.models.analysis import ComplaintAnalysis
from app.models.complaint import Complaint
from app.models.user import User
from app.schemas.analysis import AnalysisIngest

router = APIRouter(prefix="/complaints", tags=["Analysis"])


@router.post("/{public_id}/analysis", status_code=201)
def save_analysis(
    public_id: str,
    payload: AnalysisIngest,
    _actor: User = Depends(require_roles("officer", "admin", "super_admin")),
    db: Session = Depends(get_db),
):
    complaint = db.scalar(
        select(Complaint).where(Complaint.public_id == public_id)
    )
    if complaint is None:
        raise HTTPException(404, "Complaint not found")

    record = ComplaintAnalysis(
        complaint_id=complaint.id,
        model_name=payload.model_name,
        model_version=payload.model_version,
        category=payload.category,
        language=payload.language,
        priority=payload.priority,
        confidence=payload.confidence,
        result_json=payload.result_json,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return {"analysis_id": record.id, "complaint_id": public_id, "saved": True}

"""Lightweight Postgres outbox worker for async non-LLM ML enrichment.

Usage (from CRM/backend):
    python -m app.workers.enrichment_worker --once
    python -m app.workers.enrichment_worker --interval 5
"""
import argparse
from datetime import datetime, timezone
import logging
from pathlib import Path
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.analysis import ComplaintAnalysis
from app.models.attachment import Attachment
from app.models.complaint import Complaint
from app.models.department import Department
from app.models.outbox import EnrichmentJob
from app.services.assignment_and_sla import find_and_link_duplicates
from app.services.fusion import fuse_classification
from app.services.ml_gateway import call_clip_batch_similarity, call_clip_embed, call_text_classify
from app.services.rules import (
    classify_rules,
    compute_sla_deadline,
    generate_template_title,
    route_department,
)

logger = logging.getLogger(__name__)


def _compute_clip_image_similarities(db: Session, complaint: Complaint) -> dict[int, float] | None:
    """Compute CLIP image cosine similarities vs. nearby same-category complaints if available."""
    att = db.scalar(
        select(Attachment)
        .where(Attachment.complaint_id == complaint.id)
        .order_by(Attachment.id.asc())
        .limit(1)
    )
    if att is None:
        return None
    upload_root = Path(settings.upload_dir)
    img_path = upload_root / att.stored_name
    if not img_path.is_file():
        return None

    embed_res = call_clip_embed(img_path.read_bytes())
    db.add(
        ComplaintAnalysis(
            complaint_id=complaint.id,
            model_name=embed_res.get("model_name", "clip-vit-b32"),
            latency_ms=embed_res.get("latency_ms"),
            result_json={"available": embed_res.get("available"), "error": embed_res.get("error")},
        )
    )
    query_vec = (embed_res.get("data") or {}).get("embedding")
    if not embed_res.get("available") or not query_vec:
        return None

    # Gather first attachment embedding for nearby candidate complaints with images
    cand_rows = list(
        db.scalars(
            select(Complaint).where(
                Complaint.id != complaint.id,
                Complaint.status != "rejected",
            )
        ).all()
    )
    candidates_payload: list[dict[str, Any]] = []
    for cand in cand_rows:
        cand_att = db.scalar(
            select(Attachment)
            .where(Attachment.complaint_id == cand.id)
            .order_by(Attachment.id.asc())
            .limit(1)
        )
        if cand_att is None:
            continue
        cand_path = upload_root / cand_att.stored_name
        if not cand_path.is_file():
            continue
        cand_embed = call_clip_embed(cand_path.read_bytes())
        cand_vec = (cand_embed.get("data") or {}).get("embedding")
        if cand_embed.get("available") and cand_vec:
            candidates_payload.append({"id": cand.id, "embedding": cand_vec})

    if not candidates_payload:
        return None

    sim_res = call_clip_batch_similarity(query_vec, candidates_payload)
    if not sim_res.get("available"):
        return None
    results = (sim_res.get("data") or {}).get("results") or []
    return {int(r["id"]): float(r["similarity"]) for r in results if "id" in r and "similarity" in r}


def enqueue_enrichment_job(
    db: Session,
    complaint_id: str,
    job_type: str = "enrich_complaint",
    payload: dict[str, Any] | None = None,
) -> EnrichmentJob:
    """Insert a pending outbox job inside the caller's DB session."""
    job = EnrichmentJob(
        complaint_id=complaint_id,
        job_type=job_type,
        status="pending",
        payload_json=payload or {},
    )
    db.add(job)
    return job


def process_job(db: Session, job: EnrichmentJob) -> dict[str, Any]:
    """Process one enrichment job. Never overwrites manual_override=True."""
    complaint = db.get(Complaint, job.complaint_id)
    if complaint is None:
        job.status = "failed"
        job.attempts += 1
        job.last_error = f"Complaint {job.complaint_id} not found"
        job.processed_at = datetime.now(timezone.utc)
        db.commit()
        return {"job_id": job.id, "status": "failed", "reason": "complaint_not_found"}

    job_id = job.id
    complaint_id = job.complaint_id
    attempt_count = (job.attempts or 0) + 1
    job.attempts = attempt_count
    job.status = "processing"
    complaint.triage_status = "processing"
    db.flush()

    try:
        if complaint.manual_override:
            job.status = "completed"
            job.processed_at = datetime.now(timezone.utc)
            complaint.triage_status = "skipped_override"
            db.commit()
            return {"job_id": job.id, "status": "skipped_override", "complaint_id": complaint.id}

        rule_result = classify_rules(complaint.description)
        p3_result = call_text_classify(complaint.description)

        # Log P3 inference run for AIML audit/evaluation
        db.add(
            ComplaintAnalysis(
                complaint_id=complaint.id,
                model_name=p3_result.get("model_name", "text-intelligence"),
                model_version=p3_result.get("model_version"),
                category=(p3_result.get("data") or {}).get("category"),
                priority=(p3_result.get("data") or {}).get("priority"),
                confidence=(p3_result.get("data") or {}).get("category_confidence"),
                latency_ms=p3_result.get("latency_ms"),
                result_json=p3_result,
            )
        )

        fused = fuse_classification(rule_result, p3_result=p3_result)
        complaint.category = fused["category"]
        complaint.priority = fused["priority"]
        complaint.requires_manual_review = bool(fused.get("requires_review", False))
        if not complaint.title:
            complaint.title = generate_template_title(
                complaint.description,
                category=fused["category"],
                priority=fused["priority"],
            )

        _sla_hours, sla_deadline = compute_sla_deadline(fused["category"], fused["priority"])
        if complaint.sla_deadline is None:
            complaint.sla_deadline = sla_deadline

        if complaint.assigned_department_id is None:
            routing = route_department(fused["category"])
            dept = db.scalar(select(Department).where(Department.code == routing["department_code"]))
            if dept:
                complaint.assigned_department_id = dept.id

        image_similarities = _compute_clip_image_similarities(db, complaint)
        dup_result = find_and_link_duplicates(db, complaint, image_similarities=image_similarities)

        complaint.triage_status = "completed"
        job.status = "completed"
        job.last_error = None
        job.processed_at = datetime.now(timezone.utc)
        db.commit()
        return {
            "job_id": job.id,
            "status": "completed",
            "complaint_id": complaint.id,
            "category": complaint.category,
            "priority": complaint.priority,
            "duplicate": dup_result,
        }
    except Exception as exc:
        db.rollback()
        # Re-fetch after rollback using plain ints so expired ORM attrs don't reset attempts
        job_row = db.get(EnrichmentJob, job_id)
        complaint_row = db.get(Complaint, complaint_id)
        if job_row is not None:
            job_row.attempts = max(job_row.attempts or 0, attempt_count)
            job_row.last_error = str(exc)[:1000]
            if job_row.attempts >= job_row.max_attempts:
                job_row.status = "failed"
                job_row.processed_at = datetime.now(timezone.utc)
                if complaint_row is not None:
                    complaint_row.triage_status = "failed"
            else:
                job_row.status = "pending"
                if complaint_row is not None:
                    complaint_row.triage_status = "pending"
            db.commit()
            return {"job_id": job_row.id, "status": job_row.status, "error": job_row.last_error}
        return {"job_id": job_id, "status": "failed", "error": str(exc)}


def process_pending_jobs(db: Session, limit: int = 10) -> list[dict[str, Any]]:
    """Fetch and process up to `limit` pending outbox jobs in FIFO order."""
    jobs = list(
        db.scalars(
            select(EnrichmentJob)
            .where(EnrichmentJob.status == "pending")
            .order_by(EnrichmentJob.created_at.asc(), EnrichmentJob.id.asc())
            .limit(limit)
        ).all()
    )
    return [process_job(db, job) for job in jobs]


def main() -> None:
    from app.database.session import SessionLocal

    parser = argparse.ArgumentParser(description="JanSamadhan enrichment outbox worker")
    parser.add_argument("--once", action="store_true", help="Process pending batch once and exit")
    parser.add_argument("--interval", type=float, default=5.0, help="Polling interval in seconds")
    parser.add_argument("--limit", type=int, default=10, help="Max jobs per poll")
    args = parser.parse_args()

    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL is not configured in backend/.env")

    while True:
        with SessionLocal() as db:
            results = process_pending_jobs(db, limit=args.limit)
            if results:
                logger.info("Processed %d enrichment job(s): %s", len(results), results)
        if args.once:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()

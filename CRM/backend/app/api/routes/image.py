from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.services.gemini_validator import is_gemini_enabled, validate_complaint_image
from app.services.ml_gateway import call_clip_relevance
from app.services.storage import ALLOWED_TYPES, analyze_image_locally

router = APIRouter(prefix="/image", tags=["Image Analysis"])


@router.post("/analyze")
async def analyze_image(
    image: UploadFile = File(...),
    category: str | None = Form(default=None),
    description: str | None = Form(default=None),
):
    """Non-LLM image analysis: magic-byte inspection + optional P4 CLIP relevance."""
    if image.content_type not in ALLOWED_TYPES:
        raise HTTPException(415, "Only JPEG, PNG and WEBP images are allowed")
    data = await image.read()
    if not data:
        raise HTTPException(400, "Empty file")

    local = analyze_image_locally(data, content_type=image.content_type)
    clip = call_clip_relevance(data)

    match_status = "uncertain"
    confidence = 0.5
    requires_review = False

    if clip.get("available") and clip.get("data"):
        scores = clip["data"].get("scores") or {}
        top_label = clip["data"].get("top_label")
        top_score = float(clip["data"].get("top_score", 0.0))
        if category and category in scores:
            cat_score = float(scores[category])
            if cat_score >= 0.35 or top_label == category:
                match_status = "match"
                confidence = round(max(cat_score, top_score if top_label == category else cat_score), 4)
            elif top_score > 0.60:
                match_status = "mismatch"
                confidence = round(top_score, 4)
                requires_review = True
        else:
            confidence = round(top_score, 4)
            match_status = "match" if top_score >= 0.40 else "uncertain"

    gemini_result = None
    if is_gemini_enabled():
        gemini_result = validate_complaint_image(
            data,
            mime_type=image.content_type or "image/jpeg",
            category=category,
            description=description,
        )
        if gemini_result.get("available") and gemini_result.get("data"):
            g_data = gemini_result["data"]
            match_status = g_data["match"]
            confidence = round(float(g_data.get("confidence", confidence)), 4)
            requires_review = match_status == "mismatch"

    return {
        "local_analysis": local,
        "clip_analysis": clip,
        "gemini_analysis": gemini_result,
        "image_analysis": {
            "match": match_status,
            "confidence": confidence,
            "requires_review": requires_review,
        },
        "status": "VERIFIED" if match_status == "match" else "REVIEW_REQUIRED" if requires_review else "LOCAL_ONLY",
    }

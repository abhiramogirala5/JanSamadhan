from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.fusion import fuse_classification
from app.services.ml_gateway import call_text_classify
from app.services.rules import classify_rules, generate_template_title

router = APIRouter(prefix="/nlp", tags=["NLP & Triage Preview"])


class NlpPreviewRequest(BaseModel):
    text: str = Field(min_length=3, max_length=10000)
    state_id: str | int | None = None
    use_ml_service: bool = True


class GenerateTitleRequest(BaseModel):
    text: str = Field(min_length=3, max_length=10000)
    category: str | None = None
    priority: str | None = None


@router.post("/preview")
def preview_classification(payload: NlpPreviewRequest):
    """Live non-LLM classification preview (rules + optional P3 model). No DB write."""
    rule_result = classify_rules(payload.text)
    p3_result = call_text_classify(payload.text) if payload.use_ml_service else None
    fused = fuse_classification(rule_result, p3_result=p3_result)
    return {
        **fused,
        "rule_prediction": rule_result,
        "text_prediction": p3_result,
        "suggested_title": generate_template_title(
            payload.text,
            category=fused["category"],
            priority=fused["priority"],
        ),
    }


@router.post("/generate-title")
def generate_title(payload: GenerateTitleRequest):
    """Deterministic template title generator (no LLM)."""
    title = generate_template_title(
        payload.text,
        category=payload.category,
        priority=payload.priority,
    )
    return {"title": title}

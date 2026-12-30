from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.constants import PRIORITY_ORDER
from app.services.fusion import fuse_classification
from app.services.gemini_validator import is_gemini_enabled, validate_complaint_text
from app.services.ml_gateway import call_text_classify
from app.services.rules import (
    classify_rules,
    compute_sla_deadline,
    generate_template_title,
    route_department,
)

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
    suggested_title = generate_template_title(
        payload.text,
        category=fused["category"],
        priority=fused["priority"],
    )
    gemini_result = None
    if is_gemini_enabled():
        gemini_result = validate_complaint_text(
            payload.text,
            suggested_category=fused["category"],
            suggested_priority=fused["priority"],
        )
        if gemini_result.get("available") and gemini_result.get("data"):
            g_data = gemini_result["data"]
            if g_data.get("category"):
                fused["category"] = g_data["category"]
            g_prio = g_data.get("priority")
            # Never let Gemini demote a rule-detected critical hazard
            if g_prio in PRIORITY_ORDER and fused["priority"] != "critical":
                if PRIORITY_ORDER.index(g_prio) >= PRIORITY_ORDER.index(fused["priority"]):
                    fused["priority"] = g_prio
            if g_data.get("title"):
                suggested_title = g_data["title"]

    routing = route_department(fused["category"])
    sla_hours, _sla_deadline = compute_sla_deadline(fused["category"], fused["priority"])

    return {
        **fused,
        "department": routing["department_name"],
        "department_code": routing["department_code"],
        "slaHours": sla_hours,
        "sla_hours": sla_hours,
        "rule_prediction": rule_result,
        "text_prediction": p3_result,
        "gemini_validation": gemini_result,
        "suggested_title": suggested_title,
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

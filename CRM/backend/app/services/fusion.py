"""Deterministic hybrid decision & multimodal duplicate fusion (no LLMs)."""

from typing import Any

from app.core.constants import (
    DUPLICATE_SEARCH_RADIUS_M,
    DUPLICATE_THRESHOLDS,
    DUPLICATE_WEIGHTS_WITH_IMAGE,
    DUPLICATE_WEIGHTS_WITHOUT_IMAGE,
    PRIORITY_ORDER,
)
from app.services.rules import compute_sla_deadline, haversine_meters, route_department


def _max_priority(p1: str, p2: str) -> str:
    idx1 = PRIORITY_ORDER.index(p1) if p1 in PRIORITY_ORDER else 1
    idx2 = PRIORITY_ORDER.index(p2) if p2 in PRIORITY_ORDER else 1
    return PRIORITY_ORDER[max(idx1, idx2)]


def fuse_classification(
    rule_result: dict[str, Any],
    p3_result: dict[str, Any] | None = None,
    clip_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Combine rule-based, P3 (IndicBERT+XGBoost), and P4 (CLIP) deterministically.

    Safety rule: weak ML never demotes a rule-detected critical hazard.
    Disagreements flag `requires_manual_review = True`.
    """
    final_category = rule_result["category"]
    final_confidence = float(rule_result["confidence"])
    final_priority = rule_result["priority"]
    requires_review = False
    reasons: list[str] = ["rule-based baseline"]

    if p3_result and p3_result.get("available") and p3_result.get("data"):
        p3 = p3_result["data"]
        p3_cat = p3.get("category")
        p3_conf = float(p3.get("category_confidence", 0.0))
        p3_prio = p3.get("priority")
        p3_prio_conf = float(p3.get("priority_confidence", 0.0))

        if p3_cat and p3_conf >= 0.60:
            if final_category == "other" or p3_conf >= final_confidence:
                final_category = p3_cat
                final_confidence = p3_conf
                reasons.append(f"p3-model selected ({p3_conf:.2f})")
            elif p3_cat != final_category:
                requires_review = True
                reasons.append(f"rule/p3 mismatch ({final_category} vs {p3_cat})")
        else:
            requires_review = True
            reasons.append("p3 low confidence")

        if p3_prio in PRIORITY_ORDER and p3_prio_conf >= 0.65:
            final_priority = _max_priority(final_priority, p3_prio)

    if clip_result and clip_result.get("available") and clip_result.get("data"):
        clip = clip_result["data"]
        top_label = clip.get("top_label")
        top_score = float(clip.get("top_score", 0.0))
        scores = clip.get("scores") or {}
        selected_score = float(scores.get(final_category, 0.0))
        if top_score > 0.60 and top_label != final_category and selected_score < 0.35:
            requires_review = True
            reasons.append(f"clip mismatch ({top_label}={top_score:.2f} vs {final_category}={selected_score:.2f})")

    sla_hours, sla_deadline = compute_sla_deadline(final_category, final_priority)
    routing = route_department(final_category)

    return {
        "category": final_category,
        "priority": final_priority,
        "confidence": round(final_confidence, 4),
        "requires_manual_review": requires_review,
        "sla_hours": sla_hours,
        "sla_deadline": sla_deadline.isoformat(),
        "decision_notes": reasons,
        **routing,
    }


def location_similarity(
    lat1: float, lon1: float, lat2: float, lon2: float, max_radius_m: float = DUPLICATE_SEARCH_RADIUS_M
) -> float:
    dist = haversine_meters(lat1, lon1, lat2, lon2)
    if dist >= max_radius_m:
        return 0.0
    return round(1.0 - (dist / max_radius_m), 4)


def duplicate_tier(score: float) -> str:
    if score >= DUPLICATE_THRESHOLDS["HIGH"]:
        return "HIGH"
    if score >= DUPLICATE_THRESHOLDS["PROBABLE"]:
        return "PROBABLE"
    if score >= DUPLICATE_THRESHOLDS["POSSIBLE"]:
        return "POSSIBLE"
    return "NONE"


def fuse_duplicate_score(
    text_similarity: float,
    loc_similarity: float,
    image_similarity: float | None = None,
) -> dict[str, Any]:
    """Compute weighted multimodal duplicate score with automatic renormalization."""
    has_image = image_similarity is not None
    w = DUPLICATE_WEIGHTS_WITH_IMAGE if has_image else DUPLICATE_WEIGHTS_WITHOUT_IMAGE
    img_val = float(image_similarity) if has_image else 0.0

    combined = (
        w["text"] * max(0.0, min(1.0, float(text_similarity)))
        + w["image"] * max(0.0, min(1.0, img_val))
        + w["location"] * max(0.0, min(1.0, float(loc_similarity)))
    )
    combined = round(combined, 4)
    tier = duplicate_tier(combined)

    return {
        "combined_score": combined,
        "tier": tier,
        "is_duplicate": tier in {"HIGH", "PROBABLE"},
        "weights_used": w,
        "breakdown": {
            "text": round(float(text_similarity), 4),
            "image": round(img_val, 4) if has_image else None,
            "location": round(float(loc_similarity), 4),
        },
    }

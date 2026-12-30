"""Optional Gemini REST validator (strictly feature-flagged OFF by default).

Zero extra SDK dependencies (uses httpx). When ENABLE_GEMINI_FALLBACK is False
or GEMINI_API_KEY is unset, all calls are instant no-ops and the backend runs
in 100% pure zero-LLM AIML mode.
"""
import base64
import json
import re
import time
from typing import Any

import httpx

from app.core.config import settings
from app.core.constants import ComplaintCategory, PriorityLevel

_VALID_CATEGORIES: set[str] = {c.value for c in ComplaintCategory}
_VALID_PRIORITIES: set[str] = {p.value for p in PriorityLevel}

_CATEGORY_SYNONYMS: dict[str, str] = {
    "road": "roads",
    "roads and infrastructure": "roads",
    "pothole": "roads",
    "water": "water_supply",
    "water supply": "water_supply",
    "pipe leak": "water_supply",
    "drain": "drainage",
    "sewage": "drainage",
    "sewer": "drainage",
    "power": "electricity",
    "electricity supply": "electricity",
    "electric": "electricity",
    "garbage": "waste_management",
    "waste": "waste_management",
    "trash": "waste_management",
    "sanitation": "waste_management",
    "streetlight": "street_lights",
    "street light": "street_lights",
    "street lights": "street_lights",
    "lighting": "street_lights",
    "park": "parks",
    "garden": "parks",
    "hospital": "health",
    "medical": "health",
    "school": "education",
    "police": "law_enforcement",
    "crime": "law_enforcement",
    "noise": "noise_pollution",
    "public service": "public_services",
    "public services": "public_services",
}


def is_gemini_enabled() -> bool:
    return bool(settings.enable_gemini_fallback and settings.gemini_api_key)


def normalize_category(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    key = raw.strip().lower().replace("-", "_")
    if key in _VALID_CATEGORIES:
        return key
    spaced = key.replace("_", " ")
    if spaced in _CATEGORY_SYNONYMS:
        return _CATEGORY_SYNONYMS[spaced]
    for syn, canonical in _CATEGORY_SYNONYMS.items():
        if syn in spaced:
            return canonical
    return None


def _parse_json_object(raw_text: str) -> dict[str, Any] | None:
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1)
    else:
        brace = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if brace:
            cleaned = brace.group(0)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _call_gemini(parts: list[dict[str, Any]]) -> dict[str, Any]:
    model = settings.gemini_model
    if not is_gemini_enabled():
        return {
            "model_name": model,
            "available": False,
            "latency_ms": 0,
            "data": None,
            "error": "disabled",
        }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=settings.gemini_timeout_seconds) as client:
            resp = client.post(
                url,
                headers={"x-goog-api-key": settings.gemini_api_key or ""},
                json={
                    "contents": [{"parts": parts}],
                    "generationConfig": {"temperature": 0.1},
                },
            )
            if resp.status_code >= 400:
                latency_ms = int((time.perf_counter() - started) * 1000)
                return {
                    "model_name": model,
                    "available": False,
                    "latency_ms": latency_ms,
                    "data": None,
                    "error": f"HTTP {resp.status_code}: {resp.text[:240]}",
                }
            payload = resp.json()
        latency_ms = int((time.perf_counter() - started) * 1000)

        candidates = payload.get("candidates") or []
        content_parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        text_out = "".join(str(p.get("text", "")) for p in content_parts)
        parsed = _parse_json_object(text_out)
        if parsed is None:
            return {
                "model_name": model,
                "available": False,
                "latency_ms": latency_ms,
                "data": None,
                "error": "invalid_json",
            }
        return {
            "model_name": model,
            "available": True,
            "latency_ms": latency_ms,
            "data": parsed,
            "error": None,
        }
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return {
            "model_name": model,
            "available": False,
            "latency_ms": latency_ms,
            "data": None,
            "error": str(exc)[:300],
        }


def validate_complaint_text(
    text: str,
    suggested_category: str | None = None,
    suggested_priority: str | None = None,
) -> dict[str, Any]:
    """Validate/refine complaint classification using Gemini (only when enabled)."""
    valid_cats = ", ".join(sorted(_VALID_CATEGORIES))
    prompt = (
        "Classify this Indian civic grievance complaint. Respond ONLY with a JSON object "
        "with keys: category (one of: " + valid_cats + "), "
        "priority (one of: low, medium, high, critical), "
        "title (short title in the same language as the complaint, max 12 words), "
        "confidence (0.0 to 1.0).\n"
        f"Initial rule category: {suggested_category or 'unknown'}, priority: {suggested_priority or 'unknown'}.\n"
        f"Complaint: {text[:4000]}"
    )
    res = _call_gemini([{"text": prompt}])
    if res["available"] and res["data"]:
        data = res["data"]
        cat = normalize_category(data.get("category"))
        prio = str(data.get("priority", "")).strip().lower()
        res["data"] = {
            "category": cat,
            "priority": prio if prio in _VALID_PRIORITIES else None,
            "title": str(data.get("title", "")).strip()[:200] or None,
            "confidence": float(data["confidence"]) if isinstance(data.get("confidence"), (int, float)) else None,
        }
    return res


def validate_complaint_image(
    image_bytes: bytes,
    mime_type: str,
    category: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    """Validate image relevance against complaint category/description (only when enabled)."""
    b64 = base64.b64encode(image_bytes).decode("ascii")
    prompt = (
        "Analyze whether this photo matches the civic complaint. Respond ONLY with a JSON object "
        "with keys: match (one of: match, mismatch, uncertain), confidence (0.0 to 1.0), "
        "detected_category (optional string), reason (short sentence).\n"
        f"Claimed category: {category or 'unspecified'}.\n"
        f"Description: {(description or '')[:1000]}"
    )
    res = _call_gemini(
        [
            {"text": prompt},
            {"inline_data": {"mime_type": mime_type, "data": b64}},
        ]
    )
    if res["available"] and res["data"]:
        data = res["data"]
        match_val = str(data.get("match", "uncertain")).strip().lower()
        if match_val not in {"match", "mismatch", "uncertain"}:
            match_val = "uncertain"
        res["data"] = {
            "match": match_val,
            "confidence": float(data["confidence"]) if isinstance(data.get("confidence"), (int, float)) else 0.5,
            "detected_category": normalize_category(data.get("detected_category")),
            "reason": str(data.get("reason", "")).strip()[:300] or None,
        }
    return res

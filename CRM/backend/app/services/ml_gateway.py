"""Timeout-safe HTTP adapters for P3 (text_intelligence) and P4 (clip_service).

No LLM APIs. All methods degrade gracefully when local GPU services are offline.
"""

import base64
import time
from typing import Any

import httpx

from app.core.config import settings


def _timed_post(url: str, payload: dict[str, Any], timeout: float) -> tuple[dict[str, Any] | None, int, str | None]:
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
        latency_ms = int((time.perf_counter() - started) * 1000)
        return data, latency_ms, None
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return None, latency_ms, str(exc)


def call_text_classify(text: str) -> dict[str, Any]:
    """Call P3 FastAPI service POST /classify (port 8001)."""
    base = settings.text_intelligence_url.rstrip("/")
    data, latency_ms, error = _timed_post(
        f"{base}/classify",
        {"text": text},
        settings.ml_timeout_seconds,
    )
    return {
        "model_name": "indicbert-xgboost",
        "available": data is not None,
        "latency_ms": latency_ms,
        "data": data,
        "error": error,
    }


def call_text_similarity(text: str, candidates: list[str]) -> dict[str, Any]:
    """Call P3 FastAPI service POST /similarity (port 8001)."""
    if not candidates:
        return {"model_name": "multilingual-e5", "available": True, "latency_ms": 0, "data": {"scores": []}, "error": None}
    base = settings.text_intelligence_url.rstrip("/")
    data, latency_ms, error = _timed_post(
        f"{base}/similarity",
        {"text": text, "candidates": candidates[:32]},
        settings.ml_timeout_seconds,
    )
    return {
        "model_name": "multilingual-e5",
        "available": data is not None,
        "latency_ms": latency_ms,
        "data": data,
        "error": error,
    }


def call_clip_relevance(image_bytes: bytes) -> dict[str, Any]:
    """Call P4 Flask CLIP service POST /relevance (port 5001)."""
    if not settings.enable_image_layer:
        return {"model_name": "clip-vit-b32", "available": False, "latency_ms": 0, "data": None, "error": "disabled"}
    base = settings.clip_service_url.rstrip("/")
    b64 = base64.b64encode(image_bytes).decode("ascii")
    data, latency_ms, error = _timed_post(
        f"{base}/relevance",
        {"image": b64, "use_category_prompts": True},
        settings.clip_timeout_seconds,
    )
    return {
        "model_name": "clip-vit-b32",
        "available": data is not None,
        "latency_ms": latency_ms,
        "data": data,
        "error": error,
    }


def call_text_embed(texts: list[str]) -> dict[str, Any]:
    """Call P3 FastAPI service POST /embed (port 8001) → 384-dim E5 vectors."""
    if not texts:
        return {"model_name": "multilingual-e5", "available": True, "latency_ms": 0, "data": {"embeddings": []}, "error": None}
    base = settings.text_intelligence_url.rstrip("/")
    data, latency_ms, error = _timed_post(
        f"{base}/embed",
        {"texts": texts[:32]},
        settings.ml_timeout_seconds,
    )
    return {
        "model_name": "multilingual-e5",
        "available": data is not None,
        "latency_ms": latency_ms,
        "data": data,
        "error": error,
    }


def call_clip_embed(image_bytes: bytes) -> dict[str, Any]:
    """Call P4 Flask CLIP service POST /embed (port 5001) → 512-dim image vector."""
    if not settings.enable_image_layer:
        return {"model_name": "clip-vit-b32", "available": False, "latency_ms": 0, "data": None, "error": "disabled"}
    base = settings.clip_service_url.rstrip("/")
    b64 = base64.b64encode(image_bytes).decode("ascii")
    data, latency_ms, error = _timed_post(
        f"{base}/embed",
        {"image": b64},
        settings.clip_timeout_seconds,
    )
    return {
        "model_name": "clip-vit-b32",
        "available": data is not None,
        "latency_ms": latency_ms,
        "data": data,
        "error": error,
    }


def call_clip_batch_similarity(
    query_embedding: list[float],
    candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    """Call P4 Flask CLIP service POST /batch-similarity (port 5001)."""
    if not query_embedding or not candidates:
        return {"model_name": "clip-vit-b32", "available": True, "latency_ms": 0, "data": {"results": []}, "error": None}
    base = settings.clip_service_url.rstrip("/")
    data, latency_ms, error = _timed_post(
        f"{base}/batch-similarity",
        {"query_embedding": query_embedding, "candidates": candidates},
        settings.clip_timeout_seconds,
    )
    return {
        "model_name": "clip-vit-b32",
        "available": data is not None,
        "latency_ms": latency_ms,
        "data": data,
        "error": error,
    }

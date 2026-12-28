"""
CLIP Image Intelligence Microservice
=====================================
Runs a Flask HTTP server that exposes CLIP ViT-B/32 (openai/clip-vit-base-patch32)
for use by the JanSamadhan Node.js backend.

Endpoints
---------
GET  /health           → service status + model info
POST /embed            → image  → 512-dim embedding
POST /text-embed       → text   → 512-dim embedding
POST /relevance        → image vs list of text labels → per-label cosine scores
POST /image-similarity → cosine similarity between two embeddings (precomputed)

All POST bodies are JSON.  Images are sent as base64 strings.
"""

import os
import io
import sys
import json
import base64
import logging
import traceback

import numpy as np
from PIL import Image
import torch
from transformers import CLIPProcessor, CLIPModel
from flask import Flask, request, jsonify

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [CLIP] %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("clip_service")

# ── Flask app ─────────────────────────────────────────────────────────────────
app = Flask(__name__)

# ── CLIP model (loaded once at startup) ───────────────────────────────────────
MODEL_NAME = os.environ.get("CLIP_MODEL_PATH", "openai/clip-vit-base-patch32")
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
EMBEDDING_DIM = 512  # CLIP ViT-B/32 output dimension

log.info(f"Loading CLIP model '{MODEL_NAME}' on device '{DEVICE}' …")
try:
    _model = CLIPModel.from_pretrained(MODEL_NAME)
    _processor = CLIPProcessor.from_pretrained(MODEL_NAME)
    _model.to(DEVICE)
    _model.eval()
    log.info("CLIP model loaded successfully ✅")
except Exception as exc:
    log.error(f"Failed to load CLIP model: {exc}")
    # Allow the service to start so health checks can report the problem
    _model = None
    _processor = None

# ── Civic complaint category label prompts ────────────────────────────────────
# Richer prompts help CLIP zero-shot classification generalise better.
CATEGORY_PROMPTS = {
    "roads":            "a photo of a pothole, broken road, damaged pavement or road infrastructure",
    "water_supply":     "a photo of a water pipe leaking, broken tap, water shortage or contaminated water",
    "electricity":      "a photo of a fallen electric pole, sparking wire, power outage or transformer damage",
    "waste_management": "a photo of overflowing garbage, trash dump, litter or unclean public area",
    "drainage":         "a photo of a blocked drain, flooded street, overflowing manhole or waterlogging",
    "infrastructure":   "a photo of a cracked building wall, collapsed structure or unsafe construction",
    "parks":            "a photo of a damaged park, overgrown garden or broken playground equipment",
    "health":           "a photo of a dirty hospital, unhygienic food stall or disease outbreak sign",
    "education":        "a photo of a damaged school building or absent classroom facilities",
    "public_services":  "a photo related to a government office service issue or public facility",
    "law_enforcement":  "a photo of a road accident, traffic violation or suspicious activity",
    "street_lights":    "a photo of a broken street light, dark road at night or damaged lamp post",
    "noise_pollution":  "a photo of a loudspeaker, DJ equipment or noise-producing machinery in public",
    "unrelated":        "a portrait, selfie, pet, meal, screenshot, graphic or unrelated indoor object",
    "other":            "a photo of a civic or public infrastructure issue",
}

# Pre-compute text embeddings for all category prompts at startup
_category_embeddings: dict[str, list[float]] = {}

def _precompute_category_embeddings():
    if _model is None or _processor is None:
        return
    log.info("Pre-computing category text embeddings …")
    with torch.no_grad():
        for cat, prompt in CATEGORY_PROMPTS.items():
            inputs = _processor(text=[prompt], return_tensors="pt", padding=True).to(DEVICE)
            features = _model.get_text_features(**inputs)
            features = features / features.norm(dim=-1, keepdim=True)
            _category_embeddings[cat] = features[0].cpu().numpy().tolist()
    log.info(f"Pre-computed embeddings for {len(_category_embeddings)} categories ✅")

_precompute_category_embeddings()

# ── Helpers ───────────────────────────────────────────────────────────────────

def _decode_image(b64_string: str) -> Image.Image:
    """Decode a base64 image string (with or without data-URL prefix) into PIL."""
    if "," in b64_string:
        b64_string = b64_string.split(",", 1)[1]
    img_bytes = base64.b64decode(b64_string)
    return Image.open(io.BytesIO(img_bytes)).convert("RGB")


def _embed_image(pil_image: Image.Image) -> list[float]:
    """Return L2-normalised 512-dim CLIP image embedding."""
    inputs = _processor(images=pil_image, return_tensors="pt").to(DEVICE)
    with torch.no_grad():
        features = _model.get_image_features(**inputs)
        features = features / features.norm(dim=-1, keepdim=True)
    return features[0].cpu().numpy().tolist()


def _embed_text(text: str) -> list[float]:
    """Return L2-normalised 512-dim CLIP text embedding."""
    inputs = _processor(text=[text], return_tensors="pt", padding=True).to(DEVICE)
    with torch.no_grad():
        features = _model.get_text_features(**inputs)
        features = features / features.norm(dim=-1, keepdim=True)
    return features[0].cpu().numpy().tolist()


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Cosine similarity between two equal-length vectors."""
    a = np.array(vec_a, dtype=np.float32)
    b = np.array(vec_b, dtype=np.float32)
    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(np.dot(a, b) / (norm_a * norm_b))


def _model_ready() -> bool:
    return _model is not None and _processor is not None


# ── Routes ─────────────────────────────────────────────────────────────────────

@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok" if _model_ready() else "model_load_failed",
        "model": MODEL_NAME,
        "device": DEVICE,
        "embedding_dim": EMBEDDING_DIM,
        "categories_precomputed": len(_category_embeddings),
        "cuda_available": torch.cuda.is_available(),
    })


@app.route("/embed", methods=["POST"])
def embed_image():
    """
    Body: { "image": "<base64>" }
    Returns: { "embedding": [float, ...] (512-dim), "dim": 512 }
    """
    if not _model_ready():
        return jsonify({"error": "CLIP model not loaded"}), 503

    data = request.get_json(force=True)
    b64 = data.get("image")
    if not b64:
        return jsonify({"error": "Missing 'image' field (base64 string)"}), 400

    try:
        pil_img = _decode_image(b64)
        embedding = _embed_image(pil_img)
        return jsonify({"embedding": embedding, "dim": len(embedding)})
    except Exception as exc:
        log.error(f"/embed error: {exc}\n{traceback.format_exc()}")
        return jsonify({"error": str(exc)}), 500


@app.route("/text-embed", methods=["POST"])
def embed_text():
    """
    Body: { "text": "some description" }
    Returns: { "embedding": [float, ...] (512-dim), "dim": 512 }
    """
    if not _model_ready():
        return jsonify({"error": "CLIP model not loaded"}), 503

    data = request.get_json(force=True)
    text = data.get("text", "").strip()
    if not text:
        return jsonify({"error": "Missing or empty 'text' field"}), 400

    try:
        embedding = _embed_text(text)
        return jsonify({"embedding": embedding, "dim": len(embedding)})
    except Exception as exc:
        log.error(f"/text-embed error: {exc}\n{traceback.format_exc()}")
        return jsonify({"error": str(exc)}), 500


@app.route("/relevance", methods=["POST"])
def relevance():
    """
    Image-text relevance: compare one image against multiple text labels.

    Body:
    {
      "image": "<base64>",
      "labels": ["label A", "label B", ...],   // optional, defaults to category prompts
      "use_category_prompts": true              // if true, use built-in CATEGORY_PROMPTS
    }

    Returns:
    {
      "scores": { "label A": 0.72, "label B": 0.31, ... },
      "top_label": "label A",
      "top_score": 0.72,
      "image_embedding": [...]   // 512-dim, stored by Node for future comparisons
    }
    """
    if not _model_ready():
        return jsonify({"error": "CLIP model not loaded"}), 503

    data = request.get_json(force=True)
    b64 = data.get("image")
    if not b64:
        return jsonify({"error": "Missing 'image' field"}), 400

    use_precomputed = data.get("use_category_prompts", True)
    custom_labels: list[str] = data.get("labels", [])

    try:
        pil_img = _decode_image(b64)
        image_embedding = _embed_image(pil_img)
        image_vec = np.array(image_embedding, dtype=np.float32)

        scores: dict[str, float] = {}

        if use_precomputed and _category_embeddings:
            # Use pre-computed category embeddings (fast path)
            for cat, cat_emb in _category_embeddings.items():
                scores[cat] = _cosine_similarity(image_embedding, cat_emb)
        elif custom_labels:
            # Compute text embeddings on-the-fly for custom labels
            for label in custom_labels:
                label_emb = _embed_text(label)
                scores[label] = _cosine_similarity(image_embedding, label_emb)
        else:
            return jsonify({"error": "No labels provided and category prompts unavailable"}), 400

        # Convert raw cosine similarities to CLIP's relative label probabilities.
        scale = _model.logit_scale.exp().item()
        logits = np.array(list(scores.values())) * scale
        weights = np.exp(logits - logits.max())
        scores = dict(zip(scores.keys(), (weights / weights.sum()).tolist()))
        top_label = max(scores, key=scores.__getitem__)
        top_score = scores[top_label]

        return jsonify({
            "scores": scores,
            "top_label": top_label,
            "top_score": round(top_score, 6),
            "image_embedding": image_embedding,
        })
    except Exception as exc:
        log.error(f"/relevance error: {exc}\n{traceback.format_exc()}")
        return jsonify({"error": str(exc)}), 500


@app.route("/image-similarity", methods=["POST"])
def image_similarity():
    """
    Compute cosine similarity between two pre-computed embeddings.
    Used by Node.js duplicate detection to compare stored vectors.

    Body:
    {
      "embedding_a": [float, ...],  // 512-dim
      "embedding_b": [float, ...]   // 512-dim
    }

    Returns: { "similarity": 0.0–1.0 }
    """
    data = request.get_json(force=True)
    emb_a = data.get("embedding_a")
    emb_b = data.get("embedding_b")

    if not emb_a or not emb_b:
        return jsonify({"error": "Both 'embedding_a' and 'embedding_b' are required"}), 400
    if len(emb_a) != len(emb_b):
        return jsonify({"error": f"Dimension mismatch: {len(emb_a)} vs {len(emb_b)}"}), 400

    try:
        sim = _cosine_similarity(emb_a, emb_b)
        return jsonify({"similarity": round(sim, 6)})
    except Exception as exc:
        log.error(f"/image-similarity error: {exc}")
        return jsonify({"error": str(exc)}), 500


@app.route("/batch-similarity", methods=["POST"])
def batch_similarity():
    """
    Compare one query embedding against many candidate embeddings at once.
    Much more efficient than N individual /image-similarity calls.

    Body:
    {
      "query_embedding": [float, ...],           // 512-dim
      "candidates": [
        { "id": "uuid1", "embedding": [float, ...] },
        { "id": "uuid2", "embedding": [float, ...] },
        ...
      ]
    }

    Returns:
    {
      "results": [
        { "id": "uuid1", "similarity": 0.91 },
        { "id": "uuid2", "similarity": 0.34 },
        ...
      ]
    }
    """
    data = request.get_json(force=True)
    query = data.get("query_embedding")
    candidates = data.get("candidates", [])

    if not query:
        return jsonify({"error": "Missing 'query_embedding'"}), 400
    if not candidates:
        return jsonify({"results": []})

    try:
        query_vec = np.array(query, dtype=np.float32)
        query_norm = np.linalg.norm(query_vec)
        if query_norm > 0:
            query_vec = query_vec / query_norm

        results = []
        for cand in candidates:
            cand_id = cand.get("id", "")
            cand_emb = cand.get("embedding")
            if not cand_emb:
                continue
            cand_vec = np.array(cand_emb, dtype=np.float32)
            cand_norm = np.linalg.norm(cand_vec)
            if cand_norm > 0:
                cand_vec = cand_vec / cand_norm
            sim = float(np.dot(query_vec, cand_vec))
            results.append({"id": cand_id, "similarity": round(sim, 6)})

        # Sort by similarity descending
        results.sort(key=lambda x: x["similarity"], reverse=True)
        return jsonify({"results": results})
    except Exception as exc:
        log.error(f"/batch-similarity error: {exc}\n{traceback.format_exc()}")
        return jsonify({"error": str(exc)}), 500


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    port = int(os.environ.get("CLIP_PORT", 5001))
    log.info(f"Starting CLIP service on port {port} …")
    # Use threaded=True so multiple Node.js requests don't queue
    app.run(host="0.0.0.0", port=port, threaded=True, debug=False)

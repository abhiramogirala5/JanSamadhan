"""Shared encoders and persisted XGBoost inference for JanSamadhan."""
import json
import re
from pathlib import Path

import numpy as np
import torch
from safetensors.torch import load_file
from torch.nn import functional as F
from transformers import AutoModel, AutoTokenizer
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parent
INDIC = "ai4bharat/IndicBERTv2-MLM-only"
E5 = "intfloat/multilingual-e5-small"
REVISIONS = {
    INDIC: "8598f13fe52443bc3fc054fcd665944560145b5c",
    E5: "614241f622f53c4eeff9890bdc4f31cfecc418b3",
}
LABELS = {
    "category": [
        "roads", "infrastructure", "water_supply", "drainage", "electricity",
        "street_lights", "waste_management", "parks", "health", "education",
        "public_services", "law_enforcement", "noise_pollution", "other",
    ],
    "priority": ["low", "medium", "high", "critical"],
}
MAX_CHARS = 6000
BATCH = 8
FEATURE_VERSION = 2

# Explicit safety cues complement pooled representations. These are input
# features for XGBoost, never used to manufacture training or evaluation labels.
PRIORITY_CUES = [
    re.compile(pattern, re.I) for pattern in (
        r"danger|unsafe|accident|threat|injur|fatal|serious|emergency|death|died|trapped|"
        r"durghat|khatarn|khatarna|asurakshit|jaanleva|दुर्घटन|खतर|ख़तर|असुरक्षित|गंभीर|"
        r"जानलेवा|मौत|आपात|प्राण|ప్రమాద|ప్రాణ|விபத்து|ஆபத்து",
        r"live (wire|cable)|electroc|shock|spark|on fire|collaps|explosion|"
        r"करंट|चिंगारी|आग लगी|झटका|ढह|మంటలు|షాక్|மின்சாரம் தாக்க",
        r"urgent|immediate|asap|तुरंत|जल्द|వెంటనే|உடனடி|அவசர",
        r"\d+\s*(day|week|month|दिन|రోజు|நா)|since|several days|कई दिन|రోజులుగా|நாட்களாக",
    )
]


class Encoder:
    def __init__(self, name, device):
        revision = REVISIONS[name]
        self.tokenizer = AutoTokenizer.from_pretrained(name, revision=revision)
        self.model = AutoModel.from_pretrained(
            name, revision=revision, add_pooling_layer=False, use_safetensors=name == E5
        ).to(device).eval()
        self.device = device
        # Symmetric similarity uses the same E5 prefix on both sides.
        self.prefix = "query: " if name == E5 else ""

    def pooled(self, texts):
        tokens = self.tokenizer(
            [self.prefix + text.strip() for text in texts], padding=True,
            truncation=True, max_length=256, return_tensors="pt"
        ).to(self.device)
        hidden = self.model(**tokens).last_hidden_state
        mask = tokens.attention_mask.unsqueeze(-1)
        return (hidden * mask).sum(1) / mask.sum(1).clamp_min(1)

    @torch.inference_mode()
    def encode(self, texts):
        batches = []
        for i in range(0, len(texts), BATCH):
            values = self.pooled(texts[i:i + BATCH])
            batches.append(F.normalize(values, dim=1).cpu().numpy())
        return np.concatenate(batches)


def features(indic, semantic, texts):
    return np.column_stack((indic.encode(texts), semantic.encode(texts)))


def target_features(target, vectors, texts):
    if target != "priority":
        return vectors
    cues = [[bool(pattern.search(text)) for pattern in PRIORITY_CUES] for text in texts]
    return np.column_stack((vectors, np.asarray(cues, dtype=np.float32)))


def similarities(semantic, text, candidates):
    # Dot products of L2-normalized E5 vectors are cosine similarities.
    vectors = semantic.encode([text, *candidates])
    return np.clip(vectors[1:] @ vectors[0], -1, 1).tolist()


class Pipeline:
    def __init__(self, directory: Path, device: str):
        self.metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
        if (self.metadata["revisions"] != REVISIONS or self.metadata["labels"] != LABELS
                or self.metadata.get("feature_version") != FEATURE_VERSION):
            raise ValueError("Checkpoint and label versions differ. Retrain before serving.")
        self.indic = Encoder(INDIC, device)
        if self.metadata["epochs"]:
            layer = self.indic.model.encoder.layer[-1]
            layer.load_state_dict(load_file(directory / "indic_last.safetensors"))
        self.semantic = Encoder(E5, device)
        self.classifiers = {}
        for target in LABELS:
            model = XGBClassifier(n_jobs=2)
            model.load_model(directory / f"{target}.json")
            self.classifiers[target] = model

    def classify(self, text):
        x = features(self.indic, self.semantic, [text])
        result = {}
        for target, model in self.classifiers.items():
            scores = model.predict_proba(target_features(target, x, [text]))[0]
            best = int(scores.argmax())
            result[target] = LABELS[target][best]
            result[target + "_confidence"] = float(scores[best])
            result[target + "_scores"] = dict(zip(LABELS[target], scores.tolist()))
        return result

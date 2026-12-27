"""Fine-tune the last IndicBERT block, then train two independent XGBoost models."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import numpy as np
import torch
from safetensors.torch import save_file
from sklearn.metrics import accuracy_score, f1_score, recall_score
from sklearn.utils.class_weight import compute_sample_weight
from torch import nn
from xgboost import XGBClassifier

from models import (BATCH, E5, FEATURE_VERSION, INDIC, LABELS, MAX_CHARS,
                    REVISIONS, ROOT, Encoder, features, target_features)


def read_data(path):
    rows, seen = [], set()
    with path.open(encoding="utf-8-sig") as f:
        for i, row in enumerate(csv.DictReader(f), 2):
            text = (row.get("complaint_text") or "").strip()
            key = " ".join(text.casefold().split())
            if not text or len(text) > MAX_CHARS or key in seen:
                raise ValueError(f"Line {i}: blank, too long or duplicate complaint_text")
            seen.add(key)
            row["complaint_text"] = text
            row["split"] = (row.get("split") or "train").strip().lower()
            if row["split"] not in {"train", "val", "test"}:
                raise ValueError(f"Line {i}: unknown split")
            for field, labels in LABELS.items():
                value = (row.get(field) or "").strip().lower()
                if value not in labels:
                    raise ValueError(f"Line {i}: invalid {field}")
                row[field] = value
            rows.append(row)
    for field, labels in LABELS.items():
        missing = set(labels) - {r[field] for r in rows if r["split"] == "train"}
        if missing:
            raise ValueError(f"Missing training labels for {field}: {sorted(missing)}")
    return rows


def fine_tune(encoder, texts, targets, epochs):
    # Only update the last attention block to fit a 4 GB GPU. The linear heads
    # provide supervision during adaptation and are replaced by XGBoost at inference.
    encoder.model.requires_grad_(False)
    layer = encoder.model.encoder.layer[-1]
    layer.requires_grad_(True).train()
    heads = nn.ModuleDict({
        k: nn.Linear(encoder.model.config.hidden_size, len(labels))
        for k, labels in LABELS.items()
    }).to(encoder.device)
    optimizer = torch.optim.AdamW([
        {"params": layer.parameters(), "lr": 4e-5},
        {"params": heads.parameters(), "lr": 1e-3},
    ])
    y = {k: torch.tensor(values, dtype=torch.long, device=encoder.device)
         for k, values in targets.items()}
    for epoch in range(epochs):
        running = 0
        for indices in torch.randperm(len(texts)).split(BATCH):
            optimizer.zero_grad(set_to_none=True)
            pooled = encoder.pooled([texts[i] for i in indices.tolist()])
            loss = sum(nn.functional.cross_entropy(head(pooled), y[k][indices])
                       for k, head in heads.items())
            loss.backward()
            optimizer.step()
            running += loss.item() * len(indices)
        print(f"Epoch {epoch + 1}: combined loss {running / len(texts):.4f}", flush=True)
    encoder.model.eval()


def scores(actual, predicted):
    labels = np.unique(actual)
    return {
        "rows": len(actual),
        "accuracy": float(accuracy_score(actual, predicted)),
        "macro_f1": float(f1_score(actual, predicted, labels=labels, average="macro")),
        "represented_classes": len(labels),
    }


def fit_classifier(x, y):
    model = XGBClassifier(
        n_estimators=80, learning_rate=0.12, max_depth=4, n_jobs=4,
        tree_method="hist", colsample_bytree=0.6, random_state=42,
    )
    weights = np.sqrt(compute_sample_weight("balanced", y))
    model.fit(x, y, sample_weight=weights / weights.mean())
    return model


def train(path, output, epochs, device):
    torch.manual_seed(42)
    rows = read_data(path)
    texts = [r["complaint_text"] for r in rows]
    split = np.array([r["split"] for r in rows])
    train_mask = split == "train"
    targets = {k: np.array([labels.index(r[k]) for r in rows]) for k, labels in LABELS.items()}
    print(f"Training on {device}, {train_mask.sum()} records", flush=True)
    indic = Encoder(INDIC, device)
    if epochs:
        fine_tune(indic, [t for t, keep in zip(texts, train_mask) if keep],
                  {k: y[train_mask] for k, y in targets.items()}, epochs)
    print("Encoding complaints with IndicBERT and E5", flush=True)
    x = features(indic, Encoder(E5, device), texts)
    output.mkdir(exist_ok=True, parents=True)
    if epochs:
        save_file(indic.model.encoder.layer[-1].state_dict(), output / "indic_last.safetensors")
    report = {}
    for k, values in targets.items():
        matrix = target_features(k, x, texts)
        y = values[train_mask]
        model = fit_classifier(matrix[train_mask], y)
        model.save_model(output / f"{k}.json")
        report[k] = {"training_counts": dict(Counter(r[k] for r in rows if r["split"] == "train"))}
        for name in ("val", "test"):
            mask = split == name
            if mask.any():
                actual, pred = values[mask], model.predict(matrix[mask])
                metrics = scores(actual, pred)
                if k == "priority" and 3 in actual:
                    metrics["critical_recall"] = float(recall_score(
                        actual == 3, pred == 3, zero_division=0
                    ))
                report[k][name] = metrics
                print(k, name, metrics, flush=True)
    metadata = dict(labels=LABELS, revisions=REVISIONS, epochs=epochs,
                    feature_version=FEATURE_VERSION, metrics=report)
    (output / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=ROOT / "data/complaints.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts")
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = parser.parse_args()
    if args.epochs < 0:
        parser.error("--epochs must be non-negative")
    train(args.data, args.output, args.epochs, args.device)

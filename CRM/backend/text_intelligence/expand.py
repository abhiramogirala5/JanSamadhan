"""Train supplemental XGBoost models without changing the baseline encoder or split."""
import argparse
import json
import shutil
from collections import Counter
from pathlib import Path

import numpy as np
import torch

from extra_data import supplement
from models import LABELS, ROOT, Pipeline, features, target_features
from train import fit_classifier, read_data, scores


def compare(data, baseline, output, device):
    if output.resolve() == baseline.resolve():
        raise ValueError("Choose a separate output directory to protect the baseline")
    base_rows = read_data(data)
    extra = supplement(base_rows)
    rows = base_rows + extra
    split = np.array([r["split"] for r in rows])
    print(Counter((r["source"], r["split"]) for r in extra), flush=True)
    pipeline = Pipeline(baseline, device)
    texts = [r["complaint_text"] for r in rows]
    vectors = features(pipeline.indic, pipeline.semantic, texts)
    metadata = pipeline.metadata
    output.mkdir(parents=True, exist_ok=True)
    if metadata["epochs"]:
        shutil.copyfile(baseline / "indic_last.safetensors", output / "indic_last.safetensors")
    for target, labels in LABELS.items():
        matrix = target_features(target, vectors, texts)
        y = np.array([labels.index(r[target]) if r[target] else -1 for r in rows])
        training = (split == "train") & (y >= 0)
        candidate = fit_classifier(matrix[training], y[training])
        report = {"training_counts": dict(Counter(labels[i] for i in y[training]))}
        for part in ("val", "test", "external"):
            mask = (split == part) & (y >= 0)
            if not mask.any():
                continue
            for version, model in (("baseline", pipeline.classifiers[target]), ("expanded", candidate)):
                pred = model.predict(matrix[mask])
                result = scores(y[mask], pred)
                if target == "priority" and (y[mask] == 3).any():
                    result["critical_recall"] = float((pred[y[mask] == 3] == 3).mean())
                print(target, version, part, result, flush=True)
                report[part if version == "expanded" else "baseline_" + part] = result
        candidate.save_model(output / f"{target}.json")
        metadata["metrics"][target] = report
    (output / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=ROOT / "data/complaints.csv")
    parser.add_argument("--baseline", type=Path, default=ROOT / "artifacts/baseline")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts")
    parser.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = parser.parse_args()
    compare(args.data, args.baseline, args.output, args.device)

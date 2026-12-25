"""Evaluate cross-language retrieval on held-out CivicDex complaint/gloss pairs."""
import csv

import numpy as np
import torch

from models import E5, ROOT, Encoder


def evaluate(encoder):
    with (ROOT / "data/complaints.csv").open(encoding="utf-8-sig") as f:
        test = {r["complaint_text"] for r in csv.DictReader(f)
                if r["source"] == "civicdex" and r["split"] == "test"}
    with (ROOT / "data/civicdex_main.csv").open(encoding="utf-8-sig") as f:
        pairs = [(r["raw_text"], r["english_gloss"]) for r in csv.DictReader(f)
                 if r["split"] == "test" and " ".join(r["raw_text"].split()) in test
                 and r["raw_text"].casefold() != r["english_gloss"].casefold()]
    if not pairs:
        raise ValueError("No evaluation pairs. Run prepare_data.py first.")
    glosses = list(dict.fromkeys(gloss for _, gloss in pairs))
    query = encoder.encode([text for text, _ in pairs])
    scores = query @ encoder.encode(glosses).T
    expected = np.array([glosses.index(gloss) for _, gloss in pairs])
    ranks = np.argsort(-scores, axis=1)
    print(f"{len(pairs)} queries, {len(glosses)} unique English glosses")
    for k in (1, 3):
        hits = (ranks[:, :k] == expected[:, None]).any(axis=1)
        print(f"Recall@{k}: {hits.mean():.3f}")
    print(f"Mean paired cosine: {scores[np.arange(len(pairs)), expected].mean():.3f}")


if __name__ == "__main__":
    evaluate(Encoder(E5, "cuda" if torch.cuda.is_available() else "cpu"))

"""Small offline tests, plus an opt-in test against the trained artifacts."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import torch
from pydantic import ValidationError

from api import BatchRequest, Comparison, Complaint
from models import E5, LABELS, ROOT, Encoder, Pipeline, similarities, target_features
from train import read_data, train
from extra_data import supplement


class PipelineTests(unittest.TestCase):
    def test_supplement_keeps_holdouts_separate_and_does_not_invent_priority(self):
        extra = [
            ("nandi", "test", "Clinic closed", "health", None),
            ("nandi", "train", "CLINIC   CLOSED", "health", None),
            ("public_grievance", "train", "A broken bridge", "roads", None),
            ("adapted", "train", "Leak by the gate", "water_supply", "medium"),
        ]
        with patch("extra_data.obtain"), patch("extra_data.examples", return_value=extra):
            rows = supplement([{"complaint_text": "a broken bridge"}])
        self.assertEqual([(r["split"], r["priority"]) for r in rows],
                         [("external", None), ("train", "medium")])

    def test_requests_validate_text_and_bounds(self):
        self.assertEqual(Complaint(text="  पानी  ").text, "पानी")
        for text in (" ", "a" * 6001):
            with self.assertRaises(ValidationError):
                Complaint(text=text)
        for candidates in ([], ["ok"] * 33, [""]):
            with self.assertRaises(ValidationError):
                Comparison(text="report", candidates=candidates)
        with self.assertRaises(ValidationError):
            BatchRequest(texts=[])

    def test_cosine_preserves_order_and_negative_scores(self):
        encoder = Mock()
        encoder.encode.return_value = np.array([[1, 0], [0, 1], [1, 0], [-1, 0]])
        self.assertEqual(similarities(encoder, "q", ["a", "b", "c"]), [0, 1, -1])

    def test_multilingual_risk_features_only_extend_priority_input(self):
        texts = ["live wire", "दुर्घटना", "ప్రమాదం", "விபத்து", "broken bench"]
        vectors = np.zeros((len(texts), 3), dtype=np.float32)
        self.assertIs(target_features("category", vectors, texts), vectors)
        risk = target_features("priority", vectors, texts)[:, 3:]
        self.assertTrue(risk[:-1].any(axis=1).all())
        self.assertFalse(risk[-1].any())

    def test_masked_pooling_excludes_padding(self):
        encoder = Encoder.__new__(Encoder)
        encoder.prefix, encoder.device = "query: ", "cpu"
        encoder.tokenizer = Mock()
        from transformers import BatchEncoding
        encoder.tokenizer.return_value = BatchEncoding({"attention_mask": torch.tensor([[1, 1, 0]])})
        encoder.model = Mock()
        encoder.model.return_value.last_hidden_state = torch.tensor([[[2., 0.], [0., 2.], [99., 0.]]])
        np.testing.assert_allclose(encoder.encode(["hello"]), [[2 ** -0.5] * 2], rtol=1e-5)
        self.assertEqual(encoder.tokenizer.call_args.args[0], ["query: hello"])

    def test_training_rejects_duplicate_text_and_unknown_label(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "invalid.csv"
            for rows in ["abc,roads,high\nABC,roads,high", "test,roads,urgent"]:
                path.write_text("complaint_text,category,priority\n" + rows, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Line"):
                    read_data(path)

    def test_training_and_reload_with_small_encoder_stand_in(self):
        def small_encoder(name, device):
            encoder = Mock()
            encoder.encode.side_effect = lambda texts: np.array([
                [len(t), t.count("a"), t.count("e"), int(name == E5)] for t in texts
            ], dtype=np.float32)
            return encoder

        with tempfile.TemporaryDirectory() as temp, patch("train.Encoder", small_encoder), \
                patch("models.Encoder", small_encoder):
            directory = Path(temp)
            train(ROOT / "data/demo.csv", directory, 0, "cpu")
            result = Pipeline(directory, "cpu").classify("There is a broken lamp")
            for field, labels in LABELS.items():
                self.assertIn(result[field], labels)
                self.assertAlmostEqual(sum(result[field + "_scores"].values()), 1, places=5)

    @unittest.skipUnless(os.getenv("RUN_MODEL_TESTS") == "1", "requires downloaded checkpoints")
    def test_trained_pipeline(self):
        pipeline = Pipeline(ROOT / "artifacts", "cuda" if torch.cuda.is_available() else "cpu")
        text = "The street lamp is broken"
        result = pipeline.classify(text)
        self.assertIn(result["category"], LABELS["category"])
        self.assertIn(result["priority"], LABELS["priority"])
        scores = similarities(pipeline.semantic, text, ["गार्बेज कलेक्शन", text])
        self.assertAlmostEqual(scores[1], 1, places=5)
        self.assertGreater(scores[1], scores[0])


if __name__ == "__main__":
    unittest.main()

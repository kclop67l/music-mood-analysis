import unittest

from instruments import INSTRUMENT_LABELS, OPENMIC_CLASSES
from instruments import features as instrument_features
from instruments import features_v2 as instrument_features_v2
from instruments import features_v3 as instrument_features_v3
from instruments import inference as instrument_inference
from instruments import model as instrument_model
from tools.dev import train_instruments


class InstrumentModelTests(unittest.TestCase):
    def test_forward_and_decode_combination(self):
        model = {
            "feature_mean": [0.0, 0.0],
            "feature_std": [1.0, 1.0],
            "W1": [[1.0, 0.0], [0.0, 1.0]],
            "b1": [0.0, 0.0],
            "W2": [[2.0, 0.0], [0.0, 2.0], [-2.0, -2.0]],
            "b2": [0.0, 0.0, -10.0],
            "classes": ["a", "b", "c"],
            "thresholds": [0.5, 0.5, 0.5],
        }
        probs = instrument_model.forward(model, [1.0, 1.0])
        self.assertGreater(probs[0], 0.5)
        self.assertGreater(probs[1], 0.5)
        self.assertLess(probs[2], 0.5)
        combo = instrument_model.decode(model, probs)
        self.assertEqual([item["instrument"] for item in combo], ["a", "b"])

    def test_masked_loss_ignores_unobserved(self):
        loss = train_instruments._masked_loss(
            [1.0, 0.0, 0.5], [1, 0, 1], [1, 1, 0], [1.0, 1.0, 1.0])
        self.assertLess(loss, 1e-6)

    def test_average_precision_ranking(self):
        scores = [0.9, 0.8, 0.7, 0.1]
        labels = [1, 0, 1, 0]
        self.assertAlmostEqual(train_instruments.average_precision(scores, labels),
                               (1.0 + 2.0 / 3.0) / 2.0, places=6)

    def test_train_accepts_noise_and_pos_weight_power(self):
        classes = ["a", "b"]
        rows = []
        for split, count in (("train", 4), ("val", 2), ("test", 2)):
            for index in range(count):
                vector = [0.1 * index, 0.2]
                rows.append({
                    "sample_key": "%s%d" % (split, index), "split": split,
                    "x": vector, "xn": vector,
                    "y": [1 if index % 2 == 0 else 0, 1 if index % 3 == 0 else 0],
                    "mask": [1, 1],
                })
        result = train_instruments.train(
            rows, classes, hidden=2, epochs=1, batch_size=2, lr=0.001,
            l2=1e-4, seed=1, log=lambda message: None,
            input_noise=0.05, pos_weight_power=0.5)
        self.assertEqual(len(result), 8)

    def test_aggregate_probabilities(self):
        probs = [[0.2, 0.8], [0.6, 0.4]]
        mean = instrument_inference._aggregate_probabilities(probs, "mean")
        self.assertAlmostEqual(mean[0], 0.4)
        self.assertAlmostEqual(mean[1], 0.6)
        self.assertEqual(instrument_inference._aggregate_probabilities(probs, "max"),
                         [0.6, 0.8])

    def test_window_specs_respects_section_range(self):
        specs = instrument_features.window_specs(100.0, 10.0, 5.0, start=20.0, end=47.0)
        self.assertEqual(specs[0], (20.0, 30.0))
        self.assertEqual(specs[-1], (37.0, 47.0))
        self.assertTrue(all(20.0 <= start < end <= 47.0 for start, end in specs))

    def test_instrument_chinese_labels_complete(self):
        self.assertEqual(set(INSTRUMENT_LABELS), set(OPENMIC_CLASSES))
        self.assertTrue(all(INSTRUMENT_LABELS[name] for name in OPENMIC_CLASSES))

    def test_features_v2_extends_v1(self):
        self.assertEqual(len(instrument_features_v2.FEATURE_NAMES),
                         len(instrument_features.FEATURE_NAMES) +
                         len(instrument_features_v2.HIGH_FEATURES))
        vector = instrument_features_v2.feature_vector_v2(
            [0.0] * len(instrument_features.FEATURE_NAMES),
            [0.0] * len(instrument_features_v2.HIGH_FEATURES))
        self.assertEqual(len(vector), len(instrument_features_v2.FEATURE_NAMES))
        vector_v3 = instrument_features_v3.feature_vector_v3(
            [0.0] * len(instrument_features_v2.FEATURE_NAMES),
            [0.0] * (len(instrument_features_v3.HARMONIC_FEATURES) +
                     len(instrument_features_v3.NOISE_FEATURES)))
        self.assertEqual(len(vector_v3), len(instrument_features_v3.FEATURE_NAMES))

    def test_descriptor_axes_from_vector(self):
        values = [0.0] * len(instrument_features.FEATURE_NAMES)
        lookup = {name: index for index, name in enumerate(instrument_features.FEATURE_NAMES)}
        values[lookup["centroid_hz"]] = 713.0
        values[lookup["zcr"]] = 1209.0
        values[lookup["low_ratio"]] = 0.16
        values[lookup["attack_ms"]] = 80.0
        axes = instrument_features.descriptor_axes_from_vector(values)
        self.assertEqual(len(axes), len(instrument_features.DESCRIPTOR_AXES))
        self.assertTrue(all(0.0 <= value <= 1.0 for value in axes))


if __name__ == "__main__":
    unittest.main()

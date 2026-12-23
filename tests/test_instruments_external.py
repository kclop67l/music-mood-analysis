import os
import tempfile
import unittest

from tools.dev import instrument_external_audit
from tools.dev import instrument_external_benchmark as benchmark
from tools.dev import instrument_external_error_analysis as error_analysis
from tools.dev import instrument_external_calibration as calibration
from tools.dev import instrument_external_calibration_eval as calibration_eval


class InstrumentExternalAuditTests(unittest.TestCase):
    def test_tag_map_uses_all_tag_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "meta.tsv")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("TRACK_ID\tARTIST_ID\tALBUM_ID\tPATH\tDURATION\tTAGS\n")
                handle.write("track_0001\ta\tb\t1.mp3\t60\tinstrument---harp\n")
                handle.write("track_0002\ta\tb\t2.mp3\t60\tinstrument---piano")
                handle.write("\tgenre---pop\tinstrument---electricguitar\n")
            tags = instrument_external_audit.load_tag_map(path)
            self.assertNotIn("track_0001", tags)
            self.assertEqual(tags["track_0002"], {"piano", "guitar"})

    def test_set_metrics(self):
        precision, recall, f1 = instrument_external_audit._set_metrics(
            {"piano", "guitar"}, {"piano", "violin"})
        self.assertAlmostEqual(precision, 0.5)
        self.assertAlmostEqual(recall, 0.5)
        self.assertAlmostEqual(f1, 0.5)

    def test_midi_program_parser_after_meta_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            header = (b"MThd" + (6).to_bytes(4, "big") + (0).to_bytes(2, "big") +
                      (1).to_bytes(2, "big") + (480).to_bytes(2, "big"))
            track = (b"\x00\xff\x21\x01\x00" + b"\x00\xc0\x00" +
                     b"\x00\x90\x3c\x64" + b"\x00\x80\x3c\x00" + b"\x00\xff\x2f\x00")
            data = header + b"MTrk" + len(track).to_bytes(4, "big") + track
            path = os.path.join(tmp, "test.mid")
            with open(path, "wb") as handle:
                handle.write(data)
            programs = benchmark.midi_programs(path)
            self.assertEqual(programs, {0: {0}})
            self.assertEqual(benchmark.map_midi_programs(programs), {"piano"})

    def test_error_analysis_ranks_false_positives(self):
        details = [
            {"id": "a", "expected": ["piano"], "predicted": ["piano", "guitar"],
             "predicted_items": [{"name": "piano", "confidence": 0.9},
                                 {"name": "guitar", "confidence": 0.7}]},
            {"id": "b", "expected": [], "predicted": ["guitar"],
             "predicted_items": [{"name": "guitar", "confidence": 0.95}]},
        ]
        result = error_analysis.analyze_dataset(
            details, {"per_class": {}}, ["piano", "guitar"])
        self.assertEqual(result["top_false_positive_classes"][0],
                         {"class": "guitar", "count": 2})
        self.assertEqual(result["confidence"]["mean_true_positive"], 0.9)
        self.assertAlmostEqual(result["confidence"]["mean_false_positive"],
                               (0.7 + 0.95) / 2.0)

    def test_probability_calibration_roundtrip(self):
        self.assertAlmostEqual(calibration.sigmoid(calibration.logit(0.73)), 0.73, places=6)
        self.assertAlmostEqual(calibration.calibrate_probability(0.73, 1.0), 0.73, places=6)
        self.assertLess(calibration.calibrate_probability(0.8, 2.0), 0.8)

    def test_choose_threshold_returns_grid_point(self):
        items = [
            {"expected": ["piano"], "probs": [0.9, 0.1]},
            {"expected": [], "probs": [0.6, 0.1]},
        ]
        result = calibration.choose_threshold(items, ["piano", "guitar"], "piano", 1.0)
        self.assertGreaterEqual(result["threshold"], 0.5)
        self.assertLessEqual(result["threshold"], 0.95)
        self.assertIn("dev_f1", result)


if __name__ == "__main__":
    unittest.main()

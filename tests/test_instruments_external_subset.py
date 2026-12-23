import csv
import os
import tempfile
import unittest

from tools.dev import instrument_external_subset as subset


class InstrumentExternalSubsetTests(unittest.TestCase):
    def test_fsd50k_subset_selection_and_mapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "eval.csv")
            with open(path, "w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["fname", "labels", "mids"])
                writer.writerow(["1", "Harp,Music", "0"])
                writer.writerow(["2", "Piano,Guitar", "0"])
                writer.writerow(["3", "Electric_guitar,Plucked_string_instrument", "0"])
                writer.writerow(["4", "Speech", "0"])
            rows = subset.read_fsd50k(path)
            self.assertEqual({row["item_id"] for row in rows}, {"1", "2", "3"})
            harp = [row for row in rows if row["item_id"] == "1"][0]
            self.assertIn("harp", harp["expansion_classes"].split("|"))
            piano = [row for row in rows if row["item_id"] == "2"][0]
            self.assertEqual(piano["benchmark_classes"].split("|"), ["guitar", "piano"])
            dev_rows = subset.read_fsd50k(path, split="dev")
            self.assertEqual(dev_rows[0]["split"], "dev")
            self.assertEqual(dev_rows[0]["download_scope"], "dev_audio+metadata")
            self.assertEqual(dev_rows[0]["audio_expected_path"], os.path.join("dev", "1.wav"))

    def test_balanced_selection_caps_total_and_reuses_multi_label_rows(self):
        rows = [
            {"source": "x", "item_id": str(index), "mapped_classes": cls}
            for index, cls in enumerate(["piano|guitar", "piano", "violin", "harp"])
        ]
        selected = subset.select_balanced(rows, "mapped_classes", max_total=3,
                                          max_per_class=1, seed=1)
        self.assertLessEqual(len(selected), 3)
        self.assertEqual(len({row["item_id"] for row in selected}), len(selected))

    def test_slakh_metadata_subset(self):
        with tempfile.TemporaryDirectory() as tmp:
            track = os.path.join(tmp, "Track00001")
            os.makedirs(track)
            with open(os.path.join(track, "metadata.yaml"), "w", encoding="utf-8") as handle:
                handle.write("stems:\n  S00:\n    instrument: Piano\n")
                handle.write("  S01:\n    instrument: Orchestral Harp\n")
                handle.write("  S02:\n    instrument: Violin\n")
            rows = subset.read_slakh(tmp)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["item_id"], "Track00001")
            self.assertEqual(rows[0]["download_scope"], "mix+midi+metadata")
            self.assertIn("harp", rows[0]["expansion_classes"].split("|"))
            self.assertIn("piano", rows[0]["benchmark_classes"].split("|"))
            self.assertIn("violin", rows[0]["benchmark_classes"].split("|"))
            with_stems = subset.read_slakh(tmp, include_stems=True)
            self.assertEqual(with_stems[0]["download_scope"], "mix+stems+midi+metadata")
            self.assertTrue(with_stems[0]["stems_expected_dir"])


if __name__ == "__main__":
    unittest.main()

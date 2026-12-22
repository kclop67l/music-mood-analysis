import json
import os
import tempfile
import unittest

from tools.dev import openmic_data


class OpenmicDataTests(unittest.TestCase):
    def test_prepare_builds_sparse_labels_and_artist_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio_root = os.path.join(tmp, "audio")
            os.makedirs(os.path.join(audio_root, "000"))
            for key in ("000001_0", "000002_0", "000003_0"):
                with open(os.path.join(audio_root, "000", key + ".ogg"), "wb") as handle:
                    handle.write(b"x")
            with open(os.path.join(tmp, "class-map.json"), "w", encoding="utf-8") as handle:
                json.dump({"piano": 0, "guitar": 1}, handle)
            with open(os.path.join(tmp, "openmic-2018-metadata.csv"), "w",
                      encoding="utf-8", newline="") as handle:
                handle.write("sample_key,artist_id,album_id,track_id,artist_name,track_title,"
                             "track_duration,start_time,license_title,license_url\n")
                handle.write("000001_0,A,1,1,A1,T1,00:10,0.0,CC,http://x\n")
                handle.write("000002_0,A,1,1,A1,T2,00:10,10.0,CC,http://x\n")
                handle.write("000003_0,B,2,2,B1,T3,00:10,0.0,CC,http://x\n")
            with open(os.path.join(tmp, "openmic-2018-aggregated-labels.csv"), "w",
                      encoding="utf-8", newline="") as handle:
                handle.write("sample_key,instrument,relevance,num_responses\n")
                handle.write("000001_0,piano,0.9,3\n")
                handle.write("000001_0,guitar,0.2,3\n")
                handle.write("000002_0,piano,0.7,3\n")
                handle.write("000003_0,guitar,0.8,3\n")
            os.makedirs(os.path.join(tmp, "partitions"))
            with open(os.path.join(tmp, "partitions", "split01_train.csv"), "w",
                      encoding="utf-8") as handle:
                handle.write("000001_0\n000002_0\n")
            with open(os.path.join(tmp, "partitions", "split01_test.csv"), "w",
                      encoding="utf-8") as handle:
                handle.write("000003_0\n")
            summary, manifest = openmic_data.prepare(
                tmp, os.path.join(tmp, "out"), val_ratio=0.5, seed=1)
            self.assertEqual(summary["samples"], 3)
            self.assertEqual(summary["missing_audio"], 0)
            self.assertEqual(summary["split_artists"]["train_val_artist_overlap"], 0)
            with open(manifest, encoding="utf-8-sig") as handle:
                text = handle.read()
            self.assertIn("000001_0", text)
            self.assertIn("piano", text)


class InstrumentFeatureTests(unittest.TestCase):
    def test_window_specs_cover_full_track(self):
        specs = __import__("instruments.features", fromlist=["features"]).window_specs(
            22.0, 10.0, 5.0)
        self.assertEqual(specs[0], (0.0, 10.0))
        self.assertEqual(specs[-1], (12.0, 22.0))
        self.assertEqual(specs[1], (5.0, 15.0))


if __name__ == "__main__":
    unittest.main()

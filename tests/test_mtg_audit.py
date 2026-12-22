import csv
import os
import tempfile
import unittest

from tools.dev import mtg_audit


def write_manifest(path, rows):
    fields = ["track_id", "artist_id", "album_id", "title", "artist", "duration",
              "target_tag", "tags", "audio_path", "license", "license_url", "status", "error"]
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def manifest_row(track_id, artist_id, status, audio_path, target="", tags=""):
    return {
        "track_id": track_id, "artist_id": artist_id, "album_id": "album_1",
        "title": "Track " + track_id, "artist": "Artist " + artist_id,
        "duration": "180", "target_tag": target, "tags": tags,
        "audio_path": audio_path, "license": "CC", "license_url": "",
        "status": status, "error": "",
    }


class MtgAuditTests(unittest.TestCase):
    def test_build_master_merges_status_and_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio = os.path.join(tmp, "a.mp3")
            with open(audio, "wb") as handle:
                handle.write(b"audio")
            write_manifest(os.path.join(tmp, "manifest.csv"), [
                manifest_row("track_1", "artist_1", "downloaded", audio,
                             target="mood/theme---happy", tags="mood/theme---happy"),
                manifest_row("track_2", "artist_2", "failed", "", target="mood/theme---calm"),
            ])
            write_manifest(os.path.join(tmp, "manifest_multilabel.csv"), [
                manifest_row("track_1", "artist_1", "exists", audio,
                             target="mood/theme---happy",
                             tags="mood/theme---happy|mood/theme---calm"),
            ])
            out = os.path.join(tmp, "out")
            master, summary, path = mtg_audit.build_master(tmp, out, hash_audio=False)
            self.assertTrue(os.path.isfile(path))
            self.assertEqual(len(master), 2)
            self.assertEqual(summary["success_tracks"], 1)
            self.assertEqual(summary["failed_tracks"], 1)
            self.assertEqual(summary["overlap_tracks"], 1)
            self.assertEqual(master[0]["single_target"], "mood/theme---happy")
            self.assertEqual(master[0]["all_mood_tags"],
                             "mood/theme---calm|mood/theme---happy")

    def test_summarize_tracks_basics(self):
        tracks = [
            {"energy": 0.1, "dynamic_db": 5.0, "trend_slope": 0.0, "rise": False,
             "tempo_bpm": 90.0, "centroid_hz": 500.0, "low_ratio": 0.2,
             "tension": 0.2, "valence": 0.0, "arousal": 0.3, "duration": 40.0,
             "analyzed_seconds": 40.0},
            {"energy": 0.7, "dynamic_db": 12.0, "trend_slope": 0.1, "rise": True,
             "tempo_bpm": 140.0, "centroid_hz": 1500.0, "low_ratio": 0.4,
             "tension": 0.6, "valence": 0.5, "arousal": 0.8, "duration": 120.0,
             "analyzed_seconds": 60.0},
        ]
        summary = mtg_audit.summarize_tracks(tracks)
        self.assertEqual(summary["n"], 2)
        self.assertEqual(summary["rise_share"], 0.5)
        self.assertEqual(summary["energy_coarse"]["0.2-0.4"], 0.0)


if __name__ == "__main__":
    unittest.main()

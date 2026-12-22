import unittest

from tools.dev import mtg_jamendo_repair as repair


def manifest_row(track_id, artist_id, tag, status):
    return {
        "track_id": track_id,
        "artist_id": artist_id,
        "target_tag": tag,
        "status": status,
    }


def meta_track(track_id, artist_id, tag, license_name="cc"):
    return {
        "track_id": track_id,
        "artist_id": artist_id,
        "tags": [tag],
        "license": license_name,
    }


class RepairPlanTests(unittest.TestCase):
    def test_plan_counts_gaps_and_excludes_used_tracks(self):
        rows = [
            manifest_row("track_0001", "artist_a", "mood/theme---dark", "downloaded"),
            manifest_row("track_0002", "artist_b", "mood/theme---dark", "failed"),
            manifest_row("track_0003", "artist_c", "mood/theme---calm", "exists"),
        ]
        tracks = [
            meta_track("track_0001", "artist_a", "mood/theme---dark"),
            meta_track("track_0002", "artist_b", "mood/theme---dark"),
            meta_track("track_0004", "artist_d", "mood/theme---dark"),
            meta_track("track_0005", "artist_e", "mood/theme---dark", ""),
        ]
        plan = repair.plan_repair(rows, tracks)
        self.assertEqual(plan["gaps"]["mood/theme---dark"], 1)
        self.assertEqual(plan["gaps"]["mood/theme---calm"], 0)
        self.assertEqual([row["track_id"] for row in plan["pools"]["mood/theme---dark"]],
                         ["track_0004"])
        self.assertEqual(plan["failed_slots"]["mood/theme---dark"], [1])

    def test_repair_progress_line(self):
        line = repair.repair_progress_line(
            replaced=2, initial_gaps=4, failed_attempts=1, elapsed=10.0,
            round_index=1, current="Artist - Title")
        self.assertIn("[修复 2/4]", line)
        self.assertIn("50.0%", line)
        self.assertIn("成功替换 2", line)
        self.assertIn("候选失败 1", line)
        self.assertIn("剩余缺口 2", line)
        self.assertIn("第 1 轮", line)
        self.assertIn("预计剩余 00:10", line)

    def test_take_candidates_respects_artist_cap(self):
        pool = [
            {"track_id": "track_a", "artist_id": "artist_x"},
            {"track_id": "track_b", "artist_id": "artist_x"},
            {"track_id": "track_c", "artist_id": "artist_y"},
        ]
        used = set()
        artist_counts = {"artist_x": 0, "artist_y": 0}
        chosen, pointer = repair.take_candidates(
            "mood/theme---dark", 3, pool, 0, used, artist_counts, 1)
        self.assertEqual([row["track_id"] for row in chosen],
                         ["track_a", "track_c"])
        self.assertEqual(pointer, 3)
        self.assertEqual(artist_counts["artist_x"], 1)
        self.assertEqual(artist_counts["artist_y"], 1)


if __name__ == "__main__":
    unittest.main()

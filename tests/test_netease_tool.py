import os
import tempfile
import unittest

from tools.dev import netease


class ParseCookieTests(unittest.TestCase):
    def test_strips_prefix_and_splits(self):
        parsed = netease.parse_cookie(
            "Cookie: MUSIC_U=abc123; __csrf=xyz; NMTID=1")
        self.assertEqual(parsed["MUSIC_U"], "abc123")
        self.assertEqual(parsed["__csrf"], "xyz")
        self.assertEqual(netease.csrf_of(parsed), "xyz")

    def test_handles_newlines_and_bare_entries(self):
        parsed = netease.parse_cookie("MUSIC_U=a\n__csrf=b\nbroken\n")
        self.assertEqual(sorted(parsed), ["MUSIC_U", "__csrf"])

    def test_empty_is_empty(self):
        self.assertEqual(netease.parse_cookie(""), {})
        self.assertEqual(netease.csrf_of({}), "")

    def test_cookie_header_roundtrip(self):
        header = netease.cookie_header({"a": "1", "b": "2"})
        self.assertEqual(header, "a=1; b=2")
        self.assertEqual(netease.parse_cookie(header), {"a": "1", "b": "2"})


class ChunkTests(unittest.TestCase):
    def test_chunks_split_and_remainder(self):
        self.assertEqual(netease.chunks([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]])

    def test_chunks_empty(self):
        self.assertEqual(netease.chunks([], 10), [])

    def test_chunks_clamps_zero_size(self):
        self.assertEqual(netease.chunks([1, 2], 0), [[1], [2]])


class ScoreMatchTests(unittest.TestCase):
    def hit(self, name, artists):
        return {"id": 1, "name": name, "artists": artists}

    def test_exact_name_and_artist(self):
        self.assertEqual(
            netease.score_match("Time", "Hans Zimmer",
                                self.hit("Time", ["Hans Zimmer"])), 1.0)

    def test_partial_name_is_penalised(self):
        score = netease.score_match("Time", "Hans Zimmer",
                                    self.hit("Time (Live)", ["Hans Zimmer"]))
        self.assertAlmostEqual(score, 0.82, places=2)

    def test_wrong_artist_keeps_name_only(self):
        score = netease.score_match("Time", "Hans Zimmer",
                                    self.hit("Time", ["Someone Else"]))
        self.assertAlmostEqual(score, 0.6, places=2)

    def test_no_artist_given_uses_name_only(self):
        self.assertEqual(netease.score_match("Time", "", self.hit("Time", [])), 1.0)

    def test_unrelated_hit_scores_zero(self):
        self.assertEqual(netease.score_match("Time", "Hans Zimmer",
                                             self.hit("Bohemian Rhapsody", ["Queen"])), 0.0)

    def test_best_match_prefers_higher_score(self):
        hits = [self.hit("Time", ["Other"]), self.hit("Time", ["Hans Zimmer"])]
        hit, score = netease.best_match("Time", "Hans Zimmer", hits)
        self.assertEqual(hit["artists"], ["Hans Zimmer"])
        self.assertEqual(score, 1.0)

    def test_best_match_without_hits(self):
        self.assertEqual(netease.best_match("Time", "Hans Zimmer", []), (None, 0.0))


class StatusTests(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(netease.status_of(1.0), "ok")
        self.assertEqual(netease.status_of(0.85), "ok")
        self.assertEqual(netease.status_of(0.7), "ambiguous")
        self.assertEqual(netease.status_of(0.59), "missing")


class RowTests(unittest.TestCase):
    def test_row_query_accepts_chinese_headers(self):
        self.assertEqual(netease.row_query({"歌名": "山丘", "歌手": "李宗盛"}),
                         ("山丘", "李宗盛"))
        self.assertEqual(netease.row_query({"query": "Time", "artist": "Hans Zimmer"}),
                         ("Time", "Hans Zimmer"))

    def test_row_from_resolution_marks_missing(self):
        row = netease.row_from_resolution({"stratum": "S1", "query": "x", "artist": "y"},
                                          None, 0.0)
        self.assertEqual(row["status"], "missing")
        self.assertEqual(row["song_id"], "")

    def test_row_from_resolution_fills_fields(self):
        hit = {"id": 347231, "name": "Time", "artists": ["Hans Zimmer"],
               "duration_ms": 413000, "fee": 1, "album": "Inception"}
        row = netease.row_from_resolution({"stratum": "S7", "query": "Time",
                                           "artist": "Hans Zimmer"}, hit, 1.0)
        self.assertEqual(row["song_id"], 347231)
        self.assertEqual(row["duration_s"], "413")
        self.assertEqual(row["match"], "1.00")
        self.assertEqual(row["status"], "ok")

    def test_read_rows_handles_bom(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "seed.csv")
            with open(path, "w", encoding="utf-8-sig", newline="") as fh:
                fh.write("stratum,query,artist,note\nS1,Time,Hans Zimmer,note\n")
            rows = netease.read_rows(path)
        self.assertEqual(rows[0]["query"], "Time")
        self.assertEqual(rows[0]["stratum"], "S1")


class ExportTests(unittest.TestCase):
    ROWS = [
        {"status": "ok", "query": "Time", "artist": "Hans Zimmer",
         "name": "Time", "artists": "Hans Zimmer"},
        {"status": "ambiguous", "query": "x", "artist": "y", "name": "", "artists": ""},
        {"status": "ok", "query": "山丘", "artist": "李宗盛", "name": "山丘", "artists": "李宗盛"},
    ]

    def test_text_export_keeps_only_ok(self):
        self.assertEqual(netease.export_lines(self.ROWS),
                         ["Time - Hans Zimmer", "山丘 - 李宗盛"])

    def test_text_export_can_flip_order(self):
        self.assertEqual(netease.export_lines(self.ROWS, artist_first=True)[0],
                         "Hans Zimmer - Time")

    def test_text_export_can_include_all(self):
        self.assertEqual(len(netease.export_lines(self.ROWS, only_ok=False)), 3)

    def test_text_export_falls_back_to_query_columns(self):
        rows = [{"status": "ok", "query": "x", "artist": "y"}]
        self.assertEqual(netease.export_lines(rows), ["x - y"])

    def test_csv_export_rows(self):
        rows = netease.export_rows(self.ROWS)
        self.assertEqual(rows[0], {"歌曲": "Time", "歌手": "Hans Zimmer"})
        self.assertEqual(len(rows), 2)


class PlanTests(unittest.TestCase):
    def test_plan_keeps_only_ok_rows(self):
        rows = [{"status": "ok", "song_id": "1", "query": "a"},
                {"status": "ambiguous", "song_id": "2", "query": "b"},
                {"status": "ok", "song_id": "", "query": "c"}]
        ids, skipped = netease._plan_track_ids(rows, None)
        self.assertEqual(ids, [1])
        self.assertEqual(len(skipped), 2)


if __name__ == "__main__":
    unittest.main()

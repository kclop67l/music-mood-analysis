import unittest
from unittest import mock

from tools.dev import netease_playlist


class ResultTests(unittest.TestCase):
    def test_missing_result(self):
        result = netease_playlist._result_for(None, 0.0)
        self.assertEqual(result["status"], "missing")
        self.assertEqual(result["song_id"], "")
        self.assertEqual(result["download_url"], "")

    def test_ok_result_builds_links(self):
        hit = {"id": 347231, "name": "Time", "artists": ["Hans Zimmer"],
               "duration_ms": 413000, "fee": 1, "album": "Inception"}
        result = netease_playlist._result_for(hit, 1.0)
        self.assertEqual(result["song_id"], "347231")
        self.assertEqual(result["status"], "ok")
        self.assertIn("id=347231", result["netease_url"])
        self.assertIn("outer/url?id=347231", result["download_url"])

    def test_safe_name_removes_path_chars(self):
        self.assertEqual(netease_playlist._safe_name("a/b:c", "x*y"), "x_y - a_b_c")

    def test_resolve_row_uses_best_match(self):
        hit = {"id": 1, "name": "Time", "artists": ["Hans Zimmer"],
               "duration_ms": 1000, "fee": 0, "album": "x"}
        with mock.patch.object(netease_playlist.netease, "search", return_value=[hit]):
            result = netease_playlist.resolve_row({"query": "Time", "artist": "Hans Zimmer"})
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["song_id"], "1")


if __name__ == "__main__":
    unittest.main()

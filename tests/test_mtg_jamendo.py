import io
import os
import tempfile
import unittest
from unittest import mock

from tools.dev import mtg_jamendo


def track(track_id, artist_id, tags, duration=180.0):
    return {
        "track_id": track_id,
        "artist_id": artist_id,
        "album_id": "album_1",
        "title": "Track " + track_id,
        "artist": "Artist " + artist_id,
        "duration": duration,
        "tags": tags,
        "jamendo_url": "https://www.jamendo.com/track/%s" % track_id.split("_")[-1],
        "license": "cc",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "path": "x.mp3",
    }


class SelectionTests(unittest.TestCase):
    def test_selection_balances_tags_and_caps_artist(self):
        tracks = [
            track("track_0001", "artist_a", ["mood/theme---dark"]),
            track("track_0002", "artist_a", ["mood/theme---dark"]),
            track("track_0003", "artist_b", ["mood/theme---dark"]),
            track("track_0004", "artist_c", ["mood/theme---energetic"]),
            track("track_0005", "artist_d", ["mood/theme---energetic"]),
        ]
        selected, quotas = mtg_jamendo.select_tracks(
            tracks, per_tag=2, max_per_artist=1)
        self.assertEqual(len(selected), 4)
        self.assertEqual(quotas["mood/theme---dark"], 2)
        self.assertEqual(quotas["mood/theme---energetic"], 2)
        artists = [row["artist_id"] for row in selected]
        self.assertEqual(len(artists), len(set(artists)))

    def test_tag_filter_and_limit(self):
        tracks = [
            track("track_0001", "artist_a", ["mood/theme---dark"]),
            track("track_0002", "artist_b", ["mood/theme---calm"]),
        ]
        selected, _quotas = mtg_jamendo.select_tracks(
            tracks, tags=["dark"], per_tag=5, limit=1)
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["target_tag"], "mood/theme---dark")

    def test_proportional_quotas_respect_floor_and_max(self):
        tracks = []
        for index in range(30):
            tracks.append(track("track_a%03d" % index, "artist_a%03d" % index,
                                ["mood/theme---dark"]))
        for index in range(30):
            tracks.append(track("track_b%03d" % index, "artist_b%03d" % index,
                                ["mood/theme---calm"]))
        quotas = mtg_jamendo.build_tag_quotas(
            tracks, target_total=50, min_per_tag=10, max_per_tag=40)
        self.assertEqual(quotas["mood/theme---dark"], 25)
        self.assertEqual(quotas["mood/theme---calm"], 25)
        selected, filled = mtg_jamendo.select_tracks(
            tracks, tag_quotas=quotas, max_per_artist=3)
        self.assertEqual(len(selected), 50)
        self.assertEqual(filled, quotas)


class ParsingTests(unittest.TestCase):
    def test_license_blocks(self):
        text = (
            "14/214.mp3\n"
            "Intro chiante\n"
            "Available under a Creative Commons Attribution-Non-Commercial-Share-Alike license: "
            "http://creativecommons.org/licenses/by-nc-sa/2.0/\n"
            "\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "licenses.txt")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
            parsed = mtg_jamendo.load_licenses(path)
        self.assertEqual(parsed["14/214.mp3"]["license"],
                         "Creative Commons Attribution-Non-Commercial-Share-Alike")
        self.assertTrue(parsed["14/214.mp3"]["license_url"].startswith("http://creativecommons.org/"))

    def test_row_tags_handles_extra_tab_columns(self):
        row = {"TAGS": "genre---rock", None: ["mood/theme---happy", "instrument---guitar"]}
        self.assertEqual(
            mtg_jamendo.row_tags(row),
            ["genre---rock", "mood/theme---happy", "instrument---guitar"])

    def test_license_art_libre_without_article(self):
        text = (
            "99/12099.mp3\n"
            "Virtual defect\n"
            "Available under License Art Libre: http://artlibre.org/licence/lal/\n"
            "\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "licenses.txt")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
            parsed = mtg_jamendo.load_licenses(path)
        self.assertEqual(parsed["99/12099.mp3"]["license"], "Art Libre")
        self.assertEqual(parsed["99/12099.mp3"]["license_url"], "http://artlibre.org/licence/lal/")

    def test_audio_url_from_mock_page(self):
        page = ('<meta property="og:audio:secure_url" '
                'content="https://example.test/audio.mp3?a=1&amp;b=2">').encode("utf-8")

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return page

        with mock.patch.object(mtg_jamendo.urllib.request, "urlopen", return_value=Response()):
            url = mtg_jamendo.audio_url_from_page("https://www.jamendo.com/track/1")
        self.assertEqual(url, "https://example.test/audio.mp3?a=1&b=2")

    def test_safe_filename(self):
        self.assertEqual(mtg_jamendo._safe_filename('a/b:c*?"'), "a_b_c_")

    def test_page_info_uses_title_tag_when_og_title_has_no_artist(self):
        page = ('<meta property="og:title" content="Too Many I">'
                "<title>Too Many I's - Body Bag | Jamendo Music | Free music downloads</title>")
        self.assertEqual(mtg_jamendo._page_info(page), ("Too Many I's", "Body Bag"))

    def test_progress_line_and_duration(self):
        self.assertEqual(mtg_jamendo._format_duration(0), "00:00")
        self.assertEqual(mtg_jamendo._format_duration(3661), "1:01:01")
        line = mtg_jamendo._progress_line(
            2, 4, {"downloaded": 1, "exists": 1, "failed": 0}, 10.0, "Artist - Title")
        self.assertIn("[2/4]", line)
        self.assertIn("50.0%", line)
        self.assertIn("下载 1 | 已存在 1 | 失败 0", line)
        self.assertIn("预计剩余 00:10", line)

    def test_log_line_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "download.log")
            with open(path, "w", encoding="utf-8") as handle:
                mtg_jamendo._log_line(handle, "INFO", "hello")
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
        self.assertIn("INFO  hello", text)
        self.assertTrue(text.startswith("["))


class DownloadTaskTests(unittest.TestCase):
    def test_download_task_retries_then_succeeds(self):
        row = track("track_0001", "artist_a", ["mood/theme---dark"])
        with mock.patch.object(
                mtg_jamendo, "download_track",
                side_effect=[ValueError("temporary"), ("out.mp3", "downloaded", "")]), \
                mock.patch.object(mtg_jamendo.time, "sleep"):
            status, path, error, attempts = mtg_jamendo._download_task(
                row, ".", 1.0, 1, 1, 0.0)
        self.assertEqual((status, path, error, attempts),
                         ("downloaded", "out.mp3", "", 2))

    def test_download_task_reports_failure(self):
        row = track("track_0001", "artist_a", ["mood/theme---dark"])
        with mock.patch.object(mtg_jamendo, "download_track",
                               side_effect=ValueError("boom")), \
                mock.patch.object(mtg_jamendo.time, "sleep"):
            status, path, error, attempts = mtg_jamendo._download_task(
                row, ".", 1.0, 1, 0, 0.0)
        self.assertEqual(status, "failed")
        self.assertEqual(path, "")
        self.assertEqual(error, "boom")
        self.assertEqual(attempts, 1)


if __name__ == "__main__":
    unittest.main()

import csv
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from mood.version import __version__
from tools import library
from tools.dev.synth import chord_track, write_wav

LOUD = ("loud-1.wav", "loud-2.wav", "loud-3.wav")
QUIET = ("quiet-1.wav", "quiet-2.wav", "quiet-3.wav")


def build_library(tmp):
    """三首"响而密"、三首"轻而疏"的合成素材，用来验证聚类能把两拨分开。"""
    specs = {
        "loud-1.wav": dict(bpm=150.0, peak=0.92, amplitude=0.46, partials=(1.0, 0.6, 0.3)),
        "loud-2.wav": dict(bpm=152.0, peak=0.88, amplitude=0.44, partials=(1.0, 0.55, 0.28)),
        "loud-3.wav": dict(bpm=148.0, peak=0.90, amplitude=0.45, partials=(1.0, 0.58, 0.30)),
        "quiet-1.wav": dict(bpm=58.0, peak=0.20, amplitude=0.18, partials=(1.0, 0.2)),
        "quiet-2.wav": dict(bpm=62.0, peak=0.22, amplitude=0.19, partials=(1.0, 0.22)),
        "quiet-3.wav": dict(bpm=60.0, peak=0.21, amplitude=0.18, partials=(1.0, 0.21)),
    }
    for name, kwargs in specs.items():
        write_wav(os.path.join(tmp, name), chord_track(duration=4.0, **kwargs))


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = library.main(argv)
    return code, out.getvalue(), err.getvalue()


class LibraryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-library-")
        cls.audio = os.path.join(cls.tmp, "audio")
        os.makedirs(cls.audio)
        build_library(cls.audio)
        cls.out = os.path.join(cls.tmp, "library.json")
        cls.csv_path = os.path.join(cls.tmp, "library.csv")
        cls.m3u_dir = os.path.join(cls.tmp, "playlists")
        cls.code, cls.stdout, cls.stderr = run([
            cls.audio, "--out", cls.out, "--csv", cls.csv_path, "--m3u", cls.m3u_dir,
        ])
        with open(cls.out, encoding="utf-8") as handle:
            cls.document = json.load(handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_scan_reports_every_track(self):
        self.assertEqual(self.code, 0, self.stderr)
        self.assertEqual(self.document["kind"], "library")
        self.assertEqual(self.document["version"], __version__)
        self.assertEqual(self.document["threshold"], 0.89)
        self.assertEqual(self.document["track_count"], 6)
        self.assertEqual(self.document["failed"], [])
        self.assertEqual(
            [track["index"] for track in self.document["tracks"]], [1, 2, 3, 4, 5, 6]
        )
        self.assertEqual(
            [track["source"] for track in self.document["tracks"]],
            sorted(track["source"] for track in self.document["tracks"]),
        )

    def test_clusters_separate_loud_from_quiet(self):
        # 0.89 门槛下同一拨内部可能再分簇；关键是响/轻两拨不能混进同一簇
        clusters = {
            track["title"]: track["cluster"] for track in self.document["tracks"]
        }
        loud_clusters = {clusters[name.rsplit(".", 1)[0]] for name in LOUD}
        quiet_clusters = {clusters[name.rsplit(".", 1)[0]] for name in QUIET}
        self.assertTrue(loud_clusters.isdisjoint(quiet_clusters))
        self.assertGreaterEqual(self.document["cluster_count"], 2)

    def test_cluster_members_and_centroid(self):
        for group in self.document["clusters"]:
            self.assertEqual(group["size"], len(group["members"]))
            self.assertEqual(group["size"], len(group["titles"]))
            # 单簇质心必须落在七维之内
            for name, value in group["centroid"].items():
                self.assertGreaterEqual(value, 0.0, name)
                self.assertLessEqual(value, 1.0, name)

    def test_track_carries_vector_and_library_meta(self):
        self.assertEqual(self.document["by"], "timbre")
        for track in self.document["tracks"]:
            self.assertEqual(list(track["vector"]), self.document["dimensions"])
            self.assertGreaterEqual(track["energy"], 0.0)
            self.assertLessEqual(track["energy"], 1.0)

    def test_index_carries_both_vectors(self):
        for track in self.document["tracks"]:
            self.assertEqual(set(track["vectors"]), {"timbre", "mood"})
            self.assertEqual(len(track["vectors"]["timbre"]), 7)
            self.assertEqual(set(track["vectors"]["mood"]), {"效价", "唤醒"})

    def test_from_index_reclusters_in_mood_space(self):
        out = os.path.join(self.tmp, "mood.json")
        code, _stdout, stderr = run([
            "--from-index", self.out, "--by", "mood", "--out", out,
        ])
        self.assertEqual(code, 0, stderr)
        with open(out, encoding="utf-8") as handle:
            document = json.load(handle)
        self.assertEqual(document["by"], "mood")
        self.assertEqual(document["dimensions"], ["效价", "唤醒"])
        self.assertEqual(document["threshold"], 0.93)
        self.assertEqual(document["track_count"], 6)
        for track in document["tracks"]:
            self.assertEqual(set(track["vector"]), {"效价", "唤醒"})
            self.assertEqual(set(track["vectors"]), {"timbre", "mood"})

    def test_csv_export(self):
        with open(self.csv_path, encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
        dimensions = self.document["dimensions"]
        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[0][0], "路径")
        self.assertEqual(rows[0][-1], "走向")
        self.assertEqual(rows[0][-len(dimensions):], dimensions)
        for row in rows[1:]:
            self.assertEqual(len(row), 6 + len(dimensions))

    def test_m3u_export(self):
        files = sorted(os.listdir(self.m3u_dir))
        self.assertEqual(len(files), self.document["cluster_count"])
        for name in files:
            with open(os.path.join(self.m3u_dir, name), encoding="utf-8") as handle:
                lines = [line.rstrip("\n") for line in handle]
            self.assertEqual(lines[0], "#EXTM3U")
            self.assertTrue(any(line.startswith("#EXTINF:") for line in lines))
            self.assertTrue(any(os.path.isabs(line) for line in lines[1:]))

    def test_summary_lists_clusters(self):
        self.assertIn("库模式", self.stdout)
        self.assertIn("组 1", self.stdout)
        self.assertIn("已写入", self.stdout)

    def test_index_is_deterministic(self):
        other = os.path.join(self.tmp, "again.json")
        code, _out, err = run([self.audio, "--out", other])
        self.assertEqual(code, 0, err)
        with open(other, encoding="utf-8") as handle:
            payload = handle.read()
        with open(self.out, encoding="utf-8") as handle:
            self.assertEqual(payload, handle.read())

    def test_threshold_controls_granularity(self):
        tracks = library.scan([self.audio])[0]
        loose = library.cluster(tracks, threshold=0.2)
        strict = library.cluster(tracks, threshold=0.99)
        self.assertEqual(len(loose), 1)
        self.assertGreater(len(strict), len(loose))
        self.assertLessEqual(len(strict), len(tracks))


class LibraryEdgeCaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mood-library-edge-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_bad_file_is_skipped(self):
        audio = os.path.join(self.tmp, "audio")
        os.makedirs(audio)
        write_wav(os.path.join(audio, "good.wav"), chord_track(duration=3.0, bpm=120.0))
        with open(os.path.join(audio, "bad.pcm"), "wb") as handle:
            handle.write(b"\x00" * 64)
        code, out, _err = run([audio, "--out", os.path.join(self.tmp, "l.json")])
        self.assertEqual(code, 0)
        self.assertIn("跳过", out)
        with open(os.path.join(self.tmp, "l.json"), encoding="utf-8") as handle:
            document = json.load(handle)
        self.assertEqual(document["track_count"], 1)
        self.assertEqual(len(document["failed"]), 1)

    def test_invalid_threshold(self):
        audio = os.path.join(self.tmp, "audio")
        os.makedirs(audio)
        write_wav(os.path.join(audio, "a.wav"), chord_track(duration=3.0, bpm=120.0))
        code, _out, err = run([audio, "--threshold", "2"])
        self.assertEqual(code, 2)
        self.assertIn("--threshold", err)

    def test_duplicate_paths_are_deduped(self):
        audio = os.path.join(self.tmp, "audio")
        os.makedirs(audio)
        path = os.path.join(audio, "a.wav")
        write_wav(path, chord_track(duration=3.0, bpm=120.0))
        code, _out, err = run([path, path, "--out", os.path.join(self.tmp, "l.json")])
        self.assertEqual(code, 0, err)
        with open(os.path.join(self.tmp, "l.json"), encoding="utf-8") as handle:
            document = json.load(handle)
        self.assertEqual(document["track_count"], 1)

    def test_empty_directory(self):
        audio = os.path.join(self.tmp, "empty")
        os.makedirs(audio)
        code, _out, err = run([audio])
        self.assertEqual(code, 2)
        self.assertIn("没有可分析的音频", err)


class LibraryMoodModeTest(unittest.TestCase):
    """--by mood：按情绪向量（V/A 两维）聚类，与音色模式互不影响。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-library-mood-")
        cls.audio = os.path.join(cls.tmp, "audio")
        os.makedirs(cls.audio)
        build_library(cls.audio)
        cls.out = os.path.join(cls.tmp, "mood.json")
        cls.csv_path = os.path.join(cls.tmp, "mood.csv")
        cls.code, cls.stdout, cls.stderr = run([
            cls.audio, "--by", "mood", "--out", cls.out, "--csv", cls.csv_path,
        ])
        with open(cls.out, encoding="utf-8") as handle:
            cls.document = json.load(handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_index_is_in_mood_space(self):
        self.assertEqual(self.code, 0, self.stderr)
        self.assertEqual(self.document["by"], "mood")
        self.assertEqual(self.document["threshold"], 0.93)
        self.assertEqual(self.document["dimensions"], ["效价", "唤醒"])
        for track in self.document["tracks"]:
            self.assertEqual(list(track["vector"]), ["效价", "唤醒"])
        for group in self.document["clusters"]:
            self.assertEqual(set(group["centroid"]), {"效价", "唤醒"})

    def test_clusters_do_not_mix_loud_with_quiet(self):
        # 情绪空间只有两维，同组内部可能再分簇；关键是响/轻两拨不能混进同一簇
        clusters = {
            track["title"]: track["cluster"] for track in self.document["tracks"]
        }
        loud_clusters = {clusters[name.rsplit(".", 1)[0]] for name in LOUD}
        quiet_clusters = {clusters[name.rsplit(".", 1)[0]] for name in QUIET}
        self.assertTrue(loud_clusters.isdisjoint(quiet_clusters))
        self.assertGreaterEqual(self.document["cluster_count"], 2)

    def test_csv_has_mood_columns(self):
        with open(self.csv_path, encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(rows[0][-2:], ["效价", "唤醒"])
        self.assertEqual(len(rows), 7)
        for row in rows[1:]:
            self.assertEqual(len(row), 8)

    def test_summary_names_the_space(self):
        self.assertIn("情绪向量", self.stdout)


class ThresholdCalibrationTest(unittest.TestCase):
    """门槛是在 303 首校准语料上按聚类结构定的，不是拍脑袋。"""

    def test_defaults_are_space_specific(self):
        self.assertEqual(library.DEFAULT_THRESHOLDS, {"timbre": 0.89, "mood": 0.93})
        self.assertEqual(library.default_threshold("timbre"), 0.89)
        self.assertEqual(library.default_threshold("mood"), 0.93)

    def test_cluster_picks_default_by_dimensions(self):
        # 两首在情绪空间里相差 0.09（相似度 0.955）→ 0.93 会并、0.99 不会
        left = {"效价": 0.50, "唤醒": 0.50}
        right = {"效价": 0.59, "唤醒": 0.50}
        tracks = [{"index": 1, "title": "a", "vector": left},
                  {"index": 2, "title": "b", "vector": right}]
        self.assertEqual(len(library.cluster(tracks, dimensions=("效价", "唤醒"))), 1)
        self.assertEqual(len(library.cluster(tracks, threshold=0.99,
                                            dimensions=("效价", "唤醒"))), 2)


if __name__ == "__main__":
    unittest.main()

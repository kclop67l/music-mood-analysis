import csv
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from mood.version import __version__
from tools.dev import corpus_audit
from tools.dev.synth import chord_track, write_wav


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = corpus_audit.main(argv)
    return code, out.getvalue(), err.getvalue()


def build_corpus(tmp):
    rows = [
        ("S1_测试", "Song A", "Artist A", "高能 快"),
        ("S1_测试", "Song B", "Artist B", "低能量 慢"),
        ("S2_测试", "Song C", "Artist C", "中能量"),
    ]
    csv_path = os.path.join(tmp, "corpus.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["stratum", "query", "artist", "note"])
        writer.writerows(rows)
    audio = os.path.join(tmp, "audio")
    os.makedirs(audio)
    write_wav(os.path.join(audio, "Artist A - Song A.wav"),
              chord_track(duration=4.0, bpm=150.0, peak=0.9, amplitude=0.45))
    write_wav(os.path.join(audio, "Song B - Artist B.wav"),
              chord_track(duration=4.0, bpm=58.0, peak=0.2, amplitude=0.18))
    write_wav(os.path.join(audio, "artist_c_-_song_c.wav"),
              chord_track(duration=4.0, bpm=100.0, peak=0.5, amplitude=0.3))
    write_wav(os.path.join(audio, "Unknown - Mystery.wav"),
              chord_track(duration=4.0, bpm=120.0, peak=0.5, amplitude=0.3))
    # 语料里多一行没有下载到
    with open(csv_path, "a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["S2_测试", "Missing Song", "Nobody", "缺失"])
    return csv_path, audio


class CorpusAuditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-corpus-")
        cls.csv_path, cls.audio = build_corpus(cls.tmp)
        cls.out = os.path.join(cls.tmp, "audit.json")
        cls.mapping = os.path.join(cls.tmp, "mapping.csv")
        cls.code, cls.stdout, cls.stderr = run([
            "--dir", cls.audio, "--corpus", cls.csv_path,
            "--out", cls.out, "--mapping", cls.mapping,
        ])
        with open(cls.out, encoding="utf-8") as handle:
            cls.document = json.load(handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_matches_files_in_both_orders(self):
        self.assertEqual(self.code, 0, self.stderr)
        corpus = self.document["corpus"]
        self.assertEqual(corpus["matched"], 3)
        self.assertEqual(len(corpus["unmatched_files"]), 1)
        self.assertIn("Mystery", os.path.basename(corpus["unmatched_files"][0]))
        self.assertEqual(len(corpus["missing_rows"]), 1)
        self.assertEqual(corpus["missing_rows"][0]["query"], "Missing Song")

    def test_document_shape(self):
        self.assertEqual(self.document["kind"], "corpus-audit")
        self.assertEqual(self.document["version"], __version__)
        self.assertEqual(len(self.document["tracks"]), 3)
        track = self.document["tracks"][0]
        for key in ("energy", "arousal", "valence", "trend_slope", "fingerprint",
                    "mood_vector", "stratum", "query", "artist"):
            self.assertIn(key, track)
        self.assertGreaterEqual(track["energy"], 0.0)
        self.assertLessEqual(track["energy"], 1.0)

    def test_overall_stats_and_histogram(self):
        overall = self.document["overall"]
        self.assertEqual(overall["energy"]["n"], 3)
        self.assertAlmostEqual(sum(overall["energy_histogram"].values()), 3)
        for key in ("timbre", "mood"):
            pairs = overall["pairs"][key]
            self.assertIn("within", pairs)
            self.assertIn("between", pairs)
            self.assertIn("hit_rates", pairs)

    def test_physical_summary_present(self):
        physical = self.document["overall"]["physical"]
        for key in ("flatness", "harmonicity", "peak_count", "floor_flatness", "chroma_entropy",
                    "clipping_ratio", "peak_dbfs", "dc_offset", "silence_ratio"):
            self.assertIn(key, physical["stats"])
            self.assertIn("p50", physical["stats"][key])
        self.assertEqual(len(physical["bands"]), 9)
        for shares in physical["bands"].values():
            self.assertAlmostEqual(sum(shares.values()), 1.0, places=2)
        for key in ("clipping_ratio", "peak_dbfs", "dc_offset", "silence_ratio"):
            self.assertIn(key, self.document["tracks"][0])
        self.assertIn("物理描述分布", self.stdout)

    def test_strata_have_distributions(self):
        names = [row["stratum"] for row in self.document["strata"]]
        self.assertEqual(names, ["S1_测试", "S2_测试"])
        first = self.document["strata"][0]
        self.assertEqual(first["count"], 2)
        for key in ("energy", "trend_slope", "centroid_hz"):
            self.assertIn("p50", first[key])

    def test_text_summary_and_mapping(self):
        self.assertIn("语料审计", self.stdout)
        self.assertIn("整体能量", self.stdout)
        self.assertIn("缺失语料", self.stdout)
        with open(self.mapping, encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0][0], "文件")

    def test_invalid_arguments(self):
        code, _out, err = run(["--dir", os.path.join(self.tmp, "nope"), "--corpus", self.csv_path])
        self.assertEqual(code, 2)
        self.assertIn("目录不存在", err)
        code, _out, err = run(["--dir", self.audio, "--corpus", self.csv_path, "--match", "2"])
        self.assertEqual(code, 2)
        self.assertIn("--match", err)
        code, _out, err = run(["--dir", self.audio, "--corpus", self.csv_path, "--jobs", "-1"])
        self.assertEqual(code, 2)
        self.assertIn("--jobs", err)

    def test_parallel_jobs_match_serial(self):
        out = os.path.join(self.tmp, "parallel.json")
        code, _stdout, stderr = run([
            "--dir", self.audio, "--corpus", self.csv_path, "--out", out, "--jobs", "2",
        ])
        self.assertEqual(code, 0, stderr)
        with open(out, encoding="utf-8") as handle:
            parallel = json.load(handle)
        self.assertEqual(parallel["tracks"], self.document["tracks"])

    def test_cache_reuses_results(self):
        cache = os.path.join(self.tmp, "cache.json")
        first = os.path.join(self.tmp, "cache_first.json")
        second = os.path.join(self.tmp, "cache_second.json")
        for out in (first, second):
            code, _stdout, stderr = run([
                "--dir", self.audio, "--corpus", self.csv_path,
                "--out", out, "--cache", cache,
            ])
            self.assertEqual(code, 0, stderr)
        self.assertTrue(os.path.isfile(cache))
        with open(first, encoding="utf-8") as handle:
            first_doc = json.load(handle)
        with open(second, encoding="utf-8") as handle:
            second_doc = json.load(handle)
        self.assertEqual(second_doc["tracks"], first_doc["tracks"])


class AliasMatchTest(unittest.TestCase):
    """别名表：同一首曲子标题语言不同（下载是英文名）时直接认作语料行。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-corpus-alias-")
        cls.audio = os.path.join(cls.tmp, "audio")
        os.makedirs(cls.audio)
        write_wav(os.path.join(cls.audio, "Composer - Known Song.wav"),
                  chord_track(duration=4.0, bpm=120.0))
        write_wav(os.path.join(cls.audio, "Composer - Theme From Movie.wav"),
                  chord_track(duration=4.0, bpm=120.0))
        cls.csv_path = os.path.join(cls.tmp, "corpus.csv")
        with open(cls.csv_path, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["stratum", "query", "artist", "note"])
            writer.writerow(["S9_测试", "Known Song", "Composer", "已知"])
            writer.writerow(["S9_测试", "Movie Theme", "Composer", "待匹配"])
            writer.writerow(["S9_测试", "Missing", "Nobody", "缺失"])
        cls.alias_path = os.path.join(cls.tmp, "aliases.csv")
        with open(cls.alias_path, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["file", "stratum", "query", "artist", "note"])
            writer.writerow(["Theme From Movie", "S9_测试", "Movie Theme", "Composer", "别名"])
        cls.out = os.path.join(cls.tmp, "audit.json")
        cls.code, cls.stdout, cls.stderr = run([
            "--dir", cls.audio, "--corpus", cls.csv_path,
            "--aliases", cls.alias_path, "--out", cls.out,
        ])
        with open(cls.out, encoding="utf-8") as handle:
            cls.document = json.load(handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_alias_resolves_language_mismatch(self):
        corpus = self.document["corpus"]
        self.assertEqual(self.code, 0, self.stderr)
        self.assertEqual(corpus["matched"], 2)
        self.assertEqual(corpus["unmatched_files"], [])
        self.assertEqual([row["query"] for row in corpus["missing_rows"]], ["Missing"])

    def test_aliased_track_keeps_corpus_identity(self):
        queries = {track["query"] for track in self.document["tracks"]}
        self.assertIn("Movie Theme", queries)


if __name__ == "__main__":
    unittest.main()

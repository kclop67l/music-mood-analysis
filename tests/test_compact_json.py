import gzip
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from tools import compact_json


def sample_report(title="主歌", dominant="伤感", valence=-0.4, arousal=0.3):
    return {
        "title": title, "source_kind": "sections",
        "valence": valence, "arousal": arousal, "energy": 0.4, "intensity": 0.5,
        "confidence": 0.7, "dominant": dominant, "description": "伤感 · 低能",
        "summary": "……", "mixture": [[dominant, 1.0]], "tags": [dominant],
        "tag_weights": [{"tag": dominant, "weight": 1.0}],
        "tag_groups": {"emotion": [dominant]}, "tag_scope": "section", "tied": [],
        "label_state": "decided", "label_margin": 0.5, "label_confidence": 0.6,
        "dominant_source": "mixture",
        "labels": {"polarity": "负向", "arousal": "低", "quadrant": "低唤醒 · 负向"},
        "polarities": {"正向": 0.1, "负向": 0.9},
        "dimension_confidence": {"情绪": 0.7},
        "texture": {"axes": {"明亮度": 0.4}, "signature": "颗粒明显", "summary": "……"},
        "fingerprint": {"明亮度": 0.4, "能量": 0.4},
        "label_distribution": [{"label": dominant, "share": 1.0}],
        "descriptors": [{"group": "音色", "name": "亮度", "value": "均衡", "detail": "…"}],
        "audio": {"container": "WAV", "codec": "PCM 16 bit", "sample_rate": 8000,
                  "tempo_bpm": 120.0, "chroma": [0.1] * 12,
                  "cues": [{"name": "节奏", "effect": "…", "value": 0.4}]},
        "segments": [{"start": 0.0, "end": 5.0, "dominant": dominant}],
    }


def sample_doc():
    final = sample_report("整曲", "伤感 / 激昂", 0.1, 0.4)
    final.update({
        "source_kind": "sections", "total_duration": 10.0,
        "sections": [{"index": 1, "title": "主歌", "start": 0.0, "end": 5.0, "share": 0.5,
                      "dominant": "伤感", "valence": -0.4, "arousal": 0.3, "energy": 0.4,
                      "confidence": 0.7, "features": {"明亮度": 0.4}}],
        "coverage": {"coverage_ratio": 1.0, "overlaps": [], "gaps": []},
        "contrast": {"valence_range": 0.5},
        "highlights": {"most_intense": "副歌"},
    })
    return {
        "source": "demo.wav", "version": "2.32.0", "section_count": 2,
        "analysis": {
            "0": {"title": "主歌", "range": "0-5", "report": sample_report()},
            "1": {"title": "副歌", "range": "5-10",
                  "report": sample_report("副歌", "激昂", 0.5, 0.7)},
        },
        "finalReport": final,
        "wholeReport": sample_report("整曲", "伤感", 0.2, 0.4),
        "reconcile": {"agreement": {"dominant": True}, "delta": {}, "notes": [],
                      "policy": "两侧标签各自列出"},
    }


class CompactProfilesTest(unittest.TestCase):
    def test_lean_drops_details_keeps_conclusions(self):
        out = compact_json.compact(sample_doc(), "lean")
        report = out["analysis"]["0"]["report"]
        for key in ("descriptors", "segments"):
            self.assertNotIn(key, report)
        self.assertNotIn("cues", report["audio"])
        self.assertNotIn("chroma", report["audio"])
        self.assertEqual(report["audio"]["container"], "WAV")
        for key in ("dominant", "valence", "mixture", "tags", "label_distribution",
                    "texture", "fingerprint", "labels", "summary", "description"):
            self.assertIn(key, report)
        self.assertIn("sections", out["finalReport"])
        self.assertIn("coverage", out["finalReport"])
        self.assertIn("wholeReport", out)

    def test_mini_keeps_only_core_fields(self):
        out = compact_json.compact(sample_doc(), "mini")
        report = out["analysis"]["1"]["report"]
        self.assertTrue(set(report).issubset(set(compact_json.MINI_REPORT_FIELDS)))
        for key in ("audio", "descriptors", "segments", "label_distribution",
                    "polarities", "tag_weights", "tag_groups"):
            self.assertNotIn(key, report)
        for key in ("dominant", "valence", "tags", "texture", "fingerprint",
                    "label_state", "description"):
            self.assertIn(key, report)
        for key in ("sections", "coverage", "total_duration", "contrast", "highlights",
                    "label_distribution", "tag_weights", "tag_groups", "polarities",
                    "dimension_confidence"):
            self.assertIn(key, out["finalReport"])
        self.assertNotIn("wholeReport", out)
        self.assertNotIn("reconcile", out)

    def test_full_keeps_every_field(self):
        out = compact_json.compact(sample_doc(), "full")
        self.assertEqual(out, sample_doc())
        self.assertIn("descriptors", out["analysis"]["0"]["report"])
        self.assertIn("wholeReport", out)
        self.assertIn("reconcile", out)

    def test_does_not_mutate_input(self):
        doc = sample_doc()
        before = json.dumps(doc, ensure_ascii=False, sort_keys=True)
        compact_json.compact(doc, "lean")
        compact_json.compact(doc, "mini")
        after = json.dumps(doc, ensure_ascii=False, sort_keys=True)
        self.assertEqual(before, after)

    def test_single_report_and_array_shapes(self):
        report = sample_report()
        single = compact_json.compact(report, "lean")
        self.assertNotIn("descriptors", single)
        self.assertEqual(single["dominant"], "伤感")
        array = compact_json.compact([report, sample_report("副歌", "激昂")], "mini")
        self.assertEqual(len(array), 2)
        self.assertNotIn("audio", array[0])
        self.assertEqual(array[1]["title"], "副歌")

    def test_unknown_shape_and_profile_raise(self):
        with self.assertRaises(ValueError):
            compact_json.compact({"hello": "world"}, "lean")
        with self.assertRaises(ValueError):
            compact_json.compact(sample_doc(), "ultra")

    def test_encode_is_deterministic_and_compact(self):
        doc = sample_doc()
        first = compact_json.encode(compact_json.compact(doc, "lean"))
        second = compact_json.encode(compact_json.compact(doc, "lean"))
        self.assertEqual(first, second)
        self.assertNotIn("\n", first)
        self.assertIn('"dominant":"伤感"', first)
        self.assertIn("\n", compact_json.encode(doc, pretty=True))


class CompactCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mood-compact-")
        self.path = os.path.join(self.tmp, "report.json")
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(sample_doc(), handle, ensure_ascii=False, indent=2)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = compact_json.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_default_writes_compact_next_to_input(self):
        code, stdout, err = self.run_cli([self.path])
        self.assertEqual(code, 0, err)
        target = os.path.join(self.tmp, "report.compact.json")
        self.assertTrue(os.path.isfile(target))
        self.assertIn("JSON 提纯", stdout)
        self.assertIn("已写入", stdout)
        self.assertLess(os.path.getsize(target), os.path.getsize(self.path))
        with open(target, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data, compact_json.compact(sample_doc(), "lean"))

    def test_stdin_to_stdout(self):
        from unittest import mock

        text = json.dumps(sample_doc(), ensure_ascii=False)
        with mock.patch("sys.stdin", io.StringIO(text)):
            code, stdout, err = self.run_cli(["-", "--out", "-", "--profile", "mini"])
        self.assertEqual(code, 0, err)
        data = json.loads(stdout)
        self.assertEqual(data, compact_json.compact(sample_doc(), "mini"))
        self.assertIn("标准输入", err)
        self.assertIn("未写文件", err)

    def test_stdin_requires_out_or_dash(self):
        from unittest import mock

        text = json.dumps(sample_doc(), ensure_ascii=False)
        with mock.patch("sys.stdin", io.StringIO(text)):
            code, _stdout, err = self.run_cli(["-"])
        self.assertEqual(code, 2)
        self.assertIn("--out", err)

    def test_mini_gzip_roundtrip(self):
        target = os.path.join(self.tmp, "small.json.gz")
        code, stdout, err = self.run_cli(
            [self.path, "--profile", "mini", "--gzip", "--out", target])
        self.assertEqual(code, 0, err)
        self.assertIn("gzip", stdout)
        with gzip.open(target, "rt", encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data, compact_json.compact(sample_doc(), "mini"))
        self.assertNotIn("wholeReport", data)

    def test_reads_gzip_input(self):
        source = os.path.join(self.tmp, "in.json.gz")
        with gzip.open(source, "wt", encoding="utf-8") as handle:
            json.dump(sample_doc(), handle, ensure_ascii=False)
        target = os.path.join(self.tmp, "out.json")
        code, _stdout, err = self.run_cli([source, "--out", target])
        self.assertEqual(code, 0, err)
        with open(target, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data, compact_json.compact(sample_doc(), "lean"))

    def test_pretty_and_full_roundtrip(self):
        target = os.path.join(self.tmp, "pretty.json")
        code, _stdout, err = self.run_cli(
            [self.path, "--profile", "full", "--pretty", "--out", target])
        self.assertEqual(code, 0, err)
        with open(target, encoding="utf-8") as handle:
            text = handle.read()
        self.assertEqual(json.loads(text), sample_doc())
        self.assertIn("\n  ", text)

    def test_bad_inputs_return_code_2(self):
        code, _stdout, err = self.run_cli([os.path.join(self.tmp, "missing.json")])
        self.assertEqual(code, 2)
        self.assertIn("找不到文件", err)

        broken = os.path.join(self.tmp, "broken.json")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        code, _stdout, err = self.run_cli([broken])
        self.assertEqual(code, 2)
        self.assertIn("不是合法 JSON", err)

    def test_invalid_profile_is_rejected_by_argparse(self):
        err = io.StringIO()
        with self.assertRaises(SystemExit) as caught, \
                redirect_stdout(io.StringIO()), redirect_stderr(err):
            compact_json.main([self.path, "--profile", "ultra"])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("profile", err.getvalue())


if __name__ == "__main__":
    unittest.main()

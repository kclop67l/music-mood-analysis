import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from mood import sections
from mood.version import __version__
from tools import auto_sections, auto_sections_high_precision
from tools.dev.synth import chord_track, silence, write_wav


def run_module(module, argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = module.main(argv)
    return code, out.getvalue(), err.getvalue()


def run(argv):
    return run_module(auto_sections, argv)


def run_high(argv):
    return run_module(auto_sections_high_precision, argv)


def build_three_part(tmp):
    """安静 → 响亮 → 安静，各 10 秒：真边界在 10s 和 20s。"""
    calm = chord_track(duration=10.0, bpm=58.0, peak=0.2, amplitude=0.18, partials=(1.0, 0.2))
    loud = chord_track(duration=10.0, bpm=150.0, peak=0.92, amplitude=0.46, partials=(1.0, 0.6, 0.3))
    path = os.path.join(tmp, "three.wav")
    write_wav(path, calm + loud + calm)
    return path


class AutoSectionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-auto-")
        cls.audio = build_three_part(cls.tmp)
        cls.out = os.path.join(cls.tmp, "draft.txt")
        cls.json_path = os.path.join(cls.tmp, "draft.json")
        cls.code, cls.stdout, cls.stderr = run([
            cls.audio, "--out", cls.out, "--json", cls.json_path,
        ])
        with open(cls.out, encoding="utf-8") as handle:
            cls.text = handle.read()
        with open(cls.json_path, encoding="utf-8") as handle:
            cls.document = json.load(handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_finds_the_two_real_edges(self):
        self.assertEqual(self.code, 0, self.stderr)
        self.assertEqual(len(self.document["sections"]), 3)
        starts = [item["start"] for item in self.document["sections"]]
        self.assertAlmostEqual(starts[0], 0.0, places=2)
        self.assertAlmostEqual(starts[1], 10.0, delta=2.0)
        self.assertAlmostEqual(starts[2], 20.0, delta=2.0)
        self.assertAlmostEqual(self.document["sections"][-1]["end"], 30.0, delta=0.2)

    def test_output_is_struct_compatible(self):
        parsed = sections.parse_sections(self.text)
        self.assertEqual([item["title"] for item in parsed],
                         [item["title"] for item in self.document["sections"]])
        for left, right in zip(parsed, parsed[1:]):
            self.assertAlmostEqual(left["end"], right["start"], places=2)

    def test_sections_carry_bpm_and_key_metadata(self):
        parsed = sections.parse_sections(self.text)
        self.assertEqual(len(parsed), len(self.document["sections"]))
        for item, raw in zip(parsed, self.document["sections"]):
            self.assertIn("bpm", raw)
            self.assertIn("key", raw)
            self.assertAlmostEqual(item["bpm"], raw["bpm"], places=1)
            self.assertEqual(item["key"], raw["key"])
            self.assertTrue(item["key"].endswith(("大调", "小调")), item["key"])
        self.assertIn("bpm=", self.text)
        self.assertIn("key=", self.text)

    def test_draft_carries_no_emotion_claims(self):
        self.assertNotIn("主导", self.text)
        self.assertNotIn("情绪", self.text)
        self.assertIn("草稿", self.text)

    def test_json_has_confidence_and_candidates(self):
        self.assertEqual(self.document["kind"], "sections-draft")
        self.assertEqual(self.document["version"], __version__)
        self.assertEqual(len(self.document["boundaries"]), 2)
        for boundary in self.document["boundaries"]:
            self.assertGreaterEqual(boundary["confidence"], 0.0)
            self.assertLessEqual(boundary["confidence"], 1.0)
        used = [item for item in self.document["candidates"] if item["used"]]
        self.assertEqual(len(used), 2)
        for candidate in self.document["candidates"]:
            self.assertIn("used", candidate)

    def test_summary_points_at_next_command(self):
        self.assertIn("自动分段草稿", self.stdout)
        self.assertIn("--struct", self.stdout)
        self.assertIn("已写入", self.stdout)

    def test_out_dash_prints_text_without_writing(self):
        default = os.path.splitext(self.audio)[0] + ".sections.txt"
        existed = os.path.exists(default)
        code, stdout, err = run([self.audio, "--out", "-"])
        self.assertEqual(code, 0, err)
        self.assertIn("=", stdout)
        self.assertGreaterEqual(len(sections.parse_sections(stdout)), 2)
        self.assertIn("打印到标准输出", err)
        self.assertIn("自动分段草稿", stdout)
        self.assertFalse(os.path.exists(default), "不应写出默认的 .sections.txt")

    def test_is_deterministic(self):
        other = os.path.join(self.tmp, "again.txt")
        code, _out, err = run([self.audio, "--out", other])
        self.assertEqual(code, 0, err)
        with open(other, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), self.text)

    def test_min_seconds_can_coarsen(self):
        strict = os.path.join(self.tmp, "coarse.txt")
        code, _out, err = run([self.audio, "--out", strict, "--min-seconds", "25"])
        self.assertEqual(code, 0, err)
        with open(strict, encoding="utf-8") as handle:
            parsed = sections.parse_sections(handle.read())
        self.assertLess(len(parsed), 3)


class AutoSectionsEdgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mood-auto-edge-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_silent_audio_gives_one_section_with_hint(self):
        path = os.path.join(self.tmp, "quiet.wav")
        write_wav(path, silence(duration=20.0))
        out = os.path.join(self.tmp, "q.txt")
        code, _stdout, err = run([path, "--out", out])
        self.assertEqual(code, 0)
        self.assertIn("静音", err)
        with open(out, encoding="utf-8") as handle:
            parsed = sections.parse_sections(handle.read())
        self.assertEqual(len(parsed), 1)
        # 静音段不写无意义的 bpm / key 元数据
        self.assertNotIn("bpm", parsed[0])
        self.assertNotIn("key", parsed[0])

    def test_too_short_audio_is_rejected(self):
        path = os.path.join(self.tmp, "short.wav")
        write_wav(path, chord_track(duration=2.0, bpm=120.0))
        code, _stdout, err = run([path])
        self.assertEqual(code, 2)
        self.assertIn("太短", err)

    def test_directory_is_rejected(self):
        code, _stdout, err = run([self.tmp])
        self.assertEqual(code, 2)
        self.assertIn("单个音频文件", err)

    def test_invalid_arguments(self):
        path = os.path.join(self.tmp, "a.wav")
        write_wav(path, chord_track(duration=20.0, bpm=120.0))
        for argv, needle in (
            (["--min-seconds", "0.1"], "min-seconds"),
            (["--threshold", "-1"], "threshold"),
            (["--window", "1", "--hop", "2"], "hop"),
        ):
            code, _stdout, err = run([path, "--out", os.path.join(self.tmp, "x.txt")] + argv)
            self.assertEqual(code, 2, argv)
            self.assertIn(needle, err)


class AutoSectionsRoundTripTest(unittest.TestCase):
    """草稿必须能直接喂给 --struct 的主流程。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-auto-round-")
        cls.audio = build_three_part(cls.tmp)
        cls.out = os.path.join(cls.tmp, "draft.txt")
        code, _stdout, err = run([cls.audio, "--out", cls.out])
        assert code == 0, err
        with open(cls.out, encoding="utf-8") as handle:
            cls.text = handle.read()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_draft_feeds_struct_analysis(self):
        parsed = sections.parse_sections(self.text)
        document = sections.analyze_sections(self.audio, parsed)
        self.assertEqual(document["section_count"], 3)
        self.assertEqual(len(document["finalReport"]["sections"]), 3)
        self.assertAlmostEqual(document["finalReport"]["total_duration"], 30.0, delta=0.2)
        # 草稿里写进去的 bpm/key 会被 --struct 当作段内手动覆盖（tempo_source/key_source=manual）
        for index, section in enumerate(parsed):
            audio = document["analysis"][str(index)]["report"]["audio"]
            self.assertEqual(audio["tempo_source"], "manual")
            self.assertEqual(audio["key_source"], "manual")
            self.assertAlmostEqual(audio["tempo_bpm"], section["bpm"], places=1)


class PruneBoundariesTest(unittest.TestCase):
    """置信门槛：弱边界不导出，两侧的段合并到保留边界那一侧。"""

    DURATION = 75.49

    @staticmethod
    def _sections(times, duration):
        cuts = [0.0] + list(times) + [duration]
        return [
            {"index": index + 1, "title": "段 %d" % (index + 1),
             "start": cuts[index], "end": cuts[index + 1]}
            for index in range(len(cuts) - 1)
        ]

    @staticmethod
    def _boundaries(pairs):
        return [
            {"time": time, "confidence": confidence, "novelty": 1.0, "used": True}
            for time, confidence in pairs
        ]

    def _prune(self, pairs, threshold):
        sections = self._sections([time for time, _ in pairs], self.DURATION)
        boundaries = self._boundaries(pairs)
        merged_sections, kept, merged = auto_sections.prune_boundaries(
            sections, boundaries, threshold
        )
        return merged_sections, kept, merged, boundaries

    def test_zero_threshold_keeps_everything(self):
        merged_sections, kept, merged, _boundaries = self._prune(
            [(8.5, 0.07), (25.5, 0.29)], 0.0
        )
        self.assertEqual(len(merged_sections), 3)
        self.assertEqual([item["time"] for item in kept], [8.5, 25.5])
        self.assertEqual(merged, [])

    def test_weak_left_boundary_merges_the_two_segments(self):
        # 段 2 的起界 0.07、段 3 的起界 0.29；门槛 0.15 → 砍 0:08.5，段 1 + 段 2 合并
        merged_sections, kept, merged, _boundaries = self._prune(
            [(8.5, 0.07), (25.5, 0.29)], 0.15
        )
        self.assertEqual([(item["start"], item["end"]) for item in merged_sections],
                         [(0.0, 25.5), (25.5, self.DURATION)])
        self.assertEqual([item["time"] for item in kept], [25.5])
        self.assertEqual(merged[0]["between"], ["段 1", "段 2"])
        self.assertEqual((merged[0]["merged_start"], merged[0]["merged_end"]), (0.0, 25.5))

    def test_weak_right_boundary_merges_into_the_right(self):
        # 反过来：起界 0.40 留着、终界 0.07 被砍 → 段 2 并入段 3
        merged_sections, kept, merged, _boundaries = self._prune(
            [(8.5, 0.40), (25.5, 0.07)], 0.15
        )
        self.assertEqual([item["time"] for item in kept], [8.5])
        self.assertEqual([(item["start"], item["end"]) for item in merged_sections],
                         [(0.0, 8.5), (8.5, self.DURATION)])
        self.assertEqual(merged[0]["between"], ["段 2", "段 3"])
        self.assertEqual((merged[0]["merged_start"], merged[0]["merged_end"]),
                         (8.5, self.DURATION))

    def test_threshold_above_all_collapses_to_one(self):
        merged_sections, kept, merged, _boundaries = self._prune(
            [(8.5, 0.07), (25.5, 0.29)], 0.5
        )
        self.assertEqual(len(merged_sections), 1)
        self.assertEqual(kept, [])
        self.assertEqual(len(merged), 2)
        self.assertEqual((merged_sections[0]["start"], merged_sections[0]["end"]),
                         (0.0, self.DURATION))

    def test_merged_sections_stay_contiguous(self):
        merged_sections, _kept, _merged, _boundaries = self._prune(
            [(8.5, 0.07), (25.5, 0.29), (40.0, 0.9)], 0.15
        )
        for left, right in zip(merged_sections, merged_sections[1:]):
            self.assertAlmostEqual(left["end"], right["start"], places=2)

    def test_boundaries_are_flagged_for_json(self):
        _sections, _kept, _merged, boundaries = self._prune(
            [(8.5, 0.07), (25.5, 0.29)], 0.15
        )
        self.assertEqual([item["kept"] for item in boundaries], [False, True])


class AutoSectionsMetadataToggleTest(unittest.TestCase):
    """--no-bpm / --no-key：只关闭对应字段，不影响另一字段与已有内容。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-auto-meta-")
        cls.audio = build_three_part(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _generate(self, name, *extra):
        out = os.path.join(self.tmp, name + ".txt")
        json_path = os.path.join(self.tmp, name + ".json")
        code, _stdout, err = run([self.audio, "--out", out, "--json", json_path] + list(extra))
        self.assertEqual(code, 0, err)
        with open(out, encoding="utf-8") as handle:
            text = handle.read()
        with open(json_path, encoding="utf-8") as handle:
            document = json.load(handle)
        return text, sections.parse_sections(text), document

    def test_no_bpm_omits_bpm_and_keeps_key(self):
        text, parsed, document = self._generate("no-bpm", "--no-bpm")
        self.assertTrue(all("bpm" not in item for item in parsed))
        self.assertTrue(any("key" in item for item in parsed))
        self.assertNotIn("bpm=", text)
        self.assertFalse(document["params"]["include_bpm"])
        self.assertTrue(document["params"]["include_key"])

    def test_no_key_omits_key_and_keeps_bpm(self):
        text, parsed, document = self._generate("no-key", "--no-key")
        self.assertTrue(all("key" not in item for item in parsed))
        self.assertTrue(any("bpm" in item for item in parsed))
        self.assertNotIn("key=", text)
        self.assertTrue(document["params"]["include_bpm"])
        self.assertFalse(document["params"]["include_key"])

    def test_both_disabled_omit_all_metadata(self):
        text, parsed, document = self._generate("no-meta", "--no-bpm", "--no-key")
        for item in parsed:
            self.assertNotIn("bpm", item)
            self.assertNotIn("key", item)
        self.assertNotIn("bpm=", text)
        self.assertNotIn("key=", text)
        self.assertFalse(document["params"]["include_bpm"])
        self.assertFalse(document["params"]["include_key"])

    def test_draft_no_bpm_keeps_existing_bpm(self):
        draft = "前奏=0:00-0:08\n主歌=0:08-0:15, bpm=120, key=G\n副歌=0:15-0:22\n"
        draft_path = os.path.join(self.tmp, "half-nobpm.txt")
        with open(draft_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(draft)
        out = os.path.join(self.tmp, "filled-nobpm.txt")
        json_path = os.path.join(self.tmp, "filled-nobpm.json")
        code, _stdout, err = run([self.audio, "--draft", draft_path, "--out", out,
                                  "--json", json_path, "--no-bpm"])
        self.assertEqual(code, 0, err)
        with open(out, encoding="utf-8") as handle:
            text = handle.read()
        parsed = sections.parse_sections(text)
        self.assertNotIn("bpm", parsed[0])
        self.assertIn("key", parsed[0])
        self.assertAlmostEqual(parsed[1]["bpm"], 120.0, places=2)
        self.assertEqual(parsed[1]["key"], "G")
        self.assertNotIn("bpm", parsed[2])
        self.assertIn("key", parsed[2])
        with open(json_path, encoding="utf-8") as handle:
            document = json.load(handle)
        self.assertFalse(document["params"]["include_bpm"])
        self.assertTrue(document["params"]["include_key"])
        self.assertEqual([item["added"] for item in document["sections"]],
                         [["key"], [], ["key"]])

    def test_draft_no_key_keeps_existing_key(self):
        draft = "前奏=0:00-0:08\n主歌=0:08-0:15, key=G\n副歌=0:15-0:22\n"
        draft_path = os.path.join(self.tmp, "half-nokey.txt")
        with open(draft_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(draft)
        out = os.path.join(self.tmp, "filled-nokey.txt")
        code, _stdout, err = run([self.audio, "--draft", draft_path, "--out", out, "--no-key"])
        self.assertEqual(code, 0, err)
        with open(out, encoding="utf-8") as handle:
            text = handle.read()
        parsed = sections.parse_sections(text)
        self.assertIn("bpm", parsed[0])
        self.assertNotIn("key", parsed[0])
        self.assertIn("bpm", parsed[1])
        self.assertEqual(parsed[1]["key"], "G")
        self.assertIn("bpm", parsed[2])
        self.assertNotIn("key", parsed[2])


class AutoSectionsDraftRefineTest(unittest.TestCase):
    """半成品草稿加工：保留标签、时间区间与已有元数据，只补缺失的 bpm / key。"""

    DRAFT = (
        "# 半成品草稿：标签与区间已定，bpm / key 只写了一部分\n"
        "前奏=0:00-0:08, bpm=120\n"
        "主歌=0:08-0:15, key=G\n"
        "副歌=0:15-0:22\n"
        "尾声=0:22-0:30, bpm=99.5, key=A\n"
    )

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-auto-refine-")
        cls.audio = build_three_part(cls.tmp)
        cls.draft = os.path.join(cls.tmp, "half.sections.txt")
        with open(cls.draft, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(cls.DRAFT)
        cls.out = os.path.join(cls.tmp, "filled.sections.txt")
        cls.json_path = os.path.join(cls.tmp, "filled.json")
        cls.code, cls.stdout, cls.stderr = run([
            cls.audio, "--draft", cls.draft, "--out", cls.out, "--json", cls.json_path,
        ])
        with open(cls.out, encoding="utf-8") as handle:
            cls.text = handle.read()
        with open(cls.json_path, encoding="utf-8") as handle:
            cls.document = json.load(handle)
        cls.parsed = sections.parse_sections(cls.text)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_titles_ranges_and_existing_metadata_are_preserved(self):
        self.assertEqual(self.code, 0, self.stderr)
        original = sections.parse_sections(self.DRAFT)
        self.assertEqual([item["title"] for item in self.parsed],
                         [item["title"] for item in original])
        for before, after in zip(original, self.parsed):
            self.assertAlmostEqual(before["start"], after["start"], places=3)
            self.assertAlmostEqual(before["end"], after["end"], places=3)
            if "bpm" in before:
                self.assertAlmostEqual(before["bpm"], after["bpm"], places=2)
            if "key" in before:
                self.assertEqual(before["key"], after["key"])
        # 原文的区间写法和已有元数据写法都不被改写
        self.assertIn("前奏=0:00-0:08, bpm=120", self.text)
        self.assertIn("主歌=0:08-0:15, key=G", self.text)
        self.assertIn("尾声=0:22-0:30, bpm=99.5, key=A", self.text)

    def test_missing_metadata_is_filled_per_section(self):
        self.assertAlmostEqual(self.parsed[0]["bpm"], 120.0, places=2)
        self.assertTrue(self.parsed[0]["key"].endswith(("大调", "小调")))
        self.assertEqual(self.parsed[1]["key"], "G")
        self.assertGreater(self.parsed[1]["bpm"], 0.0)
        self.assertGreater(self.parsed[2]["bpm"], 0.0)
        self.assertTrue(self.parsed[2]["key"].endswith(("大调", "小调")))
        self.assertEqual([entry["added"] for entry in self.document["sections"]],
                         [["key"], ["bpm"], ["bpm", "key"], []])

    def test_json_document_records_refine_mode(self):
        self.assertEqual(self.document["kind"], "sections-draft")
        self.assertEqual(self.document["version"], __version__)
        self.assertEqual(self.document["mode"], "refine")
        self.assertEqual(self.document["source"], os.path.abspath(self.audio))
        self.assertEqual(self.document["draft"], os.path.abspath(self.draft))
        self.assertEqual(self.document["boundaries"], [])
        self.assertEqual(self.document["candidates"], [])
        self.assertEqual(self.document["merged"], [])
        self.assertEqual(self.document["skipped"], [])
        self.assertEqual(len(self.document["sections"]), 4)

    def test_refined_draft_feeds_struct_analysis(self):
        document = sections.analyze_sections(self.audio, self.parsed)
        self.assertEqual(document["section_count"], 4)
        audio = document["analysis"]["0"]["report"]["audio"]
        self.assertEqual(audio["tempo_source"], "manual")
        self.assertEqual(audio["key_source"], "manual")
        self.assertAlmostEqual(audio["tempo_bpm"], 120.0, places=1)

    def test_default_out_writes_back_to_draft(self):
        copy = os.path.join(self.tmp, "inplace.sections.txt")
        with open(copy, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(self.DRAFT)
        code, _stdout, err = run([self.audio, "--draft", copy])
        self.assertEqual(code, 0, err)
        with open(copy, encoding="utf-8") as handle:
            parsed = sections.parse_sections(handle.read())
        self.assertEqual([item["title"] for item in parsed],
                         ["前奏", "主歌", "副歌", "尾声"])
        self.assertIn("bpm", parsed[2])
        self.assertIn("key", parsed[2])

    def test_draft_from_stdin_with_dash_out(self):
        with mock.patch("sys.stdin", io.StringIO(self.DRAFT)):
            code, stdout, err = run([self.audio, "--draft", "-", "--out", "-"])
        self.assertEqual(code, 0, err)
        parsed = sections.parse_sections(stdout)
        self.assertEqual([item["title"] for item in parsed],
                         ["前奏", "主歌", "副歌", "尾声"])
        self.assertEqual(parsed[0]["key"].endswith(("大调", "小调")), True)
        self.assertIn("打印到标准输出", err)
        self.assertIn("加工已有草稿", err)

    def test_invalid_draft_is_rejected(self):
        bad = os.path.join(self.tmp, "bad.sections.txt")
        with open(bad, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("前奏=0:00-0:10, tempo=99\n")
        code, _stdout, err = run([self.audio, "--draft", bad, "--out", "-"])
        self.assertEqual(code, 2)
        self.assertIn("tempo", err)

    def test_missing_draft_file_is_rejected(self):
        missing = os.path.join(self.tmp, "nope.sections.txt")
        code, _stdout, err = run([self.audio, "--draft", missing, "--out", "-"])
        self.assertEqual(code, 2)
        self.assertIn("无法读取草稿", err)


class AutoSectionsDraftRefineEdgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mood-auto-refine-edge-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_silent_and_out_of_range_sections_stay_unfilled(self):
        path = os.path.join(self.tmp, "quiet.wav")
        write_wav(path, silence(duration=20.0))
        draft = os.path.join(self.tmp, "half.sections.txt")
        with open(draft, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("静音段=0:00-0:10\n超界段=0:20-0:30\n")
        out = os.path.join(self.tmp, "filled.txt")
        json_path = os.path.join(self.tmp, "filled.json")
        code, stdout, err = run([path, "--draft", draft, "--out", out, "--json", json_path])
        self.assertEqual(code, 0, err)
        self.assertIn("未补全", stdout)
        with open(out, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("静音段=0:00-0:10", text)
        self.assertIn("超界段=0:20-0:30", text)
        parsed = sections.parse_sections(text)
        for item in parsed:
            self.assertNotIn("bpm", item)
            self.assertNotIn("key", item)
        with open(json_path, encoding="utf-8") as handle:
            document = json.load(handle)
        self.assertEqual(len(document["skipped"]), 2)
        self.assertIn("超出音频时长", document["skipped"][1]["reason"])


class AutoSectionsHighPrecisionTest(unittest.TestCase):
    """高精度版：边界精修 / 重复一致性 / 稳定元数据 + 同一套草稿补全。"""

    DRAFT = AutoSectionsDraftRefineTest.DRAFT

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-auto-hp-")
        cls.audio = build_three_part(cls.tmp)
        cls.draft = os.path.join(cls.tmp, "half.sections.txt")
        with open(cls.draft, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(cls.DRAFT)
        cls.gen_out = os.path.join(cls.tmp, "hp.sections.txt")
        cls.gen_json = os.path.join(cls.tmp, "hp.json")
        cls.gen_code, cls.gen_stdout, cls.gen_stderr = run_high([
            cls.audio, "--out", cls.gen_out, "--json", cls.gen_json,
        ])
        with open(cls.gen_out, encoding="utf-8") as handle:
            cls.gen_text = handle.read()
        with open(cls.gen_json, encoding="utf-8") as handle:
            cls.gen_document = json.load(handle)
        cls.out = os.path.join(cls.tmp, "hp-refined.sections.txt")
        cls.json_path = os.path.join(cls.tmp, "hp-refined.json")
        cls.code, cls.stdout, cls.stderr = run_high([
            cls.audio, "--draft", cls.draft, "--out", cls.out, "--json", cls.json_path,
        ])
        with open(cls.out, encoding="utf-8") as handle:
            cls.text = handle.read()
        with open(cls.json_path, encoding="utf-8") as handle:
            cls.document = json.load(handle)
        cls.parsed = sections.parse_sections(cls.text)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_high_precision_generation_is_struct_compatible(self):
        self.assertEqual(self.gen_code, 0, self.gen_stderr)
        parsed = sections.parse_sections(self.gen_text)
        self.assertEqual(len(parsed), 3)
        self.assertIn("lib/tools/auto_sections_high_precision.py", self.gen_text)
        for item in parsed:
            self.assertIn("bpm", item)
            self.assertIn("key", item)
        self.assertEqual(self.gen_document["kind"], "sections-draft")
        self.assertTrue(self.gen_document["params"]["boundary_refine"])
        self.assertTrue(self.gen_document["params"]["repeat_consistency"])
        self.assertTrue(self.gen_document["params"]["key_consistency"])
        self.assertIn("repeat", self.gen_document)

    def test_high_precision_switches_are_accepted(self):
        out = os.path.join(self.tmp, "hp-off.txt")
        path = os.path.join(self.tmp, "hp-off.json")
        code, _stdout, err = run_high([
            self.audio, "--out", out, "--json", path,
            "--no-repeat-consistency", "--no-boundary-refine", "--no-key-consistency",
        ])
        self.assertEqual(code, 0, err)
        with open(path, encoding="utf-8") as handle:
            document = json.load(handle)
        self.assertFalse(document["params"]["boundary_refine"])
        self.assertFalse(document["params"]["repeat_consistency"])
        self.assertFalse(document["params"]["key_consistency"])

    def test_high_precision_refine_preserves_and_fills(self):
        self.assertEqual(self.code, 0, self.stderr)
        original = sections.parse_sections(self.DRAFT)
        self.assertEqual([item["title"] for item in self.parsed],
                         [item["title"] for item in original])
        for before, after in zip(original, self.parsed):
            self.assertAlmostEqual(before["start"], after["start"], places=3)
            self.assertAlmostEqual(before["end"], after["end"], places=3)
            if "bpm" in before:
                self.assertAlmostEqual(before["bpm"], after["bpm"], places=2)
            if "key" in before:
                self.assertEqual(before["key"], after["key"])
        self.assertIn("lib/tools/auto_sections_high_precision.py", self.text)
        self.assertIn("前奏=0:00-0:08, bpm=120", self.text)
        self.assertIn("主歌=0:08-0:15, key=G", self.text)
        self.assertIn("尾声=0:22-0:30, bpm=99.5, key=A", self.text)
        self.assertEqual([entry["added"] for entry in self.document["sections"]],
                         [["key"], ["bpm"], ["bpm", "key"], []])
        self.assertEqual(self.document["mode"], "refine")
        self.assertEqual(self.document["tool"], "auto_sections_high_precision")
        self.assertEqual(self.document["skipped"], [])

    def test_high_precision_metadata_switches(self):
        out = os.path.join(self.tmp, "hp-no-meta.txt")
        path = os.path.join(self.tmp, "hp-no-meta.json")
        code, _stdout, err = run_high([
            self.audio, "--out", out, "--json", path, "--no-bpm", "--no-key",
        ])
        self.assertEqual(code, 0, err)
        with open(out, encoding="utf-8") as handle:
            text = handle.read()
        with open(path, encoding="utf-8") as handle:
            document = json.load(handle)
        parsed = sections.parse_sections(text)
        for item in parsed:
            self.assertNotIn("bpm", item)
            self.assertNotIn("key", item)
        self.assertNotIn("bpm=", text)
        self.assertNotIn("key=", text)
        self.assertFalse(document["params"]["include_bpm"])
        self.assertFalse(document["params"]["include_key"])

    def test_high_precision_refine_matches_standard_core(self):
        other = os.path.join(self.tmp, "std-refined.sections.txt")
        code, _stdout, err = run([self.audio, "--draft", self.draft, "--out", other])
        self.assertEqual(code, 0, err)
        with open(other, encoding="utf-8") as handle:
            standard = sections.parse_sections(handle.read())
        for left, right in zip(self.parsed, standard):
            for field in ("title", "start", "end", "bpm", "key"):
                self.assertEqual(left.get(field), right.get(field), field)
        self.assertEqual(len(self.parsed), len(standard))


class AutoSectionsConfidenceCliTest(unittest.TestCase):
    """--min-confidence 的端到端行为：合并后的草稿仍能被 --struct 吃。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-auto-conf-")
        cls.audio = build_three_part(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_default_uses_general_confidence_floor(self):
        out = os.path.join(self.tmp, "all.txt")
        path = os.path.join(self.tmp, "all.json")
        code, stdout, err = run([self.audio, "--out", out, "--json", path])
        self.assertEqual(code, 0, err)
        with open(out, encoding="utf-8") as handle:
            parsed = sections.parse_sections(handle.read())
        # 两个真边界的置信度（约 0.6）都高于默认门槛 0.15，所以仍是 3 段
        self.assertEqual(len(parsed), 3)
        self.assertIn("置信门槛 0.15", stdout)
        with open(path, encoding="utf-8") as handle:
            document = json.load(handle)
        self.assertEqual(document["params"]["min_confidence"], 0.15)

    def test_zero_min_confidence_exports_everything(self):
        out = os.path.join(self.tmp, "zero.txt")
        code, stdout, err = run([self.audio, "--out", out, "--min-confidence", "0"])
        self.assertEqual(code, 0, err)
        self.assertIn("置信门槛 0.00", stdout)

    def test_high_threshold_merges_and_writes_json(self):
        out = os.path.join(self.tmp, "merged.txt")
        path = os.path.join(self.tmp, "merged.json")
        code, stdout, err = run([
            self.audio, "--out", out, "--json", path, "--min-confidence", "1.0",
        ])
        self.assertEqual(code, 0, err)
        self.assertIn("合并", stdout)
        with open(out, encoding="utf-8") as handle:
            parsed = sections.parse_sections(handle.read())
        self.assertEqual(len(parsed), 1)
        with open(path, encoding="utf-8") as handle:
            document = json.load(handle)
        self.assertEqual(document["params"]["min_confidence"], 1.0)
        self.assertTrue(document["merged"])
        self.assertFalse(any(item["kept"] for item in document["boundaries"]))
        # 合并后的草稿照样能推进主链路
        analysis = sections.analyze_sections(self.audio, parsed)
        self.assertEqual(analysis["section_count"], 1)

    def test_invalid_min_confidence_is_rejected(self):
        code, _stdout, err = run([self.audio, "--min-confidence", "1.5",
                                  "--out", os.path.join(self.tmp, "bad.txt")])
        self.assertEqual(code, 2)
        self.assertIn("min-confidence", err)


if __name__ == "__main__":
    unittest.main()

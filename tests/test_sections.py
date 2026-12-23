import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from mood import sections
from mood.cli import main
from mood.sections import SectionError
from tools.dev.synth import chord_track, write_wav


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


def build_pair(tmp):
    """前 5 秒安静小调，后 5 秒明亮大调——用来验证"段间差异"能被识别。"""
    calm = chord_track(
        duration=5.0, notes=(220.00, 261.63, 329.63), bass=110.00,
        bpm=58.0, amplitude=0.2, decay=2.2, partials=(1.0, 0.3), peak=0.25,
    )
    loud = chord_track(
        duration=5.0, notes=(523.25, 659.25, 783.99), bass=130.81,
        bpm=144.0, amplitude=0.42, decay=5.0, partials=(1.0, 0.55, 0.3, 0.15), peak=0.9,
    )
    path = os.path.join(tmp, "pair.wav")
    write_wav(path, calm + loud)
    return path


class ParseTest(unittest.TestCase):
    def test_timestamp_formats(self):
        cases = {
            "0:00": 0.0,
            "0:12.1": 12.1,
            "1:01.44": 61.44,
            "12.5": 12.5,
            "1:02:03": 3723.0,
        }
        for text, expected in cases.items():
            self.assertAlmostEqual(sections.parse_timestamp(text), expected, places=3, msg=text)

    def test_timestamp_errors(self):
        for bad in ("", "abc", "-1", "1:60", "1:2:3:4", "0:-5"):
            with self.assertRaises(SectionError, msg=bad):
                sections.parse_timestamp(bad)

    def test_range_variants(self):
        self.assertEqual(sections.parse_range("0:00-0:12.1"), (0.0, 12.1))
        self.assertEqual(sections.parse_range("0:12.1 – 0:32.5"), (12.1, 32.5))
        self.assertEqual(sections.parse_range("0-10"), (0.0, 10.0))
        self.assertEqual(sections.parse_range("0~10"), (0.0, 10.0))

    def test_range_errors(self):
        for bad in ("5-2", "0:00", "0-1-2", "-"):
            with self.assertRaises(SectionError, msg=bad):
                sections.parse_range(bad)

    def test_sections_with_comments_and_blank_lines(self):
        text = "\ufeff# 注释\n\nintro=0:00-0:12.1\n主歌=0:12.1-0:32.5\n\n"
        parsed = sections.parse_sections(text)
        self.assertEqual([item["title"] for item in parsed], ["intro", "主歌"])
        self.assertAlmostEqual(parsed[1]["start"], 12.1, places=3)

    def test_missing_equals_reports_line_number(self):
        with self.assertRaises(SectionError) as ctx:
            sections.parse_sections("intro 0:00-0:12.1")
        self.assertIn("第 1 行", str(ctx.exception))

    def test_empty_title(self):
        with self.assertRaises(SectionError):
            sections.parse_sections("=0:00-0:10")

    def test_no_sections(self):
        with self.assertRaises(SectionError):
            sections.parse_sections("\n# 只有注释\n")

    def test_load_from_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.txt")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("intro=0:00-0:05\n")
            parsed = sections.load_sections(path)
        self.assertEqual(len(parsed), 1)

    def test_missing_file(self):
        with self.assertRaises(SectionError):
            sections.load_sections("definitely_missing.txt")

    def test_format_helpers(self):
        self.assertEqual(sections.format_seconds(12.1), "12.1")
        self.assertEqual(sections.format_seconds(61.44), "61.44")
        self.assertEqual(sections.format_seconds(0), "0")
        self.assertEqual(sections.format_range(0, 12.1), "0-12.1")


class SectionBpmTest(unittest.TestCase):
    """段内 bpm 的解析与优先级：段内 > --bpm > 自动检测。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-secbpm-")
        cls.audio = build_pair(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_parse_bpm_param(self):
        parsed = sections.parse_sections("intro=0:00-0:05, bpm=120\n")
        self.assertEqual(parsed[0]["bpm"], 120.0)

    def test_spaces_and_fullwidth_comma(self):
        parsed = sections.parse_sections("intro=0:00-0:05， bpm = 96\n")
        self.assertEqual(parsed[0]["bpm"], 96.0)

    def test_unknown_param_is_rejected(self):
        with self.assertRaises(SectionError) as ctx:
            sections.parse_sections("intro=0:00-0:05, tempo=120\n")
        self.assertIn("第 1 行", str(ctx.exception))
        self.assertIn("bpm", str(ctx.exception))

    def test_invalid_bpm_is_rejected(self):
        with self.assertRaises(SectionError) as ctx:
            sections.parse_sections("intro=0:00-0:05, bpm=5\n")
        self.assertIn("第 1 行", str(ctx.exception))

    def test_section_bpm_beats_cli_bpm(self):
        parsed = sections.parse_sections("慢=0:00-0:05, bpm=100\n快=0:05-0:10\n")
        document = sections.analyze_sections(self.audio, parsed, bpm=160)
        slow = document["analysis"]["0"]["report"]["audio"]
        fast = document["analysis"]["1"]["report"]["audio"]
        self.assertEqual(slow["tempo_bpm"], 100.0)
        self.assertEqual(fast["tempo_bpm"], 160.0)
        self.assertEqual(slow["tempo_source"], "manual")
        self.assertEqual(fast["tempo_source"], "manual")

    def test_auto_when_no_bpm_anywhere(self):
        parsed = sections.parse_sections("a=0:00-0:05\n")
        document = sections.analyze_sections(self.audio, parsed)
        audio = document["analysis"]["0"]["report"]["audio"]
        self.assertEqual(audio["tempo_source"], "detected")


class SectionKeyTest(unittest.TestCase):
    """段内 key 的解析与优先级：段内 > --key > 自动判定。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-seckey-")
        cls.audio = build_pair(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_parse_key_param(self):
        parsed = sections.parse_sections("主歌=0:12.1-0:32.5, key=Gm\n")
        self.assertEqual(parsed[0]["key"], "Gm")

    def test_bpm_and_key_without_comma(self):
        # "bpm=125 key=G" 与 "bpm=125, key=G" 等价（逗号可省略，但不能把 key 的取值切开）
        parsed = sections.parse_sections("副歌=0:32.5-1:01.44, bpm=125 key=G\n")
        self.assertEqual(parsed[0]["bpm"], 125.0)
        self.assertEqual(parsed[0]["key"], "G")

    def test_key_value_with_space_is_kept(self):
        parsed = sections.parse_sections("a=0:00-0:05, key=Db 大调\n")
        self.assertEqual(parsed[0]["key"], "Db 大调")

    def test_invalid_key_is_rejected(self):
        with self.assertRaises(SectionError) as ctx:
            sections.parse_sections("intro=0:00-0:05, key=H\n")
        self.assertIn("第 1 行", str(ctx.exception))
        self.assertIn("key", str(ctx.exception))

    def test_section_key_beats_cli_key(self):
        parsed = sections.parse_sections("a=0:00-0:05, key=Am\nb=0:05-0:10\n")
        document = sections.analyze_sections(self.audio, parsed, key="C")
        first = document["analysis"]["0"]["report"]["audio"]
        second = document["analysis"]["1"]["report"]["audio"]
        self.assertEqual(first["key"], "A 小调")
        self.assertEqual(first["key_source"], "manual")
        self.assertEqual(second["key"], "C 大调")
        self.assertEqual(second["key_source"], "manual")

    def test_cli_key_applies_to_sections_without_key(self):
        parsed = sections.parse_sections("a=0:00-0:05\nb=0:05-0:10\n")
        document = sections.analyze_sections(self.audio, parsed, key="F#m")
        for index in ("0", "1"):
            audio = document["analysis"][index]["report"]["audio"]
            self.assertEqual(audio["key"], "F# 小调")
            self.assertEqual(audio["key_source"], "manual")

    def test_auto_when_no_key_anywhere(self):
        parsed = sections.parse_sections("a=0:00-0:05\n")
        document = sections.analyze_sections(self.audio, parsed)
        self.assertEqual(document["analysis"]["0"]["report"]["audio"]["key_source"], "detected")

    def test_whole_reconcile_notes_section_keys(self):
        parsed = sections.parse_sections("a=0:00-0:05, key=Am\n")
        document = sections.analyze_sections(self.audio, parsed, whole=True)
        notes = document["reconcile"]["notes"]
        self.assertTrue(any("手动 key" in note for note in notes), notes)


class CoverageTest(unittest.TestCase):
    """重叠 / 空隙 / 乱序：检测、按覆盖加权、严格模式。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-coverage-")
        cls.audio = build_pair(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _doc(self, text, **kwargs):
        return sections.analyze_sections(self.audio, sections.parse_sections(text), **kwargs)

    def test_overlap_is_reported_and_weighted(self):
        document = self._doc("主歌=0:00-0:06\n副歌=0:04-0:10\n")
        coverage = document["finalReport"]["coverage"]
        self.assertEqual(len(coverage["overlaps"]), 1)
        self.assertEqual(coverage["overlaps"][0]["between"], ["主歌", "副歌"])
        self.assertAlmostEqual(coverage["overlaps"][0]["duration"], 2.0, places=2)
        # 覆盖 10 秒，而不是两段相加的 12 秒
        self.assertAlmostEqual(coverage["covered_duration"], 10.0, places=2)
        self.assertAlmostEqual(coverage["sum_duration"], 12.0, places=2)
        self.assertAlmostEqual(document["finalReport"]["total_duration"], 10.0, places=2)

    def test_overlap_weights_split_the_shared_region(self):
        document = self._doc("主歌=0:00-0:06\n副歌=0:04-0:10\n")
        sections_out = document["finalReport"]["sections"]
        self.assertAlmostEqual(sections_out[0]["weight_seconds"], 5.0, places=2)
        self.assertAlmostEqual(sections_out[1]["weight_seconds"], 5.0, places=2)
        self.assertAlmostEqual(sum(item["share"] for item in sections_out), 1.0, places=3)

    def test_asymmetric_overlap(self):
        document = self._doc("a=0:00-0:08\nb=0:06-0:10\n")
        weights = [item["weight_seconds"] for item in document["finalReport"]["sections"]]
        self.assertAlmostEqual(weights[0], 7.0, places=2)
        self.assertAlmostEqual(weights[1], 3.0, places=2)

    def test_gap_is_reported(self):
        document = self._doc("a=0:00-0:04\nb=0:06-0:10\n")
        coverage = document["finalReport"]["coverage"]
        self.assertEqual(len(coverage["gaps"]), 1)
        self.assertAlmostEqual(coverage["gaps"][0]["duration"], 2.0, places=2)
        self.assertAlmostEqual(coverage["covered_duration"], 8.0, places=2)
        self.assertAlmostEqual(coverage["coverage_ratio"], 0.8, places=2)

    def test_tiny_overlap_is_tolerated(self):
        document = self._doc("a=0:00-0:05\nb=0:04.995-0:10\n")
        coverage = document["finalReport"]["coverage"]
        self.assertEqual(coverage["overlaps"], [])
        self.assertEqual(coverage["gaps"], [])

    def test_out_of_order_is_detected_and_timeline_sorted(self):
        document = self._doc("后=0:05-0:10\n前=0:00-0:05\n")
        coverage = document["finalReport"]["coverage"]
        self.assertTrue(coverage["out_of_order"])
        titles = [item["title"] for item in document["finalReport"]["sections"]]
        self.assertEqual(titles, ["前", "后"])

    def test_summary_mentions_overlap(self):
        document = self._doc("主歌=0:00-0:06\n副歌=0:04-0:10\n")
        self.assertIn("重叠", document["finalReport"]["summary"])

    def test_strict_mode_rejects_overlap(self):
        with self.assertRaises(SectionError) as ctx:
            self._doc("a=0:00-0:06\nb=0:04-0:10\n", strict=True)
        self.assertIn("重叠", str(ctx.exception))

    def test_strict_mode_rejects_gap(self):
        with self.assertRaises(SectionError) as ctx:
            self._doc("a=0:00-0:04\nb=0:06-0:10\n", strict=True)
        self.assertIn("空隙", str(ctx.exception))

    def test_strict_mode_rejects_out_of_order(self):
        with self.assertRaises(SectionError) as ctx:
            self._doc("后=0:05-0:10\n前=0:00-0:05\n", strict=True)
        self.assertIn("时间顺序", str(ctx.exception))

    def test_strict_mode_accepts_clean_partition(self):
        document = self._doc("a=0:00-0:05\nb=0:05-0:10\n", strict=True)
        self.assertEqual(document["finalReport"]["coverage"]["overlaps"], [])


class ViewerTest(unittest.TestCase):
    """分段输出固定为 JSON；可视化交给 viewer.html。"""

    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def test_viewer_asset_is_self_contained(self):
        path = os.path.join(self.ROOT, "lib", "tools", "viewer.html")
        self.assertTrue(os.path.isfile(path))
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("<style>", text)
        self.assertIn("<script>", text)
        self.assertIn("__MOOD_DATA__", text)         # 支持嵌入渲染
        self.assertIn('id="file"', text)             # 文件选择入口
        self.assertIn("prefers-color-scheme", text)  # 跟随系统主题
        self.assertLess(text.index("</style>"), text.index("<script>"))
        # 单文件：不引外部样式/脚本（SVG 命名空间里的 http:// 不算资源引用）
        self.assertNotIn("<link", text)
        self.assertNotIn('src="http', text)
        self.assertNotIn("cdn.", text.lower())

    def test_out_writes_json_even_with_md_suffix(self):
        tmp = tempfile.mkdtemp(prefix="mood-viewer-")
        try:
            document = sections.analyze_sections(
                build_pair(tmp), sections.parse_sections("a=0:00-0:05\n")
            )
            target = os.path.join(tmp, "out.md")
            sections.write_document(document, target)
            with open(target, encoding="utf-8") as handle:
                data = json.load(handle)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertEqual(data["section_count"], 1)


class AnalyzeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-sections-")
        cls.audio = build_pair(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _document(self, text=None):
        parsed = sections.parse_sections(text or "主歌=0:00-0:05\n副歌=0:05-0:10\n")
        return sections.analyze_sections(self.audio, parsed)

    def test_document_shape(self):
        document = self._document()
        self.assertEqual(sorted(document.keys()),
                         ["analysis", "finalReport", "section_count", "source", "version"])
        self.assertEqual(document["version"], "3.3.4")
        self.assertEqual(document["section_count"], 2)
        self.assertEqual(document["analysis"]["0"]["title"], "主歌")
        self.assertEqual(document["analysis"]["1"]["range"], "5-10")
        for entry in document["analysis"].values():
            self.assertIn("report", entry)
            self.assertIn("valence", entry["report"])
            self.assertIn("descriptors", entry["report"])

    def test_sections_are_different(self):
        document = self._document()
        first = document["analysis"]["0"]["report"]
        second = document["analysis"]["1"]["report"]
        self.assertLess(first["valence"], second["valence"])
        self.assertLess(first["arousal"], second["arousal"])

    def test_final_report_has_aggregate_and_highlights(self):
        final = self._document()["finalReport"]
        for key in ("valence", "arousal", "dominant", "mixture", "tags",
                    "sections", "contrast", "highlights", "summary", "total_duration"):
            self.assertIn(key, final)
        self.assertEqual(len(final["sections"]), 2)
        self.assertFalse(final["contrast"]["consistent"])
        self.assertGreater(final["contrast"]["valence_range"], 0.5)
        self.assertIn("largest_shift", final["highlights"])
        self.assertEqual(final["highlights"]["most_positive"]["title"], "副歌")
        self.assertEqual(final["highlights"]["most_negative"]["title"], "主歌")

    def test_aggregate_is_duration_weighted(self):
        # 6 秒安静 + 2 秒明亮：综合效价应更靠近安静那一段
        document = self._document("长=0:00-0:06\n短=0:06-0:08\n")
        long_report = document["analysis"]["0"]["report"]
        short_report = document["analysis"]["1"]["report"]
        final = document["finalReport"]
        self.assertLess(abs(final["valence"] - long_report["valence"]),
                        abs(final["valence"] - short_report["valence"]))

    def test_section_entries_carry_energy_and_features(self):
        final = self._document()["finalReport"]
        for item in final["sections"]:
            self.assertIn("energy", item)
            self.assertGreater(item["energy"], 0.0)
            self.assertEqual(set(item["features"]),
                             {"明亮度", "颗粒", "起音", "低频", "走向"})
        self.assertTrue(0.0 < final["energy"] < 1.0)
        # 后段更响更密，能量应该更高
        self.assertLess(final["sections"][0]["energy"], final["sections"][1]["energy"])

    def test_section_energy_matches_its_report(self):
        document = self._document()
        for item in document["finalReport"]["sections"]:
            report = document["analysis"][str(item["index"] - 1)]["report"]
            self.assertEqual(item["energy"], report["energy"])

    def test_summary_mentions_titles(self):
        final = self._document()["finalReport"]
        self.assertIn("主歌", final["summary"])
        self.assertIn("副歌", final["summary"])

    def test_consistent_flag_for_uniform_sections(self):
        document = self._document("a=0:00-0:05\nb=0:05-0:10\n")
        # 再把同一段拆成两个一样的区间，差异应该很小
        calm = sections.parse_sections("a=0:00-0:03\nb=0:03-0:05\n")
        uniform = sections.analyze_sections(self.audio, calm)
        self.assertLess(uniform["finalReport"]["contrast"]["valence_range"], 0.4)
        self.assertTrue(document["finalReport"]["contrast"]["valence_range"] > 0.5)

    def test_section_beyond_duration(self):
        parsed = sections.parse_sections("a=0:12-0:20\n")
        with self.assertRaises(SectionError) as ctx:
            sections.analyze_sections(self.audio, parsed)
        self.assertIn("超出音频时长", str(ctx.exception))

    def test_too_short_section(self):
        parsed = sections.parse_sections("a=0:00-0:00.2\n")
        with self.assertRaises(SectionError) as ctx:
            sections.analyze_sections(self.audio, parsed)
        self.assertIn("不足", str(ctx.exception))

    def test_end_beyond_duration_is_clipped(self):
        parsed = sections.parse_sections("a=0:08-0:20\n")
        document = sections.analyze_sections(self.audio, parsed)
        self.assertEqual(document["analysis"]["0"]["range"], "8-10")

    def test_manual_bpm_propagates(self):
        parsed = sections.parse_sections("a=0:00-0:05\n")
        document = sections.analyze_sections(self.audio, parsed, bpm=100)
        audio = document["analysis"]["0"]["report"]["audio"]
        self.assertEqual(audio["tempo_bpm"], 100.0)
        self.assertEqual(audio["tempo_source"], "manual")

    def test_write_document(self):
        document = self._document()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "nested", "out.json")
            sections.write_document(document, path)
            with open(path, encoding="utf-8") as handle:
                loaded = json.load(handle)
        self.assertEqual(loaded["section_count"], 2)


class WholeReconcileTest(unittest.TestCase):
    """--whole：整首单次分析只做参照，不合并进分段结论。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-whole-")
        cls.audio = build_pair(cls.tmp)
        cls.parsed = sections.parse_sections("主歌=0:00-0:05\n副歌=0:05-0:10\n")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_document_gains_whole_and_reconcile(self):
        document = sections.analyze_sections(self.audio, self.parsed, whole=True)
        self.assertIn("wholeReport", document)
        self.assertIn("reconcile", document)
        self.assertEqual(
            sorted(document.keys()),
            ["analysis", "finalReport", "reconcile", "section_count", "source",
             "version", "wholeReport"],
        )

    def test_final_report_is_untouched_by_whole(self):
        plain = sections.analyze_sections(self.audio, self.parsed)
        whole = sections.analyze_sections(self.audio, self.parsed, whole=True)
        self.assertEqual(
            json.dumps(plain["finalReport"], ensure_ascii=False, sort_keys=True),
            json.dumps(whole["finalReport"], ensure_ascii=False, sort_keys=True),
        )

    def test_whole_report_is_a_track_scope_audio_report(self):
        document = sections.analyze_sections(self.audio, self.parsed, whole=True)
        whole = document["wholeReport"]
        self.assertEqual(whole["source_kind"], "audio")
        self.assertEqual(whole["tag_scope"], "track")
        self.assertIn("valence", whole)
        self.assertIn("fingerprint", whole)

    def test_reconcile_shape_and_math(self):
        document = sections.analyze_sections(self.audio, self.parsed, whole=True)
        reconcile = document["reconcile"]
        self.assertEqual(
            sorted(reconcile.keys()),
            ["agreement", "delta", "notes", "only_sections", "only_whole",
             "policy", "sections", "whole"],
        )
        whole = document["wholeReport"]
        final = document["finalReport"]
        self.assertAlmostEqual(
            reconcile["delta"]["valence"], final["valence"] - whole["valence"], places=4
        )
        self.assertAlmostEqual(
            reconcile["delta"]["arousal"], final["arousal"] - whole["arousal"], places=4
        )
        for key in ("dominant", "labels", "coordinates"):
            self.assertIn(key, reconcile["agreement"])
        self.assertIn("不合并", reconcile["policy"])

    def test_labels_are_not_merged(self):
        document = sections.analyze_sections(self.audio, self.parsed, whole=True)
        reconcile = document["reconcile"]
        # 两侧各自保留自己的标签，多出来的单列，不取并集当结论
        self.assertEqual(
            sorted(set(reconcile["whole"]["music_tags"]) - set(reconcile["sections"]["music_tags"])),
            reconcile["only_whole"]["music_tags"],
        )
        self.assertEqual(
            sorted(set(reconcile["sections"]["music_tags"]) - set(reconcile["whole"]["music_tags"])),
            reconcile["only_sections"]["music_tags"],
        )
        self.assertEqual(document["finalReport"]["tags"], document["finalReport"]["tags"])


class WholeCliTest(unittest.TestCase):
    AUDIO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "data", "sample_sections", "段落对比.wav")
    TEXT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "data", "sample_sections", "段落对比.sections.txt")

    def test_whole_writes_reconcile(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            out_path = os.path.join(tmp, "w.json")
            code, out, err = run([self.AUDIO, "--struct", self.TEXT, "--whole",
                                  "--out", out_path])
            self.assertEqual(code, 0, err)
            self.assertIn("对账", out)
            with open(out_path, encoding="utf-8") as handle:
                data = json.load(handle)
        self.assertIn("reconcile", data)
        self.assertIn("wholeReport", data)
        self.assertIn("whole", data["reconcile"])

    def test_whole_requires_struct(self):
        code, _out, err = run([self.AUDIO, "--whole"])
        self.assertEqual(code, 2)
        self.assertIn("--whole", err)


if __name__ == "__main__":
    unittest.main()

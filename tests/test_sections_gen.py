import contextlib
import io
import os
import tempfile
import unittest

from mood import sections
from tools import sections_gen as gen


class ParseTest(unittest.TestCase):
    def test_time_signature(self):
        self.assertEqual(gen.parse_time_signature("4/4"), (4, 4))
        self.assertEqual(gen.parse_time_signature(" 3 / 4 "), (3, 4))
        self.assertEqual(gen.parse_time_signature("6/8"), (6, 8))
        self.assertEqual(gen.parse_time_signature("12/8"), (12, 8))

    def test_bad_time_signatures(self):
        for bad in ("", "4", "4/", "0/4", "4/0", "4/5", "4/-4", "a/b", "4/4/4"):
            with self.assertRaises(gen.SectionGenError, msg=bad):
                gen.parse_time_signature(bad)

    def test_bars(self):
        self.assertEqual(gen.parse_bars("8 8 16"), [8, 8, 16])
        self.assertEqual(gen.parse_bars("8,8,16"), [8, 8, 16])
        self.assertEqual(gen.parse_bars("8，8，16"), [8, 8, 16])
        self.assertEqual(gen.parse_bars("8x2,16"), [8, 8, 16])
        self.assertEqual(gen.parse_bars("8*2 8×2"), [8, 8, 8, 8])

    def test_bad_bars(self):
        for bad in ("", "0", "-2", "8a", "8x", "x2", "8 0"):
            with self.assertRaises(gen.SectionGenError, msg=bad):
                gen.parse_bars(bad)

    def test_bar_seconds(self):
        self.assertAlmostEqual(gen.bar_seconds(120, 4, 4), 2.0)
        self.assertAlmostEqual(gen.bar_seconds(90, 3, 4), 2.0)
        self.assertAlmostEqual(gen.bar_seconds(100, 5, 4), 3.0)
        # 6/8：默认按八分音符计拍；用附点四分音符数拍时传 bpm_note=4
        self.assertAlmostEqual(gen.bar_seconds(120, 6, 8), 3.0)
        self.assertAlmostEqual(gen.bar_seconds(120, 6, 8, bpm_note=4), 1.5)

    def test_bpm_range(self):
        with self.assertRaises(gen.SectionGenError):
            gen.bar_seconds(10, 4, 4)
        with self.assertRaises(gen.SectionGenError):
            gen.bar_seconds(500, 4, 4)

    def test_timestamp_format(self):
        self.assertEqual(gen.format_timestamp(0), "0:00")
        self.assertEqual(gen.format_timestamp(0.769), "0:00.769")
        self.assertEqual(gen.format_timestamp(65.5), "1:05.5")
        self.assertEqual(gen.format_timestamp(60), "1:00")
        self.assertEqual(gen.format_timestamp(3723.0), "1:02:03")
        self.assertEqual(gen.format_timestamp(3723.25), "1:02:03.25")


class PlanTest(unittest.TestCase):
    def test_sections_tile_the_duration(self):
        plan, warnings = gen.plan_sections(16, 120, "4/4", [2, 2, 4])
        self.assertEqual([(item["start"], item["end"]) for item in plan],
                         [(0.0, 4.0), (4.0, 8.0), (8.0, 16.0)])
        self.assertEqual(warnings, [])

    def test_tail_fills_remainder(self):
        plan, _warnings = gen.plan_sections(20, 120, "4/4", [2, 2, 4])
        self.assertEqual(plan[-1]["title"], "尾声")
        self.assertEqual((plan[-1]["start"], plan[-1]["end"]), (16.0, 20.0))
        self.assertIsNone(plan[-1]["bars"])

    def test_tiny_remainder_is_merged(self):
        plan, warnings = gen.plan_sections(16.2, 120, "4/4", [2, 2, 4])
        self.assertEqual((plan[-1]["start"], plan[-1]["end"]), (8.0, 16.2))
        self.assertIn("并入", warnings[0])

    def test_overrun_is_clipped(self):
        plan, warnings = gen.plan_sections(10, 120, "4/4", [2, 2, 4])
        self.assertEqual(plan[-1]["end"], 10.0)
        self.assertIn("截断", warnings[0])

    def test_strict_rejects_overrun(self):
        with self.assertRaises(gen.SectionGenError):
            gen.plan_sections(10, 120, "4/4", [2, 2, 4], strict=True)

    def test_no_tail_leaves_gap_and_warns(self):
        plan, warnings = gen.plan_sections(20, 120, "4/4", [2, 2, 4], allow_tail=False)
        self.assertEqual(plan[-1]["end"], 16.0)
        self.assertIn("空隙", warnings[0])

    def test_too_short_section_is_rejected(self):
        with self.assertRaises(gen.SectionGenError) as ctx:
            gen.plan_sections(10, 400, "1/4", [1])
        self.assertIn("短于", str(ctx.exception))

    def test_names_must_match(self):
        with self.assertRaises(gen.SectionGenError):
            gen.plan_sections(16, 120, "4/4", [2, 2, 4], names=["引子"])
        plan, _warnings = gen.plan_sections(
            16, 120, "4/4", [2, 2, 4], names=["引子", "主歌", "副歌"]
        )
        self.assertEqual([item["title"] for item in plan], ["引子", "主歌", "副歌"])

    def test_duplicate_titles_are_numbered(self):
        plan, _warnings = gen.plan_sections(
            16, 120, "4/4", [2, 2, 4], names=["副歌", "副歌", "副歌"]
        )
        self.assertEqual([item["title"] for item in plan], ["副歌", "副歌 (2)", "副歌 (3)"])

    def test_negative_duration(self):
        with self.assertRaises(gen.SectionGenError):
            gen.plan_sections(-1, 120, "4/4", [2])


class UniformTest(unittest.TestCase):
    """--uniform：把乐段长度当成重复单元，铺满整段时长。"""

    def test_fills_duration_with_partial_last_section(self):
        plan, warnings = gen.plan_sections(96, 128, "4/4", [8], uniform=True)
        self.assertEqual(len(plan), 7)
        self.assertEqual((plan[-1]["start"], plan[-1]["end"]), (90.0, 96.0))
        self.assertIn("重复 7 次", warnings[0])

    def test_exact_division_has_no_warning(self):
        plan, warnings = gen.plan_sections(90, 128, "4/4", [8], uniform=True)
        self.assertEqual(len(plan), 6)
        self.assertEqual(plan[-1]["end"], 90.0)
        self.assertEqual(warnings, [])

    def test_tiny_remainder_is_merged_into_previous(self):
        plan, warnings = gen.plan_sections(90.2, 128, "4/4", [8], uniform=True)
        self.assertEqual(len(plan), 6)
        self.assertEqual(plan[-1]["end"], 90.2)
        self.assertIn("并入上一段", warnings[0])

    def test_names_cycle_and_get_numbered(self):
        plan, _warnings = gen.plan_sections(
            60, 128, "4/4", [8, 8], names=["主歌", "副歌"], uniform=True
        )
        self.assertEqual(
            [item["title"] for item in plan],
            ["主歌", "副歌", "主歌 (2)", "副歌 (2)"],
        )

    def test_uniform_still_contiguous_for_odd_duration(self):
        plan, _warnings = gen.plan_sections(1873.6, 130, "4/4", [8], uniform=True)
        for left, right in zip(plan, plan[1:]):
            self.assertAlmostEqual(left["end"], right["start"], places=3)
        self.assertAlmostEqual(plan[-1]["end"], 1873.6, places=3)

    def test_uniform_with_strict_still_clips(self):
        # 重复铺满必然"超出"时长，strict 只保证不改写乐段长度本身
        plan, _warnings = gen.plan_sections(96, 128, "4/4", [8], uniform=True, strict=True)
        self.assertEqual(plan[-1]["end"], 96.0)


class RoundTripTest(unittest.TestCase):
    """生成的文本必须能被项目自己的解析器原样读回。"""

    def test_generated_text_parses(self):
        plan, _warnings = gen.plan_sections(96, 128, "4/4", [4, 4, 8, 8, 8])
        text = gen.render(plan)
        parsed = sections.parse_sections(text)
        self.assertEqual(len(parsed), 6)
        for left, right in zip(parsed, parsed[1:]):
            self.assertAlmostEqual(left["end"], right["start"], places=3)
        self.assertEqual(parsed[0]["start"], 0.0)
        self.assertAlmostEqual(parsed[-1]["end"], 96.0, places=3)

    def test_embed_bpm(self):
        plan, _warnings = gen.plan_sections(16, 128, "4/4", [2, 2, 4])
        parsed = sections.parse_sections(gen.render(plan, bpm=128))
        self.assertEqual(parsed[0]["bpm"], 128.0)

    def test_embed_key(self):
        plan, _warnings = gen.plan_sections(16, 128, "4/4", [2, 2, 4])
        parsed = sections.parse_sections(gen.render(plan, key="Gm"))
        self.assertEqual(parsed[0]["key"], "Gm")

    def test_embed_bpm_and_key_together(self):
        plan, _warnings = gen.plan_sections(16, 128, "4/4", [2, 2, 4])
        parsed = sections.parse_sections(gen.render(plan, bpm=128, key="Bb"))
        self.assertEqual((parsed[0]["bpm"], parsed[0]["key"]), (128.0, "Bb"))

    def test_many_sections_still_contiguous(self):
        bars = [4] * 40
        plan, _warnings = gen.plan_sections(320, 120, "4/4", bars)
        parsed = sections.parse_sections(gen.render(plan))
        self.assertEqual(len(parsed), 40)
        for left, right in zip(parsed, parsed[1:]):
            self.assertAlmostEqual(left["end"], right["start"], places=3)


class CliTest(unittest.TestCase):
    def test_writes_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "分段.txt")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = gen.main([
                    "--duration", "16", "--bpm", "120", "--time", "4/4",
                    "--bars", "2,2,4", "--names", "引子,主歌,副歌", "--out", target,
                ])
            self.assertEqual(code, 0)
            with open(target, encoding="utf-8") as handle:
                text = handle.read()
        self.assertEqual(len(sections.parse_sections(text)), 3)
        self.assertIn("每小节 2.000 秒", stderr.getvalue())

    def test_prints_to_stdout(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = gen.main(["--duration", "8", "--bpm", "120", "--bars", "4"])
        self.assertEqual(code, 0)
        self.assertIn("乐段 1=0:00-0:08", stdout.getvalue())

    def test_invalid_input_exits_2(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = gen.main(["--duration", "8", "--bpm", "120", "--time", "4/5", "--bars", "4"])
        self.assertEqual(code, 2)
        self.assertIn("拍号", stderr.getvalue())

    def test_uniform_flag_repeats_until_filled(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = gen.main([
                "--duration", "96", "--bpm", "128", "--bars", "8", "--uniform",
            ])
        self.assertEqual(code, 0)
        lines = stdout.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 7)
        self.assertIn("乐段 7=1:30-1:36", lines[-1])
        self.assertIn("重复 7 次", stderr.getvalue())

    def test_strict_exits_2(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = gen.main([
                "--duration", "10", "--bpm", "120", "--bars", "2,2,4", "--strict",
            ])
        self.assertEqual(code, 2)
        self.assertIn("超过时长", stderr.getvalue())

    def test_embed_key_flag_writes_key(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = gen.main(["--duration", "8", "--bpm", "120", "--bars", "4",
                             "--key", "Gm", "--embed-key"])
        self.assertEqual(code, 0)
        parsed = sections.parse_sections(stdout.getvalue())
        self.assertEqual(parsed[0]["key"], "Gm")
        self.assertIn("调性 Gm", stderr.getvalue())

    def test_key_without_embed_is_a_hint_not_an_error(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = gen.main(["--duration", "8", "--bpm", "120", "--bars", "4",
                             "--key", "Gm"])
        self.assertEqual(code, 0)
        self.assertNotIn("key=", stdout.getvalue())
        self.assertIn("--embed-key", stderr.getvalue())

    def test_embed_key_without_key_exits_2(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = gen.main(["--duration", "8", "--bpm", "120", "--bars", "4", "--embed-key"])
        self.assertEqual(code, 2)
        self.assertIn("--key", stderr.getvalue())

    def test_invalid_key_exits_2(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = gen.main(["--duration", "8", "--bpm", "120", "--bars", "4",
                             "--key", "H", "--embed-key"])
        self.assertEqual(code, 2)
        self.assertIn("调性", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()

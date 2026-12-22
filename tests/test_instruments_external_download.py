import os
import tempfile
import unittest

from tools.dev import instrument_external_download as download


class InstrumentExternalDownloadTests(unittest.TestCase):
    def test_plan_ranges_cover_file_once(self):
        ranges = download.plan_ranges(10 * 1024 * 1024, 1024 * 1024, 4)
        self.assertEqual(ranges[0][0], 0)
        self.assertEqual(ranges[-1][1], 10 * 1024 * 1024 - 1)
        for left, right in zip(ranges, ranges[1:]):
            self.assertEqual(left[1] + 1, right[0])

    def test_safe_join_rejects_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = download.safe_join(tmp, os.path.join("sub", "a.flac"))
            self.assertTrue(target.startswith(os.path.abspath(tmp) + os.sep))
            with self.assertRaises(ValueError):
                download.safe_join(tmp, os.path.join("..", "escape.flac"))

    def test_load_tasks_uses_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = os.path.join(tmp, "manifest.csv")
            with open(manifest, "w", encoding="utf-8", newline="") as handle:
                handle.write("source,item_id,audio_expected_path\n")
                handle.write("fsd50k,1,eval/1.wav\n")
            tasks = download.load_tasks(
                manifest, tmp, "https://example.invalid/{audio_expected_path}")
            self.assertEqual(tasks[0][0], "https://example.invalid/eval/1.wav")
            self.assertEqual(tasks[0][1], os.path.join(tmp, "eval", "1.wav"))


if __name__ == "__main__":
    unittest.main()

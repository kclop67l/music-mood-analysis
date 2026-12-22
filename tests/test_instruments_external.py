import os
import tempfile
import unittest

from tools.dev import instrument_external_audit


class InstrumentExternalAuditTests(unittest.TestCase):
    def test_tag_map_uses_all_tag_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "meta.tsv")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("TRACK_ID\tARTIST_ID\tALBUM_ID\tPATH\tDURATION\tTAGS\n")
                handle.write("track_0001\ta\tb\t1.mp3\t60\tinstrument---harp\n")
                handle.write("track_0002\ta\tb\t2.mp3\t60\tinstrument---piano")
                handle.write("\tgenre---pop\tinstrument---electricguitar\n")
            tags = instrument_external_audit.load_tag_map(path)
            self.assertNotIn("track_0001", tags)
            self.assertEqual(tags["track_0002"], {"piano", "guitar"})

    def test_set_metrics(self):
        precision, recall, f1 = instrument_external_audit._set_metrics(
            {"piano", "guitar"}, {"piano", "violin"})
        self.assertAlmostEqual(precision, 0.5)
        self.assertAlmostEqual(recall, 0.5)
        self.assertAlmostEqual(f1, 0.5)


if __name__ == "__main__":
    unittest.main()

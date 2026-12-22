import json
import os
import tempfile
import unittest

from instruments import inference, policy


class InstrumentPolicyTests(unittest.TestCase):
    def test_policy_precedence_and_validation(self):
        classes = ["piano", "voice", "guitar"]
        resolved = policy.resolve_policy(
            classes, whitelist="piano,voice", blacklist="voice")
        self.assertTrue(policy.is_allowed("piano", resolved)[0])
        self.assertFalse(policy.is_allowed("voice", resolved)[0])
        self.assertEqual(policy.is_allowed("voice", resolved)[1], "blacklist")
        self.assertFalse(policy.is_allowed("guitar", resolved)[0])
        self.assertEqual(policy.is_allowed("guitar", resolved)[1], "whitelist")
        with self.assertRaises(ValueError):
            policy.resolve_policy(classes, blacklist="harp")

    def test_policy_file_and_topk_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "policy.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"blacklist": ["voice"]}, handle)
            resolved = policy.resolve_policy(["piano", "voice"], policy_path=path)
            self.assertEqual(resolved["blacklist"], ["voice"])
        items = [
            {"name": "voice", "confidence": 0.9},
            {"name": "piano", "confidence": 0.8},
            {"name": "guitar", "confidence": 0.7},
        ]
        selected, suppressed = inference._filter_policy(
            items, {"whitelist": ["piano", "voice"], "blacklist": ["voice"]}, top_k=1)
        self.assertEqual([item["name"] for item in selected], ["piano"])
        self.assertEqual(suppressed[0]["name"], "voice")
        self.assertEqual(suppressed[0]["reason"], "blacklist")


if __name__ == "__main__":
    unittest.main()

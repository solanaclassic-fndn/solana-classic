"""Run the examples in VOTES.md through the receipt checker offline."""
import json
import re
import runpy
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(ROOT / "classic-check.py"))
EXAMPLES = re.findall(r"^```json\n(.*?)^```", (ROOT / "VOTES.md").read_text(encoding="utf-8"), re.M | re.S)


def verify(example):
    """Add the synthetic fields that the guide leaves out."""
    vote = {"slot": example["slot"], "signature": "1" * 63 + "2", "blockTime": 1700000000}
    tx = {**vote, **example, "kind": "Vote", "status": "Finalized",
          "payer": "1" * 31 + "2", "programs": [CHECK["VOTE"]]}
    return CHECK["verify_receipt"](vote, tx)


class VoteGuide(unittest.TestCase):
    def setUp(self):
        self.valid, self.invalid = map(json.loads, EXAMPLES)

    def test_valid_example(self):
        self.assertEqual(verify(self.valid), (108, 140))
        self.assertEqual(self.valid["slot"], 142)

    def test_valid_example_has_a_full_tower_and_one_gap(self):
        rows = self.valid["tower"]["lockouts"]
        self.assertEqual([row["confirmation_count"] for row in rows], list(range(31, 0, -1)))
        self.assertEqual(set(range(109, 141)) - {row["slot"] for row in rows}, {125})

    def test_vote_ahead_of_its_recording_block(self):
        with self.assertRaisesRegex(ValueError, "Unexpected Tower history"):
            verify(self.invalid)

    def test_recording_slot_is_the_only_fault(self):
        with self.assertRaisesRegex(ValueError, "Unexpected Tower history"):
            verify({**self.invalid, "slot": 140})
        self.assertEqual(verify({**self.invalid, "slot": 141}), (108, 140))


if __name__ == "__main__":
    unittest.main()

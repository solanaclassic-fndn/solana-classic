"""Offline tests. All node IDs and block observations are synthetic."""
import copy
import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "classic-progress.py"
CHECK = runpy.run_path(str(CLI))
progress, Invalid = CHECK["progress"], CHECK["Invalid"]
parse = CHECK["COMPARE"]["parse"]
HASHES = {row["slot"]: row["blockhash"]
          for name in ("left", "right")
          for row in json.loads((ROOT / "examples" / f"{name}.json").read_bytes())["blocks"]
          if "blockhash" in row}
OTHER = json.loads((ROOT / "examples" / "fork.json").read_bytes())["blocks"][0]["blockhash"]


def example(side, number):
    return json.loads((ROOT / "examples" / f"progress-{side}-{number}.json").read_bytes())


def invoke(*args):
    result = subprocess.run(
        [sys.executable, "-IBS", str(CLI), *map(str, args)],
        capture_output=True, text=True, timeout=10, cwd=ROOT,
    )
    if result.stderr:
        raise AssertionError(result.stderr)
    return result.returncode, json.loads(result.stdout)


def files(*names):
    return [f"examples/progress-{name}.json" for name in names]


class Progress(unittest.TestCase):
    def setUp(self):
        self.rounds = [[example("left", n), example("right", n)] for n in (1, 2, 3)]

    def result(self):
        return progress([tuple(parse(json.dumps(o).encode()) for o in pair)
                         for pair in self.rounds])

    def test_a_node_that_catches_up(self):
        code, data = invoke(*files("left-1", "right-1", "left-2", "right-2", "left-3", "right-3"))
        self.assertEqual(code, 0)
        self.assertEqual(data, {
            "status": "advancing", "rounds": 3,
            "leftFinalizedSlots": [103, 104, 105], "rightFinalizedSlots": [100, 102, 105],
            "headGaps": [3, 2, 0], "freshMatches": [102, 105],
            "regressed": [], "stalled": [], "hashMismatches": [], "skipConflicts": [],
            "historyChanges": {"left": [], "right": []},
        })

    def test_a_node_stuck_on_its_snapshot_is_not_progress(self):
        # Starts, answers and agrees every time, but never passes slot 100.
        code, data = invoke(*files("left-1", "right-1", "left-2", "right-1", "left-3", "right-1"))
        self.assertEqual((code, data["status"]), (3, "stalled"))
        self.assertEqual(data["stalled"], ["right"])
        self.assertEqual(data["headGaps"], [3, 4, 5])

    def test_a_pause_in_any_round_counts(self):
        self.rounds[2][0]["finalizedSlot"] = 104
        self.rounds[2][0]["blocks"].pop()
        code, data = self.result()
        self.assertEqual((code, data["status"], data["stalled"]), (3, "stalled", ["left"]))

    def test_moving_heads_without_a_new_common_block(self):
        # Slot 100 matches in every round. It says nothing about later replay.
        for left, right in self.rounds:
            for side in (left, right):
                side["blocks"] = [{"slot": 100, "blockhash": HASHES[100]}]
        code, data = self.result()
        self.assertEqual((code, data["status"]), (3, "no_fresh_match"))
        self.assertEqual(data["freshMatches"], [None, None])

    def test_a_shared_skip_is_not_a_fresh_match(self):
        for side in self.rounds[1]:
            side["blocks"] = [{"slot": 102, "skipped": True}]
        code, data = self.result()
        self.assertEqual((code, data["status"]), (3, "no_fresh_match"))
        self.assertEqual(data["freshMatches"], [None, 105])

    def test_an_early_fork_is_not_hidden_by_later_progress(self):
        self.rounds[0][1]["blocks"][0]["blockhash"] = OTHER
        code, data = self.result()
        self.assertEqual((code, data["status"]), (1, "fork"))
        self.assertEqual(data["hashMismatches"], [100])
        self.assertEqual(data["freshMatches"], [102, 105])

    def test_a_fork_across_different_rounds(self):
        # The left node reports slot 101 first, the right node one round later.
        self.rounds[0][0]["blocks"].append({"slot": 101, "blockhash": HASHES[103]})
        self.rounds[1][1]["blocks"].insert(0, {"slot": 101, "blockhash": OTHER})
        code, data = self.result()
        self.assertEqual((code, data["status"], data["hashMismatches"]), (1, "fork", [101]))

    def test_a_skip_conflict_across_different_rounds(self):
        self.rounds[0][0]["blocks"].append({"slot": 101, "skipped": True})
        self.rounds[1][1]["blocks"].insert(0, {"slot": 101, "blockhash": OTHER})
        code, data = self.result()
        self.assertEqual((code, data["status"], data["skipConflicts"]), (1, "slot_conflict", [101]))

    def test_one_node_changing_a_finalized_slot(self):
        self.rounds[0][0]["blocks"].append({"slot": 101, "blockhash": HASHES[103]})
        self.rounds[1][0]["blocks"].insert(0, {"slot": 101, "blockhash": OTHER})
        code, data = self.result()
        self.assertEqual((code, data["status"]), (1, "history_changed"))
        self.assertEqual(data["historyChanges"], {"left": [101], "right": []})

    def test_a_finalized_head_that_goes_back(self):
        self.rounds[2][1] = copy.deepcopy(self.rounds[0][1])
        code, data = self.result()
        self.assertEqual((code, data["status"], data["regressed"]), (3, "regressed", ["right"]))

    def test_identity_must_stay_the_same(self):
        self.rounds[1][1]["identity"] = OTHER
        with self.assertRaisesRegex(Invalid, "right node identity changed"):
            self.result()
        for pair in self.rounds:
            pair[1]["identity"] = pair[0]["identity"]
        with self.assertRaisesRegex(Invalid, "distinct"):
            self.result()

    def test_round_limits(self):
        one = files("left-1", "right-1")
        for args in (one, one * 2, one * 65, one + files("left-2")):
            with self.subTest(files=len(args)):
                code, data = invoke(*args)
                self.assertEqual((code, data["status"], data["input"]), (2, "invalid", "series"))

    def test_a_bad_file_names_its_round_without_its_path_or_content(self):
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "private-name.json"
            bad.write_text('{"secret":"value"}')
            args = files("left-1", "right-1", "left-2") + [bad] + files("left-3", "right-3")
            code, data = invoke(*args)
        self.assertEqual((code, data["input"], data["round"]), (2, "right", 2))
        self.assertNotIn("private-name", json.dumps(data))
        self.assertNotIn("secret", json.dumps(data))


if __name__ == "__main__":
    unittest.main()

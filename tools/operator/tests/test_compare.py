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
CLI = ROOT / "classic-compare.py"
CHECK = runpy.run_path(str(CLI))
parse, compare, Invalid = CHECK["parse"], CHECK["compare"], CHECK["Invalid"]


def sample(side):
    return json.loads((ROOT / "examples" / f"{side}.json").read_bytes())


def observation(obj):
    return parse(json.dumps(obj).encode())


def invoke(*args):
    result = subprocess.run(
        [sys.executable, "-IBS", str(CLI), *args],
        capture_output=True, text=True, timeout=10, cwd=ROOT,
    )
    if result.stderr:
        raise AssertionError(result.stderr)
    return result.returncode, json.loads(result.stdout)


class Comparison(unittest.TestCase):
    def setUp(self):
        self.left, self.right = sample("left"), sample("right")

    def result(self):
        return compare(observation(self.left), observation(self.right))

    def test_matching_samples_with_skips_and_different_heads(self):
        code, data = invoke("examples/left.json", "examples/right.json")
        self.assertEqual(code, 0)
        self.assertEqual(data, {
            "status": "match", "sharedSlots": 3, "matchingBlocks": 2,
            "leftOnlySlots": 1, "rightOnlySlots": 1,
            "matchingSkipped": 1, "highestMatch": 102,
            "headGap": 2, "leftFinalizedSlot": 105, "rightFinalizedSlot": 103,
            "hashMismatches": [], "skipConflicts": [],
        })

    def test_left_only_slot(self):
        self.right["blocks"].pop()
        _, result = self.result()
        self.assertEqual((result["leftOnlySlots"], result["rightOnlySlots"]), (1, 0))

    def test_right_only_slot(self):
        self.left["blocks"].pop()
        _, result = self.result()
        self.assertEqual((result["leftOnlySlots"], result["rightOnlySlots"]), (0, 1))

    def test_identical_coverage(self):
        self.left["blocks"].pop()
        self.right["blocks"].pop()
        _, result = self.result()
        self.assertEqual((result["leftOnlySlots"], result["rightOnlySlots"]), (0, 0))

    def test_unshared_skip_is_not_a_match_or_conflict(self):
        for side, expected in (("left", (1, 0)), ("right", (0, 1))):
            with self.subTest(side=side):
                left, right = sample("left"), sample("right")
                left["blocks"].pop()
                right["blocks"].pop()
                missing = right if side == "left" else left
                del missing["blocks"][1]  # Only the other node reports a skip at 101.
                code, result = compare(observation(left), observation(right))
                self.assertEqual((result["leftOnlySlots"], result["rightOnlySlots"]), expected)
                self.assertEqual((code, result["status"]), (0, "match"))
                self.assertEqual(result["matchingSkipped"], 0)
                self.assertEqual(result["skipConflicts"], [])

    def test_fork_not_hidden_by_later_match(self):
        code, data = invoke("examples/left.json", "examples/fork.json")
        self.assertEqual((code, data["status"]), (1, "fork"))
        self.assertEqual(data["hashMismatches"], [100])
        self.assertEqual(data["highestMatch"], 102)

    def test_conflicting_skip(self):
        self.right["blocks"][0] = {"slot": 100, "skipped": True}
        code, result = self.result()
        self.assertEqual((code, result["status"]), (1, "slot_conflict"))
        self.assertEqual(result["skipConflicts"], [100])

    def test_preserve_all_conflicts(self):
        self.right = sample("fork")
        self.right["blocks"][2] = {"slot": 102, "skipped": True}
        code, result = self.result()
        self.assertEqual((code, result["status"]), (1, "fork"))
        self.assertEqual(result["skipConflicts"], [102])
        self.assertEqual(result["hashMismatches"], [100])

    def test_skips_are_not_block_evidence(self):
        self.right["blocks"] = self.right["blocks"][1:2]
        code, result = self.result()
        self.assertEqual((code, result["status"]), (3, "skipped_only"))
        self.assertIsNone(result["highestMatch"])

    def test_omitted_slot_is_not_a_skip(self):
        self.right["blocks"] = self.right["blocks"][-1:]
        code, result = self.result()
        self.assertEqual((code, result["status"]), (3, "no_overlap"))
        self.assertEqual(result["sharedSlots"], 0)
        self.assertEqual((result["leftOnlySlots"], result["rightOnlySlots"]), (4, 1))

    def test_distinct_nodes(self):
        code, result = invoke("examples/left.json", "examples/left.json")
        self.assertEqual((code, result["status"], result["input"]), (2, "invalid", "pair"))

    def test_endpoints_of_slot_range(self):
        for n in (0, 2**64 - 1):
            for side in (self.left, self.right):
                side.update(finalizedSlot=n, blocks=[{"slot": n, "blockhash": "1" * 31 + "2"}])
            self.assertEqual(self.result()[1]["highestMatch"], n)


class Validation(unittest.TestCase):
    def test_base58_exact_length(self):
        check = CHECK["is_base58_32"]
        for value in ("1" * 32, "1" * 31 + "2", sample("right")["identity"]):
            self.assertTrue(check(value))
        for value in ("1" * 31, "1" * 33, "z" * 44, "2" * 32, "0" * 44, "I" * 43,
                      "O" * 43, "l" * 43, "é" * 43, None, 32, [], False):
            with self.subTest(value=value):
                self.assertFalse(check(value))

    def test_pinned_genesis(self):
        pins = json.loads((ROOT / "v1/network.json").read_bytes())
        self.assertEqual(pins["genesis"], CHECK["GENESIS"])
        self.assertRaises(Invalid, observation, {**sample("left"), "genesisHash": "1" * 32})

    def test_invalid_slots_and_heads(self):
        for n in (-1, 2**64, 0.0, True, False, "100", None, [], {}):
            sample_data = sample("left")
            self.assertRaises(Invalid, observation, {**sample_data, "finalizedSlot": n})
            sample_data["blocks"][0]["slot"] = n
            self.assertRaises(Invalid, observation, sample_data)

    def test_duplicate_slots_decreasing_order_or_above_head(self):
        obj = sample("left")
        rows = obj["blocks"]
        for blocks in ([rows[0], rows[0]], rows[::-1], [{"slot": 106, "skipped": True}]):
            self.assertRaises(Invalid, observation, {**obj, "blocks": blocks})

    def test_no_extra_fields_or_implicit_skips(self):
        obj = sample("left")
        self.assertRaises(Invalid, observation, {**obj, "other": "discard"})
        self.assertRaises(Invalid, observation, {**obj, "identity": "1" * 33})
        for key in obj:
            missing = copy.copy(obj)
            del missing[key]
            self.assertRaises(Invalid, observation, missing)
        for row in (None, [], {}, {"slot": 3}, {"slot": 3, "blockhash": None},
                    {"slot": 3, "skipped": 1}, {"slot": 3, "skipped": False},
                    {"slot": 3, "blockhash": "1" * 33}, {**obj["blocks"][0], "skipped": True},
                    {**obj["blocks"][0], "extra": 1}):
            self.assertRaises(Invalid, observation, {**obj, "blocks": [row]})

    def test_malformed_and_duplicate_json(self):
        good = json.dumps(sample("right")).encode()
        for raw in (b"", b"\xff", b"null", b"[]", b"{}{}", b"[" * 1200 + b"]" * 1200,
                    good.replace(b'"slot": 100', b'"slot": 100, "slot": 100'),
                    good.replace(b'"finalizedSlot": 103', b'"finalizedSlot": 0, "finalizedSlot": 103')):
            self.assertRaises(Invalid, parse, raw)

    def test_strict_input_limits(self):
        obj = sample("left")
        good = json.dumps(obj).encode()
        n = CHECK["MAX_BYTES"]
        self.assertEqual(parse(good.ljust(n)).head, 105)
        self.assertRaises(Invalid, parse, good.ljust(n + 1))
        n = CHECK["MAX_ROWS"]
        rows = [{"slot": i, "skipped": True} for i in range(n + 1)]
        obj.update(finalizedSlot=n)
        self.assertEqual(len(observation({**obj, "blocks": rows[:n]}).blocks), n)
        for bad in (rows, [], None, {}):
            self.assertRaises(Invalid, observation, {**obj, "blocks": bad})

    def test_invalid_input_does_not_print_file_content_or_path(self):
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "private-path.json"
            bad.write_text('{"unknown":"untrusted-content"}', encoding="utf-8")
            code, result = invoke("examples/left.json", bad)
            self.assertEqual((code, result["input"]), (2, "right"))
            self.assertNotIn("private-path", str(result))
            self.assertNotIn("untrusted-content", str(result))

    def test_unreadable_or_special_file(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            link = directory / "alias"
            self.assertRaises(Invalid, CHECK["load"], directory)
            self.assertRaises(Invalid, CHECK["load"], link)
            try:
                link.symlink_to(ROOT / "examples/left.json")
            except (OSError, NotImplementedError):
                self.skipTest("Cannot create a symbolic link on this platform.")
            self.assertRaises(Invalid, CHECK["load"], link)


if __name__ == "__main__":
    unittest.main()

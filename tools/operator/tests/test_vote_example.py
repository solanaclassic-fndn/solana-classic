"""Derive the receipt in VOTE.md from Tower rules and run it through the checker. Offline and synthetic."""
import json
import re
import runpy
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(ROOT / "classic-check.py"))
STACK = 31


def load(name):
    """The payer is added here so the examples carry no 32-byte identifier."""
    return {**json.loads((ROOT / "examples" / name).read_text(encoding="utf-8")), "payer": "1" * 31 + "2"}


def tower(slots, root=0):
    """Replay votes the way the vote program stacks them, and return the resulting root and lockouts."""
    stack = []
    for new in slots:
        while stack and stack[-1][0] + 2 ** stack[-1][1] < new:
            stack.pop()
        if len(stack) == STACK:
            root = stack.pop(0)[0]
        stack.append([new, 1])
        for depth, row in enumerate(stack):
            if len(stack) > depth + row[1]:
                row[1] += 1
    return root, [{"slot": s, "confirmation_count": n} for s, n in stack]


def verify(tx):
    feed = {key: tx[key] for key in ("slot", "signature", "blockTime")}
    return CHECK["verify_receipt"](feed, tx)


class VoteExample(unittest.TestCase):
    def test_example_follows_from_32_votes(self):
        votes = [n for n in range(1000, 1033) if n != 1010]
        root, lockouts = tower(votes)
        self.assertEqual(len(votes), 32)
        self.assertEqual(load("vote.json")["tower"], {"root": root, "lockouts": lockouts})

    def test_checker_reads_the_three_slots(self):
        tx = load("vote.json")
        self.assertEqual((*verify(tx), tx["slot"]), (1000, 1032, 1034))

    def test_root_waits_for_the_32nd_vote(self):
        self.assertEqual(tower(range(1000, 1031), root=900)[0], 900)
        self.assertEqual(tower(range(1000, 1032), root=900)[0], 1000)

    def test_vote_ahead_of_its_block_fails_for_that_reason_alone(self):
        good, bad = load("vote.json"), load("vote-ahead.json")
        self.assertEqual({**bad, "slot": good["slot"]}, good)
        for recorded in (bad["slot"], 1032):
            with self.subTest(recorded=recorded), self.assertRaisesRegex(ValueError, "Unexpected Tower history"):
                verify({**good, "slot": recorded})
        self.assertEqual(verify({**good, "slot": 1033}), (1000, 1032))

    def test_guide_quotes_the_example(self):
        text = (ROOT / "VOTE.md").read_text(encoding="utf-8")
        for name in ("vote.json", "vote-ahead.json"):
            tx = load(name)
            line = f"root {tx['tower']['root']} | voted {tx['tower']['lockouts'][-1]['slot']} | recorded {tx['slot']}"
            self.assertEqual(len(re.findall(re.escape(line), text)), 1)


if __name__ == "__main__":
    unittest.main()

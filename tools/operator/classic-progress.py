#!/usr/bin/env python3
"""Check offline whether two Solana Classic nodes keep agreeing as finality advances."""

import argparse
import json
import runpy
import sys
from pathlib import Path


# One parser and one definition of a match for both tools.
COMPARE = runpy.run_path(str(Path(__file__).resolve().with_name("classic-compare.py")))
Invalid, Observation = COMPARE["Invalid"], COMPARE["Observation"]
load, compare = COMPARE["load"], COMPARE["compare"]

SIDES = ("left", "right")
MIN_ROUNDS = 3
MAX_ROUNDS = 64


def merge(observations):
    """Join one node's readings. A finalized slot must never change its answer."""
    blocks = {}
    changed = set()
    for seen in observations:
        for slot, value in seen.blocks.items():
            if blocks.setdefault(slot, value) != value:
                changed.add(slot)
    first = observations[0]
    return Observation(first.identity, max(o.head for o in observations), blocks), sorted(changed)


def fresh_match(before, now):
    """Highest agreeing block that at least one node could not have finalized last time."""
    left, right = now
    floor = min(o.head for o in before)
    return max((slot for slot in left.blocks.keys() & right.blocks.keys()
                if slot > floor and left.blocks[slot] is not None
                and left.blocks[slot] == right.blocks[slot]), default=None)


def progress(rounds):
    if not MIN_ROUNDS <= len(rounds) <= MAX_ROUNDS:
        raise Invalid(f"Expected between {MIN_ROUNDS} and {MAX_ROUNDS} rounds.")
    series = dict(zip(SIDES, zip(*rounds)))
    for side in SIDES:
        if len({o.identity for o in series[side]}) != 1:
            raise Invalid(f"The {side} node identity changed between rounds.")
    left, left_changed = merge(series["left"])
    right, right_changed = merge(series["right"])
    # Every reading is compared with every other one, not only those from the same round.
    _, pair = compare(left, right)

    heads = {side: [o.head for o in series[side]] for side in SIDES}
    steps = {side: list(zip(heads[side], heads[side][1:])) for side in SIDES}
    regressed = [side for side in SIDES if any(b < a for a, b in steps[side])]
    stalled = [side for side in SIDES if any(a == b for a, b in steps[side])]
    fresh = [fresh_match(before, now) for before, now in zip(rounds, rounds[1:])]

    # A disagreement comes first. Later progress must never hide it.
    if pair["hashMismatches"]:
        code, status = 1, "fork"
    elif pair["skipConflicts"]:
        code, status = 1, "slot_conflict"
    elif left_changed or right_changed:
        code, status = 1, "history_changed"
    elif regressed:
        code, status = 3, "regressed"
    elif stalled:
        code, status = 3, "stalled"
    elif None in fresh:
        code, status = 3, "no_fresh_match"
    else:
        code, status = 0, "advancing"

    return code, {
        "status": status,
        "rounds": len(rounds),
        "leftFinalizedSlots": heads["left"],
        "rightFinalizedSlots": heads["right"],
        "headGaps": [abs(a - b) for a, b in zip(heads["left"], heads["right"])],
        "freshMatches": fresh,
        "regressed": regressed,
        "stalled": stalled,
        "hashMismatches": pair["hashMismatches"],
        "skipConflicts": pair["skipConflicts"],
        "historyChanges": {"left": left_changed, "right": right_changed},
    }


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("files", type=Path, nargs="+", metavar="LEFT RIGHT",
                     help="observation files in pairs, oldest round first")
    files = cli.parse_args(argv).files
    where = {"input": "series"}
    try:
        if len(files) % 2:
            raise Invalid("Expected a left and a right file for every round.")
        if not MIN_ROUNDS <= len(files) // 2 <= MAX_ROUNDS:
            raise Invalid(f"Expected between {MIN_ROUNDS} and {MAX_ROUNDS} rounds.")
        rounds = []
        for number, pair in enumerate(zip(files[::2], files[1::2]), 1):
            row = []
            for side, path in zip(SIDES, pair):
                where = {"input": side, "round": number}
                row.append(load(path))
            rounds.append(tuple(row))
        where = {"input": "series"}
        code, result = progress(rounds)
    except Invalid as exc:
        code, result = 2, {"status": "invalid", **where, "error": str(exc)}
    print(json.dumps(result, separators=(",", ":")))
    return code


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Compare two local Solana Classic finalized-block observations offline."""

import argparse
import json
import os
import stat
import sys
from dataclasses import dataclass
from pathlib import Path


GENESIS = "DnysGa3U88dFuyTKMS9JzoP1sWRpJATw5GvcBYunrGPd"
ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
MAX_BYTES = 1_048_576
MAX_ROWS = 4096
MAX_SLOT = (1 << 64) - 1


class Invalid(ValueError):
    """Messages are safe to print without printing the supplied data."""


@dataclass(frozen=True)
class Observation:
    identity: str
    head: int
    blocks: dict[int, str | None]  # None is reserved for an explicit skip.


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise Invalid("Duplicate JSON field.")
        obj[key] = value
    return obj


def is_base58_32(value):
    """Account for the zero bytes represented by leading '1' characters."""
    if not isinstance(value, str) or not 32 <= len(value) <= 44:
        return False
    number = 0
    for char in value:
        digit = ALPHABET.find(char)
        if digit < 0:
            return False
        number = number * 58 + digit
    zeros = len(value) - len(value.lstrip("1"))
    return zeros + (number.bit_length() + 7) // 8 == 32


def is_slot(n):
    return type(n) is int and 0 <= n <= MAX_SLOT


def parse(raw: bytes) -> Observation:
    if len(raw) > MAX_BYTES:
        raise Invalid("Input exceeds 1 MiB.")
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    except Invalid:
        raise
    except (ValueError, RecursionError):
        raise Invalid("Expected a UTF-8 JSON object.") from None
    fields = {"identity", "genesisHash", "finalizedSlot", "blocks"}
    if not isinstance(obj, dict) or set(obj) != fields:
        raise Invalid("Expected only identity, genesisHash, finalizedSlot and blocks.")
    if obj["genesisHash"] != GENESIS:
        raise Invalid("Expected the Solana Classic mainnet genesis hash.")
    if not is_base58_32(obj["identity"]):
        raise Invalid("Expected a 32-byte Base58 identity.")
    head = obj["finalizedSlot"]
    if not is_slot(head):
        raise Invalid("Expected an unsigned 64-bit finalizedSlot.")
    rows = obj["blocks"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise Invalid(f"Expected between 1 and {MAX_ROWS} blocks.")
    blocks = {}
    previous = -1
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or not is_slot(row.get("slot")):
            raise Invalid(f"blocks[{index}] needs an unsigned 64-bit slot.")
        slot = row["slot"]
        if not previous < slot <= head:
            raise Invalid(f"blocks[{index}] must advance without exceeding finalizedSlot.")
        if set(row) == {"slot", "blockhash"} and is_base58_32(row["blockhash"]):
            blocks[slot] = row["blockhash"]
        elif set(row) == {"slot", "skipped"} and row["skipped"] is True:
            blocks[slot] = None
        else:
            raise Invalid(f"blocks[{index}] needs a 32-byte Base58 blockhash or skipped=true.")
        previous = slot
    return Observation(obj["identity"], head, blocks)


def load(path: Path) -> Observation:
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise Invalid("Use a regular file, without a symlink.")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise Invalid("Use a regular file.")
            return parse(stream.read(MAX_BYTES + 1))
    except OSError:
        raise Invalid("Cannot read the observation file.") from None


def compare(left: Observation, right: Observation) -> tuple[int, dict]:
    if left.identity == right.identity:
        raise Invalid("Two distinct node identities are required.")

    shared = sorted(left.blocks.keys() & right.blocks.keys())
    matches = []
    forks = []
    conflicts = []
    skipped = 0
    for slot in shared:
        a, b = left.blocks[slot], right.blocks[slot]
        if a is None and b is None:
            skipped += 1
        elif a is None or b is None:
            conflicts.append(slot)
        elif a != b:
            forks.append(slot)
        else:
            matches.append(slot)

    # A later match must never hide a disagreement earlier in the sample.
    if forks:
        code, status = 1, "fork"
    elif conflicts:
        code, status = 1, "slot_conflict"
    elif matches:
        code, status = 0, "match"
    elif shared:
        code, status = 3, "skipped_only"
    else:
        code, status = 3, "no_overlap"

    return code, {
        "status": status,
        "leftFinalizedSlot": left.head,
        "rightFinalizedSlot": right.head,
        "headGap": abs(left.head - right.head),
        "sharedSlots": len(shared),
        "leftOnlySlots": len(left.blocks) - len(shared),
        "rightOnlySlots": len(right.blocks) - len(shared),
        "matchingBlocks": len(matches),
        "highestMatch": matches[-1] if matches else None,
        "matchingSkipped": skipped,
        "hashMismatches": forks,
        "skipConflicts": conflicts,
    }


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("left", type=Path)
    cli.add_argument("right", type=Path)
    args = cli.parse_args(argv)
    side = "left"
    try:
        left = load(args.left)
        side = "right"
        right = load(args.right)
        side = "pair"
        code, result = compare(left, right)
    except Invalid as exc:
        code, result = 2, {"status": "invalid", "input": side, "error": str(exc)}
    print(json.dumps(result, separators=(",", ":")))
    return code


if __name__ == "__main__":
    sys.exit(main())

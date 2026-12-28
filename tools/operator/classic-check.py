#!/usr/bin/env python3
"""Solana Classic operator checks. No keys, ledger writes, transactions or daemon startup."""
import argparse
import hashlib
import json
import os
import platform
import resource
import shutil
import sys
import time
import urllib.request
from pathlib import Path

GENESIS = "DnysGa3U88dFuyTKMS9JzoP1sWRpJATw5GvcBYunrGPd"
IDENTITY = "BCdCfh835jsddx5Zp9VGcJm6dSZjyVZYegbKsjtQaDFx"
DIGEST = "65614325423316a48f57f1ceeaa91ca78f4516e165e305b38c01873cf8c6b8b4"
ORIGIN = "https://solanaclassic.io"
VOTE = "Vote111111111111111111111111111111111111111"
GIB = 1024 ** 3
MAX_RECEIPTS = 4
BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def host(directory):
    require(platform.system() == "Linux" and platform.machine() == "x86_64",
            "Use a dedicated x86_64 Linux server.")
    require(directory.is_dir() and os.access(directory, os.W_OK | os.X_OK),
            "Select an existing writable data directory.")
    flags = [set(line.split()) for line in Path("/proc/cpuinfo").read_text().splitlines()
             if line.startswith("flags")]
    cpu = float(len(os.sched_getaffinity(0)))
    ram = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    cpu_from = "host" if cpu >= (os.cpu_count() or cpu) else "CPU affinity"
    ram_from = "host"
    root = Path("/sys/fs/cgroup")
    group = Path("/proc/self/cgroup").read_text().strip()
    require(group.startswith("0::/") and "\n" not in group and (root/"cgroup.controllers").is_file(),
            "Unable to verify effective resources. Check cgroup v2.")
    here = (root / group[4:]).resolve()
    require((here == root or root in here.parents) and here.is_dir(), "Unknown cgroup path.")
    while here != root.parent:
        if (here/"cpu.max").exists():
            quota, period = (here/"cpu.max").read_text().split()
            if quota != "max" and int(quota) / int(period) < cpu:
                cpu, cpu_from = int(quota) / int(period), "cgroup v2"
        if (here/"memory.max").exists():
            limit = (here/"memory.max").read_text().strip()
            if limit != "max" and int(limit) < ram:
                ram, ram_from = int(limit), "cgroup v2"
        here = here.parent
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    free = shutil.disk_usage(directory).free
    checks = {
        "Unprivileged user": os.geteuid() != 0,
        "AVX2": bool(flags) and all("avx2" in row for row in flags),
        "4 logical CPUs for rehearsal": cpu >= 4,
        "16 GiB RAM for rehearsal": ram >= 16 * GIB,
        "16 GiB free for rehearsal": free >= 16 * GIB,
        "Open file hard limit of 1,000,000": hard == resource.RLIM_INFINITY or hard >= 1000000,
    }
    print(f"CPU {cpu:g} | RAM {ram // GIB} GiB | free {free // GIB} GiB | files {soft}/{hard}")
    print(f"CPU limit: {cpu_from} | RAM limit: {ram_from}")
    for name, ok in checks.items():
        print("OK  " if ok else "FAIL", name)
    require(all(checks.values()), "Review the failed checks before applying.")
    print("Host screen passed. Check NVMe, network and production sizing separately.")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read(path, body=None):
    request = urllib.request.Request(
        ORIGIN + "/api/markets/" + path,
        data=json.dumps(body).encode() if body else None,
        headers={"Origin": ORIGIN, "Content-Type": "application/json", "Cache-Control": "no-cache"})
    with urllib.request.build_opener(NoRedirect).open(request, timeout=18) as resp:
        raw = resp.read(1_048_577)
    require(len(raw) <= 1_048_576, "Response too large.")
    data = json.loads(raw)
    require(isinstance(data, dict) and data.get("genesis") == GENESIS, "Unexpected genesis. Stop.")
    return data


def slot(n):
    return type(n) is int and 0 <= n < 2**64


def encoded_size(value, size):
    """Check the exact decoded byte count, including leading zero bytes."""
    if not isinstance(value, str) or not size <= len(value) <= 88:
        return False
    number = 0
    for char in value:
        digit = BASE58.find(char)
        if digit < 0:
            return False
        number = number * 58 + digit
    zeros = len(value) - len(value.lstrip("1"))
    return zeros + (number.bit_length() + 7) // 8 == size


def candidates(entries, first, head):
    # The feed contains up to six blocks with at most twenty entries each.
    require(isinstance(entries, list) and len(entries) <= 120, "Invalid feed entries.")
    seen = {}
    for entry in entries:
        require(isinstance(entry, dict), "Invalid feed entry.")
        if entry.get("kind") != "Vote" or entry.get("status") != "Finalized":
            continue
        recorded = entry.get("slot")
        require(slot(recorded) and recorded <= head, "Invalid vote slot.")
        if recorded <= first:
            continue
        sig = entry.get("signature")
        require(encoded_size(sig, 64), "Invalid vote signature.")
        require(sig not in seen or seen[sig] == entry, "Conflicting vote entries.")
        seen[sig] = entry
    return sorted(seen.values(), key=lambda row: row["slot"], reverse=True)[:MAX_RECEIPTS]


def verify_receipt(vote, tx):
    """Validate even a different voter's receipt before looking any further."""
    programs = tx.get("programs")
    require(tx.get("signature") == vote["signature"] and slot(tx.get("slot"))
            and tx["slot"] == vote["slot"] and tx.get("kind") == "Vote"
            and tx.get("status") == "Finalized" and encoded_size(tx.get("payer"), 32)
            and isinstance(programs, list) and VOTE in programs
            and all(encoded_size(program, 32) for program in programs),
            "Vote receipt differs from the feed or is malformed.")
    if vote.get("blockTime") is not None or tx.get("blockTime") is not None:
        require(slot(tx.get("blockTime")) and slot(vote.get("blockTime"))
                and tx["blockTime"] == vote["blockTime"], "Inconsistent vote time.")
    tower = tx.get("tower")
    require(isinstance(tower, dict) and slot(tower.get("root")), "Invalid Tower root.")
    lockouts = tower.get("lockouts")
    require(isinstance(lockouts, list) and 1 <= len(lockouts) <= 31, "Invalid Tower lockouts.")
    previous = tower["root"]
    for entry in lockouts:
        require(isinstance(entry, dict) and slot(entry.get("slot"))
                and previous < entry["slot"] < tx["slot"], "Unexpected Tower history.")
        previous = entry["slot"]
    return tower["root"], previous


def observe():
    first = read("feed").get("finalizedSlot")
    require(slot(first), "Missing finalized slot.")
    print("Classic finalized slot", first, flush=True)
    for _ in range(3):
        time.sleep(4)
        latest = read("feed")
        head = latest.get("finalizedSlot")
        require(slot(head) and head >= first, "Invalid or regressing finality.")
        if head > first:
            break
    require(head > first, "No finalized progress observed. Retry later.")
    for vote in candidates(latest.get("entries"), first, head):
        sig = vote["signature"]
        tx = read("transaction", {"signature": sig})
        root, voted = verify_receipt(vote, tx)
        if tx["payer"] != IDENTITY:
            continue
        print(f"Finalized {first} to {head} | root {root} | voted {voted} | recorded {tx['slot']}")
        print(ORIGIN + "/explorer/tx/" + sig)
        print("Public feed observed. Independent replay and voting remain closed.")
        return
    raise ValueError("No new finalized vote from the pinned operator in this sample. Retry later.")


def archive(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size == 214232615,
            "Expected the unmodified Linux x86_64 Agave 3.0.14 release archive.")
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024**2), b""):
            h.update(chunk)
    require(h.hexdigest() == DIGEST, "Release SHA-256 mismatch. Do not extract.")
    print("Agave 3.0.14 Linux archive matches", DIGEST)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    sub.add_parser("host", help="Read-only Linux rehearsal screen").add_argument("directory", type=Path)
    sub.add_parser("observe", help="Read finalized votes over HTTPS")
    sub.add_parser("archive", help="Check the official Linux release").add_argument("file", type=Path)
    args = cli.parse_args()
    try:
        if args.command == "host":
            host(args.directory)
        elif args.command == "archive":
            archive(args.file)
        else:
            observe()
    except ValueError as e:
        print("Check failed.", str(e) if type(e) is ValueError else "Invalid response.", file=sys.stderr)
        return 1
    except (OSError, KeyError, TypeError, AttributeError, ArithmeticError):
        print("Could not complete check. Check the host or retry later.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

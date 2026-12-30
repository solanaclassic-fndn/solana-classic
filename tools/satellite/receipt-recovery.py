#!/usr/bin/env python3
"""Offline model: a payment receipt is lost, the relay restarts and the sender retries."""
import argparse, hashlib, hmac, json, os, sqlite3, struct, subprocess, sys, tempfile
from pathlib import Path

CREDITED, REFUSED, EXPIRED = 1, 2, 3
OUTCOMES = {CREDITED: "credited", REFUSED: "refused", EXPIRED: "expired"}
STOPS = ("received", "crediting", "credited", "saved")
PAYMENT = struct.Struct(">4s16s32s32sQQ")
RECEIPT = struct.Struct(">4s32sBQQ")
TAG = 32
MAX = 2**63 - 1  # SQLite integers are signed


class Invalid(Exception):
    """The relay refuses these bytes. Nothing is recorded and no receipt is sent."""


def key(label):
    """Synthetic key material, derived from a label so no key is stored in the tree."""
    return hashlib.sha256(b"synthetic " + label.encode()).digest()


def seal(secret, body):
    """HMAC stands in for a signature. The standard library has no Ed25519."""
    return body + hmac.new(secret, body, hashlib.sha256).digest()


def unseal(secret, raw, shape, magic):
    if len(raw) != shape.size + TAG:
        raise Invalid("length")
    body = raw[:-TAG]
    if not hmac.compare_digest(seal(secret, body), raw):
        raise Invalid("signature")
    fields = shape.unpack(body)
    if fields[0] != magic:
        raise Invalid("version")
    return fields[1:]


def payment(nonce, sender, recipient, amount, expiry):
    if len(nonce) != 16 or not 0 < amount <= MAX or not 0 <= expiry <= MAX:
        raise ValueError("payment out of range")
    return seal(key(sender), PAYMENT.pack(b"SPY1", nonce, key("id " + sender), key("id " + recipient), amount, expiry))


def database(path, schema):
    db = sqlite3.connect(str(path), isolation_level=None)
    db.execute("PRAGMA synchronous=FULL")
    db.executescript(schema)
    return db


class Ledger:
    """Stands in for the chain. The credit and the record that a payment was used commit together."""

    def __init__(self, path):
        self.db = database(path, """
            CREATE TABLE IF NOT EXISTS clock (height INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS balance (account BLOB PRIMARY KEY, amount INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS used (sender BLOB, nonce BLOB, digest BLOB NOT NULL, outcome INTEGER NOT NULL,
                amount INTEGER NOT NULL, height INTEGER NOT NULL, PRIMARY KEY (sender, nonce));
            CREATE TABLE IF NOT EXISTS credit (recipient BLOB NOT NULL, amount INTEGER NOT NULL);""")

    def height(self):
        return (self.db.execute("SELECT height FROM clock").fetchone() or (0,))[0]

    def set_height(self, height):
        self.db.execute("DELETE FROM clock")
        self.db.execute("INSERT INTO clock VALUES (?)", (height,))

    def fund(self, name, amount):
        self.db.execute("INSERT INTO balance VALUES (?, ?) ON CONFLICT (account) DO UPDATE SET amount = amount + excluded.amount",
                        (key("id " + name), amount))

    def balance(self, account):
        return (self.db.execute("SELECT amount FROM balance WHERE account = ?", (account,)).fetchone() or (0,))[0]

    def credits(self):
        return self.db.execute("SELECT count(*) FROM credit").fetchone()[0]

    def find(self, sender, nonce):
        return self.db.execute("SELECT digest, outcome, amount, height FROM used WHERE sender = ? AND nonce = ?", (sender, nonce)).fetchone()

    def settle(self, digest, nonce, sender, recipient, amount, expiry, stop):
        """Return the outcome of this payment, applying it only if it was never used."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            found = self.find(sender, nonce)
            if found is None:
                height = self.height()
                outcome = EXPIRED if height > expiry else REFUSED if self.balance(sender) < amount else CREDITED
                if outcome == CREDITED:
                    self.db.execute("UPDATE balance SET amount = amount - ? WHERE account = ?", (amount, sender))
                    self.db.execute("INSERT INTO balance VALUES (?, ?) ON CONFLICT (account) DO UPDATE SET amount = amount + excluded.amount", (recipient, amount))
                    self.db.execute("INSERT INTO credit VALUES (?, ?)", (recipient, amount))
                found = (digest, outcome, amount, height)
                self.db.execute("INSERT INTO used VALUES (?, ?, ?, ?, ?, ?)", (sender, nonce) + found)
            stop("crediting")
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise
        return found

    def close(self):
        self.db.close()


class Relay:
    """Turns a signed payment into a receipt. Its only durable state is the receipts it saved."""

    def __init__(self, ledger, path, senders, stop=lambda point: None):
        self.ledger, self.stop = ledger, stop
        self.senders = {key("id " + name): key(name) for name in senders}
        self.db = database(path, "CREATE TABLE IF NOT EXISTS receipt (digest BLOB PRIMARY KEY, raw BLOB NOT NULL);")

    def handle(self, raw):
        if len(raw) != PAYMENT.size + TAG:
            raise Invalid("length")
        secret = self.senders.get(raw[20:52])
        if secret is None:
            raise Invalid("sender")
        nonce, sender, recipient, amount, expiry = unseal(secret, raw, PAYMENT, b"SPY1")
        digest = hashlib.sha256(raw).digest()
        self.stop("received")
        saved = self.db.execute("SELECT raw FROM receipt WHERE digest = ?", (digest,)).fetchone()
        if saved:
            return saved[0]
        used, outcome, paid, height = self.ledger.settle(digest, nonce, sender, recipient, amount, expiry, self.stop)
        if used != digest:
            raise Invalid("nonce used by a different payment")
        self.stop("credited")
        receipt = seal(key("relay"), RECEIPT.pack(b"SRC1", digest, outcome, paid, height))
        self.db.execute("INSERT INTO receipt VALUES (?, ?)", (digest, receipt))
        self.stop("saved")
        return receipt

    def close(self):
        self.db.close()


def read_receipt(raw, sent):
    """The sender accepts a receipt only for the exact payment it sent."""
    digest, outcome, amount, height = unseal(key("relay"), raw, RECEIPT, b"SRC1")
    if digest != hashlib.sha256(sent).digest():
        raise Invalid("receipt for another payment")
    if outcome not in OUTCOMES:
        raise Invalid("outcome")
    return {"outcome": OUTCOMES[outcome], "amount": amount, "height": height}


def relay_once(folder, raw, stop_at=None):
    """Run one request in its own relay process. Return the receipt, or None if the process was stopped."""
    command = [sys.executable, "-IBS", str(Path(__file__).resolve()), "--relay", str(folder)]
    if stop_at:
        command += ["--stop", stop_at]
    done = subprocess.run(command, input=raw, capture_output=True, timeout=30)
    if done.returncode == 70 and stop_at:
        return None
    if done.returncode:
        raise RuntimeError("relay process failed")
    return done.stdout


def scenario(stop_at):
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        ledger = Ledger(folder / "ledger.db")
        ledger.fund("sender", 1000)
        ledger.set_height(10)
        sent = payment(bytes(16), "sender", "recipient", 250, 100)
        first = relay_once(folder, sent, None if stop_at == "reply" else stop_at)
        landed = ledger.credits()
        ledger.set_height(20)
        second, third = relay_once(folder, sent), relay_once(folder, sent)
        answer, credits = read_receipt(second, sent), ledger.credits()
        # The record of the first commit, whichever attempt made it, is the original outcome.
        original = ledger.find(key("id sender"), bytes(16))
        same = answer["height"] == original[3] and answer["outcome"] == OUTCOMES[original[1]] and first in (None, second) and second == third
        if landed:
            same = same and answer["height"] == 10
        paid = ledger.balance(key("id recipient"))
        left = ledger.balance(key("id sender"))
        ledger.close()
        return {"stoppedAt": stop_at, "creditsBeforeRetry": landed, "credits": credits, "recipient": paid, "sender": left,
                "receipt": answer, "sameOutcome": same, "ok": same and credits == 1 and paid == 250 and left == 750}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stop", choices=STOPS + ("reply",), help="test one stopping point instead of all of them")
    parser.add_argument("--relay", metavar="FOLDER", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.relay:
        ledger = Ledger(Path(args.relay) / "ledger.db")
        # os._exit skips every cleanup handler, so an open transaction is abandoned as it would be in a crash.
        relay = Relay(ledger, Path(args.relay) / "relay.db", ["sender"], lambda point: os._exit(70) if point == args.stop else None)
        sys.stdout.buffer.write(relay.handle(sys.stdin.buffer.read(4096)))
        return 0
    results = [scenario(point) for point in ([args.stop] if args.stop else STOPS + ("reply",))]
    ok = all(result["ok"] for result in results)
    print(json.dumps({"status": "recovered" if ok else "failed", "results": results}, separators=(",", ":")))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

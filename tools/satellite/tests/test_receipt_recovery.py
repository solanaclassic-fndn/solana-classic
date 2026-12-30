"""Offline tests. All keys, payments and receipts are synthetic."""
import importlib.util, itertools, json, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "receipt-recovery.py"
spec = importlib.util.spec_from_file_location("receipt_recovery", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class Stopped(BaseException):
    pass

class ForgetfulLedger(m.Ledger):
    """A broken ledger that credits without looking for the earlier use."""
    def find(self, sender, nonce):
        return None
    def settle(self, digest, nonce, *rest):
        self.db.execute("DELETE FROM used")
        return super().settle(digest, nonce, *rest)

class UnhelpfulLedger(m.Ledger):
    """A broken ledger that blocks a second use but cannot say how the first one ended."""
    def settle(self, digest, nonce, sender, *rest):
        if self.find(sender, nonce):
            raise m.Invalid("already used")
        return super().settle(digest, nonce, sender, *rest)

class Case(unittest.TestCase):
    ledger_type = m.Ledger

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        with_ledger = self.open_ledger()
        with_ledger.fund("sender", 1000)
        with_ledger.set_height(10)
        with_ledger.close()
        self.sent = m.payment(b"n" * 16, "sender", "recipient", 250, 100)

    def open_ledger(self):
        return self.ledger_type(self.folder / "ledger.db")

    def on_ledger(self, action):
        ledger = self.open_ledger()
        try:
            return action(ledger)
        finally:
            ledger.close()

    def attempt(self, raw=None, stop_at=None):
        """One relay lifetime: open both stores, handle one request, close. A stop returns None."""
        def stop(point):
            if point == stop_at:
                raise Stopped()
        ledger = self.open_ledger()
        relay = m.Relay(ledger, self.folder / "relay.db", ["sender"], stop)
        try:
            return relay.handle(self.sent if raw is None else raw)
        except Stopped:
            return None
        finally:
            relay.close()
            ledger.close()

    def credits(self):
        return self.on_ledger(lambda l: l.credits())

    def height(self, value):
        self.on_ledger(lambda l: l.set_height(value))

    def outcome(self, raw, sent=None):
        return m.read_receipt(raw, sent or self.sent)["outcome"]

class RecoveryTests(Case):
    def test_lost_receipt_then_restart_returns_the_same_bytes(self):
        first = self.attempt()
        self.height(50)
        self.assertEqual(self.attempt(), first)
        self.assertEqual(self.credits(), 1)

    def test_relay_process_killed_at_every_point(self):
        done = subprocess.run([sys.executable, "-IBS", str(SCRIPT)], capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        report = json.loads(done.stdout)
        self.assertEqual(report["status"], "recovered")
        self.assertEqual([(r["stoppedAt"], r["creditsBeforeRetry"], r["credits"], r["receipt"]["height"]) for r in report["results"]],
            [("received", 0, 1, 20), ("crediting", 0, 1, 20), ("credited", 1, 1, 10), ("saved", 1, 1, 10), ("reply", 1, 1, 10)])

    def test_three_failures_in_a_row_at_any_points(self):
        for number, points in enumerate(itertools.product(m.STOPS + (None,), repeat=3)):
            with self.subTest(points=points):
                sent = m.payment(number.to_bytes(16, "big"), "sender", "recipient", 1, 100)
                before = self.credits()
                seen = {raw for raw in (self.attempt(sent, p) for p in points) if raw}
                final = self.attempt(sent)
                self.assertTrue(seen <= {final})
                self.assertEqual(self.outcome(final, sent), "credited")
                self.assertEqual(self.credits(), before + 1)

    def test_lost_relay_store_is_rebuilt_from_the_ledger(self):
        first = self.attempt()
        (self.folder / "relay.db").unlink()
        self.height(50)
        self.assertEqual(self.attempt(), first)
        self.assertEqual(self.credits(), 1)

    def test_retry_after_expiry_still_returns_the_credit(self):
        self.assertIsNone(self.attempt(stop_at="credited"))
        self.height(101)
        self.assertEqual(m.read_receipt(self.attempt(), self.sent), {"outcome": "credited", "amount": 250, "height": 10})
        self.assertEqual(self.credits(), 1)

    def test_payment_that_never_landed_expires_for_good(self):
        self.assertIsNone(self.attempt(stop_at="crediting"))
        self.height(101)
        self.assertEqual(self.outcome(self.attempt()), "expired")
        self.height(50)
        self.assertEqual(self.outcome(self.attempt()), "expired")
        self.assertEqual(self.credits(), 0)

    def test_expiry_height_itself_is_accepted(self):
        self.height(100)
        self.assertEqual(self.outcome(self.attempt()), "credited")

    def test_refusal_does_not_turn_into_a_credit(self):
        sent = m.payment(b"r" * 16, "sender", "recipient", 5000, 100)
        self.assertIsNone(self.attempt(sent, "credited"))
        self.on_ledger(lambda l: l.fund("sender", 9000))
        self.assertEqual(self.outcome(self.attempt(sent), sent), "refused")
        self.assertEqual(self.credits(), 0)

    def test_two_payments_get_two_credits(self):
        self.attempt()
        other = m.payment(b"o" * 16, "sender", "recipient", 250, 100)
        self.assertEqual(self.outcome(self.attempt(other), other), "credited")
        self.assertEqual(self.credits(), 2)

class RefusedInputTests(Case):
    def test_same_nonce_with_other_content_is_refused(self):
        first = self.attempt()
        with self.assertRaises(m.Invalid):
            self.attempt(m.payment(b"n" * 16, "sender", "recipient", 251, 100))
        self.assertEqual((self.attempt(), self.credits()), (first, 1))

    def test_every_changed_byte_is_refused(self):
        for i in range(len(self.sent)):
            bad = self.sent[:i] + bytes([self.sent[i] ^ 1]) + self.sent[i + 1:]
            with self.subTest(byte=i), self.assertRaises(m.Invalid):
                self.attempt(bad)
        for bad in (b"", self.sent[:-1], self.sent + b"x"):
            with self.assertRaises(m.Invalid):
                self.attempt(bad)
        self.assertEqual(self.credits(), 0)

    def test_sender_refuses_a_changed_receipt_or_one_for_another_payment(self):
        receipt = self.attempt()
        for i in range(len(receipt)):
            with self.subTest(byte=i), self.assertRaises(m.Invalid):
                m.read_receipt(receipt[:i] + bytes([receipt[i] ^ 1]) + receipt[i + 1:], self.sent)
        with self.assertRaises(m.Invalid):
            m.read_receipt(receipt, m.payment(b"o" * 16, "sender", "recipient", 250, 100))

class ForgetfulLedgerTests(Case):
    ledger_type = ForgetfulLedger
    def test_the_scenario_catches_a_second_credit(self):
        self.assertIsNone(self.attempt(stop_at="credited"))
        self.attempt()
        self.assertEqual(self.credits(), 2)

class UnhelpfulLedgerTests(Case):
    ledger_type = UnhelpfulLedger
    def test_the_scenario_catches_a_lost_outcome(self):
        self.assertIsNone(self.attempt(stop_at="credited"))
        with self.assertRaises(m.Invalid):
            self.attempt()
        self.assertEqual(self.credits(), 1)

if __name__ == "__main__":
    unittest.main()

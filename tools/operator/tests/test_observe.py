"""Exercise public vote observation offline. All responses are synthetic."""
import importlib.util
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    "classic_check", Path(__file__).resolve().parents[1] / "classic-check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def vote(i=0):
    return {"slot": 110 - i, "kind": "Vote", "status": "Finalized",
            "blockTime": 1700000000 - i, "signature": "1" * 63 + "23456789"[i]}


def receipt(i=0, *, other=False):
    return {**vote(i), "payer": "1" * 31 + "2" if other else check.IDENTITY,
            "programs": [check.VOTE], "tower": {"root": 80, "lockouts": [
                {"slot": 90}, {"slot": 109 - i}]}}


def sample(rows):
    return [{"finalizedSlot": 100}, {"finalizedSlot": 110, "entries": rows}]


class ObserveTests(unittest.TestCase):
    def setUp(self):
        self.lookups = []
        self.output = io.StringIO()

    def observe(self, responses):
        replies = iter(responses)

        def reply(request, timeout):
            self.assertEqual(timeout, 18)
            if request.data is None:
                self.assertEqual(request.full_url, check.ORIGIN + "/api/markets/feed")
            else:
                self.assertEqual(request.full_url, check.ORIGIN + "/api/markets/transaction")
                payload = json.loads(request.data)
                self.assertEqual(set(payload), {"signature"})
                self.lookups.append(payload["signature"])
            data = next(replies)
            if isinstance(data, Exception):
                raise data
            return io.BytesIO(json.dumps({"genesis": check.GENESIS, **data}).encode())

        with patch.object(check.urllib.request, "build_opener") as opener, \
                patch.object(check.time, "sleep"), redirect_stdout(self.output):
            opener.return_value.open.side_effect = reply
            check.observe()
        return self.output.getvalue()

    def test_single_pinned_vote_keeps_intake_format(self):
        result = self.observe(sample([vote()]) + [receipt()])
        self.assertEqual(self.lookups, [vote()["signature"]])
        self.assertEqual(result.splitlines(), [
            "Classic finalized slot 100",
            "Finalized 100 to 110 | root 80 | voted 109 | recorded 110",
            check.ORIGIN + "/explorer/tx/" + vote()["signature"],
            "Public feed observed. Independent replay and voting remain closed.",
        ])

    def test_another_validator_may_vote_first_in_the_same_slot(self):
        row = {**vote(), "signature": vote(1)["signature"]}
        tx = {**receipt(), "signature": row["signature"]}
        result = self.observe(sample([vote(), row]) + [receipt(other=True), tx])
        self.assertEqual(self.lookups, [vote()["signature"], row["signature"]])
        self.assertIn(row["signature"], result)
        self.assertNotIn(vote()["signature"], result)

    def test_distinct_newest_first_stop_at_first_pinned_vote(self):
        rows = [vote(2), vote(0), vote(0), vote(1)]
        result = self.observe(sample(rows) + [receipt(other=True), receipt(1)])
        self.assertEqual(self.lookups, [vote(0)["signature"], vote(1)["signature"]])
        self.assertIn("voted 108 | recorded 109", result)

    def test_no_fifth_lookup_even_when_the_fifth_vote_would_match(self):
        responses = [receipt(i, other=True) for i in range(4)] + [receipt(4)]
        with self.assertRaisesRegex(ValueError, "pinned operator"):
            self.observe(sample([vote(i) for i in range(5)]) + responses)
        self.assertEqual(self.lookups, [vote(i)["signature"] for i in range(4)])
        self.assertNotIn("/explorer/", self.output.getvalue())

    def test_skip_old_failed_and_nonvote_rows(self):
        rows = [{**vote(), "slot": 100}, {**vote(), "status": "Failed"},
                {**vote(), "kind": "Market"}, vote(1)]
        self.observe(sample(rows) + [receipt(1)])
        self.assertEqual(self.lookups, [vote(1)["signature"]])

    def test_invalid_feed_stops_before_lookup(self):
        for rows in ([], {}, [None], [vote()] * 121, [vote(), {**vote(), "slot": 109}],
                     [{**vote(), "signature": "0" * 88}], [{**vote(), "signature": "1" * 65}],
                     [{**vote(), "slot": True}], [{**vote(), "slot": 111}]):
            with self.subTest(rows=repr(rows)[:50]), self.assertRaises(ValueError):
                self.observe(sample(rows))
        self.assertEqual(self.lookups, [])

    def test_reject_regression_stall_and_wrong_chain(self):
        for changes in ([99], [100, 100, 100], [False], [2**64]):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.observe([{"finalizedSlot": n} for n in [100, *changes]])
        with self.assertRaisesRegex(ValueError, "genesis"):
            self.observe([{"genesis": "wrong", "finalizedSlot": 100}])
        self.assertEqual(self.lookups, [])

    def test_bad_receipt_cannot_fall_through_to_a_good_one(self):
        for key, value in [
            ("genesis", "wrong"), ("payer", "bad"), ("payer", None),
            ("kind", "Market"), ("status", "Failed"), ("signature", vote(1)["signature"]),
            ("slot", 109), ("slot", 110.0), ("blockTime", 1700000001),
            ("programs", check.VOTE), ("programs", []), ("programs", [check.VOTE, None]),
            ("tower", None), ("tower", {"root": False, "lockouts": [{"slot": 99}]}),
            ("tower", {"root": 80, "lockouts": []}), ("tower", {"root": 80, "lockouts": [None]}),
            *[("tower", {"root": 10, "lockouts": [{"slot": s} for s in slots]})
              for slots in ([10], [50, 50], [99, 98], [110], [111], [True], range(11, 43))],
        ]:
            with self.subTest(field=key, value=value):
                self.lookups.clear()
                with self.assertRaises(ValueError):
                    self.observe(sample([vote(), vote(1)]) +
                                 [{**receipt(other=True), key: value}, receipt(1)])
                self.assertEqual(self.lookups, [vote()["signature"]])
                self.assertNotIn("/explorer/", self.output.getvalue())

    def test_vote_example_in_votes_md(self):
        row = {**vote(), "slot": 432}

        def recorded(voted):
            return {**row, "payer": check.IDENTITY, "programs": [check.VOTE],
                    "tower": {"root": 400, "lockouts": [{"slot": 430}, {"slot": voted}]}}

        self.assertEqual(check.verify_receipt(row, recorded(431)), (400, 431))
        for voted in (432, 433):
            with self.subTest(voted=voted), self.assertRaisesRegex(ValueError, "Tower history"):
                check.verify_receipt(row, recorded(voted))

    def test_network_error_stops_observation(self):
        with self.assertRaises(TimeoutError):
            self.observe(sample([vote(), vote(1)]) + [TimeoutError(), receipt(1)])
        self.assertEqual(self.lookups, [vote()["signature"]])


if __name__ == "__main__":
    unittest.main()

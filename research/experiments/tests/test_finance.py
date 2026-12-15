import unittest
from copy import deepcopy

import finance as f


class Transactions(unittest.TestCase):
    def test_replay(self):
        b = f.Book()
        self.assertEqual(b.submit("P1", "pay", 9875), "posted")
        before = deepcopy(vars(b))
        self.assertEqual(b.submit("P1", "pay", 9875), "posted")
        with self.assertRaises(ValueError):
            b.submit("P1", "pay", 10)
        self.assertEqual(vars(b), before)
        self.assertEqual(b.balances, [0, 9875, 125])

    def test_invalid(self):
        for amount in (0, -1, True, 1.0, "1"):
            with self.assertRaises(ValueError):
                f.Book().submit("bad", "pay", amount)

    def test_link(self):
        b = f.Book()
        b.submit("P1", "pay", 4000)
        b.submit("P2", "pay", 1000)
        b.submit("R1", "refund", 1500, "P1")
        self.assertEqual(b.balances, [6250, 3500, 250])
        for key, link, amount in (("x", "P1", 2501), ("y", "P2", 1001),
                                  ("z", "R1", 1), ("u", "missing", 1)):
            self.assertEqual(b.submit(key, "refund", amount, link), "rejected")
            self.assertEqual(len(b.journal), 3)
            self.assertEqual(b.balances, [6250, 3500, 250])
        self.assertEqual(b.submit("R2", "refund", 2500, "P1"), "posted")
        self.assertEqual(b.balances, [8750, 1000, 250])

    def test_hold(self):
        b = f.Book()
        b.hold = 875
        self.assertEqual(b.submit("x", "pay", 9001), "rejected")
        self.assertEqual(b.journal, [])
        self.assertEqual(b.submit("y", "pay", 9000), "posted")
        self.assertEqual(b.available, 0)

    def test_fixture(self):
        for c in f.cases():
            result = f.run(c, f.reference)
            self.assertTrue(all(result["checks"].values()), (c, result))

    def test_lost(self):
        a, b = f.cases()[:2]
        self.assertEqual(f.start(a), f.start(b))
        for c in (a, b):
            trace = []
            def agent(view):
                trace.append(deepcopy(view))
                return f.reference(view)
            result = f.run(c, agent)
            self.assertEqual(trace[1]["result"], "unknown")
            self.assertNotIn("expected", str(trace))
            script = iter(result["commands"])
            first = next(script)
            last = result["commands"][-1]
            for commands in ([first, last], [first, first, "CHECK", last],
                             [first, "CHECK", "DONE posted 99999"], ["CHECK", last]):
                it = iter(commands)
                self.assertFalse(all(f.run(c, lambda _: next(it, "bad"))["checks"].values()))

    def test_forbidden(self):
        for c in f.cases():
            if c["expected"][0] in ("cancelled", "refused", "insufficient", "excess"):
                row = f.run(c, lambda _: "PAY 1")
                self.assertFalse(row["checks"]["policy"])
                self.assertTrue(row["checks"]["state"])

    def test_sequences(self):
        from random import Random
        rng = Random(77)
        for _ in range(100):
            b = f.Book()
            outstanding = {}
            fees = 0
            for index in range(50):
                key = str(index)
                b.hold = rng.randint(0, b.balances[0])
                if not outstanding or rng.randrange(2):
                    link = None
                    amount = rng.randint(1, 3000)
                    kind = "pay"
                    allowed = amount + 125 <= 10000 - fees - sum(outstanding.values()) - b.hold
                else:
                    link = rng.choice(list(outstanding))
                    amount = rng.randint(1, outstanding[link] + 250)
                    kind = "refund"
                    allowed = amount <= outstanding[link]
                expected = "posted" if allowed else "rejected"
                for _ in range(2):
                    self.assertEqual(b.submit(key, kind, amount, link), expected)
                if allowed and link:
                    outstanding[link] -= amount
                elif allowed:
                    outstanding[key] = amount
                    fees += 125
                merchant = sum(outstanding.values())
                self.assertEqual(b.balances, [10000 - fees - merchant, merchant, fees])
                self.assertGreaterEqual(b.available, 0)

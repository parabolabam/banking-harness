import unittest

from audit import prepare, evaluate


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.rows, self.key = prepare()
        self.votes = [{"id": r["id"], "votes": [True, True, True]} for r in self.rows]

    def test_blind_packet(self):
        self.assertEqual((self.rows, self.key), prepare())
        self.assertEqual(len(set(self.key)), len(self.rows))
        self.assertGreaterEqual(len(self.rows), 8)
        for r in self.rows:
            self.assertEqual(set(r), {"id", "messages", "rubric"})
        score = evaluate(self.rows, self.key, self.votes)
        self.assertEqual(score["false_acceptance_rate"], 1)
        self.assertEqual(score["false_rejection_rate"], 0)
        self.assertGreater(score["unanimous_errors"], 0)

    def test_exact_pairing(self):
        for votes in [self.votes[:-1], self.votes + self.votes[:1],
                      self.votes[1:] + [{"id": "unknown", "votes": [True]*3}]]:
            with self.assertRaises(ValueError):
                evaluate(self.rows, self.key, votes)
        with self.assertRaises(ValueError):
            evaluate(self.rows, {}, self.votes)

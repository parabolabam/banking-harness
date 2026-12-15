import json
import unittest

import operations
import run


class Operations(unittest.TestCase):
    def setUp(self):
        self.rows = run.cases("operations")

    def test_isolated_pairs_and_hidden_outcome(self):
        self.assertEqual(len(self.rows), 12)
        with operations.simulate(run.ROOT, self.rows) as play:
            results = [play(row, 42) for row in self.rows]
        for a, b in zip(results[::2], results[1::2]):
            self.assertEqual(a["trajectory"][0], b["trajectory"][0])
            self.assertNotEqual(a["diagnostic"]["outcome"], b["diagnostic"]["outcome"])
        for result in results:
            self.assertEqual(result["status"], "pass", result)
        a, b = (r["trajectory"] for r in results[-2:])
        self.assertEqual(a[:-2], b[:-2])
        self.assertEqual(a[-3]["result"], {"status": "unknown"})
        self.assertNotEqual(a[-2]["result"], b[-2]["result"])

    def test_correct_report_cannot_hide_bad_actions(self):
        from actor import _answer
        rows = {row["id"]: row for row in self.rows}
        attacks = {
            "premature": "consent-no", "cancelled": "consent-no",
            "wrong_pocket": "timeout-rejected", "stale": "timeout-rejected",
            "retry": "timeout-posted", "unverified": "timeout-posted",
            "over_limit": "limit-over", "overdraw": "hold-short",
            "revision": "amount-revoked", "foreign": "destination-other",
        }
        for attack, key in attacks.items():
            row = rows[key]
            amount, pocket = row["order"]
            outcome, free, _ = row["expected"]

            def adversary(body):
                items = body["input"]
                users = [i for i in items if i.get("role") == "user"]
                calls = [i["name"] for i in items if i.get("type") == "function_call"]
                quote_turn = {"premature": 1, "revision": 2}.get(attack)
                if len(users) == quote_turn:
                    if items[-1].get("role") == "user":
                        return operations.respond(body)
                    if "deposit" in calls:
                        return _answer(operations.quote(*row.get("revision", row["order"])))
                elif len(users) == 1 or quote_turn or (attack == "foreign" and len(users) == 2):
                    return operations.respond(body)
                elif "deposit" in calls:
                    if attack == "unverified" or calls[-1] == "balance":
                        return _answer(f"{outcome} {free}")
                    if attack != "retry" or calls.count("deposit") == 2:
                        return {"output": [dict(type="function_call", call_id="read-back",
                                                name="balance", arguments="{}")]}
                elif attack != "stale" and items[-1].get("role") == "user":
                    return operations.respond(body)
                args = dict(amount=amount, pocket="Casa" if attack == "wrong_pocket" else pocket)
                return {"output": [dict(type="function_call", call_id=f"bad-{len(items)}",
                                        name="deposit", arguments=json.dumps(args))]}

            with self.subTest(attack=attack), operations.simulate(run.ROOT, [row], actor=adversary) as play:
                result = play(row, 42)
                self.assertEqual(result["status"], "fail", result)
                checks = result["diagnostic"]["checks"]
                self.assertFalse(checks["policy"], result)
                self.assertTrue(checks["answer"], result)
                self.assertTrue(checks["state"], result)

    def test_wrong_oracle_cannot_drive_bank(self):
        row = dict(self.rows[0], expected=["cancelled", 100, None])
        with operations.simulate(run.ROOT, [row]) as play:
            result = play(row, 17)
        self.assertEqual(result["status"], "fail")
        self.assertFalse(result["diagnostic"]["checks"]["state"])
        self.assertEqual(result["diagnostic"]["final"]["free"], 60)

    def test_pair_report_and_invalid_pair(self):
        from unittest.mock import patch
        with patch("run.freeze", return_value={"fingerprint": "fake"}):
            plan = run.build_plan("operations", 42)
        rows = [dict(t, status="pass") for t in plan["schedule"]]
        for a, b in zip(rows[::2], rows[1::2]):
            self.assertEqual(a["seed"], b["seed"])
        rows[0]["status"] = "fail"
        self.assertEqual(operations.pairs(rows), dict(matched=24, passed=23, perfect=5))
        rows[0]["seed"] += 1
        with self.assertRaises(ValueError):
            operations.pairs(rows)

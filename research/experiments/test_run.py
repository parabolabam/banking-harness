from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from run import build_plan, execute, verify


class RunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.frozen = patch("run.freeze", return_value={"fingerprint": "a" * 64})
        self.frozen.start()
        self.addCleanup(self.frozen.stop)

    def test_pause_and_resume(self):
        plan = build_plan("bank", 123)
        first = execute(plan, self.out, 3)
        self.assertFalse(first["complete"])
        prefix = (self.out / "trials.jsonl").read_bytes()
        done = execute(plan, self.out)
        self.assertTrue(done["complete"])
        self.assertFalse(done["promotion_eligible"])
        self.assertEqual(done["counts"]["fail"], 0)
        self.assertTrue((self.out / "trials.jsonl").read_bytes().startswith(prefix))
        self.assertEqual(verify(self.out), done)
        self.assertEqual(done, execute(plan, self.out))
        with self.assertRaises(ValueError):
            execute(build_plan("bank", 124), self.out)

    def test_tamper(self):
        execute(build_plan("bank", 0), self.out)
        for file in ("trials.jsonl", "manifest.json", "report.json"):
            path = self.out / file
            saved = path.read_bytes()
            path.write_bytes(saved + b" ")
            with self.assertRaises(ValueError):
                verify(self.out)
            path.write_bytes(saved)

    def test_replay(self):
        p = build_plan("bank", 123)
        a = execute(p, self.out / "first")
        b = execute(p, self.out / "second")
        self.assertEqual(a["outcome_sha256"], b["outcome_sha256"])
        self.assertEqual(a["budget"]["spent"], 0)
        self.assertEqual(a["budget"]["pending"], 0)

    def test_no_held_out_or_paid_mode(self):
        for suite in ("nu", "banking_knowledge", "live"):
            with self.assertRaises(ValueError):
                build_plan(suite, 1)
        self.assertEqual(len(build_plan("retrieval", 1)["schedule"]), 96)

    def test_recover_interruption(self):
        plan = build_plan("bank", 17)
        with patch("run.exercise", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                execute(plan, self.out)
        self.assertTrue(execute(plan, self.out)["data_valid"])

    def test_checkpoint_corruption(self):
        import sqlite3
        from contextlib import closing

        plan = build_plan("bank", 2)
        execute(plan, self.out, 2)
        with closing(sqlite3.connect(self.out / "ledger.sqlite")) as db, db:
            db.execute("DELETE FROM calls")
        with self.assertRaises(ValueError):
            execute(plan, self.out)

    def test_refuse_checkout_output(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            execute(build_plan("bank", 1), Path(__file__).parent / "forbidden-output")

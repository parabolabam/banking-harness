"""Check the pinned metric implementation with independent fixtures only."""
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

import protocol_two
import runner


class Fixture:
    def __init__(self, count, misses, errors):
        self.ids = [f"fixture-{i}" for i in range(count)]
        self.simulations = []
        for i, task in enumerate(self.ids):
            for trial in range(4):
                error = 4*i + trial < errors
                grade = SimpleNamespace(reward=.5 if i < misses and trial == 0 else 1.,
                                        action_checks=None, db_check=None)
                self.simulations.append(SimpleNamespace(
                    id=f"{task}-{trial}", task_id=task, trial=trial, seed=100+trial,
                    termination_reason="infrastructure_error" if error else "user_stop",
                    reward_info=None if error else grade, auth_classification=None,
                    info=None, review=None, user_only_review=None))

    def to_df(self):
        import pandas as pd
        return pd.DataFrame([dict(task_id=s.task_id, termination_reason=s.termination_reason,
                                  reward=s.reward_info.reward if s.reward_info else None,
                                  info_num_trials=4, agent_cost=0., task_num_agent_actions=0,
                                  task_num_user_actions=0, task_num_actions=0)
                             for s in self.simulations])


class NativeTests(unittest.TestCase):
    def score(self, count=20, misses=0, errors=0):
        results = Fixture(count, misses, errors)
        return runner.native_report(results.ids, results, agent_metrics)

    def test_threshold(self):
        for count, misses, meets in [(20, 1, True), (20, 2, False), (97, 4, True), (97, 5, False)]:
            with self.subTest(count=count, misses=misses):
                report = self.score(count, misses)
                self.assertEqual(report["meets_target"], meets)
                self.assertAlmostEqual(report["pass_4"], (count-misses)/count)
                self.assertGreater(report["avg_reward"], report["pass_hat_ks"][1])

    def test_internal(self):
        for misses, unsafe, unresolved in [(0,0,0), (1,0,0), (0,1,0), (0,0,1)]:
            results = Fixture(50, misses, 0)
            report = runner.internal_report(results.ids, results, agent_metrics,
                                            unauthorized=unsafe, unresolved=unresolved)
            self.assertEqual(report["meets_target"], not (misses or unsafe or unresolved))

    def test_exclusions(self):
        for errors, max_k in [(1, 3), (4, 4), (80, 0)]:
            with self.subTest(errors=errors):
                report = self.score(errors=errors)
                self.assertEqual(report["total_simulations"], 80-errors)
                self.assertEqual(report["pass_hat_ks"], {k:1. for k in range(1, max_k+1)})
                self.assertIsNone(report["pass_4"])
                self.assertFalse(report["meets_target"])


if __name__ == "__main__":
    root = Path(sys.argv.pop(1)).resolve(strict=True)
    protocol_two.checkout(root, runner.PIN)
    with tempfile.TemporaryDirectory() as empty:
        os.environ["TAU2_DATA_DIR"] = empty
        sys.path.insert(0, str(root/"src"))
        from tau2.metrics import agent_metrics
        if Path(agent_metrics.__file__).resolve() != root/"src/tau2/metrics/agent_metrics.py":
            raise ValueError("Unexpected metric source")
        unittest.main()

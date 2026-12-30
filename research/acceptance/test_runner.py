"""No upstream checkout, benchmark import or model calls required."""
import json
import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import Mock, patch

import runner


HARNESS = dict(timeout_seconds=900, max_iterations=60, max_tool_calls=100,
               max_tool_corrections=5, max_retries=5, max_output_retries=1,
               max_output_tokens=8192, tolerant=True, reasoning_effort="",
               prices=dict(input=.15, cached_input=.03, output=.5))
TOOLS = {"lookup": "write"}


class RunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.binary = self.root / "service"
        self.binary.write_text(f"""#!{sys.executable}
import json, os, time
with open('trial.json') as file:
    cfg = json.load(file)
assert cfg['instructions'] == 'fixed\\n\\npolicy'
assert cfg["effects"] == {{"lookup": "write"}}
assert cfg["harness"]["max_iterations"] == 60
assert os.environ['HARNESS_MODEL'] == 'demo'
assert 'UNRELATED_KEY' not in os.environ
print('gRPC listening on 127.0.0.1:55555', file=__import__('sys').stderr)
time.sleep(60)
""")
        self.binary.chmod(0o700)
        self.cfg = dict(upstream_commit=runner.PIN, binary_sha256=runner.digest(self.binary),
                        endpoint="https://fixture.invalid/v1/responses", model="demo", user_model="sim",
                        retrieval_config="bm25", seed=11, prompt="fixed", tools=TOOLS,
                        harness=HARNESS, max_concurrency=3, budget_usd=10)

    @patch.dict(os.environ, {"UNRELATED_KEY": "secret"})
    @patch("grpc.channel_ready_future")
    @patch("grpc.insecure_channel")
    def test_one_process(self, channel, ready):
        with runner.agent_service(self.binary, "test", "demo", "fixed", Mock(), TOOLS, HARNESS) as start:
            with patch("runner.subprocess.Popen", wraps=runner.subprocess.Popen) as popen:
                config = dict(instructions="policy", tools=[dict(name="lookup")],
                              effects=TOOLS, history=[])
                for drift in [dict(tools=[dict(name="mutate")]), dict(effects={"lookup": "read"}),
                              dict(effects={"lookup": None})]:
                    with self.assertRaisesRegex(ValueError, "differ"):
                        start(dict(config, **drift))
                popen.assert_not_called()
                with ThreadPoolExecutor(1) as pool:
                    pool.submit(start, config).result()
                    with self.assertRaisesRegex(RuntimeError, "frozen concurrency"):
                        start(config)
                path = Path(popen.call_args.kwargs["env"]["TRIAL_CONFIG"])
                self.assertTrue(path.exists())
                start(config)
                self.assertFalse(path.exists())
                path = Path(popen.call_args.kwargs["env"]["TRIAL_CONFIG"])
                self.assertEqual(ready.call_count, 2)
                self.binary.write_text("tampered")
                with self.assertRaisesRegex(ValueError, "Binary mismatch"):
                    start(config)
                self.assertEqual(popen.call_count, 2)
        self.assertFalse(path.exists())
        self.assertEqual(channel.return_value.__exit__.call_count, 2)

    @patch.dict(os.environ, {}, clear=True)
    @patch("grpc.channel_ready_future")
    @patch("grpc.insecure_channel")
    def test_parallel_workers(self, channel, ready):
        config = dict(instructions="policy", tools=[dict(name="lookup")], effects=TOOLS, history=[])
        barrier = threading.Barrier(3, timeout=30)
        procs = []

        def work(start):
            for _ in range(3):
                start(config)
                barrier.wait()

        real = runner.subprocess.Popen

        def launch(*args, **kwargs):
            procs.append(real(*args, **kwargs))
            return procs[-1]

        with runner.agent_service(self.binary, "test", "demo", "fixed", Mock(), TOOLS, HARNESS,
                                  workers=3) as start:
            with patch("runner.subprocess.Popen", side_effect=launch):
                with ThreadPoolExecutor(3) as pool:
                    for job in [pool.submit(work, start) for _ in range(3)]:
                        job.result()
            self.assertEqual(len(procs), 9)
            # A retired trial never outlives its successor on the same worker.
            self.assertEqual(sum(p.poll() is None for p in procs), 3)
        self.assertTrue(all(p.poll() is not None for p in procs))

    @patch("runner.subprocess.check_output")
    def test_pin_and_scope(self, git):
        git.side_effect = [runner.PIN, "", runner.PIN, "", "wrong"]
        invalid = [dict(tools=t) for t in ({}, {" ": "read"}, {"*": "read"}, {"a": "generic"},
                                           ["lookup"], None)]
        invalid += [dict(harness=dict(HARNESS, **change)) for change in (
            dict(timeout_seconds=0), dict(max_retries=-1), dict(max_iterations=True),
            dict(tolerant=1), dict(extra=1), dict(prices=None),
            dict(prices=dict(input=1, cached_input=2, output=1)),
            dict(prices=dict(input=1, cached_input=0, output=float("nan"))))]
        invalid += [dict(max_concurrency=0), dict(budget_usd=0), dict(budget_usd=None)]
        for change in invalid:
            with self.assertRaises(ValueError, msg=change):
                runner.preflight(dict(self.cfg, **change), self.binary, self.root)
        args, fingerprint = runner.preflight(self.cfg, self.binary, self.root)
        self.assertEqual([args[k] for k in ("seed", "num_trials", "max_concurrency")],
                         [11, 4, 3])
        for key in ["task_set_name", "task_split_name", "task_ids", "num_tasks"]:
            self.assertIsNone(args[key])
        changed = runner.preflight(dict(self.cfg, seed=12), self.binary, self.root)
        self.assertNotEqual(fingerprint, changed[1])
        with self.assertRaises(ValueError):
            runner.preflight(self.cfg, self.binary, self.root)
        self.binary.write_text("modified")
        with self.assertRaises(ValueError):
            runner.preflight(self.cfg, self.binary, self.root)

    @patch("runner.subprocess.check_output", side_effect=[runner.PIN, ""] * 2)
    def test_offline_by_default(self, git):
        path = self.root / "plan.json"
        path.write_text(json.dumps(self.cfg))
        argv = ["runner.py", "--config", str(path), "--binary", str(self.binary),
                "--upstream", str(self.root)]
        with patch.object(sys, "argv", argv), patch.dict(sys.modules, {"tau2": None}):
            runner.main()
            argv.extend(["--execute", "--approved-sha256", "wrong"])
            with self.assertRaises(SystemExit):
                runner.main()

    @patch("runner.subprocess.check_output", side_effect=[runner.PIN, ""] * 4)
    @patch.dict(os.environ, {"HARNESS_API_KEY": "synthetic"})
    def test_aborted_run_has_no_score(self, git):
        path = self.root / "plan.json"
        path.write_text(json.dumps(self.cfg))
        _, fingerprint = runner.preflight(self.cfg, self.binary, self.root)
        seen = {}

        def register(start, pb, budget, timeout):
            seen.update(budget=budget, timeout=timeout)

        runs = [SimpleNamespace(task_id="a", trial=t, termination_reason="user_stop",
                                reward_info=SimpleNamespace(reward=1)) for t in range(4)]
        run_domain = Mock(return_value=SimpleNamespace(simulations=runs))
        modules = {
            "tau2": SimpleNamespace(__file__=str(self.root / "src" / "tau2" / "__init__.py")),
            "tau2.data_model": Mock(),
            "tau2.data_model.simulation": SimpleNamespace(TextRunConfig=SimpleNamespace),
            "tau2.runner": SimpleNamespace(run_domain=run_domain, get_tasks=lambda **_: [
                SimpleNamespace(id="a")]),
            "tau2.metrics": Mock(),
            "tau2.metrics.agent_metrics": SimpleNamespace(is_successful=lambda reward: reward == 1),
            "tau2.utils": Mock(),
            "tau2.utils.utils": SimpleNamespace(DATA_DIR=self.root),
            "harness.v1": SimpleNamespace(agent_pb2=Mock(), agent_pb2_grpc=Mock()),
            "adapter": SimpleNamespace(register=register),
        }
        argv = ["runner.py", "--config", str(path), "--binary", str(self.binary), "--upstream",
                str(self.root), "--execute", "--approved-sha256", fingerprint]
        with patch.object(sys, "argv", argv), patch.dict(sys.modules, modules), patch.object(
                sys, "path", list(sys.path)), patch("builtins.print") as output:
            runner.main()
            self.assertEqual(json.loads(output.call_args.args[0])["pass_1"], 1)
            self.assertEqual((seen["timeout"], seen["budget"].limit), (930, 10))
            run_domain.side_effect = lambda config: (
                seen["budget"].abort("budget exhausted"), SimpleNamespace(simulations=runs))[1]
            output.reset_mock()
            with self.assertRaisesRegex(SystemExit, "No score.*budget exhausted"):
                runner.main()
            self.assertEqual(json.loads(output.call_args.args[0])["limit_usd"], 10)

    def test_target_with_complete_coverage(self):
        cases = [str(i) for i in range(20)]
        runs = [SimpleNamespace(task_id=k, trial=t, termination_reason="user_stop",
                                reward_info=SimpleNamespace(reward=1))
                for k in cases for t in range(4)]
        def assess(records):
            return runner.assess(cases, records, lambda value: value == 1)
        runs[0].reward_info.reward = 0
        self.assertEqual(assess(runs), dict(passed=19, total=20, pass_4=.95, pass_1=79 / 80,
                                            infrastructure_errors=0, meets_target=True))
        runs[-1].reward_info.reward = 0
        self.assertFalse(assess(runs)["meets_target"])
        # A failed launch or a harness stop has no grade and still counts.
        broken = SimpleNamespace(**{**vars(runs[4]), "reward_info": None,
                                    "termination_reason": "infrastructure_error"})
        report = assess([*runs[:4], broken, *runs[5:]])
        self.assertEqual((report["passed"], report["infrastructure_errors"], report["pass_1"]),
                         (17, 1, 77 / 80))
        for bad in [[*runs, broken], runs[:-1], runs + [runs[0]], runs[4:], []]:
            with self.assertRaises(ValueError):
                assess(bad)
        for key, value in [("reward_info", None), ("reward_info", SimpleNamespace(reward=float("nan"))),
                           ("trial", 4), ("task_id", "extra"), ("termination_reason", "user_error")]:
            with self.assertRaises(ValueError):
                assess([SimpleNamespace(**{**vars(runs[0]), key: value}), *runs[1:]])

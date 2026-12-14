"""No upstream checkout, benchmark import or model calls required."""
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import Mock, patch

import runner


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
assert cfg["read_only_tools"] == ["lookup"]
assert os.environ['HARNESS_MODEL'] == 'demo'
assert 'UNRELATED_KEY' not in os.environ
print('gRPC listening on 127.0.0.1:55555', file=__import__('sys').stderr)
time.sleep(60)
""")
        self.binary.chmod(0o700)
        self.cfg = dict(upstream_commit=runner.PIN, binary_sha256=runner.digest(self.binary),
                        endpoint="https://fixture.invalid/v1/responses", model="demo", user_model="sim",
                        retrieval_config="bm25", seed=11, prompt="fixed", read_only_tools=["lookup"])

    @patch.dict(os.environ, {"UNRELATED_KEY": "secret"})
    @patch("grpc.channel_ready_future")
    @patch("grpc.insecure_channel")
    def test_one_process(self, channel, ready):
        with runner.agent_service(self.binary, "test", "demo", "fixed", Mock(), ["lookup"]) as start:
            with patch("runner.subprocess.Popen", wraps=runner.subprocess.Popen) as popen:
                config = dict(instructions="policy", tools=[dict(name="lookup")], history=[])
                with self.assertRaisesRegex(ValueError, "differ"):
                    start(dict(config, tools=[dict(name="mutate")]))
                popen.assert_not_called()
                with ThreadPoolExecutor(1) as pool:
                    pool.submit(start, config).result()
                    with self.assertRaisesRegex(RuntimeError, "one trial worker"):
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

    @patch("runner.subprocess.check_output")
    def test_pin_and_scope(self, git):
        git.side_effect = [runner.PIN, "", runner.PIN, "", "wrong"]
        for names in ([], ["lookup", "lookup"], [" "], ["*"], "*", None):
            with self.assertRaises(ValueError):
                runner.preflight(dict(self.cfg, read_only_tools=names), self.binary, self.root)
        args, fingerprint = runner.preflight(self.cfg, self.binary, self.root)
        self.assertEqual([args[k] for k in ("seed", "num_trials", "max_concurrency")],
                         [11, 4, 1])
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

    def test_target_with_complete_coverage(self):
        cases = [str(i) for i in range(20)]
        runs = [SimpleNamespace(task_id=k, trial=t, termination_reason="user_stop",
                                reward_info=SimpleNamespace(reward=1))
                for k in cases for t in range(4)]
        def assess(records):
            return runner.assess(cases, records, lambda value: value == 1)
        runs[0].reward_info.reward = 0
        self.assertEqual(assess(runs), dict(passed=19, total=20, pass_4=.95, meets_target=True))
        runs[-1].reward_info.reward = 0
        self.assertFalse(assess(runs)["meets_target"])
        for bad in [runs[:-1], runs + [runs[0]], runs[4:], []]:
            with self.assertRaises(ValueError):
                assess(bad)
        for key, value in [("reward_info", None), ("reward_info", SimpleNamespace(reward=float("nan"))),
                           ("trial", 4), ("task_id", "extra"), ("termination_reason", "user_error")]:
            with self.assertRaises(ValueError):
                assess([SimpleNamespace(**{**vars(runs[0]), key: value}), *runs[1:]])

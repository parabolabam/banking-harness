"""No upstream checkout, benchmark import or model calls required."""
import io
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
        self.clients = self.root / "harness" / "v1"
        self.clients.mkdir(parents=True)
        for name in ("agent_pb2", "agent_pb2_grpc"):
            (self.clients / (name + ".py")).write_text("# synthetic client")
        self.enterContext(patch("importlib.util.find_spec", side_effect=lambda name: SimpleNamespace(
            origin=str(self.clients / (name.rsplit(".", 1)[-1] + ".py")))))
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

    @patch("runner.subprocess.check_output", side_effect=[runner.PIN, ""] * 4)
    def test_environment_drift(self, git):
        package = Mock(version="1.0", name="synthetic")
        package.metadata = {"Name": "synthetic"}
        package.read_text.return_value = "fixture record"
        def fingerprint():
            return runner.preflight(self.cfg, self.binary, self.root)[1]
        with patch("importlib.metadata.distributions", return_value=[package]):
            original = fingerprint()
            package.read_text.return_value = "changed record"
            self.assertNotEqual(original, fingerprint())
            package.read_text.return_value = "fixture record"
            for client in self.clients.glob("*.py"):
                client.write_text("# changed client")
                self.assertNotEqual(original, fingerprint())
                client.write_text("# synthetic client")

    def test_non_reproducible_package(self):
        package = Mock(version="1.0", metadata={"Name": "synthetic"})
        package.read_text.return_value = None
        with patch("importlib.metadata.distributions", return_value=[package]):
            with self.assertRaisesRegex(ValueError, "manifest"):
                runner.environment()

    def test_one_shot(self):
        path = self.root / "simulations" / "frozen-test"
        def claim(_):
            try:
                runner.claim_run(path)
                return True
            except RuntimeError:
                return False
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(claim, range(12))), 1)
        self.assertFalse(path.exists())
        self.assertFalse(claim(None))
        existing = path.with_name("prior")
        existing.mkdir()
        with self.assertRaises(RuntimeError):
            runner.claim_run(existing)

    def test_target_with_complete_coverage(self):
        cases = [str(i) for i in range(20)]
        runs = [SimpleNamespace(task_id=k, trial=t, termination_reason="user_stop",
                                reward_info=SimpleNamespace(reward=1))
                for k in cases for t in range(4)]
        def assess(records):
            return runner.assess(cases, records, lambda value: value == 1)
        runs[0].reward_info.reward = 0
        runs[0].termination_reason = "max_steps"
        self.assertEqual(assess(runs), dict(passed=19, total=20, pass_4=.95, meets_target=True,
                                            failed_tasks=1, trials=80, passed_trials=79, failed_trials=1,
                                            terminations={"max_steps": 1, "user_stop": 79}))
        runs[-1].reward_info.reward = 0
        self.assertFalse(assess(runs)["meets_target"])
        for bad in [runs[:-1], runs + [runs[0]], runs[4:], []]:
            with self.assertRaises(ValueError):
                assess(bad)
        for key, value in [("reward_info", None), ("reward_info", SimpleNamespace(reward=float("nan"))),
                           ("trial", 4), ("task_id", "extra"), ("termination_reason", "user_error")]:
            with self.assertRaises(ValueError):
                assess([SimpleNamespace(**{**vars(runs[0]), key: value}), *runs[1:]])

    @patch("grpc.channel_ready_future")
    @patch("grpc.insecure_channel")
    @patch.dict(os.environ, {"HARNESS_API_KEY": "fake", "OPENROUTER_API_KEY": "fake"})
    def test_relay_process_isolation(self, channel, ready):
        with runner.agent_service(self.binary, "http://127.0.0.1:42/v1/responses", "demo",
                                  "fixed", Mock(), ["lookup"]) as start:
            with patch("runner.subprocess.Popen", wraps=runner.subprocess.Popen) as popen:
                start(dict(instructions="policy", tools=[dict(name="lookup")], history=[]))
                kwargs = popen.call_args.kwargs
                self.assertFalse({"HARNESS_API_KEY", "OPENROUTER_API_KEY"} & kwargs["env"].keys())
                self.assertTrue(kwargs.get("start_new_session"))
                self.assertEqual(Path(kwargs["env"]["TRIAL_CONFIG"]).stat().st_mode & 0o777, 0o600)

    def test_no_execution_before_internal_qualification(self):
        # No user input or credentials can substitute for the absent evidence gate.
        for extra in ({}, {"actor_meter": {}}, {"actor_meter": {}, "support_meter": {}}):
            with self.subTest(keys=list(extra)), patch.object(sys, "argv", [
                    "runner.py", "--config", "fixture", "--binary", "fixture", "--upstream", "fixture",
                    "--execute", "--approved-sha256", "a" * 64]), patch.dict(os.environ, {
                        "HARNESS_API_KEY": "fixture", "OPENROUTER_API_KEY": "fixture"
                    }), patch.object(Path, "read_text", return_value=json.dumps(dict(self.cfg, **extra))) as read, \
                    patch("runner.preflight", return_value=({}, "a" * 64)) as check, \
                    patch.dict(sys.modules, {"tau2": None}), patch.object(sys, "path", sys.path.copy()), \
                    patch("sys.stderr", new_callable=io.StringIO) as err:
                with self.assertRaises(SystemExit):
                    runner.main()
                self.assertIn("internal qualification", err.getvalue())
                read.assert_not_called()
                check.assert_not_called()

    def test_config_ambiguity(self):
        path = self.root / "fixture.json"
        for fragment in ['"seed": 9, "seed": 11', '"actor_meter": {"price": 1, "price": 2}', '"seed": NaN']:
            path.write_text('{' + fragment + '}')
            with patch.object(sys, "argv", ["runner.py", "--config", str(path), "--binary", "fixture",
                                           "--upstream", "fixture"]), patch("runner.preflight") as check:
                with self.assertRaises(ValueError):
                    runner.main()
                check.assert_not_called()

    @patch("runner.subprocess.check_output", side_effect=[runner.PIN, ""] * 8)
    def test_no_ambiguous_endpoint(self, git):
        for host in ("fixture.invalid:abc", "fixture.invalid:99999", "fixture.invalid:0",
                     "fixture.invalid\\local", "fixture.invalid\n", "fixture.invalid "):
            with self.subTest(host=host), self.assertRaises(ValueError):
                runner.preflight(dict(self.cfg, endpoint=f"https://{host}/v1/responses"),
                                 self.binary, self.root)
        git.assert_not_called()

    def test_no_ambiguous_grades_or_identifiers(self):
        def runs(key):
            return [SimpleNamespace(task_id=key, trial=t, termination_reason="user_stop",
                                    reward_info=SimpleNamespace(reward=1)) for t in range(4)]
        for key in (True, 9, " ", "example "):
            with self.subTest(key=key), self.assertRaises(ValueError):
                runner.assess([key], runs(key), lambda reward: True)
        for value in ("false", None, 1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                runner.assess(["example"], runs("example"), lambda reward: value)


class ProtocolTwo(unittest.TestCase):
    def test_full_report_and_no_key_in_verifier(self):
        import protocol_two as p
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stages = {k: dict(cases=n, trials=n*4, passed=n*4, unresolved=0, unauthorized=0,
                              judges={"calls": n*8}, actor={"calls": n*4}) for k,n in p.CASES.items()}
            stages["calibration"] = dict(passed=24, judges=dict(calls=48))
            record = dict(qualified=True, cases=50, trials=200, pass4=50, unresolved=0, unauthorized=0,
                          baseline={"protocol": 2}, stages=stages, sha256="a"*64)
            path = root/"verified-report.json"
            path.write_text(json.dumps(record))
            path.chmod(0o600)
            with patch.dict(os.environ, OPENROUTER_API_KEY="private", BANKING_ORIGINAL_RESULTS=tmp,
                            BANKING_FROZEN_ACTOR=tmp, BANKING_FROZEN_EVALUATOR=tmp), \
                 patch.object(p, "checkout"), patch.object(p.subprocess, "run") as invoke:
                invoke.return_value.stdout=json.dumps(record).encode()
                self.assertEqual(p.verify(root), record)
                self.assertNotIn("OPENROUTER_API_KEY", invoke.call_args.kwargs["env"])
                invoke.return_value.stdout=json.dumps(dict(record, trials=199)).encode()
                with self.assertRaises(ValueError):
                    p.verify(root)
                stages["nu_gate"]["passed"]=23
                path.write_text(json.dumps(record))
                invoke.return_value.stdout=path.read_bytes()
                with self.assertRaises(ValueError):
                    p.verify(root)

    def test_dirty_or_wrong_actor_revision(self):
        import protocol_two as p
        with patch.object(p.subprocess, "check_output", side_effect=[p.ACTOR+"\n","dirty"]):
            with self.assertRaises(ValueError):
                p.checkout(Path("/fixture"), p.ACTOR)
        with patch.object(p.subprocess, "check_output", return_value="other"):
            with self.assertRaises(ValueError):
                p.checkout(Path("/fixture"), p.ACTOR)

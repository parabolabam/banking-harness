"""Offline preflight by default. Never import the benchmark during preflight."""
import argparse
import hashlib
import json
import math
import shutil
import os
import re
import selectors
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.parse import urlsplit

PIN = "fc0055dc4e0a316c3f83133267fbd6faaa770992"
FIELDS = {"upstream_commit", "binary_sha256", "endpoint", "model", "prompt",
          "user_model", "retrieval_config", "seed", "tools", "harness",
          "max_concurrency", "budget_usd"}
INHERITED = ("PATH", "SSL_CERT_FILE", "SSL_CERT_DIR", "HARNESS_API_KEY",
             "HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy")


def _address(proc, timeout=15):
    deadline = time.monotonic() + timeout
    line = b""
    with selectors.DefaultSelector() as selector:
        selector.register(proc.stderr, selectors.EVENT_READ)
        while len(line) < 512 and selector.select(max(0, deadline - time.monotonic())):
            chunk = os.read(proc.stderr.fileno(), 512)
            if not chunk:
                break
            line += chunk
            if b"\n" in line:
                match = re.fullmatch(rb"gRPC listening on (127\.0\.0\.1:[0-9]+)",
                                     line.partition(b"\n")[0])
                if match:
                    return match[1].decode()
                break
    raise RuntimeError("Missing or invalid loopback startup address")


def _stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


@contextmanager
def agent_service(binary: Path, endpoint, model, prompt, pb_grpc, effects, harness,
                  workers=1, expected_digest=None):
    """Give each worker thread its own process. A new trial retires the prior one."""
    import grpc

    _effects(effects)
    active = {}
    lock = threading.Lock()
    # A concurrent fork would inherit a writable executable and fail with ETXTBSY.
    launch = threading.Lock()
    frozen_digest = expected_digest or digest(binary)

    def retire():
        """Release this worker's slot and any slot left by a finished worker."""
        current = threading.current_thread()
        with lock:
            stale = [active.pop(t) for t in list(active) if t is current or not t.is_alive()]
            fresh = None
            if len(active) < workers:
                fresh = active[current] = ExitStack()
        _close(stale)
        if fresh is None:
            raise RuntimeError("More trial workers than the frozen concurrency")
        return fresh

    def start_trial(config):
        if config["effects"] != effects or {t["name"] for t in config["tools"]} != set(effects):
            raise ValueError("Tools or effects differ from the frozen declarations")
        stack = retire()
        directory = stack.enter_context(tempfile.TemporaryDirectory())
        path = Path(directory) / "trial.json"
        policy = config["instructions"]
        path.write_text(json.dumps(dict(config, harness=harness,
                                        instructions=prompt + "\n\n" + policy)))
        env = {k: os.environ[k] for k in INHERITED if k in os.environ}
        env.update(TRIAL_CONFIG=str(path), HARNESS_ENDPOINT=endpoint, HARNESS_MODEL=model)
        executable = Path(directory) / "trial-service"
        with launch:
            shutil.copyfile(binary, executable)
            if digest(executable) != frozen_digest:
                raise ValueError("Binary mismatch at trial startup")
            executable.chmod(0o500)
            proc = stack.enter_context(subprocess.Popen(
                [str(executable)], env=env, cwd=directory, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE))
        stack.callback(_stop, proc)
        address = _address(proc)
        # Drain without recording possible prompt or customer data.
        threading.Thread(target=lambda: _drain(proc.stderr), daemon=True).start()
        channel = stack.enter_context(grpc.insecure_channel(
            address, options=[("grpc.enable_http_proxy", 0)]))
        grpc.channel_ready_future(channel).result(timeout=5)
        return pb_grpc.AgentStub(channel).Step

    try:
        yield start_trial
    finally:
        _close(active.values())


def _close(stacks):
    """Close every stack even if one of them fails."""
    with ExitStack() as closing:
        for stack in stacks:
            closing.callback(stack.close)


def _drain(pipe):
    while pipe.read(8192):
        pass


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _effects(tools):
    if not isinstance(tools, dict) or not tools or any(
            not n.strip() or n.strip() != n or "*" in n or e not in ("read", "write")
            for n, e in tools.items()):
        raise ValueError("Expected explicit tool names mapped to read or write")


def _number(value, minimum, kinds=(int,)):
    return type(value) in kinds and math.isfinite(value) and value >= minimum


def _harness(settings):
    minimum = dict(timeout_seconds=1, max_iterations=1, max_tool_calls=1, max_output_tokens=1,
                   max_tool_corrections=0, max_retries=0, max_output_retries=0)
    if not isinstance(settings, dict) or set(settings) != {
            *minimum, "tolerant", "reasoning_effort", "prices"}:
        raise ValueError("Unexpected harness settings")
    prices = settings["prices"]
    if (any(not _number(settings[k], low) for k, low in minimum.items())
            or type(settings["tolerant"]) is not bool
            or not isinstance(settings["reasoning_effort"], str)
            or not isinstance(prices, dict) or set(prices) != {"input", "cached_input", "output"}
            or any(not _number(p, 0, (int, float)) for p in prices.values())
            or prices["cached_input"] > prices["input"] or prices["output"] <= 0):
        raise ValueError("Invalid harness settings")


def preflight(config, binary, upstream):
    if set(config) != FIELDS or type(config["seed"]) is not int:
        raise ValueError("Unexpected frozen configuration")
    _effects(config["tools"])
    _harness(config["harness"])
    if not _number(config["max_concurrency"], 1) or not _number(
            config["budget_usd"], 0, (int, float)) or config["budget_usd"] == 0:
        raise ValueError("Expected positive concurrency and budget")
    strings = FIELDS - {"seed", "tools", "harness", "max_concurrency", "budget_usd"}
    if any(not isinstance(config[k], str) or not config[k].strip() for k in strings):
        raise ValueError("Missing frozen input")
    endpoint = urlsplit(config["endpoint"])
    if (endpoint.scheme != "https" or not endpoint.hostname or endpoint.username is not None
            or endpoint.query or endpoint.fragment or not endpoint.path.endswith("/v1/responses")):
        raise ValueError("Expected HTTPS /v1/responses without credentials, query or fragment")
    if config["binary_sha256"] != digest(binary):
        raise ValueError("Binary mismatch")
    def git(*args):
        return subprocess.check_output(["git", "-C", str(upstream), *args],
                                       text=True, timeout=30).strip()
    if (config["upstream_commit"] != PIN or git("rev-parse", "HEAD") != PIN
            or git("status", "--porcelain", "--untracked-files=all")):
        raise ValueError("Expected clean upstream checkout at " + PIN)
    options = dict(domain="banking_knowledge", agent="banking_harness", user="user_simulator",
                   num_trials=4, seed=config["seed"], max_concurrency=config["max_concurrency"],
                   llm_agent=config["model"], llm_user=config["user_model"],
                   task_split_name=None, task_set_name=None, task_ids=None, num_tasks=None,
                   retrieval_config=config["retrieval_config"], max_retries=0,
                   auto_resume=False, auto_review=False)
    record = dict(config=config, options=options, runner=digest(Path(__file__)),
                  adapter=digest(Path(__file__).with_name("adapter.py")),
                  budget=digest(Path(__file__).with_name("budget.py")))
    return options, hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()


def assess(task_ids, simulations, is_successful):
    """Check the complete Cartesian product before computing observed Pass^4.

    A trial that the harness or its provider failed counts as a failure. The
    upstream metrics drop such trials, which would flatter an unreliable agent.
    """
    scores = {key: {} for key in task_ids}
    infrastructure = 0
    if not scores or len(scores) != len(task_ids) or any(not k for k in scores):
        raise ValueError("Invalid expected task set")
    for run in simulations:
        if (run.task_id not in scores or type(run.trial) is not int
                or run.trial not in range(4) or run.trial in scores[run.task_id]):
            raise ValueError("Unexpected or duplicate repetition")
        if run.termination_reason == "infrastructure_error":
            scores[run.task_id][run.trial] = False
            infrastructure += 1
            continue
        if run.termination_reason not in {"user_stop", "agent_stop", "max_steps",
                                          "too_many_errors", "context_window_exceeded"}:
            raise ValueError("Unresolved termination requires review")
        reward = getattr(run.reward_info, "reward", None)
        if type(reward) not in (int, float) or not math.isfinite(reward) or not 0 <= reward <= 1:
            raise ValueError("Missing or invalid grade")
        scores[run.task_id][run.trial] = is_successful(reward)
    if any(len(trials) != 4 for trials in scores.values()):
        raise ValueError("Incomplete trial coverage")
    passed = sum(all(trials.values()) for trials in scores.values())
    total = len(scores)
    successes = sum(sum(trials.values()) for trials in scores.values())
    return dict(passed=passed, total=total, pass_4=passed / total,
                pass_1=successes / (4 * total), infrastructure_errors=infrastructure,
                meets_target=100 * passed >= 95 * total)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "config", "upstream"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--approved-sha256")
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text())
    options, fingerprint = preflight(cfg, args.binary, args.upstream)
    if not args.execute:
        print("Offline preflight SHA-256", fingerprint)
        return
    if args.approved_sha256 != fingerprint or not os.getenv("HARNESS_API_KEY"):
        parser.error("Execution requires approved fingerprint and HARNESS_API_KEY")

    source = args.upstream.resolve() / "src"
    sys.path.insert(0, str(source))
    import tau2
    if (source / "tau2") != Path(tau2.__file__).resolve().parent:
        raise RuntimeError("Unexpected tau2 package")
    from tau2.data_model.simulation import TextRunConfig
    from tau2.runner import run_domain, get_tasks
    from tau2.metrics.agent_metrics import is_successful
    from tau2.utils.utils import DATA_DIR
    from harness.v1 import agent_pb2 as pb, agent_pb2_grpc as pb_grpc
    from adapter import register
    from budget import Budget

    budget = Budget(cfg["budget_usd"], cfg["harness"]["prices"])
    with agent_service(args.binary, cfg["endpoint"], cfg["model"], cfg["prompt"],
                       pb_grpc, cfg["tools"], cfg["harness"], cfg["max_concurrency"],
                       cfg["binary_sha256"]) as start:
        # The harness must report its own deadline before the RPC gives up.
        register(start, pb, budget, cfg["harness"]["timeout_seconds"] + 30)
        config = TextRunConfig(**options, save_to="frozen-" + fingerprint)
        if any(getattr(config, k) != v for k, v in options.items()):
            raise RuntimeError("Upstream changed frozen options")
        if (DATA_DIR / "simulations" / config.save_to).exists():
            raise RuntimeError("Refusing to rerun a prior acceptance plan")
        expected = [t.id for t in get_tasks(task_set_name=config.domain, task_split_name=None)]
        results = run_domain(config)
    print(json.dumps(budget.report(), sort_keys=True))
    if budget.reason:
        raise SystemExit("No score. Run aborted: " + budget.reason)
    report = assess(expected, results.simulations, is_successful)
    print(json.dumps(report, sort_keys=True))
    if not report["meets_target"]:
        raise SystemExit("Pass^4 below target")


if __name__ == "__main__":
    main()

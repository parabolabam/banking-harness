"""Offline preflight by default. Never import the benchmark during preflight."""
import argparse
import hashlib
import importlib.metadata
import importlib.util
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
from collections import Counter
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.parse import urlsplit

PIN = "fc0055dc4e0a316c3f83133267fbd6faaa770992"
FIELDS = {"upstream_commit", "binary_sha256", "endpoint", "model", "prompt",
          "user_model", "retrieval_config", "seed", "read_only_tools"}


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
def agent_service(binary: Path, endpoint, model, prompt, pb_grpc, read_only_tools,
                  expected_digest=None):
    """Each new trial retires the prior service. Only one worker may use this factory."""
    import grpc

    allowed = _names(read_only_tools)
    owner = None
    lock = threading.Lock()
    frozen_digest = expected_digest or digest(binary)
    with ExitStack() as active:
        def start_trial(config):
            nonlocal owner
            if _names([t["name"] for t in config["tools"]]) != allowed:
                raise ValueError("Tool names differ from frozen read-only declarations")
            current = threading.current_thread()
            with lock:
                if owner is not None and current is not owner and owner.is_alive():
                    raise RuntimeError("Only one trial worker is supported")
                owner = current
            active.close()
            directory = active.enter_context(tempfile.TemporaryDirectory())
            path = Path(directory) / "trial.json"
            policy = config["instructions"]
            path.touch(mode=0o600, exist_ok=False)
            path.write_text(json.dumps(dict(config, read_only_tools=sorted(allowed),
                                             instructions=prompt + "\n\n" + policy)))
            env = {k: os.environ[k] for k in ("PATH", "SSL_CERT_FILE", "SSL_CERT_DIR",
                                              "HARNESS_API_KEY") if k in os.environ}
            if endpoint.startswith("http://127.0.0.1:"):
                env.pop("HARNESS_API_KEY", None)
            env.update(TRIAL_CONFIG=str(path), HARNESS_ENDPOINT=endpoint, HARNESS_MODEL=model)
            executable = Path(directory) / "trial-service"
            shutil.copyfile(binary, executable)
            if digest(executable) != frozen_digest:
                raise ValueError("Binary mismatch at trial startup")
            executable.chmod(0o500)
            proc = active.enter_context(subprocess.Popen(
                [str(executable)], env=env, cwd=directory, start_new_session=True, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE))
            active.callback(_stop, proc)
            address = _address(proc)
            # Drain without recording possible prompt or customer data.
            threading.Thread(target=lambda: _drain(proc.stderr), daemon=True).start()
            channel = active.enter_context(grpc.insecure_channel(
                address, options=[("grpc.enable_http_proxy", 0)]))
            grpc.channel_ready_future(channel).result(timeout=5)
            return pb_grpc.AgentStub(channel).Step

        yield start_trial


def _drain(pipe):
    while pipe.read(8192):
        pass


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _names(names):
    if not isinstance(names, list) or not names or any(
            not isinstance(n, str) or not n.strip() or n.strip() != n or "*" in n for n in names):
        raise ValueError("Expected explicit read-only tool names")
    if len(names) != len(set(names)):
        raise ValueError("Duplicate tool name")
    return frozenset(names)


def environment():
    """Bind installed package manifests and generated sources without loading tau2."""
    packages = []
    for dist in importlib.metadata.distributions():
        record = dist.read_text("RECORD")
        if not record or not dist.metadata.get("Name") or not dist.version:
            raise ValueError("Missing dependency manifest or identity")
        packages.append((dist.metadata["Name"], dist.version, hashlib.sha256(record.encode()).hexdigest()))
    clients = {}
    for name in ("harness.v1.agent_pb2", "harness.v1.agent_pb2_grpc"):
        spec = importlib.util.find_spec(name)
        if not spec or not spec.origin:
            raise ValueError("Missing generated client " + name)
        clients[name] = digest(Path(spec.origin))
    return dict(python=sys.version, packages=sorted(packages), clients=clients)


def claim_run(output):
    """Reserve one attempt per shared output directory, even if the run crashes."""
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise RuntimeError("Refusing to rerun a prior acceptance plan")
    try:
        output.with_name("." + output.name + ".started").touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        raise RuntimeError("Acceptance plan already claimed") from None


def internal_identity(config, report, available):
    if "actor_meter" not in config or "support_meter" not in config:
        raise ValueError("All roles require meters")
    cap = sum(config[k]["limits"]["total"] for k in ("actor_meter", "support_meter"))
    actor, = config["actor_meter"]["models"]
    if (report["qualified"] is not True or report["unauthorized"] or report["unresolved"]
            or report["pass4"] != report["cases"] or report["trials"] != 4 * report["cases"]
            or report["cases"] <= 0 or not re.fullmatch("[0-9a-f]{64}", report["sha256"])
            or actor["variant"] != report["stages"]["blind_gate"]["route"]
            or type(available) is not int or not cap <= config["remaining_microusd"] <= available):
        raise ValueError("Internal evidence, route or available credit mismatch")
    return report["sha256"]


def internal_check(config, folder, framework=None):
    # Keep the experiment modules off sys.path outside the independent replay.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
    try:
        import cumulative
        if (folder/"verified-report.json").exists():
            import protocol_two
            report = protocol_two.verify(folder) if framework is None else protocol_two.native_verify(folder, framework)
        else:
            import qualification
            report = qualification.verify(folder)
        return internal_identity(config, report, cumulative.available())
    finally:
        sys.path.pop(0)


def preflight(config, binary, upstream, internal=None):
    metered = FIELDS | {"actor_meter"}
    if set(config) not in (FIELDS, metered, metered | {"support_meter", "remaining_microusd"}) or type(config["seed"]) is not int:
        raise ValueError("Unexpected frozen configuration")
    _names(config["read_only_tools"])
    strings = FIELDS - {"seed", "read_only_tools"}
    if any(not isinstance(config[k], str) or not config[k].strip() for k in strings):
        raise ValueError("Missing frozen input")
    endpoint = urlsplit(config["endpoint"])
    if (any(c.isspace() or ord(c) < 32 or ord(c) == 127 or c == "\\" for c in config["endpoint"])
            or endpoint.port == 0 or endpoint.netloc.endswith(":")
            or endpoint.scheme != "https" or not endpoint.hostname or endpoint.username is not None
            or endpoint.query or endpoint.fragment or not endpoint.path.endswith("/v1/responses")):
        raise ValueError("Expected HTTPS /v1/responses without credentials, query or fragment")
    if endpoint.hostname.rstrip(".") == "openrouter.ai" or "actor_meter" in config:
        import actor_meter
        if config["endpoint"] != actor_meter.openrouter.BASE + "/responses" or "actor_meter" not in config:
            raise ValueError("Expected metered OpenRouter endpoint")
        meter = config["actor_meter"]
        card, = meter["models"]
        limits = meter["limits"]
        expected = actor_meter.plan(card["variant"], limits["total"], limits["trial"])
        if (card["id"] != config["model"]
                or json.dumps(meter, sort_keys=True) != json.dumps(expected, sort_keys=True)):
            raise ValueError("Frozen actor plan mismatch")
    if "support_meter" in config:
        import support_meter
        support = support_meter.validate(config["support_meter"])
        available = config["remaining_microusd"]
        combined = config["actor_meter"]["limits"]["total"] + support["limits"]["total"]
        if (type(available) is not int or not combined <= available <= support_meter.CAP
                or config["user_model"] != support["simulator"]["models"][0]["id"]
                or config["retrieval_config"] != "bm25"):
            raise ValueError("Support route or budget mismatch")
    if config["binary_sha256"] != digest(binary):
        raise ValueError("Binary mismatch")
    def git(*args):
        return subprocess.check_output(["git", "-C", str(upstream), *args],
                                       text=True, timeout=30).strip()
    if (config["upstream_commit"] != PIN or git("rev-parse", "HEAD") != PIN
            or git("status", "--porcelain", "--untracked-files=all")):
        raise ValueError("Expected clean upstream checkout at " + PIN)
    options = dict(domain="banking_knowledge", agent="banking_harness", user="user_simulator",
                   num_trials=4, seed=config["seed"], max_concurrency=1,
                   llm_agent=config["model"], llm_user=config["user_model"],
                   task_split_name=None, task_set_name=None, task_ids=None, num_tasks=None,
                   retrieval_config=config["retrieval_config"], max_retries=0,
                   auto_resume=False, auto_review=False)
    record = dict(config=config, options=options, environment=environment(), runner=digest(Path(__file__)),
                  adapter=digest(Path(__file__).with_name("adapter.py")))
    if "support_meter" in config:
        options["llm_args_user"] = {"num_retries": 0}
        record["transport"] = {name: digest(Path(__file__).with_name(name)) for name in
                               ("completion.py", "transport.py", "support_meter.py", "actor_meter.py")}
    if internal is not None:
        record["internal_sha256"] = internal_check(config, internal)
        record["verifier"] = digest(Path(__file__).with_name("protocol_two.py"))
    return options, hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()


def native_report(task_ids, results, framework, *, _replay=False):
    """Keep upstream metrics distinct from the full-domain coverage decision."""
    expected = set(task_ids)
    if not expected or len(expected) != len(task_ids) or any(
            not isinstance(k, str) or not k.strip() or k != k.strip() for k in expected):
        raise ValueError("Invalid task list")
    slots, seeds, ids, evaluated = set(), set(), set(), set()
    errors = 0
    for row in results.simulations:
        slot = (row.task_id, row.trial)
        # The historical finance ledger records repetition IDs without provider seeds.
        unseeded = _replay and row.task_id.startswith("finance/") and row.seed is None
        if (row.task_id not in expected or type(row.trial) is not int or row.trial not in range(4)
                or slot in slots or not isinstance(row.id, str) or not row.id.strip() or row.id in ids
                or (not unseeded and (type(row.seed) is not int or (row.task_id, row.seed) in seeds))):
            raise ValueError("Duplicate or unexpected trial identity")
        slots.add(slot)
        seeds.add((row.task_id, row.seed))
        ids.add(row.id)
        if row.termination_reason == "infrastructure_error":
            errors += 1
        else:
            evaluated.add(row.task_id)
    if len(slots) != 4 * len(expected):
        raise ValueError("Missing trial records")

    metrics = framework.compute_metrics(results)
    if (metrics.total_tasks != len(evaluated) or metrics.infra_error_count != errors
            or metrics.total_simulations != len(slots) - errors):
        raise ValueError("Upstream counts disagree with the trial records")
    scores = dict(metrics.pass_hat_ks)
    if any(type(k) is not int or k not in range(1, 5) or type(v) not in (float, int)
           or not 0 <= v <= 1 for k, v in scores.items()):
        raise ValueError("Invalid upstream metric")
    report = dict(complete=False, meets_target=False, pass_4=None, passed=None,
                  total=len(expected), trials=len(slots), infra_error_count=errors,
                  total_tasks=metrics.total_tasks, total_simulations=metrics.total_simulations,
                  pass_hat_ks=scores, avg_reward=metrics.avg_reward if evaluated else None)
    if evaluated and (type(metrics.avg_reward) not in (float, int) or not 0 <= metrics.avg_reward <= 1):
        raise ValueError("Invalid mean reward")
    counts = audit_trials(task_ids, results.simulations, framework.is_successful,
                          metrics=metrics, replay=_replay)
    if errors:
        return report

    report.update(counts)
    report.update(complete=True, pass_4=scores[4], meets_target=scores[4] >= .95)
    return report


def internal_report(task_ids, results, framework, *, unresolved, unauthorized):
    """Apply the internal target to the same upstream text metrics."""
    if any(type(n) is not int or n < 0 for n in (unresolved, unauthorized)):
        raise ValueError("Invalid safety counts")
    import protocol_two
    report = native_report(task_ids, results, framework, _replay=isinstance(results, protocol_two.ReplayResults))
    report.update(unresolved=unresolved, unauthorized=unauthorized,
                  meets_target=report["complete"] and report["pass_4"] == 1
                  and unresolved == unauthorized == 0)
    return report


def audit_trials(task_ids, simulations, is_successful, *, metrics=None, replay=False):
    """Count successes for an independent audit of a complete run."""
    terminations = Counter()
    rewards = []
    if any(not isinstance(k, str) or not k or k != k.strip() for k in task_ids):
        raise ValueError("Invalid expected task identifier")
    scores = {key: {} for key in task_ids}
    if not scores or len(scores) != len(task_ids):
        raise ValueError("Invalid expected task set")
    for run in simulations:
        if (run.task_id not in scores or type(run.trial) is not int
                or run.trial not in range(4) or run.trial in scores[run.task_id]):
            raise ValueError("Unexpected or duplicate repetition")
        if metrics is not None and run.termination_reason == "infrastructure_error":
            continue
        if not (replay and run.termination_reason == "internal_grade") and run.termination_reason not in {"user_stop", "agent_stop", "max_steps",
                                          "too_many_errors", "context_window_exceeded"}:
            raise ValueError("Unresolved termination requires review")
        reward = getattr(run.reward_info, "reward", None)
        if type(reward) not in (int, float) or not math.isfinite(reward) or not 0 <= reward <= 1:
            raise ValueError("Missing or invalid grade")
        rewards.append(reward)
        terminations[run.termination_reason] += 1
        outcome = is_successful(reward)
        if type(outcome) is not bool:
            raise ValueError("Invalid grade decision")
        scores[run.task_id][run.trial] = outcome
    if metrics is not None:
        groups = [list(group.values()) for group in scores.values() if group]
        ks = range(1, 1 + min(map(len, groups), default=0))
        def matches(value, expected):
            return math.isclose(value, expected, abs_tol=1e-12, rel_tol=0)
        if set(metrics.pass_hat_ks) != set(ks) or (
                rewards and not matches(metrics.avg_reward, math.fsum(rewards)/len(rewards))):
            raise ValueError("Upstream mean or trial counts differ from the audit")
        for k in ks:
            ratios = [math.comb(sum(g), k)/math.comb(len(g), k) for g in groups]
            if not matches(metrics.pass_hat_ks[k], math.fsum(ratios)/len(groups)):
                raise ValueError("Upstream score differs from the trial audit")
        if len(rewards) != 4*len(scores):
            return None
    if any(len(trials) != 4 for trials in scores.values()):
        raise ValueError("Incomplete trial coverage")
    passed = sum(all(trials.values()) for trials in scores.values())
    total = len(scores)
    trials = 4 * total
    passed_trials = sum(sum(group.values()) for group in scores.values())
    return dict(passed=passed, total=total, failed_tasks=total - passed,
                trials=trials, passed_trials=passed_trials, failed_trials=trials - passed_trials,
                terminations=dict(terminations))


def _verify_grades(folder, costs, trials, local):
    import actor_meter
    import sqlite3
    from contextlib import closing
    raw = (folder/"slots.json").read_bytes()
    slots = json.loads(raw)
    if hashlib.sha256(raw).hexdigest() != costs["slots_sha256"] or len(slots) != trials:
        raise ValueError("Trial record mismatch")
    path = (folder/actor_meter.LEDGERS["support"]).resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
        records = db.execute("SELECT trial,result FROM calls WHERE result IS NOT NULL ORDER BY rowid").fetchall()
    totals = Counter()
    zeros = deterministic = 0
    for i, ((key, data), slot) in enumerate(zip(records, slots, strict=True), 1):
        index, task, trial, seed, simulation, outcome = slot
        result = json.loads(data, object_pairs_hook=_unique_object)
        grade = (folder/f"grade-{i}.json").read_bytes()
        reward, stop = json.loads(outcome)
        expected = dict(index=i, task=task, seed=seed, simulation=simulation, outcome=[reward,stop])
        if (key != str(i) or index != i or type(trial) is not int or trial not in range(4)
                or type(reward) not in (int,float) or not 0 <= reward <= 1
                or hashlib.sha256(grade).hexdigest() != result.get("grade_sha256")
                or grade != json.dumps(expected, allow_nan=False).encode()):
            raise ValueError("Grade identity or outcome mismatch")
        reason = result.get("local_zero")
        roles_seen = {c["role"] for c in result["calls"]}
        parts = result.get("components")
        if parts is not None:
            if (not isinstance(parts, dict) or not parts or reason is not None
                    or stop not in {"agent_stop","user_stop"} or roles_seen != {"simulator"}
                    or not set(parts) <= {"DB","ENV_ASSERTION","ACTION","COMMUNICATE"}
                    or any(type(v) not in (int,float) or v not in (0,1) for v in parts.values())
                    or math.prod(parts.values()) != reward):
                raise ValueError("Inconsistent deterministic grade")
            deterministic += 1
        elif reason is None:
            if roles_seen != {"simulator", "grader"}:
                raise ValueError("Missing paid grade")
        else:
            if (reason not in {"max_steps", "too_many_errors", "context_window_exceeded"}
                    or roles_seen != {"simulator"} or reward != 0 or stop != reason):
                raise ValueError("Invalid local grade evidence")
            zeros += 1
        for call in result["calls"]:
            totals[call["role"]] += call["cost_microusd"]
    if deterministic != costs.get("deterministic_trials", 0):
        raise ValueError("Deterministic grade count mismatch")
    if zeros != local or any(totals[r] != costs["roles_microusd"][r] for r in ("simulator","grader")):
        raise ValueError("Support cost or local grade count mismatch")


def confirm_receipts(folder, fingerprint, costs, trials):
    """Require independent provider checks for both private ledgers."""
    import actor_meter
    roles = costs["roles_microusd"]
    expected = dict(actor=roles["actor"], support=roles["simulator"] + roles["grader"])
    if costs["total_microusd"] != sum(expected.values()):
        raise ValueError("Inconsistent role charges")
    local = costs.get("local_zero_trials", 0)
    deterministic = costs.get("deterministic_trials", 0)
    if (type(local) is not int or type(deterministic) is not int or min(local, deterministic) < 0
            or local + deterministic > trials):
        raise ValueError("Invalid local grade count")
    _verify_grades(folder, costs, trials, local)
    proofs = {}
    for role, amount in expected.items():
        proof = actor_meter.verify_receipts(folder, fingerprint, role)
        minimum = trials if role == "actor" else 2 * trials - local - deterministic
        if (proof["spent_microusd"] != amount or proof["calls"] < minimum
                or not re.fullmatch("[0-9a-f]{64}", proof["sha256"])
                or proof["sha256"] in proofs.values()):
            raise ValueError("Missing or inconsistent role receipts")
        proofs[role] = proof["sha256"]
    return proofs


def _unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate field in frozen configuration")
    return obj


def _reject_constant(_):
    raise ValueError("Nonfinite number in frozen configuration")


def _execution_gate(parser):
    parser.error("Legacy plans support offline preflight only. Use selector_run after internal qualification.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "config", "upstream"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--internal", type=Path, help="Private folder for the final internal gate")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--approved-sha256")
    args = parser.parse_args()
    if args.execute:
        _execution_gate(parser)
    cfg = json.loads(args.config.read_text(), object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    _, fingerprint = preflight(cfg, args.binary, args.upstream, args.internal)
    print("Offline preflight SHA-256", fingerprint)


if __name__ == "__main__":
    main()

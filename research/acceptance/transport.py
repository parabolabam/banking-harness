"""Bind the serial text runner to the actor, simulator and grader ledgers."""
from contextlib import contextmanager, ExitStack
import hashlib
import json
import math
import threading

from completion import complete


_active = threading.Lock()


def _config(config):
    if (type(config.max_concurrency) is not int or config.max_concurrency != 1
            or type(config.num_trials) is not int or config.num_trials != 4
            or type(config.max_retries) is not int or config.max_retries != 0
            or config.auto_resume is not False or config.auto_review is not False):
        raise ValueError("Expected a fresh serial run with four trials and no retries")


def _outcome(simulation, grade):
    reward = grade.reward
    if type(reward) not in (float, int) or not math.isfinite(reward) or not 0 <= reward <= 1:
        raise ValueError("Invalid grade")
    return json.dumps([reward, simulation.termination_reason], allow_nan=False)


def _basis(task):
    return json.dumps(getattr(getattr(task, "evaluation_criteria", None), "reward_basis", None),
                      allow_nan=False)


def _grade_signature(grade):
    return json.dumps([getattr(grade, "reward_basis", None), getattr(grade, "reward_breakdown", None),
                       bool(getattr(grade, "nl_assertions", None))],
                      sort_keys=True, allow_nan=False)


def local_components(task, grade):
    """Require exact agreement between the declared criteria and the evaluator."""
    declared = getattr(getattr(task, "evaluation_criteria", None), "reward_basis", None)
    actual = getattr(grade, "reward_basis", None)
    parts = getattr(grade, "reward_breakdown", None)
    if (getattr(grade, "nl_assertions", None) or not declared or actual != declared or len(declared) != len(set(declared))
            or not isinstance(parts, dict) or set(parts) != set(declared)
            or not set(parts) <= {"DB","ENV_ASSERTION","ACTION","COMMUNICATE"}
            or any(type(v) not in (int,float) or v not in (0,1) for v in parts.values())
            or type(grade.reward) not in (int,float) or math.prod(parts.values()) != grade.reward):
        raise ValueError("Unverified deterministic grade")
    return dict(parts)


class _Binding:
    def __init__(self, actor, meter, config, tasks):
        _config(config)
        if (not tasks or len(set(tasks)) != len(tasks)
                or any(not isinstance(t, str) or not t.strip() or t != t.strip() for t in tasks)):
            raise ValueError("Invalid task denominator")
        self.config = config
        self.actor = actor
        self.meter = meter
        self.tasks = set(tasks)
        self.owner = self.task = self.role = None
        self.failed = self.closed = self.graded = False
        self.slots = {}
        self.evaluations = 0
        self.declarations = {}
        self.signatures = {}
        self.seeds = set()
        self.lock = threading.Lock()

    def _check(self):
        if self.failed or self.closed or self.owner is not threading.current_thread():
            self.failed = True
            raise RuntimeError("No active serial trial on this worker")

    def trial(self, function, config, task, **kwargs):
        if not self.lock.acquire(blocking=False):
            self.failed = True
            raise RuntimeError("Concurrent trials are disabled")
        try:
            _config(config)
            seed = kwargs.get("seed")
            if (self.failed or self.closed or config is not self.config or task.id not in self.tasks
                    or type(seed) is not int or (task.id, seed) in self.seeds
                    or sum(t == task.id for t, _ in self.seeds) >= 4
                    or kwargs.get("auto_review") or kwargs.get("hallucination_feedback") is not None):
                raise ValueError("Unexpected trial or retry")
            self.seeds.add((task.id, seed))
            self.seed = seed
            self.owner, self.task = threading.current_thread(), task
            self.graded = False
            self.declared = _basis(task)
            self.index = len(self.slots) + 1
            result = function(config, task, **kwargs)
            self._check()
            if (not self.graded or self.actor.index != self.index or self.meter.index != self.index
                    or not isinstance(result.id, str) or not result.id.strip() or result.id in self.slots
                    or result.task_id != task.id or result.id != self.graded_id
                    or _basis(task) != self.declared
                    or _grade_signature(result.reward_info) != self.signatures[result.id]
                    or _outcome(result, result.reward_info) != self.outcome):
                raise ValueError("Incomplete trial or mismatched simulation")
            self.actor.close_trial()
            self.meter.close_trial(local_zero=self.local_zero, components=self.components)
            self.declarations[result.id] = (task, self.declared)
            self.slots[result.id] = (task.id, seed, self.index, self.outcome)
            return result
        except BaseException:
            self.failed = True
            raise
        finally:
            self.owner = self.task = None
            self.lock.release()

    def invoke(self, role, function, *args, **kwargs):
        self._check()
        try:
            if self.graded or self.role is not None:
                raise ValueError("Unexpected nested or repeated generation phase")
            if role == "grader":
                simulation = kwargs["simulation"]
                if kwargs["task"] is not self.task or simulation.task_id != self.task.id:
                    raise ValueError("Grade belongs to another task")
                self.graded_id = simulation.id
                self.evaluations += 1
            elif kwargs.get("call_name") != "user_simulator_response":
                raise ValueError("Unexpected simulator call")
            self.role = role
            result = function(*args, **kwargs)
            self.graded = role == "grader"
            if self.graded:
                self.outcome = _outcome(simulation, result)
                self.meter.save_grade(self.index, self.task.id, self.seed, simulation.id, self.outcome)
                if self.declared != _basis(self.task):
                    raise ValueError("Changed task criteria")
                self.signatures[simulation.id] = _grade_signature(result)
                self.local_zero = self.components = None
                if (result.reward == 0 and getattr(result, "reward_basis", False) is None
                        and getattr(result, "reward_breakdown", None) is None
                        and not getattr(result, "nl_assertions", None)
                        and simulation.termination_reason in {"max_steps", "too_many_errors", "context_window_exceeded"}
                        and not any(c["role"] == "grader" for c in self.meter.calls)):
                    self.local_zero = simulation.termination_reason
                elif (simulation.termination_reason in {"user_stop","agent_stop"}
                      and not any(c["role"] == "grader" for c in self.meter.calls)):
                    self.components = local_components(self.task, result)
            return result
        except BaseException:
            self.failed = True
            raise
        finally:
            self.role = None

    def completion(self, **kwargs):
        self._check()
        try:
            if self.role == "simulator" and (type(kwargs.get("seed")) is not int or kwargs["seed"] != self.seed):
                raise ValueError("Support seed differs from the trial")
            return complete(self.meter, self.index, self.role, **kwargs)
        except BaseException:
            self.failed = True
            raise

    def report(self, simulations):
        count = 4 * len(self.tasks)
        if (self.failed or not self.closed or len(self.slots) != count or len(simulations) != count
                or {r.id for r in simulations} != set(self.slots)):
            raise ValueError("Incomplete transport coverage")
        mapping = []
        for result in simulations:
            task, seed, index, outcome = self.slots[result.id]
            original, declared = self.declarations[result.id]
            if (_basis(original) != declared or _grade_signature(result.reward_info) != self.signatures[result.id]
                    or _outcome(result, result.reward_info) != outcome):
                raise ValueError("The original trial outcome changed")
            if task != result.task_id or type(result.trial) is not int or result.trial not in range(4):
                raise ValueError("Wrong trial identity")
            mapping.append((index, task, result.trial, seed, result.id, outcome))
        if len({(task, trial) for _, task, trial, _, _, _ in mapping}) != count:
            raise ValueError("Duplicate trial")
        costs = dict(actor=self.actor.report(count), **self.meter.report(count))
        digest = hashlib.sha256(json.dumps(sorted(mapping)).encode()).hexdigest()
        return dict(roles_microusd=costs, total_microusd=sum(costs.values()), slots_sha256=digest,
                    local_zero_trials=len(self.meter.local_zeros),
                    deterministic_trials=len(self.meter.components))


@contextmanager
def session(batch, simulation, user, llm, actor, meter, config, tasks):
    """Install hooks in one dedicated interpreter. Preserve the upstream evaluator."""
    binding = _Binding(actor, meter, config, tasks)
    if not _active.acquire(blocking=False):
        raise RuntimeError("Another runner owns the transport")
    with ExitStack() as stack:
        stack.callback(_active.release)
        def replace(module, name, implementation):
            stack.callback(setattr, module, name, getattr(module, name))
            setattr(module, name, implementation)
        single, evaluate, generate = batch.run_single_task, simulation.evaluate_simulation, user.generate
        replace(batch, "run_single_task", lambda *a, **kw: binding.trial(single, *a, **kw))
        replace(simulation, "evaluate_simulation", lambda *a, **kw: binding.invoke("grader", evaluate, *a, **kw))
        replace(user, "generate", lambda *a, **kw: binding.invoke("simulator", generate, *a, **kw))
        if hasattr(llm, "DEFAULT_MAX_RETRIES"):
            replace(llm, "DEFAULT_MAX_RETRIES", 0)
        replace(llm, "completion", binding.completion)
        replace(llm, "get_response_cost", lambda response: response.cost_usd)
        try:
            yield binding
        finally:
            binding.closed = True

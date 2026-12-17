"""Serial simulator and grader transport for independent fixtures."""
from hashlib import sha256
import json
import os
from pathlib import Path
import threading

from actor_meter import (audit, BudgetPause, Ledger, LEDGERS, ledger_fingerprint,
                         openrouter, paid, plan as route_plan)

ROLES = ("simulator", "grader")
CAP = 25_000_000


ASSERTION_MODEL = "gpt-4.1-2025-04-14"
FULL_PROMPT = 922000


def _route(role, name, amount, trial):
    if role != "grader" or name != ASSERTION_MODEL:
        return route_plan(name, amount, trial)
    card = dict(id="openai/gpt-4.1", canonical_slug="openai/"+name, upstream_id=name,
                tag="openai", provider="OpenAI", variant=name, temperature=0.0,
                input_bound=131072, input="2", output="8", cached="0.5", write="2",
                rates=dict(prompt="2", completion="8", input_cache_read="0.5"))
    maximum = 4096
    if paid.reservation(card, maximum) > trial:
        raise ValueError("Grader reservation exceeds the trial limit")
    return dict(models=[card], max_output_tokens=maximum)


def plan(simulator, grader, simulator_limit, grader_limit, trial, *, simulator_bound=131072):
    if type(simulator_bound) is not int or simulator_bound not in (131072, 262144, FULL_PROMPT):
        raise ValueError("Invalid simulator input bound")
    amounts = dict(simulator=simulator_limit, grader=grader_limit)
    routes = dict(simulator=simulator, grader=grader)
    if any(type(n) is not int or not 0 < n <= CAP for n in (*amounts.values(), trial)):
        raise ValueError("Invalid support limits")
    total = sum(amounts.values())
    if not trial <= total <= CAP:
        raise ValueError("Invalid combined limit")
    cards = {role: _route(role, routes[role], amounts[role], min(trial, amounts[role]))
             for role in ROLES}
    sim = cards["simulator"]
    sim["models"][0]["input_bound"] = simulator_bound
    if simulator_bound == FULL_PROMPT:
        card = sim["models"][0]
        if card["id"] != "openai/gpt-6-luna" or card["tag"] != "openai":
            raise ValueError("Unknown long context route")
        card.update(input="0.2", output="0.75", cached="0.02", write="0.25",
                    output_bound=sim["max_output_tokens"],
                    price_tier=dict(min_prompt_tokens=272000, prompt="0.0000002",
                                    completion="0.00000075", input_cache_read="0.00000002",
                                    input_cache_write="0.00000025"))
    if paid.reservation(sim["models"][0], sim["max_output_tokens"]) > simulator_limit:
        raise ValueError("Simulator reservation exceeds the role limit")
    minimum = sum(paid.reservation(c["models"][0], c["max_output_tokens"]) for c in cards.values())
    if trial < minimum:
        raise ValueError("Trial cannot fund both roles")
    return dict(**cards, limits=dict(roles=amounts, total=total, trial=trial, concurrency=1),
                source=sha256(Path(__file__).read_bytes()).hexdigest())


def validate(cfg):
    limits = cfg["limits"]
    expected = plan(*(cfg[r]["models"][0]["variant"] for r in ROLES),
                    *(limits["roles"][r] for r in ROLES), limits["trial"],
                    simulator_bound=cfg["simulator"]["models"][0]["input_bound"])
    if json.dumps(expected, sort_keys=True) != json.dumps(cfg, sort_keys=True):
        raise ValueError("Support plan drift")
    return expected


class Chat(openrouter.Meter):
    """Use the chat endpoint for simulator requests with a trial seed."""

    def exchange(self, body):
        try:
            data = openrouter.fetch("/chat/completions", body)
        except openrouter.HTTPError as exc:
            raise BudgetPause(f"Simulator HTTP {exc.code}. Reconcile usage.") from None
        result = json.loads(data, parse_float=openrouter.Decimal, object_pairs_hook=openrouter.unique_object)
        # Only static failure codes may enter the diagnostic trace.
        if not isinstance(result, dict) or result.get("error"):
            raise ValueError("Simulator provider error")
        choices = result.get("choices")
        if not isinstance(choices,list) or len(choices) != 1 or not isinstance(choices[0],dict):
            raise ValueError("Simulator choice envelope")
        choice = choices[0]
        if choice.get("error"):
            raise ValueError("Simulator provider error")
        message = choice.get("message")
        if not isinstance(message,dict):
            raise ValueError("Simulator message envelope")
        calls = message.get("tool_calls")
        if choice.get("index") != 0:
            raise ValueError("Simulator choice index")
        if choice.get("finish_reason") != ("tool_calls" if calls else "stop"):
            raise ValueError("Simulator finish reason")
        if message.get("role") != "assistant":
            raise ValueError("Simulator role")
        if message.get("function_call"):
            raise ValueError("Simulator legacy call")
        if message.get("refusal"):
            raise ValueError("Simulator refusal")
        content = message.get("content")
        if content is not None and not isinstance(content, str):
            raise ValueError("Simulator content type")
        if not calls and content is None:
            raise ValueError("Simulator missing text")
        if not calls and not content.strip():
            raise ValueError("Simulator empty text")
        usage = result["usage"]
        usage.update(input_tokens=usage["prompt_tokens"], output_tokens=usage["completion_tokens"])
        call = self.charge_record(result)
        if calls:
            from completion import simulator_calls
            names = {t["function"]["name"]:t["function"]["parameters"] for t in json.loads(body).get("tools",[])}
            return json.dumps(dict(simulator_calls=simulator_calls(calls,names),
                                   content=message.get("content"))).encode(), call
        item = dict(type="message", role="assistant", content=[dict(type="output_text", text=message["content"])])
        return json.dumps(dict(status="completed", output=[item])).encode(), call


class Meter:
    def __init__(self, folder, fingerprint, cfg):
        self.folder = folder
        self.local_zeros = {}
        self.components = {}
        self.grades = {}
        self.cfg = validate(cfg)
        self.lock = threading.Lock()
        self.index = 0
        self.calls = []
        self.closed = False
        self.active = False
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        key = ledger_fingerprint(fingerprint, "support")
        path = folder / LEDGERS["support"]
        path.touch(mode=0o600, exist_ok=False)
        self.db = Ledger(path, key, self.cfg["limits"])
        openrouter.check_prices([self.cfg[r]["models"][0] for r in ROLES], account=self.db,
                                required=self.cfg["limits"]["total"])

    def save_grade(self, index, task, seed, simulation, outcome):
        """Preserve the original evaluator decision before either ledger closes."""
        record = dict(index=index, task=task, seed=seed, simulation=simulation, outcome=json.loads(outcome))
        path = self.folder / f"grade-{index}.json"
        raw = json.dumps(record, allow_nan=False).encode()
        with open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        self.grades[index] = sha256(raw).hexdigest()

    def close_trial(self, *, local_zero=None, components=None):
        with self.lock:
            if self.db.pending():
                raise BudgetPause("Unresolved support charges")
            self._finish(local_zero, components)

    def _finish(self, local_zero=None, components=None):
        if not self.active:
            return
        expected = set(ROLES)
        if components is not None:
            if not components or local_zero is not None or self.index not in self.grades:
                raise ValueError("Missing or conflicting deterministic grade")
            expected = {"simulator"}
        if local_zero is not None:
            if local_zero not in {"max_steps", "too_many_errors", "context_window_exceeded"}:
                raise ValueError("Unexpected local grade")
            expected = {"simulator"}
        if {c["role"] for c in self.calls} != expected:
            raise ValueError("Incomplete support charges")
        key = str(self.index)
        cost = self.db.trial_spend(key)
        if cost != sum(c["cost_microusd"] for c in self.calls):
            raise ValueError("Support charge mismatch")
        result = dict(cost=cost, calls=self.calls)
        if components is not None:
            self.components[self.index] = components
            result["components"] = components
        if self.index in self.grades:
            result["grade_sha256"] = self.grades[self.index]
        if local_zero is not None:
            result["local_zero"] = local_zero
            self.local_zeros[self.index] = local_zero
        self.db.finish(self.db.reserve(key, "grader", 0), 0, result)
        self.active = False
        self.calls = []

    def send(self, index, role, messages, *, seed=None, tools=None):
        with self.lock:
            if self.closed or self.db.pending():
                raise BudgetPause("Closed or interrupted support meter")
            if tools is not None:
                from completion import simulator_history
                if role != "simulator" or seed is None:
                    raise ValueError("Only a seeded simulator may use tools")
                messages,_ = simulator_history(messages,tools)
            if (type(index) is not int or index <= 0 or index not in (self.index, self.index + 1)
                    or role not in ROLES or not isinstance(messages, list) or not messages
                    or tools is None and any(not isinstance(m, dict) or set(m) != {"role", "content"}
                           or m["role"] not in ("user", "assistant", "system")
                           or not isinstance(m["content"], str) for m in messages)):
                raise ValueError("Invalid support request")
            if index != self.index:
                if role != "simulator":
                    raise ValueError("A simulator call must precede the grade")
                self._finish()
                self.index = index
                self.active = True
            elif not self.active or not self.calls or (role == "simulator" and self.calls[-1]["role"] == "grader"):
                raise ValueError("Invalid support role order")
            engine = Chat if role == "simulator" and seed is not None else openrouter.Meter
            transport = engine(self.db, self.cfg[role])
            card, = self.cfg[role]["models"]
            transport.model = card
            request = dict(model=card["id"], input=messages, store=False, service_tier="default",
                           reasoning={"effort": card.get("effort")}, max_output_tokens=transport.maximum)
            if "upstream_id" in card:
                request.pop("reasoning")
                request["temperature"] = card["temperature"]
                if seed is not None:
                    raise ValueError("Unexpected grader seed")
            if seed is not None:
                if type(seed) is not int or not 0 <= seed <= 2**31 - 1:
                    raise ValueError("Invalid support seed")
                if role != "simulator":
                    raise ValueError("Only the simulator accepts a seed")
                if tools:
                    request.update(tools=tools, tool_choice="auto")
                request["seed"] = seed
                request["messages"] = request.pop("input")
                request["max_tokens"] = request.pop("max_output_tokens")
                request.pop("store")
                request.pop("service_tier")
            transport.prepare(request)
            body = json.dumps(request, ensure_ascii=False, allow_nan=False).encode()
            # The full reserve covers every prompt the locked endpoint accepts.
            wire_limit = (4 << 20) if "price_tier" in card else card["input_bound"] // 2
            if len(body) > wire_limit:
                raise BudgetPause("Support context limit")
            token = self.db.reserve(str(index), role, paid.reservation(card, transport.maximum))
            data, call = self.db.dispatch(token, transport.exchange, body)
            self.calls.append(dict(role=role, **call))
            return data

    def report(self, trials):
        with self.lock:
            if self.db.pending():
                raise BudgetPause("Unresolved support charges")
            if type(trials) is not int or trials <= 0 or self.index != trials:
                raise ValueError("Support trial count mismatch")
            if not self.closed:
                self._finish()
                self.closed = True
            return audit(self.db, trials, {r: self.cfg[r] for r in ROLES}, self.cfg["limits"], "grader",
                         local_zeros=self.local_zeros, components=self.components)

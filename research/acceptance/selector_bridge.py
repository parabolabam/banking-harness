"""Use the qualified knowledge actor without an upstream tool dispatcher."""
from contextlib import contextmanager, ExitStack
from hashlib import sha256
import json
import re
from pathlib import Path
import sys
import tempfile
import threading

import actor_meter as m
import completion
from adapter import _text

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research/experiments"))
try:
    import knowledge_sources as sources
finally:
    sys.path.pop(0)

ROUTE = "openai/gpt-6-luna@low:openai"


def freeze(docs, policy):
    if (not isinstance(policy, str) or not isinstance(docs, list) or not docs or
            any(not isinstance(d, dict) or set(d) != {"title", "text"} or
                any(not isinstance(v, str) or not v.strip() for v in d.values()) for d in docs)):
        raise ValueError("Expected public documents")
    visible = "\n\n---\n\n".join(f"## {d['title']}\n\n{d['text']}" for d in docs)
    prefix, _, suffix = policy.partition(visible)
    if (policy.count(visible) != 1 or (prefix and not prefix.endswith("\n"))
            or (suffix and not suffix.startswith("\n")) or prefix.endswith("\n\n---\n\n")
            or suffix.startswith("\n\n---\n\n## ")):
        raise ValueError("Expected one visible knowledge base")
    return dict(policy=sha256(policy.encode()).hexdigest(), count=len(docs),
                corpus=sha256(json.dumps(docs, sort_keys=True).encode()).hexdigest())


def documents(docs, policy, proof):
    if freeze(docs, policy) != proof:
        raise ValueError("Knowledge base or policy changed")
    return [dict(d, id=f"doc-{i}", url=f"https://knowledge.invalid/doc-{i}") for i, d in enumerate(docs, 1)]


def verify_answer(selection, docs, searches, answer, *, observed=None):
    if len(searches) != 1 or len(searches[0]) > sources.DEPTH:
        raise ValueError("Expected one bounded search")
    keys = searches[0]
    if (any(not isinstance(k, str) or k not in docs for k in keys)
            or len(set(keys)) != len(keys) or observed is not None and observed != selection):
        raise ValueError("Changed selection or evidence")
    passages = [docs[key] for key in keys]
    try:
        rendered = sources.render(selection, passages)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        # The frozen selector emits only this literal when the original output cannot render.
        if answer == "unresolved" and observed is not None:
            return True
        if answer == "unresolved" and json.loads(selection, object_pairs_hook=m.openrouter.unique_object) == {"ids":[]}:
            return True
        raise ValueError("Invalid source selection") from None
    ids = json.loads(selection)["ids"]
    # The generated corpus reserves doc-N. Source prose may contain other brackets.
    pattern = r"\[(doc-[0-9]+)\]" if all(re.fullmatch("doc-[0-9]+", k) for k in docs) else r"\[([^\[\]]+)\]"
    if answer != rendered or re.findall(pattern, answer) != ids:
        raise ValueError("The answer differs from its sources")
    return False


def plan(total, trial, *, native=False):
    cfg = m.openrouter.settings()
    card = m.paid.variants(cfg)[ROUTE]
    if native:
        card = dict(card, input_bound=131072)
    if (type(total) is not int or type(trial) is not int or not
            m.paid.reservation(card, cfg["max_output_tokens"]) <= trial <= total <= 25_000_000):
        raise ValueError("Invalid selector limits")
    files = [Path(__file__), Path(m.__file__)]
    files.extend(ROOT/"research/experiments"/name for name in (
        "knowledge_sources.py", "controller.py", "public_bank.py", "local.py", "bridge.py",
        "models.py", "configs/plata.toml", "grounding.py", "paid.py", "openrouter.py",
        "ledger.py", "cumulative.py", "receipts.py", "provider_receipts.py"))
    files.extend(ROOT/"core"/name for name in ("go.mod", "go.sum"))
    files.extend((ROOT/"core").rglob("*.go"))
    files.extend((ROOT/"protocols").rglob("*.proto"))
    cfg = dict(models=[card], max_output_tokens=cfg["max_output_tokens"],
               limits=dict(total=total, trial=trial, roles={"agent":total}, concurrency=1),
               sources={str(f.relative_to(ROOT)):sha256(f.read_bytes()).hexdigest() for f in files})
    return cfg


class Actor(m.openrouter.Meter):
    def __init__(self, db, cfg, docs, proof):
        super().__init__(db, cfg)
        self.cfg, self.docs, self.proof = cfg, docs, proof
        self.index = 0
        self.stack = None
        self.error = None
        self.closed = False

    def _send(self, request):
        self.stage = "dispatch"
        raw = super()._send(request)
        self.stage = "envelope"
        response = json.loads(raw, object_pairs_hook=m.openrouter.unique_object)
        if not isinstance(response, dict) or response.get("error") is not None:
            raise ValueError("Provider failure")
        items = response.get("output")
        if (not isinstance(items, list) or any(not isinstance(item, dict)
                or any(item.get(field) is not None for field in
                       ("error", "function_call", "tool_calls", "call_id", "arguments"))
                for item in items)):
            raise ValueError("Unexpected selector response")
        if (response.get("status") == "incomplete"
                and response.get("incomplete_details") == {"reason":"max_output_tokens"}):
            # The original controller discards partial text at the output limit.
            self.observed = "UNSURE"
        else:
            self.stage = "message"
            try:
                self.observed = completion._text(raw).strip()
            except ValueError:
                # Preserve an explicit nonanswer only when the frozen parser cannot select IDs.
                messages = [item for item in items if item.get("type") == "message"]
                if (response.get("status") != "completed" or response.get("incomplete_details") is not None
                        or not messages or any(item.get("type") not in ("message","reasoning")
                        or item.get("status","completed") != "completed" for item in items)
                        or any(msg.get("role") != "assistant" or not isinstance(msg.get("content"),list)
                               or any(not isinstance(part,dict) or part.get("type") not in ("output_text","refusal")
                                      for part in msg["content"]) for msg in messages)):
                    raise
                self.observed = sources.controller.parse(raw)
                if self.observed not in ("UNSURE", ""):
                    raise
        self.stage = "render"
        return raw

    def begin(self, policy):
        if self.stack is not None or self.closed or self.error:
            raise RuntimeError("Expected a fresh serial trial")
        corpus = documents(self.docs, policy, self.proof)
        self.stack = ExitStack()
        tmp = self.stack.enter_context(tempfile.TemporaryDirectory())
        path = Path(tmp)/"docs.json"
        path.write_text(json.dumps(corpus, ensure_ascii=False), encoding="utf-8")
        self.model = self.models[ROUTE]
        selector = sources.Selector(self, corpus)
        ask = self.stack.enter_context(sources.local.agent(
            ROOT, None, self.model["id"], path, sources.PROMPT, meter=selector, search_limit=sources.DEPTH))
        self.index += 1
        self.key = str(self.index)
        self.calls = []
        owner, stack = threading.current_thread(), self.stack

        def step(message):
            if self.closed or self.stack is not stack or threading.current_thread() is not owner or self.error or self.active:
                raise RuntimeError("Inactive actor")
            if message.role != "user" or message.tool_calls or not _text(message).strip():
                raise ValueError("Expected a user question")
            self.stage = "search"
            selector.selection = ""
            self.observed = None
            self.query = _text(message)
            before = len(self.calls)
            self.active = True
            try:
                result = ask(self.query)
                if result["stop"] or len(self.calls) != before + 1 or result["search_limits"] != [sources.DEPTH]:
                    if self.error == "Request exceeds the text input bound":
                        raise m.BudgetPause("Selector request exceeds the text input bound")
                    raise ValueError("Incomplete knowledge request at " + self.stage)
                if self.observed is None:
                    raise ValueError("Missing provider selection")
                abstained = verify_answer(selector.selection, selector.docs, result["searches"],
                                          result["answer"], observed=self.observed)
                call = self.calls[-1]
                call["abstained"] = abstained
                return dict(role="assistant", content=result["answer"], cost=float(call["cost_usd"]),
                            usage=dict(prompt_tokens=call["input_tokens"], completion_tokens=call["output_tokens"]))
            except BaseException:
                self.error = "Actor failure"
                raise
            finally:
                self.active = False
                self.observed = None
        return step

    def close_trial(self):
        if self.active or self.error or not self.stack or self.db.pending() or not self.calls:
            raise ValueError("Incomplete selector trial")
        self.stack.close()
        self.stack = None
        cost = self.db.trial_spend(self.key)
        if cost != sum(c["cost_microusd"] for c in self.calls):
            raise ValueError("Actor charge mismatch")
        self.db.finish(self.db.reserve(self.key, "agent", 0), 0, dict(cost=cost, calls=self.calls))

    def report(self, trials):
        if self.stack or self.error or self.index != trials or not self.closed:
            raise ValueError("Incomplete actor coverage")
        return m.audit(self.db, trials, {"agent": self.cfg}, self.cfg["limits"], "agent")["agent"]


@contextmanager
def session(folder, fingerprint, cfg, docs, proof):
    limits = cfg["limits"]
    if cfg != plan(limits["total"], limits["trial"], native="input_bound" in cfg["models"][0]):
        raise ValueError("Changed selector plan")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / m.LEDGERS["actor"]
    path.touch(mode=0o600, exist_ok=False)
    db = m.Ledger(path, m.ledger_fingerprint(fingerprint, "actor"), limits)
    m.openrouter.check_prices(cfg["models"], account=db, required=limits["total"])
    actor = Actor(db, cfg, docs, proof)
    try:
        yield actor
    finally:
        actor.closed = True
        if actor.stack:
            actor.stack.close()


def check_history(history, greeting):
    if not history:
        return
    if (len(history) != 1 or history[0].role != "assistant" or history[0].tool_calls
            or _text(history[0]) != greeting.content):
        raise ValueError("Unexpected initial conversation")


def register(actor):
    from tau2.agent.base_agent import HalfDuplexAgent
    from tau2.data_model.message import AssistantMessage
    from tau2.registry import registry
    from tau2.orchestrator.orchestrator import DEFAULT_FIRST_AGENT_MESSAGE

    class SelectorAgent(HalfDuplexAgent):
        def __init__(self, tools, domain_policy, **kwargs):
            super().__init__([], domain_policy)
            self.step = None

        def get_init_state(self, message_history=None):
            check_history(message_history, DEFAULT_FIRST_AGENT_MESSAGE)
            if self.step:
                raise ValueError("Expected a new selector conversation")
            self.step = actor.begin(self.domain_policy)
            return 0

        def generate_next_message(self, message, state):
            return AssistantMessage(**self.step(message)), state + 1

    registry.register_agent_factory(SelectorAgent, "banking_harness")

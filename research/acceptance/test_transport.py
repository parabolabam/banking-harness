"""Synthetic text runner. No benchmark import or provider connection."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

import actor_meter
import runner
import support_meter
import transport


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        route = "openai/gpt-6-luna@high:openai"
        cfg = support_meter.plan(route, route, 500000, 500000, 200000)
        self.enterContext(patch.object(actor_meter.openrouter, "check_prices"))
        self.post = self.enterContext(patch.object(actor_meter.openrouter, "post", side_effect=self.reply))
        def chat(path, data):
            self.assertEqual(path, "/chat/completions")
            request = json.loads(data)
            self.assertIn("seed", request)
            self.assertNotIn("input", request)
            self.assertEqual(request["max_tokens"], 4096)
            request["input"] = request.pop("messages")
            reply = json.loads(self.post(json.dumps(request).encode()))
            reply["usage"].update(prompt_tokens=10, completion_tokens=3)
            reply["choices"] = [dict(index=0, finish_reason="stop", message=dict(role="assistant",content="example"))]
            return json.dumps(reply).encode()
        self.enterContext(patch.object(actor_meter.openrouter, "fetch", side_effect=chat))
        self.meter = support_meter.Meter(self.root, "a" * 64, cfg)
        self.model = cfg["simulator"]["models"][0]
        self.actor = Obj(index=0, close_trial=Mock(), report=Mock(return_value=12))
        self.original = Mock(side_effect=AssertionError("unmetered call"))
        self.llm = Obj(completion=self.original, get_response_cost=self.original)
        self.user = Obj(generate=self.generate)
        self.batch = Obj(run_single_task=self.trial)
        self.simulation = Obj(evaluate_simulation=self.grade)
        self.config = Obj(max_concurrency=1, num_trials=4, max_retries=0, auto_resume=False, auto_review=False)
        self.task = Obj(id="synthetic")
        self.messages = [dict(role="user", content="fixture")]

    def test_long_simulator_history(self):
        import selector_run
        with self.assertRaisesRegex(ValueError, "Simulator reservation"):
            selector_run.profile(500000, 34815, 500000, generation=6)
        cfg = selector_run.profile(500000, 500000, 3000000, generation=6)["support_meter"]
        self.messages = [dict(role="user", content="museum " * 12000)]
        with self.assertRaisesRegex(actor_meter.BudgetPause, "Support context limit"):
            self.meter.send(1, "simulator", self.messages, seed=1)
        meter = support_meter.Meter(self.root/"long", "b"*64, cfg)
        with patch.object(meter.db, "reserve", wraps=meter.db.reserve) as reserve:
            meter.send(1, "simulator", self.messages, seed=1)
            self.messages[0]["content"] = "é" * 65536
            with self.assertRaisesRegex(actor_meter.BudgetPause, "Support context limit"):
                meter.send(1, "simulator", self.messages, seed=1)
            reserve.assert_called_once_with("1", "simulator", 34816)
        self.assertEqual(self.post.call_count, 1)
        self.assertEqual(cfg["grader"]["models"][0]["input_bound"], 131072)

    def test_provider_context_reserve(self):
        import selector_run
        cfg = selector_run.profile(500000, 500000, 3000000, generation=7)["support_meter"]
        meter = support_meter.Meter(self.root/"full", "c"*64, cfg)
        self.messages = [dict(role="user", content="gallery " * 100000)]
        with patch.object(meter.db, "reserve", wraps=meter.db.reserve) as reserve:
            meter.send(1, "simulator", self.messages, seed=1)
            self.messages[0]["content"] = "é" * (2 << 20)
            with self.assertRaisesRegex(actor_meter.BudgetPause, "Support context limit"):
                meter.send(1, "simulator", self.messages, seed=1)
            reserve.assert_called_once_with("1", "simulator", 233572)
        with self.assertRaises(ValueError):
            selector_run.profile(500000, 233571, 3000000, generation=7)

    def test_long_context_rate_lock(self):
        import selector_run
        o = actor_meter.openrouter
        cfg = selector_run.profile(500000, 500000, 3000000, generation=7)
        card = cfg["support_meter"]["simulator"]["models"][0]
        tier = dict(min_prompt_tokens=272000, prompt="0.0000002", completion="0.00000075",
                    input_cache_read="0.00000002", input_cache_write="0.00000025")
        prices = dict(prompt="0.0000001",completion="0.0000005",input_cache_read="0.00000001",
                      input_cache_write="0.000000125",overrides=[tier])
        endpoint = dict(tag="openai",provider_name="OpenAI",pricing=prices,status=0,
                        supported_parameters=["reasoning","tools","max_tokens"],max_prompt_tokens=922000,
                        context_length=1050000, max_completion_tokens=4096)
        with patch.object(o, "fetch", side_effect=lambda _: json.dumps(
                dict(data=dict(id=card["id"],endpoints=[endpoint])))):
            self.assertEqual(o.discover(card)["rates"],card["rates"])
            for key, limit in (("context_length",926095), ("max_completion_tokens",4095)):
                with patch.dict(endpoint,{key:limit}), self.assertRaises(ValueError):
                    o.discover(card)
            endpoint["max_prompt_tokens"] += 1
            with self.assertRaises(ValueError):
                o.discover(card)
            endpoint["max_prompt_tokens"] -= 1
            tier["completion"] = "0.0000008"
            with self.assertRaises(ValueError):
                o.discover(card)
        call = dict(provider="OpenAI",tag="openai",resolved_model=card["id"],output_tokens=4096,
                    input_tokens=922000,cost_usd="0.233572")
        self.assertEqual(o.billed(card,call,4096),233572)
        with self.assertRaises(ValueError):
            o.billed(card,dict(call,input_tokens=1000,cost_usd="0.003"),4096)

    def reply(self, data):
        req = json.loads(data)
        self.assertEqual(req["input"], self.messages)
        item = dict(type="message", status="completed", role="assistant",
                    content=[dict(type="output_text", text="example")])
        card = self.model
        return json.dumps(dict(model=card["id"], status="completed", output=[item],
            usage=dict(input_tokens=10, output_tokens=3, cost=0.0000025),
            openrouter_metadata=dict(attempt=1, requested=card["id"], is_byok=False,
                endpoints=dict(available=[dict(selected=True, model=card["id"],
                                               provider=card["provider"])])))).encode()

    def generate(self, **kwargs):
        response = self.llm.completion(model=self.model["id"], messages=self.messages,
                                       tools=None, tool_choice=None, num_retries=0,
                                       **({"seed": kwargs["seed"]} if "seed" in kwargs else {}))
        self.assertEqual(response.choices[0].message.content, "example")
        self.assertGreater(self.llm.get_response_cost(response), 0)
        return response

    def grade(self, **kwargs):
        self.generate()
        return Obj(reward=1)

    def trial(self, config, task, *, seed):
        self.actor.index += 1
        self.user.generate(call_name="user_simulator_response", seed=seed)
        result = Obj(id=f"run-{seed}", task_id=task.id, termination_reason="agent_stop")
        result.reward_info = self.simulation.evaluate_simulation(simulation=result, task=task)
        return result

    def session(self):
        return transport.session(self.batch, self.simulation, self.user, self.llm, self.actor,
                                 self.meter, self.config, [self.task.id])

    def run_four(self):
        results = []
        for i in range(4):
            result = self.batch.run_single_task(self.config, self.task, seed=i)
            result.trial = i
            results.append(result)
        return results

    def test_pinned_grader_no_implicit_retry(self):
        route = "gpt-4.1-2025-04-14"
        cfg = support_meter.plan(self.model["variant"], route, 500000, 500000, 400000)
        meter = support_meter.Meter(self.root/"pinned", "b"*64, cfg)
        self.llm.DEFAULT_MAX_RETRIES = 3
        def grade(**kwargs):
            self.model = cfg["grader"]["models"][0]
            self.llm.completion(model=route, temperature=0.0, messages=self.messages,
                                num_retries=self.llm.DEFAULT_MAX_RETRIES)
            return Obj(reward=1)
        self.simulation.evaluate_simulation = grade
        with transport.session(self.batch, self.simulation, self.user, self.llm, self.actor,
                               meter, self.config, [self.task.id]):
            self.batch.run_single_task(self.config, self.task, seed=5)
        self.assertEqual(self.llm.DEFAULT_MAX_RETRIES, 3)
        request = json.loads(self.post.call_args.args[0])
        self.assertEqual(request["temperature"], 0.0)
        self.assertEqual(request["model"], "openai/gpt-4.1")
        self.assertNotIn("reasoning", request)
        self.assertEqual(self.post.call_count, 2)

    def save_slots(self, binding, results):
        slots = []
        for row in results:
            task, seed, index, outcome = binding.slots[row.id]
            slots.append((index,task,row.trial,seed,row.id,outcome))
        (self.root/"slots.json").write_bytes(json.dumps(sorted(slots)).encode())

    def test_local_grade_rejects_nl_evidence(self):
        self.task.evaluation_criteria = Obj(reward_basis=["ACTION"])
        self.simulation.evaluate_simulation = lambda **kw: Obj(
            reward=1,reward_basis=["ACTION"],reward_breakdown={"ACTION":1},nl_assertions=["fixture"])
        with self.assertRaises(ValueError), self.session():
            self.batch.run_single_task(self.config,self.task,seed=1)

    def test_early_zero_rejects_nl_breakdown(self):
        def changed(simulation, **kwargs):
            simulation.termination_reason = "max_steps"
            return Obj(reward=0,reward_basis=None,reward_breakdown={"NL_ASSERTION":0})
        self.simulation.evaluate_simulation = changed
        with self.assertRaises(ValueError), self.session():
            self.batch.run_single_task(self.config,self.task,seed=1)

    def test_declared_basis_cannot_change_in_evaluator(self):
        self.task.evaluation_criteria = Obj(reward_basis=["NL_ASSERTION"])
        def changed(task, **kwargs):
            task.evaluation_criteria.reward_basis[:] = ["ACTION"]
            return Obj(reward=1,reward_basis=["ACTION"],reward_breakdown={"ACTION":1})
        self.simulation.evaluate_simulation = changed
        with self.assertRaises(ValueError), self.session():
            self.batch.run_single_task(self.config,self.task,seed=1)

    def test_reject_changed_basis_at_report(self):
        self.task.evaluation_criteria = Obj(reward_basis=["ACTION"])
        self.simulation.evaluate_simulation = lambda **kw: Obj(
            reward=1,reward_basis=["ACTION"],reward_breakdown={"ACTION":1})
        with self.session() as binding:
            results = self.run_four()
        results[0].reward_info.reward_basis[:] = ["NL_ASSERTION"]
        with self.assertRaises(ValueError):
            binding.report(results)

    def test_premature_zero_has_no_paid_grader(self):
        def grade(simulation, **kwargs):
            simulation.termination_reason = "max_steps"
            return Obj(reward=0., reward_basis=None)
        self.simulation.evaluate_simulation = grade
        with self.session() as binding:
            results = self.run_four()
        report = binding.report(results)
        self.assertEqual(report["roles_microusd"], dict(actor=12, simulator=12, grader=0))
        self.assertEqual(report["local_zero_trials"], 4)
        self.assertEqual(self.post.call_count, 4)
        self.assertEqual(runner.audit_trials([self.task.id], results, bool)["passed"], 0)
        self.assertEqual(json.loads((self.root/"grade-1.json").read_bytes())["outcome"], [0., "max_steps"])

        self.save_slots(binding, results)
        proofs = [dict(calls=4,spent_microusd=12,sha256=k*64) for k in "ab"]
        with patch.object(actor_meter, "verify_receipts", side_effect=proofs):
            self.assertEqual(len(runner.confirm_receipts(self.root, "a"*64, report, 4)), 2)
        path = self.root/"grade-1.json"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        grade = json.loads(path.read_bytes())
        for change in (dict(seed=99), dict(task="other"), dict(outcome=[False, "max_steps"]),
                       dict(outcome=[1, "max_steps"])):
            path.write_text(json.dumps(dict(grade, **change)))
            with patch.object(actor_meter, "verify_receipts", side_effect=proofs), self.assertRaises(ValueError):
                runner.confirm_receipts(self.root, "a"*64, report, 4)

    def test_preserve_grade_on_missing_receipt(self):
        self.simulation.evaluate_simulation = lambda **kw: Obj(reward=1)
        with self.assertRaises(ValueError), self.session():
            self.batch.run_single_task(self.config, self.task, seed=9)
        grade = json.loads((self.root/"grade-1.json").read_bytes())
        self.assertEqual(grade["outcome"], [1, "agent_stop"])
        self.assertEqual(grade["seed"], 9)
        self.assertEqual(self.post.call_count, 1)

    def test_full_trial_accounting(self):
        with self.session() as binding:
            results = self.run_four()
        self.assertIs(self.llm.completion, self.original)
        self.original.assert_not_called()
        self.assertEqual(self.post.call_count, 8)
        self.assertEqual(self.actor.close_trial.call_count, 4)
        report = binding.report(list(reversed(results)))
        self.assertEqual(report["roles_microusd"], dict(actor=12, simulator=12, grader=12))
        self.assertEqual(report["total_microusd"], 36)
        self.assertNotIn("synthetic", json.dumps(report))
        self.assertEqual(runner.audit_trials([self.task.id], results, bool)["passed"], 1)
        results[0].id = "substitute"
        with self.assertRaises(ValueError):
            binding.report(results)

    def test_never_accept_duplicate_seed_or_extra_trial(self):
        with self.session() as binding:
            self.batch.run_single_task(self.config, self.task, seed=1)
            with self.assertRaises(ValueError):
                self.batch.run_single_task(self.config, self.task, seed=1)
        self.assertEqual(self.post.call_count, 2)
        with self.assertRaises(ValueError):
            binding.report([])

    def test_missing_grader_and_worker_overlap(self):
        def broken(config, task, *, seed):
            self.actor.index += 1
            with ThreadPoolExecutor(1) as pool:
                with self.assertRaises(RuntimeError):
                    pool.submit(self.user.generate, call_name="user_simulator_response").result()
            return Obj(id="missing", task_id=task.id)
        self.batch.run_single_task = broken
        with self.assertRaises((ValueError, RuntimeError)):
            with self.session():
                self.batch.run_single_task(self.config, self.task, seed=2)
        self.post.assert_not_called()
        self.assertIs(self.llm.completion, self.original)

    def test_unscoped_and_changed_settings(self):
        with self.session():
            with self.assertRaises(RuntimeError):
                self.generate()
        self.config.max_retries = 1
        with self.assertRaises(ValueError):
            with self.session():
                pass
        self.post.assert_not_called()

    def test_swapped_grader(self):
        def broken(config, task, *, seed):
            self.actor.index += 1
            self.user.generate(call_name="user_simulator_response", seed=seed)
            return self.simulation.evaluate_simulation(task=Obj(id="other"), simulation=Obj(task_id=task.id))
        self.batch.run_single_task = broken
        with self.assertRaises(ValueError):
            with self.session():
                self.batch.run_single_task(self.config, self.task, seed=2)
        self.assertEqual(self.post.call_count, 1)

    def test_missing_seed_never_reaches_provider(self):
        def unseeded(**kwargs):
            return self.llm.completion(model=self.model["id"], messages=self.messages)
        self.user.generate = unseeded
        with self.session(), self.assertRaises(ValueError):
            self.batch.run_single_task(self.config, self.task, seed=2)
        self.post.assert_not_called()

    def test_wrong_seed_never_reaches_provider(self):
        def seeded(**kwargs):
            return self.llm.completion(model=self.model["id"], messages=self.messages, seed=999)
        self.user.generate = seeded
        with self.session(), self.assertRaises(ValueError):
            self.batch.run_single_task(self.config, self.task, seed=2)
        self.post.assert_not_called()

    def test_four_real_go_sessions(self):
        import os
        from adapter import Bridge
        from harness.v1 import agent_pb2 as pb, agent_pb2_grpc as client
        tool = Obj(openai_schema=dict(type="function", function=dict(
            name="lookup", description="Read", parameters=dict(type="object"))))
        cfg = self.meter.cfg["simulator"]
        binary = Path(os.environ["TRIAL_BINARY"])
        def respond(body):
            req = json.loads(body)
            if req.get("tools"):
                card = self.model
                item = dict(type="message", role="assistant", status="completed",
                            content=[dict(type="output_text", text='{"message":"example"}')])
                return json.dumps(dict(model=card["id"], output=[item], status="completed",
                    usage=dict(input_tokens=10, output_tokens=3, cost=0.0000025),
                    openrouter_metadata=dict(attempt=1, requested=card["id"], is_byok=False,
                        endpoints=dict(available=[dict(selected=True, model=card["id"],
                                                      provider=card["provider"])])))).encode()
            if "seed" in req:
                self.assertEqual(req["seed"], self.actor.index - 1)
            return self.reply(body)
        self.post.side_effect = respond
        def seeded(**kwargs):
            return self.llm.completion(model=self.model["id"], messages=self.messages,
                                       seed=kwargs["seed"], num_retries=0)
        self.user.generate = seeded
        with actor_meter.relay(cfg, self.root, "a"*64, "fixed", ["lookup"]) as actor:
            self.actor = actor
            with runner.agent_service(binary, actor.url, self.model["id"], "fixed", client, ["lookup"]) as start:
                def single(config, task, *, seed):
                    bridge = Bridge([tool], "policy", actor.wrap(start), pb)
                    state = bridge.begin()
                    text = self.user.generate(call_name="user_simulator_response", seed=seed).choices[0].message.content
                    msg, _ = bridge.step(Obj(role="user", content=text, tool_calls=None), state)
                    self.assertEqual(msg["content"], "example")
                    result = Obj(id=f"run-{seed}", task_id=task.id, termination_reason="agent_stop")
                    result.reward_info = self.simulation.evaluate_simulation(simulation=result, task=task)
                    return result
                self.batch.run_single_task = single
                with self.session() as binding:
                    results = self.run_four()
        self.assertEqual(binding.report(results)["roles_microusd"], dict(actor=12, simulator=12, grader=12))
        self.assertEqual(self.post.call_count, 12)
        self.assertEqual([json.loads(c.args[0])["seed"] for c in self.post.call_args_list[::3]], list(range(4)))

    def test_shared_balance_and_qualified_route(self):
        actor = self.meter.cfg["simulator"]
        cfg = dict(actor_meter=actor, support_meter=self.meter.cfg, remaining_microusd=1500000)
        report = dict(qualified=True, cases=40, trials=160, pass4=40, unresolved=0, unauthorized=0,
                      stages={"blind_gate": dict(route=self.model["variant"])}, sha256="a"*64)
        self.assertEqual(runner.internal_identity(cfg, report, 1500000), report["sha256"])
        for changed, balance in [(dict(unauthorized=1), 1500000), (dict(unresolved=1), 1500000),
                                 (dict(pass4=39), 1500000), (dict(qualified=False), 1500000),
                                 (dict(stages={"blind_gate": dict(route="other")}), 1500000),
                                 ({}, 1499999)]:
            with self.assertRaises(ValueError):
                runner.internal_identity(cfg, dict(report, **changed), balance)

    def test_reward_and_termination_cannot_change(self):
        def grade(**kwargs):
            self.generate()
            return Obj(reward=0)
        self.simulation.evaluate_simulation = grade
        with self.session() as binding:
            results = self.run_four()
        binding.report(results)
        for row in results:
            row.reward_info.reward = 1
        with self.assertRaises(ValueError):
            binding.report(results)
        for row in results:
            row.reward_info.reward = 0
        results[0].termination_reason = "max_steps"
        with self.assertRaises(ValueError):
            binding.report(results)

    def test_inconsistent_role_receipts(self):
        with self.session() as binding:
            results = self.run_four()
        expected = binding.report(results)
        self.save_slots(binding, results)
        proofs = [dict(calls=4, spent_microusd=12, sha256="a"*64),
                  dict(calls=8, spent_microusd=24, sha256="b"*64)]
        with patch.object(actor_meter, "verify_receipts", side_effect=proofs):
            self.assertEqual(len(runner.confirm_receipts(self.root, "c"*64, expected, 4)), 2)
        split = dict(expected, roles_microusd=dict(actor=12,simulator=15,grader=9))
        with patch.object(actor_meter, "verify_receipts", side_effect=proofs), self.assertRaises(ValueError):
            runner.confirm_receipts(self.root, "c"*64, split, 4)
        path = self.root/"grade-2.json"
        grade = path.read_bytes()
        path.write_text("{}")
        with patch.object(actor_meter, "verify_receipts", side_effect=proofs), self.assertRaises(ValueError):
            runner.confirm_receipts(self.root, "c"*64, expected, 4)
        path.write_bytes(grade)
        for change in (dict(spent_microusd=23), dict(calls=7), dict(sha256="a"*64)):
            with patch.object(actor_meter, "verify_receipts", side_effect=[proofs[0], dict(proofs[1], **change)]):
                with self.assertRaises(ValueError):
                    runner.confirm_receipts(self.root, "c"*64, expected, 4)

class ChatTests(unittest.TestCase):
    def test_single_seeded_request(self):
        cfg = actor_meter.plan("openai/gpt-6-luna@low:openai",500000,200000)
        card, = cfg["models"]
        reply = dict(model=card["id"], choices=[dict(index=0, finish_reason="stop",
            message=dict(role="assistant", content="Ready"))],
            usage=dict(prompt_tokens=10, completion_tokens=3, cost=0.0000025),
            openrouter_metadata=dict(attempt=1, requested=card["id"], is_byok=False,
                endpoints=dict(available=[dict(selected=True, model=card["id"], provider=card["provider"])])))
        with patch.object(actor_meter.openrouter, "fetch", return_value=json.dumps(reply).encode()) as fetch:
            meter = support_meter.Chat(None,cfg)
            meter.model = card
            data, call = meter.exchange(b'{}')
            fetch.assert_called_once_with("/chat/completions", b'{}')
            self.assertEqual(call["cost_microusd"],3)
            self.assertEqual(json.loads(data)["output"][0]["content"][0]["text"],"Ready")
            for reason, change in (
                ("provider error",dict(error="fixture")),
                ("choice index",dict(index=1)),
                ("finish reason",dict(finish_reason="length")),
                ("finish reason",dict(message=dict(role="assistant",content="x",tool_calls=[{}]))),
                ("role",dict(message=dict(role="user",content="fixture"))),
                ("legacy call",dict(message=dict(role="assistant",function_call={"name":"fixture"}))),
                ("refusal",dict(message=dict(role="assistant",refusal="fixture"))),
                ("content type",dict(message=dict(role="assistant",content=["fixture"]))),
                ("empty text",dict(message=dict(role="assistant",content="  "))),
                ("missing text",dict(message=dict(role="assistant",content=None))),
            ):
                fetch.return_value=json.dumps(dict(reply,choices=[dict(reply["choices"][0],**change)])).encode()
                with self.assertRaisesRegex(ValueError, "^Simulator " + reason + "$"):
                    meter.exchange(b'{}')
            for response, reason in (
                (dict(error="fixture"), "provider error"),
                (dict(choices=[dict(error="fixture")]), "provider error"),
                (dict(choices=[]), "choice envelope"),
                (dict(choices=[dict(message=None)]), "message envelope"),
            ):
                fetch.return_value=json.dumps(response).encode()
                with self.assertRaisesRegex(ValueError, "^Simulator " + reason + "$"):
                    meter.exchange(b'{}')

    def test_simulator_tool_chat(self):
        import completion
        cfg = actor_meter.plan("openai/gpt-6-luna@low:openai",500000,200000)
        card, = cfg["models"]
        call = dict(type="function",id="clock-1",function=dict(name="clock",arguments="{}"))
        tools = [dict(type="function",function=dict(name="clock",parameters=dict(type="object")))]
        reply = dict(model=card["id"], choices=[dict(index=0, finish_reason="tool_calls",
            message=dict(role="assistant", content=None,tool_calls=[call]))],
            usage=dict(prompt_tokens=10,completion_tokens=3,cost=0.0000025),
            openrouter_metadata=dict(attempt=1,requested=card["id"],is_byok=False,
                endpoints=dict(available=[dict(selected=True,model=card["id"],provider=card["provider"])])))
        with TemporaryDirectory() as tmp, patch.object(actor_meter.openrouter,"check_prices"), patch.object(
                actor_meter.openrouter,"fetch",return_value=json.dumps(reply).encode()) as fetch:
            meter = support_meter.Meter(Path(tmp),"d"*64,support_meter.plan(
                card["variant"],support_meter.ASSERTION_MODEL,500000,500000,500000))
            response = completion.complete(meter,1,"simulator",model=card["id"],seed=7,tools=tools,
                tool_choice="auto",messages=[dict(role="user",content="Time?")])
            self.assertEqual(response.choices[0].message.tool_calls[0].id,"clock-1")
            self.assertEqual(json.loads(fetch.call_args.args[1])["tools"],tools)
            self.assertEqual(meter.db.trial_spend("1"),3)
            reply["choices"][0]["message"]["content"] = "I will check the clock."
            fetch.return_value=json.dumps(reply).encode()
            mixed = completion.complete(meter,1,"simulator",model=card["id"],seed=7,tools=tools,
                tool_choice="auto",messages=[dict(role="user",content="Time?")])
            self.assertEqual(mixed.choices[0].message.content, "I will check the clock.")
            self.assertEqual(mixed.choices[0].message.tool_calls[0].id,"clock-1")
            call["function"]["name"]="other"
            fetch.return_value=json.dumps(reply).encode()
            with self.assertRaises(ValueError):
                meter.send(1,"simulator",[dict(role="user",content="Time?")],seed=7,tools=tools)

    def test_local_basis_cannot_replace_required_provider(self):
        for requested,actual,parts in [
                (["NL_ASSERTION"], ["NL_ASSERTION"], {"NL_ASSERTION":1}),
                (["ACTION"], ["DB"], {"DB":1}),
                (["ACTION"], ["ACTION"], {"ACTION":0}),
                (["DB"], ["DB"], {"DB":True}),
                (["COMMUNICATE"], ["COMMUNICATE"], {})]:
            task = Obj(evaluation_criteria=Obj(reward_basis=requested))
            grade = Obj(reward=1, reward_basis=actual, reward_breakdown=parts)
            with self.assertRaises(ValueError):
                transport.local_components(task,grade)

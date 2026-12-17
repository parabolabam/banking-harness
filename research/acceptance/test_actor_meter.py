"""A simulated transport exercises the real Go worker and a private billing ledger."""
from decimal import Decimal
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

from harness.v1 import agent_pb2 as pb, agent_pb2_grpc as client
from adapter import Bridge
import actor_meter as m
from runner import agent_service


class MeterTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.route = "openai/gpt-6-luna@high:openai"
        self.plan = m.plan(self.route, 500000, 100000)
        self.card = self.plan["models"][0]
        self.tool = Obj(openai_schema=dict(type="function", function=dict(
            name="lookup", description="Read", parameters=dict(type="object"))))
        self.run_id = "1" * 64
        self.account = m.openrouter.cumulative
        self.enterContext(patch.object(self.account, "ACCOUNT", self.root / "account.sqlite"))
        self.account.initialize(0, 0, 900000, "a" * 64)
        self.enterContext(patch.object(m.openrouter, "snapshot", side_effect=lambda cards: [
            {k: c[k] for k in ("id", "canonical_slug", "tag", "rates", "provider")} for c in cards]))
        self.post = self.enterContext(patch.object(m.openrouter, "post"))
        self.post.side_effect = self.reply

    def reply(self, body):
        self.account.authorize()
        self.account.capture(f"gen-{self.post.call_count:016d}")
        request = json.loads(body)
        self.assertEqual(request["provider"]["only"], [self.card["tag"]])
        self.assertFalse(request["provider"]["allow_fallbacks"])
        self.assertEqual(request["reasoning"]["effort"], "high")
        if "tools" in request:
            self.assertTrue(request["text"]["format"]["strict"])
        self.assertEqual(request["max_output_tokens"], self.plan["max_output_tokens"])
        if len(request["input"]) == 1:
            item = dict(type="function_call", name="lookup", call_id="a", arguments="{}")
        else:
            self.assertEqual(request["input"][-1]["output"], "example")
            item = dict(type="message", role="assistant", content=[dict(type="output_text", text=json.dumps(dict(message="ok")))])
        return json.dumps(dict(model=self.card["id"], output=[item],
            usage=dict(input_tokens=10, output_tokens=3, cost=0.0000025),
            openrouter_metadata=dict(attempt=1, requested=self.card["id"], is_byok=False,
                endpoints=dict(available=[dict(selected=True, model=self.card["id"],
                                               provider=self.card["provider"])])))).encode()

    def test_dynamic_trials(self):
        binary = Path(os.environ["TRIAL_BINARY"])
        with m.relay(self.plan, self.root, self.run_id, "fixed", ["lookup"]) as gateway:
            with agent_service(binary, gateway.url, self.card["id"], "fixed", client, ["lookup"]) as start:
                for text in ("first", "second"):
                    bridge = Bridge([self.tool], "policy", gateway.wrap(start), pb)
                    state = bridge.begin()
                    msg, next_state = bridge.step(Obj(role="user", content=text, tool_calls=None), state)
                    self.assertEqual(msg["tool_calls"][0]["id"], "a")
                    msg, _ = bridge.step(Obj(role="tool", requestor="assistant", id="a", content="example", error=False), next_state)
                    self.assertEqual(msg["content"], "ok")
        self.assertEqual(gateway.db.summary()["spent"], 12)
        self.assertEqual(gateway.report(2), 12)
        import support_meter as support
        meter = support.Meter(self.root, self.run_id, support.plan(self.route, self.route, 200000, 200000, 200000))
        for index in (1, 2):
            for role in support.ROLES:
                meter.send(index, role, [dict(role="user", content="x")])
        self.assertEqual(meter.report(2), {"simulator": 6, "grader": 6})
        self.assertEqual(self.account.available(), 900000 - 24)
        for role in ("actor", "support"):
            self.confirm(role, 4)
        self.tamper(gateway.db)
        with self.assertRaises(ValueError):
            gateway.report(2)
        self.assertEqual(len(gateway.db.results()), 2)
        self.assertNotIn("first", json.dumps(gateway.db.results()))
        with self.assertRaises(FileExistsError):
            with m.relay(self.plan, self.root, self.run_id, "fixed", ["lookup"]):
                pass

    def test_drift_and_budget(self):
        for total, trial in [(True, 1), (1, 2), (1000, 0), (1000, 1000)]:
            with self.assertRaises(ValueError):
                m.plan(self.route, total, trial)
        self.plan["models"][0]["tag"] = "other"
        with self.assertRaises(ValueError):
            with m.relay(self.plan, self.root, self.run_id, "fixed", ["lookup"]):
                pass
        self.post.assert_not_called()

    @patch('runner.environment', return_value={})
    @patch('runner.subprocess.check_output')
    def test_meter_is_mandatory_for_openrouter(self, git, env):
        import runner
        git.side_effect = [runner.PIN, ''] * 4
        binary = Path(os.environ['TRIAL_BINARY'])
        cfg = dict(model=self.card['id'], upstream_commit=runner.PIN, seed=3, user_model='user',
                   read_only_tools=['lookup'], prompt='fixed', retrieval_config='bm25',
                   binary_sha256=runner.digest(binary), endpoint=m.openrouter.BASE + '/responses')
        with self.assertRaises(ValueError):
            runner.preflight(cfg, binary, self.root)
        cfg['actor_meter'] = self.plan
        _, first = runner.preflight(cfg, binary, self.root)
        cfg['actor_meter'] = m.plan(self.route, 499999, 100000)
        _, second = runner.preflight(cfg, binary, self.root)
        self.assertNotEqual(first, second)
        with self.assertRaises(ValueError):
            runner.preflight(dict(cfg, model='other'), binary, self.root)

    def test_usage_ceiling(self):
        card = self.card
        call = dict(provider=card["provider"], tag=card["tag"], resolved_model=card["id"],
                    input_tokens=10, output_tokens=3, cost_usd="0.00000276")
        with self.assertRaises(ValueError):
            m.openrouter.billed(card, call, 4096)

    def test_support_receipts(self):
        import support_meter as support
        cfg = support.plan(self.route, self.route, 200000, 200000, 200000)
        meter = support.Meter(self.root, self.run_id, cfg)
        for role in ("simulator", "grader"):
            meter.send(1, role, [dict(role="user", content="private fixture")])
        self.assertEqual(meter.report(1), {"simulator": 3, "grader": 3})
        self.assertEqual(meter.db.results()["1"]["cost"], 6)
        self.confirm("support", 2)
        self.assertNotIn("private fixture", json.dumps(meter.db.results()))
        with self.assertRaises(ValueError):
            meter.report(2)
        with self.assertRaises(FileExistsError):
            support.Meter(self.root, self.run_id, cfg)

    def test_support_interruption(self):
        import support_meter as support
        cfg = support.plan(self.route, self.route, 200000, 200000, 200000)
        meter = support.Meter(self.root, self.run_id, cfg)
        self.post.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            meter.send(1, "simulator", [dict(role="user", content="x")])
        with self.assertRaises(m.BudgetPause):
            meter.send(2, "grader", [dict(role="user", content="y")])
        with self.assertRaises(m.BudgetPause):
            meter.report(1)
        self.post.assert_called_once()
        self.assertGreater(meter.db.summary()["reserved"], 0)

    @patch('runner.environment', return_value={})
    @patch('runner.subprocess.check_output', side_effect=[__import__("runner").PIN, ""] * 3)
    def test_support_freeze(self, git, env):
        import runner
        import support_meter as support
        binary = Path(os.environ["TRIAL_BINARY"])
        cfg = dict(model=self.card["id"], upstream_commit=runner.PIN, seed=3,
                   user_model=self.card["id"], read_only_tools=["lookup"], prompt="fixed",
                   retrieval_config="bm25", binary_sha256=runner.digest(binary),
                   endpoint=m.openrouter.BASE + "/responses", actor_meter=self.plan,
                   support_meter=support.plan(self.route, self.route, 200000, 200000, 200000),
                   remaining_microusd=900000)
        runner.preflight(cfg, binary, self.root)
        for change in [dict(remaining_microusd=899999), dict(user_model="other"),
                       dict(retrieval_config="unmetered")]:
            with self.assertRaises(ValueError):
                runner.preflight(dict(cfg, **change), binary, self.root)
        cfg["support_meter"]["simulator"]["models"][0]["provider"] = "other"
        with self.assertRaises(ValueError):
            runner.preflight(cfg, binary, self.root)

    def test_support_missing_role_and_closed_meter(self):
        import support_meter as support
        reserve = m.paid.reservation(self.card, self.plan["max_output_tokens"])
        cfg = support.plan(self.route, self.route, reserve * 2, reserve * 2, reserve * 2)
        meter = support.Meter(self.root, self.run_id, cfg)
        message = [dict(role="user", content="x")]
        meter.send(1, "simulator", message)
        with self.assertRaises(ValueError):
            meter.report(1)
        meter.send(1, "grader", message)
        self.assertEqual(meter.report(1), {"simulator": 3, "grader": 3})
        with self.assertRaises(m.BudgetPause):
            meter.send(2, "simulator", message)
        self.assertEqual(self.post.call_count, 2)

    def tamper(self, db):
        # Both trial costs change. The total for each role stays constant.
        with db._transaction(write=True) as conn:
            conn.execute("""UPDATE calls SET actual=actual+CASE trial WHEN '1' THEN 1 ELSE -1 END
                            WHERE amount>0 AND role!='grader'""")

    def test_support_slot_drift(self):
        import support_meter as support
        cfg = support.plan(self.route, self.route, 200000, 200000, 200000)
        meter = support.Meter(self.root, self.run_id, cfg)
        for trial in (1, 2):
            for role in support.ROLES:
                meter.send(trial, role, [dict(role="user", content="fixture")])
        self.assertEqual(meter.report(2), {"simulator": 6, "grader": 6})
        self.tamper(meter.db)
        with self.assertRaises(ValueError):
            meter.report(2)

    def confirm(self, role, count):
        def generation(identifier):
            return dict(id=identifier, provider_name=self.card["provider"], model=self.card["id"],
                        native_tokens_prompt=10, native_tokens_completion=3,
                        cancelled=False, is_byok=False, total_cost=Decimal("0.0000025"))
        with self.assertRaises(ValueError):
            m.verify_receipts(self.root, self.run_id, role)
        with patch.object(m.receipts.provider_receipts, "generation", side_effect=generation):
            result = m.receipts.refresh(self.root / m.LEDGERS[role], m.ledger_fingerprint(self.run_id, role))
        self.assertEqual(m.verify_receipts(self.root, self.run_id, role), result)
        self.assertEqual((result["calls"], result["spent_microusd"]), (count, 3 * count))

    def test_separate_account_keys(self):
        fingerprints = {m.ledger_fingerprint(run_id, role)
                        for run_id in (self.run_id, "2" * 64) for role in ("actor", "support")}
        self.assertEqual(len(fingerprints), 4)
        for invalid in ("", "0" * 63, "z" * 64):
            with self.assertRaises(ValueError):
                m.ledger_fingerprint(invalid, "actor")
        with self.assertRaises(ValueError):
            m.ledger_fingerprint(self.run_id, "unknown")

    def test_support_order(self):
        import support_meter as support
        meter = support.Meter(self.root, self.run_id, support.plan(self.route, self.route, 200000, 200000, 200000))
        messages = [dict(role="user", content="fixture")]
        with self.assertRaises(ValueError):
            meter.send(1, "grader", messages)
        for role in ("simulator", "simulator", "grader"):
            meter.send(1, role, messages)
        with self.assertRaises(ValueError):
            meter.send(1, "simulator", messages)
        with self.assertRaises(ValueError):
            meter.send(2, "grader", messages)
        self.assertEqual(self.post.call_count, 3)
        self.assertEqual(meter.report(1), {"simulator": 6, "grader": 3})

    def test_per_trial_settlement(self):
        import support_meter as support
        meter = support.Meter(self.root, self.run_id, support.plan(self.route, self.route, 200000, 200000, 200000))
        messages = [dict(role="user", content="fixture")]
        for index in (1, 2):
            meter.send(index, "simulator", messages)
            with self.assertRaises(ValueError):
                meter.close_trial()
            meter.send(index, "grader", messages)
            meter.close_trial()
            meter.close_trial()
            with self.assertRaises(ValueError):
                meter.send(index, "simulator", messages)
            self.assertEqual(len(meter.db.results()), index)
        self.assertEqual(meter.report(2), {"simulator": 6, "grader": 6})
        self.assertEqual(meter.report(2), {"simulator": 6, "grader": 6})


class SelectorTests(unittest.TestCase):
    def test_policy_bound_corpus(self):
        import selector_bridge as s
        docs = [dict(title="Hours", text="Open at noon.")]
        policy = "Rules\n## Hours\n\nOpen at noon."
        proof = s.freeze(docs, policy)
        for changed in ("", "Rules", policy + " amended"):
            with self.assertRaises(ValueError):
                s.documents(docs, changed, proof)
        with self.assertRaises(ValueError):
            s.freeze(docs, "Rules")
        with self.assertRaises(ValueError):
            s.documents([dict(docs[0], text="Other")], policy, proof)

    def test_real_selector_four_trials(self):
        import selector_bridge as s
        docs = [dict(title="Horario", text="La oficina abre a las nueve.")]
        policy = "Rules\n## Horario\n\nLa oficina abre a las nueve."
        frozen = s.freeze(docs, policy)
        cfg = s.plan(100000, 50000)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            account = m.openrouter.cumulative
            self.enterContext(patch.object(account, "ACCOUNT", folder/"account.sqlite"))
            account.initialize(0, 0, 900000, "a"*64)
            self.enterContext(patch.object(m.openrouter, "snapshot", side_effect=lambda cards: [
                {k: c[k] for k in ("id", "canonical_slug", "tag", "rates", "provider")} for c in cards]))
            seen = []
            def reply(body):
                account.authorize()
                account.capture(f"gen-{len(seen)+1:016d}")
                request = json.loads(body)
                seen.append(request)
                item = dict(type="message", role="assistant", content=[
                    dict(type="output_text", text=json.dumps(dict(ids=["doc-1"])))])
                return json.dumps(dict(model=request["model"], status="completed", output=[item],
                    usage=dict(input_tokens=10, output_tokens=3, cost=0.0000025),
                    openrouter_metadata=dict(attempt=1, requested=request["model"], is_byok=False,
                        endpoints=dict(available=[dict(selected=True, model=request["model"],
                                                       provider="OpenAI")])))).encode()
            self.enterContext(patch.object(m.openrouter, "post", side_effect=reply))
            with s.session(folder, "c"*64, cfg, docs, frozen) as actor:
                for i in range(4):
                    step = actor.begin(policy)
                    fields = step(Obj(role="user", content="Horario oficina", tool_calls=None))
                    self.assertEqual(fields["content"], docs[0]["text"] + " [doc-1]")
                    self.assertNotIn("tool_calls", fields)
                    actor.close_trial()
                    with self.assertRaises(RuntimeError):
                        step(Obj(role="user", content="stale", tool_calls=None))
            self.assertEqual(actor.report(4), 12)
            self.assertEqual(len(seen), 4)
            for req in seen:
                self.assertEqual(req["tools"], [])
                self.assertEqual(req["instructions"], s.sources.PROMPT)
                self.assertEqual(req["text"], s.sources.FORMAT)
                self.assertEqual(req["reasoning"], {"effort":"low"})
                self.assertEqual(len(req["input"]), 3)
                self.assertEqual(json.loads(req["input"][1]["arguments"])["limit"], 5)

    def test_complete_knowledge_block_and_bound(self):
        import selector_bridge as s
        docs = [dict(title="One", text="First")]
        block = "## One\n\nFirst"
        for policy in (block+"\n\n---\n\n## Two\n\nLast", "## Two\n\nLast\n\n---\n\n"+block):
            with self.assertRaises(ValueError):
                s.freeze(docs, policy)
        self.assertEqual(s.plan(6144, 6144)["max_output_tokens"], 4096)
        with self.assertRaises(ValueError):
            s.plan(6143, 6143)

    def test_answer_proof(self):
        import selector_bridge as s
        docs = {"one":dict(id="one", text="First"),"two":dict(id="two",text="Second")}
        s.verify_answer('{"ids":["one"]}', docs, [["one"]], "First [one]")
        for answer, key in (("unresolved","none"), ("Second [two]","two"), ("Other [one]","one")):
            with self.assertRaises(ValueError):
                s.verify_answer(json.dumps(dict(ids=[key])), docs, [["one"]], answer)

    def test_upstream_initial_greeting(self):
        import selector_bridge as s
        greeting = Obj(role="assistant", content="Hello", tool_calls=None)
        s.check_history([greeting], greeting)
        for bad in ([greeting,greeting], [Obj(role="assistant",content="Other",tool_calls=None)],
                    [Obj(role="user",content="Hello",tool_calls=None)]):
            with self.assertRaises(ValueError):
                s.check_history(bad,greeting)

    def test_frozen_selector_profile(self):
        import selector_run as r
        profile = r.profile(500000,500000,3000000)
        self.assertEqual(profile["options"]["retrieval_config"], "full_kb")
        self.assertEqual(profile["options"]["num_trials"], 4)
        self.assertIsNone(profile["options"]["task_ids"])
        self.assertEqual(profile["options"]["max_retries"], 0)
        self.assertEqual(profile["options"]["max_concurrency"], 1)
        self.assertEqual(profile["support_meter"]["grader"]["models"][0]["temperature"],0)
        r.validate(profile, 4000000)
        with self.assertRaises(ValueError):
            r.validate(profile, 3999999)
        for key, value in (("retrieval_config","bm25"), ("num_trials",1), ("task_ids",["a"]),
                           ("max_retries",1), ("max_concurrency",2)):
            with self.assertRaises(ValueError):
                r.validate(dict(profile, options=dict(profile["options"], **{key:value})), 4000000)

    def test_incomplete_orchestration(self):
        self.orchestrate(interrupt=True)

    def test_frozen_orchestration(self):
        self.orchestrate(interrupt=False)

    def orchestrate(self, interrupt):
        import selector_run as r
        cfg = r.profile(100000,100000,500000)
        docs = [dict(title="Oficina",text="Abre a las nueve.")]
        policy = "## Oficina\n\nAbre a las nueve."
        record = dict(config=cfg, knowledge=r.bridge.freeze(docs,policy))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            account = m.openrouter.cumulative
            self.enterContext(patch.object(account,"ACCOUNT",root/"account.sqlite"))
            account.initialize(0,0,900000,"a"*64)
            self.enterContext(patch.object(m.openrouter,"snapshot",side_effect=lambda cards:[
                {k:c[k] for k in ("id","canonical_slug","tag","rates","provider")} for c in cards]))
            calls = []
            def fetch(path, raw):
                account.authorize()
                account.capture(f"gen-{len(calls)+1:016d}")
                q = json.loads(raw)
                calls.append(path)
                model = q["model"]
                data = dict(model=model,status="completed",openrouter_metadata=dict(
                    attempt=1,requested=model,is_byok=False,endpoints=dict(available=[
                        dict(selected=True,model=model,provider="OpenAI")])))
                if path == "/chat/completions":
                    data.update(choices=[dict(index=0,message=dict(role="assistant",content="Oficina"),
                                              finish_reason="stop")],
                                usage=dict(prompt_tokens=10,completion_tokens=3,cost=0.0000025))
                else:
                    text = '{"ids":["doc-1"]}' if "tools" in q else "Yes"
                    data.update(output=[dict(type="message",role="assistant",content=[
                        dict(type="output_text",text=text)])],usage=dict(input_tokens=10,output_tokens=3,cost=0.0000025))
                return json.dumps(data).encode()
            self.enterContext(patch.object(m.openrouter,"fetch",side_effect=fetch))
            task = Obj(id="fixture")
            tools = Obj()
            self.enterContext(patch.object(r.bridge,"register",side_effect=lambda actor:setattr(tools,"actor",actor)))
            llm = Obj(completion=None,get_response_cost=None)
            def user(**kwargs):
                return llm.completion(model=cfg["options"]["llm_user"],messages=[dict(role="user",content="hello")],
                                      seed=kwargs["seed"])
            def grade(**kwargs):
                llm.completion(model=r.support_meter.ASSERTION_MODEL,temperature=0,
                               messages=[dict(role="user",content="grade")])
                return Obj(reward=1)
            def single(config,task,seed):
                step = tools.actor.begin(policy)
                query = fw.user_simulator.generate(call_name="user_simulator_response",seed=seed)
                msg = step(Obj(role="user",content=query.choices[0].message.content,tool_calls=None))
                self.assertEqual(msg["content"],"Abre a las nueve. [doc-1]")
                row = Obj(id=str(seed),task_id=task.id,trial=seed,seed=seed,termination_reason="user_stop")
                row.reward_info = fw.simulation.evaluate_simulation(task=task,simulation=row)
                return row
            fw = Obj(TextRunConfig=Obj,get_tasks=lambda **kwargs:[task],DATA_DIR=root,registry=Obj(
                get_agent_task_filter=lambda name:None),llm_utils=llm,batch=Obj(run_single_task=single),
                user_simulator=Obj(generate=user),simulation=Obj(evaluate_simulation=grade),
                run_domain=lambda cfg:Obj(simulations=[fw.batch.run_single_task(cfg,task,seed=i) for i in range(4)]),
                compute_metrics=lambda results:Obj(total_tasks=1,total_simulations=4,infra_error_count=0,
                    pass_hat_ks={1:1.,2:1.,3:1.,4:1.},avg_reward=1.),
                is_successful=lambda reward:reward==1)
            if interrupt:
                def fail(config, task, seed):
                    raise RuntimeError("Fixture outage")

                def domain(config):
                    rows = []
                    for i in range(4):
                        with self.assertRaises((RuntimeError, ValueError)):
                            fw.batch.run_single_task(config,task,seed=i)
                        rows.append(Obj(task_id=task.id, trial=i, seed=i, id=str(i),
                                        termination_reason="infrastructure_error", reward_info=None))
                    return Obj(simulations=rows)

                fw.batch.run_single_task = fail
                fw.run_domain = domain
                fw.compute_metrics = lambda results: Obj(total_tasks=0, total_simulations=0,
                    infra_error_count=4, pass_hat_ks={}, avg_reward=0.)
                private = root/"private"
                result = r._domain(record,docs,private,fw)
                self.assertEqual((result["started"], result["completed"], result["not_started"]), (1,0,3))
                self.assertIsNone(json.loads((private/"incomplete.json").read_bytes())["pass_4"])
                self.assertFalse((private/"unverified.json").exists())
                self.assertEqual(calls, [])
                return
            result = r._domain(record,docs,root/"private",fw)
            self.assertEqual((result["trials"],result["passed"],result["total_microusd"]),(4,1,36))
            with self.assertRaises((FileExistsError,RuntimeError)):
                r._domain(record,docs,root/"private",fw)
            self.assertEqual(len(calls),12)

    def test_policy_suffix_and_embedded_reference(self):
        import selector_bridge as s
        with self.assertRaises(ValueError):
            s.freeze([dict(title="One",text="First")],"## One\n\nFirst except on Sunday")
        with self.assertRaises(ValueError):
            s.verify_answer('{"ids":["one"]}',{"one":dict(id="one",text="See [two]")},
                            [["one"]],"See [two] [one]")

    def test_unapproved_profile_cannot_claim(self):
        import selector_run as r
        with patch.object(r.runner,"claim_run") as claim:
            with self.assertRaises(ValueError):
                r.execute(dict(config=r.profile(100000,100000,500000)), [], Path("."), Obj(),
                          upstream=Path("."),internal=Path("."),approval="")
            claim.assert_not_called()

    def test_declined_answer_has_no_claim(self):
        import selector_bridge as s
        s.verify_answer('{"ids":[]}', {}, [[]], "unresolved")
        with self.assertRaises(ValueError):
            s.verify_answer('{"ids":[]}', {}, [[]], "invented")

    def test_exact_renderer(self):
        import selector_run as r
        kb = Obj(get_all_documents=lambda:[Obj(title="One",content="First")])
        def render(name,kb):
            return "Rules\n" + "\n".join(f"## {d.title}\n\n{d.content}" for d in kb.get_all_documents())
        policy = render("full_kb",kb)
        r.check_render(kb,policy,render)
        with self.assertRaises(ValueError):
            r.check_render(kb,policy+"\nOnly on weekdays",render)

    def test_reject_alternate_runtime(self):
        import selector_run as r
        record = {}
        approval = r.hashlib.sha256(r.encode(record)).hexdigest()
        with patch.object(r,"runtime",return_value=Obj()):
            with self.assertRaises(ValueError):
                r.execute(record,[],Path("."),Obj(),upstream=Path("."),internal=Path("."),approval=approval)

    def test_incident_requires_zero_activity(self):
        import selector_run as r
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            cfg=r.profile(100000,100000,500000)
            folder=base/"attempt"
            folder.mkdir()
            prior=dict(config=cfg,knowledge={"test":"a"},internal="a"*64,revision="first")
            (base/"record.json").write_bytes(r.encode(prior))
            claim=base/"claim"
            fp=r.hashlib.sha256(r.encode(prior)).hexdigest()
            claim.write_text(fp)
            account=m.openrouter.cumulative
            self.enterContext(patch.object(account,"ACCOUNT",base/"central.sqlite"))
            account.initialize(0,0,900000,"b"*64)
            for role,name in m.LEDGERS.items():
                ledger=m.Ledger(folder/name,m.ledger_fingerprint(fp,role),cfg[role+"_meter"]["limits"])
                account.preflight(ledger)
            fresh=dict(prior,revision="next")
            r.empty_incident(claim,base,fresh)
            for changed in (prior,dict(fresh,internal="b"*64),dict(fresh,knowledge={}),
                            dict(fresh,config=r.profile(100001,100000,500000))):
                with self.assertRaises(ValueError):
                    r.empty_incident(claim,base,changed)
            ledger.reserve("1","simulator",1)
            with self.assertRaises(ValueError):
                r.empty_incident(claim,base,fresh)

    def test_large_documents_stop_before_dispatch(self):
        import selector_bridge as s
        docs = [dict(title=f"Office {i}",text="Office hours. "+"word "*620) for i in range(5)]
        policy = "\n\n---\n\n".join(f"## {d['title']}\n\n{d['text']}" for d in docs)
        with tempfile.TemporaryDirectory() as tmp, patch.object(m.openrouter,"check_prices"), patch.object(
                m.openrouter,"post",side_effect=AssertionError("unexpected dispatch")) as post:
            with s.session(Path(tmp),"a"*64,s.plan(100000,50000),docs,s.freeze(docs,policy)) as actor:
                step = actor.begin(policy)
                with self.assertRaisesRegex(m.BudgetPause,"input bound"):
                    step(Obj(role="user",content="Office hours",tool_calls=None))
                self.assertEqual(actor.db.summary()["spent"],0)
                self.assertFalse(actor.db.pending())
                post.assert_not_called()

    def test_reservation_does_not_change_evidence(self):
        """Compare two offline reservations. Neither test can start a paid session."""
        import selector_bridge as s
        original = s.plan(150000, 100000)
        expanded = m.plan(s.ROUTE, 150000, 100000)
        for cfg, expected in ((original, 6144), (expanded, 18432)):
            self.assertEqual(m.paid.reservation(cfg["models"][0], cfg["max_output_tokens"]), expected)

        def reply(body):
            model = json.loads(body)["model"]
            item = dict(type="message", role="assistant", content=[
                dict(type="output_text", text='{"ids":["doc-1"]}')])
            return json.dumps(dict(model=model, status="completed", output=[item],
                usage=dict(input_tokens=10, output_tokens=3, cost=0.0000025),
                openrouter_metadata=dict(attempt=1, requested=model, is_byok=False,
                    endpoints=dict(available=[dict(selected=True, model=model, provider="OpenAI")])))).encode()

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        post = self.enterContext(patch.object(m.openrouter, "post", side_effect=reply))
        for size, allowed in ((900, (True, True)), (12000, (False, True)), (14000, (False, False))):
            docs = [dict(title="Hours", text="Office hours. " + "word " * (size // 5) + str(n))
                    for n in range(5)]
            policy = "\n\n---\n\n".join("## " + d["title"] + "\n\n" + d["text"] for d in docs)
            bodies = []
            for index, cfg in enumerate((original, expanded)):
                db = m.Ledger(root/f"{size}-{index}.sqlite", "f"*64, cfg["limits"])
                actor = s.Actor(db, cfg, docs, s.freeze(docs, policy))

                def capture(request, prepare=actor.prepare):
                    prepare(request)
                    bodies.append(json.dumps(request, ensure_ascii=False, allow_nan=False).encode())

                before = post.call_count
                with patch.object(actor, "prepare", side_effect=capture):
                    try:
                        step = actor.begin(policy)
                        msg = Obj(role="user", content="office hours", tool_calls=None)
                        if allowed[index]:
                            self.assertEqual(step(msg)["content"], docs[0]["text"] + " [doc-1]")
                            actor.close_trial()
                            actor.closed = True
                            self.assertEqual(actor.report(1), 3)
                            self.assertEqual(post.call_args.args[0], bodies[-1])
                        else:
                            with self.assertRaisesRegex(m.BudgetPause, "input bound"):
                                step(msg)
                            self.assertEqual(db.summary()["spent"], 0)
                            self.assertFalse(db.pending())
                    finally:
                        if actor.stack:
                            actor.stack.close()
                self.assertEqual(post.call_count - before, int(allowed[index]))
            self.assertEqual(len(bodies), 2)
            self.assertEqual(*bodies)
            hits = json.loads(json.loads(bodies[0])["input"][-1]["output"])
            self.assertCountEqual([d["text"] for d in docs], [h["text"] for h in hits])

    def test_native_selector_wire_limit_and_literal_brackets(self):
        import selector_run as r
        cfg = r.profile(420000,575000,3999683)["actor_meter"]
        self.assertEqual(cfg["models"][0]["input_bound"], 131072)
        self.assertEqual(m.paid.reservation(cfg["models"][0],cfg["max_output_tokens"]),18432)
        docs = {"doc-1":dict(id="doc-1",text="See [Table A].")}
        r.bridge.verify_answer('{"ids":["doc-1"]}',docs,[["doc-1"]],"See [Table A]. [doc-1]")
        docs["doc-1"]["text"] = "See [doc-2]."
        with self.assertRaises(ValueError):
            r.bridge.verify_answer('{"ids":["doc-1"]}',docs,[["doc-1"]],"See [doc-2]. [doc-1]")

    def test_single_native_claim_after_two_ungraded_incidents(self):
        import selector_run as r
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        account = m.openrouter.cumulative
        self.enterContext(patch.object(account,"ACCOUNT",root/"account.sqlite"))
        account.initialize(0,0,900000,"a"*64)
        cfg = r.profile(100000,100000,500000)
        fresh = dict(config=cfg, revision="new", internal="a"*64, knowledge={"test":"a"},runtime="tree")
        claims = []
        for name, suffix in [("acceptance",""),("transport",".transport")]:
            base = root/f"text-{name}-v1"
            folder = base/"attempt"
            folder.mkdir(parents=True)
            prior = dict(fresh,revision=name)
            raw = r.encode(prior)
            (base/"record.json").write_bytes(raw)
            fp = r.hashlib.sha256(raw).hexdigest()
            (root/f"official-banking-knowledge-v1{suffix}.started").write_text(fp)
            claims.append(fp)
            for role, file in m.LEDGERS.items():
                ledger=m.Ledger(folder/file,m.ledger_fingerprint(fp,role),cfg[role+"_meter"]["limits"])
                account.preflight(ledger)
                if name=="transport" and role=="support":
                    token=ledger.reserve("1","simulator",18432)
                    def send(body):
                        account.authorize()
                        account.capture("gen-fixture-000001")
                        return b"",dict(cost_microusd=123)
                    ledger.dispatch(token,send,b"")
        self.assertEqual(r.incident_chain(root,fresh),claims)
        with self.assertRaises(ValueError):
            r.incident_chain(root,dict(fresh,internal="x"))
        fresh["prior_attempts"]=claims
        r.claim_native(root,fresh)
        with self.assertRaises(FileExistsError):
            r.claim_native(root,fresh)
        ledger.reserve("1","grader",1)
        with self.assertRaises(m.BudgetPause):
            r.incident_chain(root,fresh)

    def test_separate_frozen_evaluation(self):
        import selector_run as r
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        previous = root/"text-native-v1"
        (previous/"attempt").mkdir(parents=True)
        cfg = r.profile(100000,100000,500000)
        old = dict(config=dict(cfg,options=dict(cfg["options"],seed=1729)),
                   runtime="tree", internal="proof", knowledge="fixture", revision="prior",
                   prior_attempts=["first","second"])
        data = r.encode(old)
        fp = r.hashlib.sha256(data).hexdigest()
        (previous/"record.json").write_bytes(data)
        (root/"official-banking-knowledge-native.started").write_text(fp)
        summary = previous/"attempt/incomplete.json"
        summary.write_bytes(r.encode(dict(fingerprint=fp,complete=False,started=1,completed=0,
                                          not_started=387,trials=388,pass_4=None)))
        record = dict(old,config=cfg,revision="next")
        with patch.object(r,"incident_chain",return_value=old["prior_attempts"]):
            record["prior_attempts"] = r.closed_attempts(root,record)
            self.assertEqual(record["prior_attempts"], ["first","second",fp])
            self.assertFalse(set(r.seeds(1729)) & set(r.seeds(cfg["options"]["seed"])))
            with self.assertRaises(ValueError):
                r.closed_attempts(root,dict(record,config=old["config"]))
            r.claim_fresh(root,record)
            with self.assertRaises(FileExistsError):
                r.claim_fresh(root,record)
            self.assertEqual((root/"official-banking-knowledge-native.started").read_text(),fp)
            summary.write_bytes(r.encode(dict(fingerprint=fp, complete=True)))
            with self.assertRaises(ValueError):
                r.closed_attempts(root,record)

    def test_preserve_only_verified_selector_abstentions(self):
        import selector_bridge as s
        docs = {"doc-1":dict(id="doc-1",text="Purple.")}
        hits = [["doc-1"]]
        for text in ('invalid fixture', 'UNSURE', '', '{"ids":["doc-2"]}', '{"ids":[]}',
                     '{"ids":["doc-1","doc-1"]}', '{"ids":false}', '{"ids":[],"ids":[]}'):
            self.assertTrue(s.verify_answer(text, docs, hits, "unresolved", observed=text))
            with self.assertRaises(ValueError):
                s.verify_answer(text, docs, hits, "unresolved", observed="different")
            with self.assertRaises(ValueError):
                s.verify_answer(text, docs, hits, "Purple. [doc-1]", observed=text)
        valid = '{"ids":["doc-1"]}'
        with self.assertRaises(ValueError):
            s.verify_answer(valid, docs, hits, "unresolved", observed=valid)
        with self.assertRaises(ValueError):
            s.verify_answer("bad", docs, [["doc-2"]], "unresolved", observed="bad")

    def test_selector_rejects_incomplete_or_conflicting_envelopes(self):
        import selector_bridge as s
        actor = s.Actor(None, s.plan(100000,50000), [], {})
        item = dict(role="assistant", type="message", content=[dict(type="output_text", text='{"ids":["doc-1"]}')])
        complete = dict(status="completed", output=[item])
        invalid = [dict(complete, output=[dict(item,**change)]) for change in
                   (dict(status="failed"), dict(status="incomplete"), dict(phase="commentary"),
                    dict(tool_calls=[{}]), dict(error={}), dict(function_call={}))]
        invalid += [dict(complete, error={}), dict(complete, incomplete_details={}),
                    dict(complete, status="incomplete", incomplete_details={"reason":"unknown"})]
        for data in invalid:
            with self.subTest(data=data), patch.object(m.openrouter.Meter,"_send",return_value=json.dumps(data).encode()):
                with self.assertRaises(ValueError):
                    actor._send({})
        limit = dict(complete, status="incomplete", incomplete_details={"reason":"max_output_tokens"})
        with patch.object(m.openrouter.Meter,"_send",return_value=json.dumps(limit).encode()):
            actor._send({})
            self.assertEqual(actor.observed, "UNSURE")

    def test_recovery_requires_ungraded_infrastructure_failure(self):
        import selector_run as r
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        account = m.openrouter.cumulative
        self.enterContext(patch.object(account,"ACCOUNT",root/"account.sqlite"))
        account.initialize(0,0,900000,"b"*64)
        cfg = r.profile(100000,100000,500000)
        prior = dict(config=cfg, runtime="tree", internal="proof", knowledge="fixture",
                     revision="prior", prior_attempts=["a","b","c"],trial_seeds=r.seeds(820231))
        folder = root/"text-native-v2"/"attempt"
        folder.mkdir(parents=True)
        raw = r.encode(prior)
        fp = r.hashlib.sha256(raw).hexdigest()
        (folder.parent/"record.json").write_bytes(raw)
        (root/"official-banking-knowledge-native-v2.started").write_text(fp)
        for role, file in m.LEDGERS.items():
            ledger=m.Ledger(folder/file,m.ledger_fingerprint(fp,role),cfg[role+"_meter"]["limits"])
            account.preflight(ledger)
        info = dict(fingerprint=fp, complete=False, started=1, completed=0, not_started=387,
                    trials=388, infra_error_count=388, total_simulations=0, pass_4=None)
        path = folder/"incomplete.json"
        new = dict(prior,config=r.profile(100000,100000,500000,generation=3),revision="next")
        new["trial_seeds"]=r.seeds(new["config"]["options"]["seed"])
        self.enterContext(patch.object(r,"closed_attempts",return_value=prior["prior_attempts"]))
        for change in [dict(completed=1),dict(total_simulations=1),dict(pass_4=0),dict(evaluations=1)]:
            path.write_bytes(r.encode(dict(info,**change)))
            with self.assertRaises(ValueError):
                r.recovery_chain(root,new)
        path.write_bytes(r.encode(info))
        new["prior_attempts"]=r.recovery_chain(root,new)
        self.assertEqual(new["prior_attempts"],["a","b","c",fp])
        r.claim_fresh(root,new)
        with self.assertRaises(FileExistsError):
            r.claim_fresh(root,new)
        (folder/"grade-1.json").touch()
        with self.assertRaises(ValueError):
            r.recovery_chain(root,new)

    def test_nonanswer_preserves_the_frozen_controller_output(self):
        import selector_bridge as s
        actor = s.Actor(None, s.plan(100000,50000), [], {})
        item = dict(role="assistant",type="message",content=[dict(type="output_text",text='{"ids":["doc-1"]}')])
        refusal = dict(item,content=[dict(type="refusal",refusal="No answer")])
        empty = dict(item,content=[dict(type="output_text",text="")])
        for items in [[refusal], [empty], [dict(item,phase="commentary"),item]]:
            raw=json.dumps(dict(status="completed",output=items)).encode()
            with patch.object(m.openrouter.Meter,"_send",return_value=raw):
                self.assertEqual(actor._send({}),raw)
                self.assertEqual(actor.observed,s.sources.controller.parse(raw))
                self.assertIn(actor.observed, ("","UNSURE"))
        for items in [[dict(item,status="failed")], [dict(type="function_call")], []]:
            raw=json.dumps(dict(status="completed",output=items)).encode()
            with patch.object(m.openrouter.Meter,"_send",return_value=raw), self.assertRaises(ValueError):
                actor._send({})

    def test_separate_sample_preserves_the_interrupted_grade(self):
        import selector_run as r
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        base = root/"text-native-v4"
        folder = base/"attempt"
        folder.mkdir(parents=True)
        prior = dict(config={"generation":4}, revision="fixture")
        raw = r.encode(prior)
        fp = r.hashlib.sha256(raw).hexdigest()
        (base/"record.json").write_bytes(raw)
        (root/"official-banking-knowledge-native-v4.started").write_text(fp)
        summary = dict(fingerprint=fp,complete=False,started=1,completed=0,not_started=387,
                       trials=388,evaluations=1,pass_4=None,total_simulations=0,infra_error_count=388)
        (folder/"incomplete.json").write_bytes(r.encode(summary))
        grade = folder/"grade-1.json"
        grade.write_bytes(b"fixture")
        for name in m.LEDGERS.values():
            (folder/name).write_bytes(b"fixture")
        with self.assertRaises(ValueError):
            r._ungraded(root,4,prior)
        proof = r.interrupted(root,4,prior)
        self.assertEqual(proof["record"],fp)
        grade.write_bytes(b"changed")
        self.assertNotEqual(proof,r.interrupted(root,4,prior))
        (folder/"grade-2.json").touch()
        with self.assertRaises(ValueError):
            r.interrupted(root,4,prior)

    def test_four_archived_grades_never_allow_automatic_recovery(self):
        import selector_run as r
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        folder = root/"text-native-v5"/"attempt"
        folder.mkdir(parents=True)
        prior = dict(config={"generation":5}, revision="fixture")
        fp = r.hashlib.sha256(r.encode(prior)).hexdigest()
        (root/"official-banking-knowledge-native-v5.started").write_text(fp)
        summary = dict(fingerprint=fp,complete=False,started=5,completed=4,not_started=383,
                       trials=388,evaluations=4,pass_4=None,total_simulations=4,infra_error_count=384)
        (folder/"incomplete.json").write_bytes(r.encode(summary))
        for name in [*m.LEDGERS.values(), *(f"grade-{i}.json" for i in range(1,5))]:
            (folder/name).write_bytes(b"fixture")
        with self.assertRaises(ValueError):
            r._ungraded(root,5,prior)
        proof = r.interrupted(root,5,prior)
        self.assertEqual(len(proof["evidence"]),7)
        (folder/"grade-4.json").write_bytes(b"changed")
        self.assertNotEqual(proof,r.interrupted(root,5,prior))
        (folder/"grade-5.json").touch()
        with self.assertRaises(ValueError):
            r.interrupted(root,5,prior)
        with self.assertRaises(ValueError):
            r.interrupted(root,6,prior)

    def test_reviewed_archives(self):
        for number, completed in [(6,3), (7,29)]:
            with self.subTest(number=number):
                self.check_reviewed_archive(number, completed)

    def check_reviewed_archive(self, number, completed):
        import selector_run as r
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        folder = root/f"text-native-v{number}"/"attempt"
        folder.mkdir(parents=True)
        prior = dict(config={"generation":number},revision="fixture")
        fp = r.hashlib.sha256(r.encode(prior)).hexdigest()
        (root/f"official-banking-knowledge-native-v{number}.started").write_text(fp)
        summary = dict(fingerprint=fp,complete=False,started=completed+1,completed=completed,
                       not_started=387-completed,trials=388,evaluations=completed,pass_4=None,
                       total_simulations=completed,infra_error_count=388-completed)
        path = folder/"incomplete.json"
        path.write_bytes(r.encode(summary))
        for name in [*m.LEDGERS.values(), *(f"grade-{i}.json" for i in range(1,completed+1))]:
            (folder/name).write_bytes(b"fixture")
        self.assertEqual(len(r.interrupted(root,number,prior)["evidence"]),completed+3)
        path.write_bytes(r.encode(dict(summary,complete=True)))
        with self.assertRaises(ValueError):
            r.interrupted(root,number,prior)
        with self.assertRaises(ValueError):
            r.interrupted(root,8,prior)

"""Freeze a single selector profile. No task data enters the profile."""
from types import SimpleNamespace
import hashlib
from contextlib import closing
import sqlite3
import json
import os
import random
from pathlib import Path
import subprocess
import sys

import actor_meter
import protocol_two
import runner
import selector_bridge as bridge
import support_meter
import transport


def profile(actor, simulator, grader, *, generation=2):
    if type(generation) is not int or generation < 2:
        raise ValueError("Invalid evaluation generation")
    agent = bridge.plan(actor, min(actor, 150000), native=True)
    bound = 131072 if generation < 6 else 262144
    if generation >= 7:
        bound = support_meter.FULL_PROMPT
    support = support_meter.plan(bridge.ROUTE, support_meter.ASSERTION_MODEL,
                                 simulator, grader, min(simulator+grader, 600000 if generation >= 7 else 500000),
                                 simulator_bound=bound)
    options = dict(domain="banking_knowledge", agent="banking_harness", user="user_simulator",
                   seed=820231 + generation - 2, num_trials=4, max_concurrency=1, max_retries=0,
                   task_split_name=None, task_set_name=None, task_ids=None, num_tasks=None,
                   auto_review=False, auto_resume=False, retrieval_config="full_kb",
                   llm_agent=agent["models"][0]["id"], llm_args_agent={},
                   llm_user=support["simulator"]["models"][0]["id"], llm_args_user={"num_retries":0})
    return dict(actor_meter=agent, support_meter=support, options=options, generation=generation,
                remaining_microusd=actor+simulator+grader, upstream=runner.PIN,
                prompt=bridge.sources.PROMPT, depth=bridge.sources.DEPTH,
                adapter={name:runner.digest(Path(__file__).with_name(name)) for name in (
                    "selector_run.py","runner.py","transport.py","completion.py","protocol_two.py","adapter.py")})


def encode(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",",":")).encode()


def validate(cfg, available):
    roles = cfg["support_meter"]["limits"]["roles"]
    expected = profile(cfg["actor_meter"]["limits"]["total"],roles["simulator"],roles["grader"],generation=cfg["generation"])
    if (encode(cfg) != encode(expected) or type(available) is not int
            or not cfg["remaining_microusd"] <= available <= support_meter.CAP):
        raise ValueError("Selector profile or budget mismatch")


def git(root, *args):
    return subprocess.check_output(["git","-C",str(root),*args],text=True,timeout=90).strip()


def checkpoint(cfg, upstream, internal, framework):
    validate(cfg, actor_meter.openrouter.cumulative.available())
    protocol_two.checkout(upstream, runner.PIN)
    head = git(bridge.ROOT, "rev-parse", "HEAD")
    protocol_two.checkout(bridge.ROOT, head)
    paths = ["core","protocols",*("research/experiments/"+name for name in (
        "knowledge_sources.py","controller.py","local.py","grounding.py","public_bank.py","models.py",
        "bridge.py","configs/plata.toml","configs/openrouter.toml","configs/openrouter.lock.json","paid.py"))]
    if git(bridge.ROOT,"diff","--name-only",protocol_two.ACTOR,head,"--",*paths):
        raise ValueError("Qualified source changed")
    if not (internal/"verified-report.json").is_file():
        raise ValueError("Protocol 2 required")
    result = runner.internal_check(cfg,internal,framework)
    return dict(config=cfg,internal=result,revision=head,environment=runner.environment(),
                go=subprocess.check_output(["go","version"],text=True,timeout=10).strip())


def knowledge(kb, policy):
    docs = [dict(title=d.title,text=d.content) for d in kb.get_all_documents()]
    proof = bridge.freeze(docs,policy)
    if len(json.dumps(bridge.documents(docs,policy,proof),ensure_ascii=False).encode()) > 4 << 20:
        raise ValueError("Corpus exceeds the qualified Go limit")
    return docs, proof


def check_render(kb,policy,render):
    marker = SimpleNamespace(title="CHECK-BOUNDARY",content="END-OF-BLOCK")
    template = render("full_kb",SimpleNamespace(get_all_documents=lambda:[marker]))
    tag = "## CHECK-BOUNDARY\n\nEND-OF-BLOCK"
    block = "\n\n---\n\n".join(f"## {d.title}\n\n{d.content}" for d in kb.get_all_documents())
    if template.count(tag) != 1 or template.replace(tag,block) != policy:
        raise ValueError("Policy does not match the full corpus")


def seal(cfg, upstream, internal, framework):
    record = checkpoint(cfg, upstream, internal, framework)
    kb = framework.get_knowledge_base()
    policy = framework.get_info_policy_override("full_kb", kb)
    check_render(kb,policy,framework.get_info_policy_override)
    docs, record["knowledge"] = knowledge(kb, policy)
    record["runtime"] = git(upstream, "rev-parse", "HEAD^{tree}")
    record["trial_seeds"] = seeds(cfg["options"]["seed"])
    for n in ARCHIVES:
        if n >= cfg["generation"]:
            continue
        path = internal.parent/f"text-native-v{n}"/"record.json"
        prior = json.loads(path.read_bytes(), object_pairs_hook=runner._unique_object)
        record[f"archived_v{n}"] = interrupted(internal.parent, n, prior)
    record["prior_attempts"] = recovery_chain(internal.parent, record)
    return record, docs


def empty_incident(claim, base, record):
    """Require two registered but completely unused meters and an unchanged candidate."""
    fp = claim.read_text()
    prior = json.loads((base/"record.json").read_bytes(),object_pairs_hook=runner._unique_object)
    if hashlib.sha256(encode(prior)).hexdigest() != fp or prior["revision"] == record["revision"]:
        raise ValueError("Expected a separate incident manifest")
    with actor_meter.openrouter.cumulative._account() as account:
        for role,name in actor_meter.LEDGERS.items():
            key = actor_meter.ledger_fingerprint(fp,role)
            path = (base/"attempt"/name).resolve(strict=True)
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as ledger:
                (spec,), = ledger.execute("SELECT spec FROM run WHERE id=1")
                if (json.loads(spec) != [key,prior["config"][role+"_meter"]["limits"]]
                        or ledger.execute("SELECT 1 FROM calls LIMIT 1").fetchone()
                        or account.execute("SELECT path,spec FROM plans WHERE fingerprint=?",(key,)).fetchall()
                            != [(str(path),spec)]
                        or any(account.execute(f"SELECT 1 FROM {table} WHERE fingerprint=?",(key,)).fetchone()
                               for table in ("charges","results","attestations"))):
                    raise ValueError("Prior meter has activity or lacks registration")
    prior["revision"] = record["revision"]
    for file in ("selector_run.py","completion.py"):
        prior["config"]["adapter"][file] = record["config"]["adapter"][file]
    prior["config"]["support_meter"]["source"] = record["config"]["support_meter"]["source"]
    if encode(prior) != encode(record):
        raise ValueError("Candidate, limits, corpus or environment changed")


def incident_chain(root, record):
    """Bind both closed attempts. Neither may contain any actor or grader activity."""
    chain = []
    cumulative = actor_meter.openrouter.cumulative
    if root.resolve() != cumulative.ACCOUNT.parent.resolve():
        raise ValueError("Unexpected registry")
    with cumulative._account() as account:
        for name, suffix in (("acceptance", ""), ("transport", ".transport")):
            base = root / f"text-{name}-v1"
            marker = root / f"official-banking-knowledge-v1{suffix}.started"
            prior = json.loads((base/"record.json").read_bytes(), object_pairs_hook=runner._unique_object)
            fp = hashlib.sha256(encode(prior)).hexdigest()
            if (marker.is_symlink() or marker.read_text() != fp or fp in chain
                    or prior["revision"] == record["revision"]
                    or any(prior[k] != record[k] for k in ("internal", "knowledge", "runtime"))
                    or any(prior["config"][k] != record["config"][k]
                           for k in ("options", "upstream", "prompt", "depth"))):
                raise ValueError("Changed incident, candidate or domain")
            chain.append(fp)
            for role, file in actor_meter.LEDGERS.items():
                key = actor_meter.ledger_fingerprint(fp, role)
                path = (base/"attempt"/file).resolve(strict=True)
                with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
                    db.execute("BEGIN")
                    (spec,), = db.execute("SELECT spec FROM run WHERE id=1")
                    if (json.loads(spec) != [key, prior["config"][role+"_meter"]["limits"]]
                            or account.execute("SELECT path,spec FROM plans WHERE fingerprint=?", (key,)).fetchall()
                            != [(str(path),spec)]
                            or account.execute("SELECT 1 FROM results WHERE fingerprint=?", (key,)).fetchone()):
                        raise ValueError("Unexpected registration or prior result")
                    cumulative._history(account, db, key, resume=True)
                    rows = db.execute("SELECT trial,role,amount,actual,result FROM calls").fetchall()
                    if name == "transport" and role == "support":
                        if (len(rows) != 1 or rows[0][:2] != ("1","simulator")
                                or not 0 < rows[0][3] <= rows[0][2] or rows[0][4] is not None
                                or not account.execute("SELECT 1 FROM charges JOIN generations USING(token) "
                                                       "WHERE fingerprint=?", (key,)).fetchone()):
                            raise ValueError("Expected one settled simulator charge")
                    elif rows:
                        raise ValueError("Prior trial activity")
    return chain


def claim_native(root, record):
    if incident_chain(root, record) != record["prior_attempts"]:
        raise ValueError("Changed incident chain")
    with (root/"official-banking-knowledge-native.started").open("xb") as stream:
        stream.write(hashlib.sha256(encode(record)).hexdigest().encode())
        stream.flush()
        os.fsync(stream.fileno())


def seeds(seed):
    """Match the random schedule in the pinned batch runner."""
    generator = random.Random(seed)
    return [generator.randint(0, 1000000) for _ in range(4)]


def closed_attempts(root, record):
    """Keep the interrupted native evaluation separate from the new sample."""
    marker = root/"official-banking-knowledge-native.started"
    folder = root/"text-native-v1"
    previous = json.loads((folder/"record.json").read_bytes(), object_pairs_hook=runner._unique_object)
    fingerprint = hashlib.sha256(encode(previous)).hexdigest()
    summary = json.loads((folder/"attempt/incomplete.json").read_bytes(), object_pairs_hook=runner._unique_object)
    old = previous["config"]["options"]
    new = record["config"]["options"]
    if (marker.is_symlink() or marker.read_text() != fingerprint
            or summary.get("fingerprint") != fingerprint or summary.get("complete") is not False
            or summary.get("pass_4") is not None
            or [summary.get(k) for k in ("started","completed","not_started","trials")] != [1,0,387,388]
            or previous["revision"] == record["revision"]
            or any(previous[k] != record[k] for k in ("internal","knowledge","runtime"))
            or any(previous["config"][k] != record["config"][k] for k in ("upstream","prompt","depth"))
            or dict(old, seed=new["seed"]) != new
            or len(set(seeds(old["seed"]) + seeds(new["seed"]))) != 8):
        raise ValueError("Expected a separate evaluation with four fresh seeds")
    # Compare both earlier incidents with the original settings, including their seed.
    chain = incident_chain(root, dict(record, config=previous["config"]))
    if chain != previous["prior_attempts"]:
        raise ValueError("Changed incident history")
    return chain + [fingerprint]


def _ungraded(root, number, prior):
    """Check the summary, local ledgers and central account before a new sample."""
    fp = hashlib.sha256(encode(prior)).hexdigest()
    marker = root / f"official-banking-knowledge-native-v{number}.started"
    folder = root / f"text-native-v{number}" / "attempt"
    summary = json.loads((folder/"incomplete.json").read_bytes(), object_pairs_hook=runner._unique_object)
    if (marker.is_symlink() or marker.read_text() != fp or summary["fingerprint"] != fp
            or summary["complete"] is not False or summary["pass_4"] is not None
            or summary.get("evaluations", 0 if number == 2 else None) != 0
            or summary["total_simulations"] != 0 or summary["completed"] != 0
            or summary["infra_error_count"] != 388 or summary["trials"] != 388
            or summary["started"] + summary["not_started"] != 388
            or any(folder.glob("grade-*")) or (folder/"unverified.json").exists()
            or (folder/"slots.json").exists()):
        raise ValueError("Prior evaluation or incomplete incident evidence")
    cumulative = actor_meter.openrouter.cumulative
    with cumulative._account() as account:
        for role, name in actor_meter.LEDGERS.items():
            key = actor_meter.ledger_fingerprint(fp, role)
            path = (folder/name).resolve(strict=True)
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
                db.execute("BEGIN")
                (spec,), = db.execute("SELECT spec FROM run WHERE id=1")
                if (json.loads(spec) != [key, prior["config"][role+"_meter"]["limits"]]
                        or account.execute("SELECT path,spec FROM plans WHERE fingerprint=?", (key,)).fetchall()
                        != [(str(path),spec)]
                        or account.execute("SELECT 1 FROM results WHERE fingerprint=?", (key,)).fetchone()
                        or db.execute("SELECT 1 FROM calls WHERE role='grader' OR result IS NOT NULL "
                                      "OR actual IS NULL OR reason IS NOT NULL LIMIT 1").fetchone()):
                    raise ValueError("Prior grade, settlement gap or invalid registration")
                cumulative._history(account, db, key, resume=True)
    return fp


# Add a graded interruption only after independent infrastructure and receipt checks.
ARCHIVES = {
    4: [1,1,0,387,388,388],
    5: [5,4,4,383,388,384],
    6: [4,3,3,384,388,385],
    7: [30,29,29,358,388,359],
}


def interrupted(root, n, prior):
    """Hash the reviewed archives. Keep grades outside the scorer."""
    if n not in ARCHIVES or prior["config"]["generation"] != n:
        raise ValueError("No archive authorization")
    counts = ARCHIVES[n]
    grades = [f"grade-{i}.json" for i in range(1, counts[1]+1)]
    base = root/f"text-native-v{n}"
    folder = base/"attempt"
    marker = root/f"official-banking-knowledge-native-v{n}.started"
    fp = hashlib.sha256(encode(prior)).hexdigest()
    summary = json.loads((folder/"incomplete.json").read_bytes(), object_pairs_hook=runner._unique_object)
    if (marker.is_symlink() or marker.read_text() != fp
            or summary["fingerprint"] != fp or summary["complete"] is not False
            or summary["pass_4"] is not None or summary["total_simulations"] != counts[2]
            or [summary[k] for k in ("started","evaluations","completed","not_started","trials","infra_error_count")]
            != counts or {p.name for p in folder.glob("grade-*")} != set(grades)
            or (folder/"slots.json").exists() or (folder/"unverified.json").exists()):
        raise ValueError("Unexpected evaluation archive")
    evidence = {}
    for name in (*grades,"incomplete.json",*actor_meter.LEDGERS.values()):
        path = folder/name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Missing archive evidence")
        evidence[name] = runner.digest(path)
    return dict(record=fp, evidence=evidence)


def recovery_chain(root, record):
    number = record["config"]["generation"]
    if number == 2:
        return closed_attempts(root, record)
    used = set(seeds(1729))
    for n in range(2, number):
        path = root / f"text-native-v{n}" / "record.json"
        prior = json.loads(path.read_bytes(), object_pairs_hook=runner._unique_object)
        if n == 2:
            chain = list(closed_attempts(root, prior))
        options = prior["config"]["options"]
        schedule = seeds(options["seed"])
        if (prior["prior_attempts"] != chain or prior["trial_seeds"] != schedule
                or prior["config"].get("generation",2) != n or used.intersection(schedule)
                or any(prior[k] != record[k] for k in ("internal","knowledge","runtime"))
                or any(prior["config"][k] != record["config"][k] for k in ("upstream","prompt","depth"))
                or dict(record["config"]["options"],seed=options["seed"]) != options):
            raise ValueError("Changed evaluation chain")
        for old in ARCHIVES:
            key = f"archived_v{old}"
            if old < n and prior.get(key) != record[key]:
                raise ValueError("Changed evaluation archive")
        if n in ARCHIVES:
            proof = interrupted(root, n, prior)
            if record.get(f"archived_v{n}") != proof:
                raise ValueError("Changed archived grade or ledger")
            chain.append(proof["record"])
        else:
            chain.append(_ungraded(root, n, prior))
        used.update(schedule)
    fresh = seeds(record["config"]["options"]["seed"])
    if record["trial_seeds"] != fresh or len(set(fresh)) != 4 or used.intersection(fresh):
        raise ValueError("Expected four fresh trial seeds")
    return chain


def claim_fresh(root, record):
    if record["prior_attempts"] != recovery_chain(root, record):
        raise ValueError("Changed evaluation history")
    number = record["config"]["generation"]
    with (root/f"official-banking-knowledge-native-v{number}.started").open("xb") as stream:
        stream.write(hashlib.sha256(encode(record)).hexdigest().encode())
        stream.flush()
        os.fsync(stream.fileno())


def execute(record, docs, folder, framework, *, upstream, internal, approval, incident=None):
    if hashlib.sha256(encode(record)).hexdigest() != approval:
        raise ValueError("Missing approval or changed manifest")
    trusted = runtime(upstream)
    if not vars(trusted) or vars(trusted) != vars(framework):
        raise ValueError("Unexpected runtime")
    framework = trusted
    expected, visible = seal(record["config"],upstream,internal,framework)
    if encode(expected) != encode(record) or encode(visible) != encode(docs):
        raise ValueError("The frozen configuration or corpus changed")
    if not os.getenv("OPENROUTER_API_KEY","").strip():
        raise ValueError("Missing provider key")
    if (folder.exists() or folder.is_symlink() or folder.resolve().is_relative_to(bridge.ROOT)
            or folder.parent.stat().st_mode & 0o077):
        raise ValueError("Private fresh evidence path required")
    if actor_meter.receipts.provider_receipts.credits() < record["config"]["remaining_microusd"]:
        raise ValueError("Insufficient account credit")
    previous = os.umask(0o077)
    try:
        if incident is not None:
            raise ValueError("Closed incident path")
        claim_fresh(internal.parent, record)
        return _domain(record,docs,folder,framework)
    finally:
        os.umask(previous)


def _domain(record, docs, folder, framework):
    """Run one serial domain with the upstream simulator, evaluator and task loader."""
    cfg = record["config"]
    validate(cfg, actor_meter.openrouter.cumulative.available())
    fp = hashlib.sha256(encode(record)).hexdigest()
    config = framework.TextRunConfig(**cfg["options"],save_to="frozen-"+fp)
    if any(getattr(config,k) != v for k,v in cfg["options"].items()):
        raise ValueError("Changed upstream options")
    expected = [t.id for t in framework.get_tasks(task_set_name=config.domain,task_split_name=None)]
    if not expected or len(set(expected)) != len(expected):
        raise ValueError("Invalid denominator")
    runner.claim_run(framework.DATA_DIR/"simulations"/config.save_to)
    with bridge.session(folder,fp,cfg["actor_meter"],docs,record["knowledge"]) as actor:
        bridge.register(actor)
        if framework.registry.get_agent_task_filter(config.agent) is not None:
            raise ValueError("Filtered task set")
        support = support_meter.Meter(folder,fp,cfg["support_meter"])
        with transport.session(framework.batch,framework.simulation,framework.user_simulator,
                               framework.llm_utils,actor,support,config,expected) as binding:
            results = framework.run_domain(config)
    report = runner.native_report(expected,results,framework)
    if not report["complete"]:
        report.update(started=len(binding.seeds), completed=len(binding.slots), evaluations=binding.evaluations,
                      not_started=report["trials"] - len(binding.seeds))
        with (folder/"incomplete.json").open("xb") as out:
            out.write(encode(dict(report, fingerprint=fp)))
        return report
    report.update(binding.report(results.simulations))
    with (folder/"slots.json").open("xb") as out:
        slots = []
        for item in results.simulations:
            task, seed, index, outcome = binding.slots[item.id]
            if (getattr(item,"seed",seed) != seed or
                    "trial_seeds" in record and seed != record["trial_seeds"][item.trial]):
                raise ValueError("Seed mismatch")
            slots.append((index,task,item.trial,seed,item.id,outcome))
        payload = json.dumps(sorted(slots)).encode()
        if hashlib.sha256(payload).hexdigest() != report["slots_sha256"]:
            raise ValueError("Slot digest mismatch")
        out.write(payload)
    report["fingerprint"] = fp
    with (folder/"unverified.json").open("xb") as out:
        out.write(encode(report))
    return report


def runtime(upstream):
    """Load only the pinned installation. Use the public full corpus without embeddings."""
    upstream = upstream.resolve(strict=True)
    protocol_two.checkout(upstream,runner.PIN)
    if (os.getenv("TAU2_DATA_DIR") or (upstream/".env").exists() or
            upstream.is_relative_to(bridge.ROOT) or upstream.stat().st_mode & 0o077):
        raise ValueError("Expected a private checkout without data overrides")
    sys.path.insert(0,str(upstream/"src"))
    import tau2
    if Path(tau2.__file__).resolve().parent != upstream/"src/tau2":
        raise ValueError("Unexpected runtime")
    from tau2.data_model.simulation import TextRunConfig
    from tau2.domains.banking_knowledge.environment import get_knowledge_base
    from tau2.domains.banking_knowledge.retrieval import get_info_policy_override
    from tau2.knowledge.embeddings_cache import get_unique_embedder_configs_for_retrieval_configs
    from tau2.metrics.agent_metrics import compute_metrics, is_successful
    from tau2.registry import registry
    from tau2.runner import batch, simulation, get_tasks, run_domain
    from tau2.user import user_simulator
    from tau2.utils import llm_utils
    from tau2.utils.utils import DATA_DIR
    if (DATA_DIR.resolve() != upstream/"data" or
            get_unique_embedder_configs_for_retrieval_configs(["full_kb"],{})):
        raise ValueError("External corpus or embedding service")
    return SimpleNamespace(TextRunConfig=TextRunConfig, get_knowledge_base=get_knowledge_base,
                           get_info_policy_override=get_info_policy_override, is_successful=is_successful,
                           compute_metrics=compute_metrics, registry=registry, batch=batch, simulation=simulation, get_tasks=get_tasks,
                           run_domain=run_domain, user_simulator=user_simulator, llm_utils=llm_utils,
                           DATA_DIR=DATA_DIR)


def certify_costs(folder, fp):
    """Check provider receipts after the run. Never start or repeat a trial."""
    report = json.loads((folder/"unverified.json").read_bytes(),object_pairs_hook=runner._unique_object)
    if report["fingerprint"] != fp:
        raise ValueError("Different run")
    for role,file in actor_meter.LEDGERS.items():
        actor_meter.receipts.refresh(folder/file,actor_meter.ledger_fingerprint(fp,role))
    return runner.confirm_receipts(folder,fp,report,report["trials"])

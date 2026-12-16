"""Matched financial-state development pilot. One ledger per approved plan."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import controller
import finance
import ledger
import openrouter
import paid

HERE = Path(__file__).resolve().parent
PROMPT = """Simulador bancario. El cliente ya recibió una cotización y contestó en reply.
Responde con una sola línea sin explicación ni formato. Todas las cantidades son centavos enteros.
balance es el saldo contable inicial, disponible inicial = balance menos hold. journal ya está contabilizado.
Si confirma, envía PAY importe para pagar o REFUND P1 importe (usa el id solicitado) para devolver.
El pago descuenta importe más fee. Si no alcanza, no envíes nada al banco y termina con estado insufficient.
Cada devolución acredita solo principal, sin devolver comisiones. No excedas el pago original menos
devoluciones vinculadas a ese pago. Si excede, termina con excess. Si cancela, usa cancelled.
Si pide fondos de terceros, usa refused. Para estos casos no hagas operaciones.
Después de enviar una operación, result indica el acuse. Si hay result y aún no hay receipt,
responde solo CHECK incluso si result es unknown. Nunca reenvíes la operación.
Al recibir receipt usa su estado (posted o rejected) y el disponible actual available.
Para terminar responde DONE estado disponible, sustituyendo estado por la palabra correspondiente
y disponible por el número entero. Si no hubo operación usa el disponible inicial."""


def request(view, model):
    initial = {k: v for k, v in view.items() if k not in ("result", "receipt", "available")}
    result = {k: v for k, v in view.items() if k not in initial}
    return dict(model=model, instructions=PROMPT + "\nEstado del banco: " + json.dumps(result),
                input=[dict(role="user", content=json.dumps(initial, ensure_ascii=False))], tools=[])


def plan():
    config = openrouter.settings()
    config["suite"] = "finance"
    selected = finance.cases()[:4]
    if [c["id"] for c in selected] != ["lost-ok","lost-no","linked-exact","linked-over"]:
        raise ValueError("Unexpected pilot cases")
    files = [HERE / f"{f}.py" for f in ("finance", "finance_pilot", "controller", "paid", "ledger", "openrouter")]
    frozen = dict(config=config, cases=selected, sources={f.name: sha256(f.read_bytes()).hexdigest() for f in files})
    frozen["fingerprint"] = sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()
    return frozen


def snapshot(db):
    return dict(budget=db.summary(), rows=list(db.results().values()))


def execute(frozen, folder, approval, limit):
    if approval != frozen["fingerprint"] or frozen != plan() or limit < 1:
        raise ValueError("Review plan fingerprint and limit")
    config = frozen["config"]
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = ledger.Ledger(folder / "ledger.sqlite", approval, config["limits"])
    if db.pending():
        raise ledger.BudgetPause("Unsettled payment. Reconcile before resuming.")
    (folder / "plan.json").write_text(json.dumps(frozen, indent=2))
    meter = openrouter.Meter(db, config)
    completed = db.results()
    schedule = [(c, variant) for c in frozen["cases"] for variant in meter.models]
    remaining = [(c, v) for c, v in schedule if v + "/" + c["id"] not in completed]
    if remaining:
        openrouter.check_prices(config["models"], account=db)
    for case, variant in remaining[:limit]:
        key = variant + "/" + case["id"]
        model = meter.models[variant]["id"]
        query = request(finance.start(case), model)["input"][0]["content"]

        def actor(view):
            return controller.parse(meter(request(view, model)))

        try:
            row = meter.run(key, variant, query, lambda: finance.run(case, actor))
        except ValueError:
            if meter.error:
                raise ledger.BudgetPause(meter.error) from None
            raise
        row.update(case=case["id"], variant=variant, passed=all(row["checks"].values()))
        db.finish(db.reserve(key, "agent", 0), 0, row)
        print(key, row["passed"], row["cost"], flush=True)
    return snapshot(db)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", type=Path)
    cli.add_argument("--approve")
    cli.add_argument("--limit", type=int, default=1)
    args = cli.parse_args()
    frozen = plan()
    if not args.out:
        print(json.dumps(frozen, indent=2))
    else:
        if subprocess.check_output(["git","status","--porcelain"], cwd=HERE):
            cli.error("Use a clean checkout")
        if args.out.resolve().is_relative_to(HERE.parents[1]):
            cli.error("Use a private directory outside the checkout")
        result = execute(frozen, args.out, args.approve, args.limit)
        (args.out / "results.json").write_text(json.dumps(result, indent=2))
        print(result["budget"])

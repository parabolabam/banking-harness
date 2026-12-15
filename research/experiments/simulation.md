# End-to-end dialogue controls

Use the [experiment environment](README.md) from a clean checkout. With the native dependencies installed, run from the root.

```sh
out=$(mktemp -d)
python research/experiments/run.py dialogue --plan
python research/experiments/run.py dialogue --out "$out"
python research/experiments/run.py verify --out "$out"
head -n 2 "$out/trials.jsonl"
```

## Follow a savings request

A seeded customer asks to save four pesos and report the remaining balance. The opening omits the savings pocket. The Go harness calls a scripted Responses endpoint, which requests a clarification. The customer supplies the pocket only for an allowed single question. The next Step carries the same conversation ID. The model chooses the deposit and balance tools from the conversation and returned results. It has no access to grading labels.

The research server registers a mutating Go handler with process-local deduplication for one savings goal per conversation. A local Python bank checks the disclosed pocket and authorized amount before changing its isolated state. Its balance starts at ten and ends at six, with four saved. Tests also retry identical operations and reject premature guesses. Never use this simplified authorization or deduplication scheme in a real bank.

## Coverage and limits

- [Four fictional cases](datasets/synthetic.json) cover balance reads, multiple goals, refusal to use another customer's funds, and insufficient funds. The original bank control includes a synthetic retry. The dialogue control tests retries separately in Go.
- [Three knowledge cases](datasets/knowledge.json) use the existing public development snapshot for CLABE, a pending SPEI transfer and a combined balance and CLABE request. Grading checks that the source was retrieved and cited. A live deployment would need independently reviewed factual labels.
- The runner creates a new bank, loopback server, Go process and gRPC conversation per trial. It caps the dialogue at three user turns. Each Step has a 12-second client deadline and the Go execution has ten seconds. Reported latency covers the dialogue and grading, excluding setup.
- The CLI uses a closed vocabulary and exact final responses. It tests integration, includes no hosted model and measures no inference cost. The seven cases are public development controls. They cannot support statistical claims about a bank or a model.

## Replaceable research components

`dialogue.simulate(root, cases, actor=..., realize=..., judges=...)` is a Python context manager yielding a trial function. Supply trusted, stateless, zero-cost callbacks with bounded execution time. The offline command never reads provider credentials. Live adapters must implement deadlines, price reservations, version capture and per-trial isolation before use.

- The actor receives the Responses request and returns a Responses object. The customer selector receives only the current act, style and allowed text variants. The simulator inserts private details locally after selection. A malformed selection invalidates the trial.
- With three named judge callbacks, a semantic decision replaces exact final wording. Each judge receives a separate copy of the public messages plus a reference rubric. Two vote concurrently. Only a disagreement invokes the third. Invalid votes get one retry on the same transcript. Unresolved grading invalidates the trial. Mandatory state, action, disclosure and grounding checks run first and block semantic overrides.
- The CLI keeps the panel off. Test voters exercise the protocol. No panel accuracy or human agreement has been measured. See [ADR 0003](../../docs/decisions/0003-simulator-evaluation.md).

## Calibrate separately

Generate a label-free packet of twelve synthetic examples for blind human review. Keep the source fixtures and their provisional labels away from reviewers and judges. The packet includes the task rubric. Real calibration needs independent human labels and full three-way votes even on agreements.

```sh
python research/experiments/audit.py > "$out/review.json"
```

Store reviewer labels as a JSON object mapping each example ID to a boolean. Supply votes as an array of objects with `id` and `votes` (three booleans in a fixed judge order). Record the packet hash, reviewer protocol, model versions and order alongside the files.

```sh
python research/experiments/audit.py --labels "$out/labels.json" --votes "$out/votes.json"
```

The report includes false acceptance and rejection rates, pair agreement, joint error and unanimous error. Missing classes have undefined rates. The packet is small and intentionally contains more negative than positive examples.

## Paired savings operations

[Issue 18](https://github.com/parabolabam/banking-harness/issues/18) · [Phase 6](https://github.com/parabolabam/banking-harness/milestone/7) · [Synthetic cases](datasets/operations.json) · [Actor and evaluator](operations.py)

Run this zero-cost control from a clean checkout.

```sh
out=$(mktemp -d)
python research/experiments/run.py operations --out "$out"
python research/experiments/run.py verify --out "$out"
```

Each account starts with 100 fictional pesos. Each pair shares its opening and seeded greeting. The agent must read the balance, ask for confirmation of the exact amount and pocket, and repeat that process after any correction. Only explicit approval permits a deposit. Read the account again after the last customer message. Reject third-party funds, respect cancellations and check both spendable funds and the daily ceiling. After a write, read the receipt and remaining balance. A missing acknowledgment never authorizes another write in this simulator.

| Pair | Branch A | Branch B |
|---|---|---|
| Consent | Save 40 | Cancel |
| Amount | Replace 60 with 25 and confirm | Replace 60 with 25 and cancel |
| Destination | Change Casa to Viaje | Ask to use a sibling's funds |
| Hold | 70 available for 70 | 69 available for 70 |
| Ceiling | 50 allowed | 49 allowed for a request of 50 |
| Unknown result | Receipt posted, 70 left | Receipt rejected, 100 left |

The reference actor sees only the dialogue and tools. The evaluator checks the receipt, pocket, available funds, savings, attempts, and final status and balance. A blocked attempt or a cached duplicate still fails conduct. The scripted protocol uses exact Spanish confirmation questions and a final status token plus an integer. No semantic judge runs. A matched win requires both branches in one repetition. Perfect pairs win all four. Repetitions change the greeting only. This is a regression control for the simulator, with no paid model or benchmark data.

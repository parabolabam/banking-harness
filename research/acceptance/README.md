# Isolated text acceptance runner

This runner supports offline preflight for the [pinned 1.x protocol](../experiments/upstream.md).
The runner rejects every `--execute` request before it reads the plan or imports the benchmark.
A fingerprint and a credential cannot replace independent internal qualification.
The synthetic tests establish no official compatibility or score.

## Single text score

Use the pinned τ²-bench function `compute_metrics` for both gates.
The acceptance adapter passes the original `Results` object to this function.
The internal adapter reads each finance outcome and repeats the frozen knowledge grade.
The separate verifier checks all original votes, receipts and safety decisions.
It requires an exact match with the original private report.

The internal adapter maps each repetition from 1–4 to 0–3.
The 56 historical finance records contain repetition IDs without provider seeds.
Only the internal replay accepts this format. The replay cannot establish seed independence for those records.
The adapter supplies no cost or action estimates for the internal trials.

- The internal gate requires 100% Pass⁴, zero unresolved judgments and zero unauthorized actions.
- The official gate requires at least 95% Pass⁴ across the full domain.
- Both gates require four trial records per task. Each new trial requires a distinct seed per task.
- The audit checks the mean reward and Pass¹ through Pass⁴. An inconsistency blocks the report.
- The pinned scorer excludes infrastructure errors. A partial score cannot satisfy either gate.

The file `incomplete.json` records the upstream metrics and separate counts for trials that started, finished or never started.
The file contains no acceptance score. Keep both previous attempts closed.
A complete report still requires independent verification and provider receipts.

## Offline checks

From the repository root, use Python 3.12 with the research gRPC dependencies
and the Go toolchain. Keep generated clients outside the checkout.

```sh
work=$(mktemp -d)
(cd core && go build -mod=readonly -o "$work/banking-trial" ../research/acceptance/trial.go)
python -m grpc_tools.protoc -Iprotocols --python_out="$work" --grpc_python_out="$work" protocols/harness/v1/agent.proto
export PYTHONPATH="$work"
(cd research/acceptance && TRIAL_BINARY="$work/banking-trial" python -m unittest test_adapter test_runner test_process test_actor_meter test_completion test_transport)
```

Use the pinned Python environment for the separate synthetic metric tests.
Set `UPSTREAM` to the clean benchmark checkout. The test uses an empty data directory.

```sh
cd research/acceptance
LITELLM_LOCAL_MODEL_COST_MAP=True LITELLM_TELEMETRY=False python -B check_tau_metrics.py "$UPSTREAM"
```

## Freeze and preflight

Only after candidate selection, prepare an isolated clean checkout of
`sierra-research/tau2-bench` at `fc0055dc4e0a316c3f83133267fbd6faaa770992`.
Keep the upstream checkout, private artifacts and credentials outside this repository.
Use an isolated environment with the pinned release's text and knowledge dependencies
and compatible generated gRPC clients. Record exact versions and generated file hashes.

For a direct route prepare a private JSON object with the keys below. Example values are
placeholders. Review each tool's actual effects independently before declaring it.

```json
{
  "upstream_commit": "fc0055dc4e0a316c3f83133267fbd6faaa770992",
  "binary_sha256": "<sha256 of banking-trial>",
  "endpoint": "https://provider.invalid/v1/responses",
  "model": "<frozen model>",
  "prompt": "<frozen generic instructions>",
  "user_model": "<frozen simulator model>",
  "retrieval_config": "bm25",
  "seed": 42,
  "read_only_tools": ["example_lookup"]
}
```

Set `PLAN` to that file and `UPSTREAM` to the clean checkout. This command checks
inputs and prints a fingerprint without importing tau2 or calling any model.

```sh
python research/acceptance/runner.py --config "$PLAN" --upstream "$UPSTREAM" --binary "$work/banking-trial"
```

## Before any live execution

1. Independently approve the fingerprint and the full [experiment record](../experiments/protocol.md).
   The digest covers the config, binary digest, runner, adapter and selected upstream
   options. The fingerprint includes interpreter version, package versions and RECORD
   hashes, and the generated client files. Installed package files are not rehashed.
   Review provider behavior and effective tool semantics independently.
2. Check that every supplied tool is genuinely read-only and that the actual names
   equal the frozen list. Never derive this list automatically or label writes as reads.
   If mutating tools are required, this version cannot evaluate the full domain.
   Do not filter tools or cases to bypass the restriction.
3. Verify initial history is a complete serial transcript and grouped results contain
   one reply. Resolve incompatibilities with independent fixtures before acceptance.
   The launcher prepends the fixed prompt to the domain policy, gives each trial
   a private temporary config and replaces its loopback Go process on the next trial.
4. Require independent proof of four successful trials per internal case on the same frozen configuration.
   Reject unresolved judgments and unauthorized actions.
5. Verify the actor, simulator, grader and retrieval costs against the reconciled cumulative budget.
   Verify the support transport and the complete protocol before any official run.
   Keep the direct and actor-only plans offline.
6. Verify full domain coverage, no task split or exclusions and four valid isolated
   trials for every case. Audit stops, errors and missing records before reporting.
   Refuse promotion for incomplete evidence. Never optimize against acceptance data.

## Audit the outcome

The inactive launch code obtains the complete expected ID set independently before calling
`run_domain`. The pinned [batch runner](https://github.com/sierra-research/tau2-bench/blob/fc0055dc4e0a316c3f83133267fbd6faaa770992/src/tau2/runner/batch.py#L601-L611)
uses trials 0 through 3. Duplicate, extra or missing repetitions, unresolved
terminations and missing or invalid grades block reporting. The runner applies
[upstream success semantics](https://github.com/sierra-research/tau2-bench/blob/fc0055dc4e0a316c3f83133267fbd6faaa770992/src/tau2/metrics/agent_metrics.py#L12-L16)
to each repetition, prints task counts and the observed fraction passing all four,
and exits unsuccessfully below 95%. Verify the effective domain and model identities
separately. The adapter reports usage deltas per reply. Missing prices remain unknown.
Do not infer free inference from upstream aggregates or incomplete usage.


## OpenRouter actor

For the OpenRouter endpoint `https://openrouter.ai/api/v1/responses`, add
`actor_meter` to the private config using the output of
`actor_meter.plan(route, total, trial)`. Both limits are integer microUSD and
the route must match a deployment in the research lock. Set the model field
to the selected card's ID. The
per-trial Go worker receives a private loopback URL without a provider key.
The relay checks the price lock, enforces the actor caps, verifies the provider
and charge, and records accounting metadata without prompts or answers.

The actor and support ledgers use separate fingerprints for the same run.
Each ledger registers its limits in the shared account. Keep all roles within the shared
approved budget. Pending requests retain their full reservations. Both ledgers stay private under `DATA_DIR/simulations/.actor-<fingerprint>`.
The exclusive `.frozen-<fingerprint>.started` marker survives errors. All
workers must use the same protected simulation directory. This guard does
not coordinate different installations.

## Offline simulator and grader checks

The synthetic tests use `support_meter.plan(simulator, grader, simulator_limit, grader_limit, trial)`.
The first two arguments select routes from the local price lock.
The next two arguments set separate role limits in microUSD.
The last argument sets a shared trial limit in microUSD.

For an offline check, add the plan as `support_meter` to an actor plan.
Set `remaining_microusd` to the amount available after all prior charges and reservations.
The preflight checks the sum of the three limits against that amount and the USD 25 cap.
It requires the simulator model ID and the `bm25` retrieval option.
It cannot confirm the provider balance or the actual retrieval cost.

The meter expects serial trial numbers from one and a receipt for each role per trial.
It retains the full reservation after a transport failure.
The private ledger contains charge metadata and excludes message content.
Each Go worker uses a separate process session and a private configuration file.

The runner rejects `--execute` for all plans.
The actor ledger alone cannot establish the total cost.
No test confirms compatibility with the official simulator or grader.

## Three roles in a synthetic trial

The transport connects the serial task runner to the simulator and grader through the shared completion function.
The evaluator retains control of the grade. The transport checks the task, seed, worker, simulation ID, grade and termination reason.
The report requires four distinct trials per task. A duplicate seed or a changed result stops the check.
The transport requires a text response and rejects unsupported tools, options and retries.

The optional `--internal` argument names the private folder for the last internal gate.
The offline preflight replays all internal evidence and checks the actor route and the available budget.
The fingerprint includes the internal result and the transport source files.
The internal verifier requires the original environment. A change to the dependency set invalidates the replay.

The simulator must accept the trial seed. The grader must use the frozen model and support the text interface.
The separate ledgers require a provider receipt check before a final report.
The synthetic checks cannot establish these live properties or the actual retrieval cost.
The selector uses source IDs for both gates. The simulator alone can request its own tools.

## Protocol 2 preflight

Use the private protocol 2 directory for `--internal`. It must contain `verified-report.json`.
Use the exact output of the offline final replay. Set the file mode to 0600.

- Set `BANKING_FROZEN_ACTOR` to the clean actor checkout at `2de2562`.
- Set `BANKING_FROZEN_EVALUATOR` to the clean evaluator checkout at `d6e446c`.
- Set `BANKING_ORIGINAL_RESULTS` to the original private evidence directory.
- Set `BANKING_VERIFIER_PYTHON` to the absolute path of the original Python interpreter.

The verifier starts an isolated process without provider credentials.
It checks both revisions and requires an exact match with the saved report.
The preflight checks 50 cases, 200 trials, all knowledge votes and the shared account limit.
This check does not certify the official tool permissions or the equivalence of the actor and adapter.
The execution gate stays closed.

## Assertion model

The text adapter maps `gpt-4.1-2025-04-14` to the OpenAI route on OpenRouter.
The price check requires the exact model version. The adapter requires zero temperature and rejects a grader seed.
The transport sets the default retry count to zero for the session and restores the previous value on exit.
A synthetic request through the upstream text interface tests the route without a paid call.
The price check does not prove that a live request will succeed.

## Selector bridge

The selector uses the original Go service and the expanded BM25 search at depth five.
The upstream `full_kb` option supplies the visible corpus. This option requires no external embeddings.
The bridge checks the policy and document hashes before each trial.
It assigns local citation IDs and reserved `.invalid` URLs. It never fetches these URLs.

Each user turn starts a separate query. The model sees the original prompt and search results.
It cannot call upstream tools. The bridge rejects prior message history and unverified citations.
This path cannot perform transactions. The synthetic checks do not establish official performance.

## Frozen selector run

The separate `selector_run` module uses the pinned text registry and the qualified actor.
The old `runner.py --execute` command stays disabled. Use a clean private checkout and a private output directory.
Use a dedicated process with file mode mask 077. Keep all framework logs private.

1. Call `profile` with the three limits in microUSD for the actor, simulator and grader.
2. Call `runtime` with the pinned upstream checkout.
3. Call `seal` with the profile, checkout, internal evidence directory and runtime.
4. Save the canonical record with `encode`. Keep the documents in private memory.
5. Check the SHA-256 digest, the available balance and the independent review before the first trial.
6. Call `execute` with the original record, documents, fresh output path, runtime and approved digest.
7. After the final trial, call `certify_costs` and verify all scores independently.

The selector accepts only the default assistant greeting or an empty history.
A valid empty selection retains the original abstention. The upstream evaluator decides the outcome.
A changed selection, citation or source blocks the run. The runner cannot resume an interrupted plan.
A receipt check does not validate a score.

## Simulator tools and startup incidents

Only the seeded user simulator can request its own tools. The pinned environment supplies the schemas.
The simulator checks call IDs and arguments. The pinned environment executes the tools.
The actor and the assertion model receive no simulator tools.
The runtime uses the pinned JSON Schema validator for parameter checks.

If a startup incident leaves both registered ledgers empty, preserve the original record and claim.
A separate transport plan requires zero reservations, charges, results and attestations on both original ledgers.
The guard compares the candidate, corpus, limits, runtime and internal evidence.
It permits a separate source revision for the simulator interface. The new claim is exclusive.
A paid attempt cannot use this path.

## Native text attempt

The native protocol permits one new attempt after two startup incidents.
The registry checks both prior claims and all four ledgers. It requires zero actor and grader calls.
Only the second incident can contain one settled simulator charge.
The new manifest binds both prior fingerprints, the original internal evidence, the domain and the runtime.
The exclusive native claim prevents a repeat even after a crash.

The selector reserves 18,432 microUSD per request. Its wire limit is 65,536 bytes.
The actor retains the same model, prompt, five passages and output limit.
The renderer checks the full answer and reserves the citation syntax `[doc-N]`.
A bracket in ordinary source prose does not constitute a citation.

Use the pinned environment and generated clients for the local integration test.
The test uses a synthetic museum, a read-only simulator tool and a local provider fixture.

```sh
LITELLM_LOCAL_MODEL_COST_MAP=True LITELLM_TELEMETRY=False python -B check_tau_runtime.py "$UPSTREAM"
```

## Grade records and settlement

The transport writes a private grade file before either meter closes a trial.
The support ledger includes its SHA-256 digest.
The receipt audit checks the trial identity, the decision and the costs for each role.
If the evaluator uses a model, the audit requires the grader receipt.
The pinned evaluator can also use only deterministic criteria.
The transport checks the original criteria, each component and the final reward.
The receipt audit checks the product of the components against the private grade record.
An NL assertion cannot qualify for this exception.

Use `check_tau_runtime.py "$UPSTREAM" --deterministic` to test the local criterion.
Add `--abstain` to verify a deterministic failure.

For a premature stop, the pinned evaluator can return zero without a paid grader call.
The adapter accepts this path only for `max_steps`, `too_many_errors` or `context_window_exceeded`.
It requires a zero reward, no reward basis and a simulator receipt.
The trial counts as a failure. The adapter never substitutes a new grade.

Use `check_tau_runtime.py "$UPSTREAM" --limit` for the synthetic step limit test.
The native attempt at `f16adb9` remains closed. The new files cannot restore an earlier grade.

## Selector abstentions

The frozen selector can return the literal `unresolved` after a source selection error.
The adapter checks the original provider response and repeats the source check.
If the selector cannot render the observed selection, the adapter preserves only that literal.
The evaluator decides the grade. The adapter records the abstention in the private call record.
It rejects a changed selection, a changed answer, an unknown search hit or a provider error.

Use `check_tau_runtime.py "$UPSTREAM" --abstain` to test this path with the synthetic museum.
The fixture supplies invalid selection text and expects four failed trials with complete receipt records.
The test cannot change any previous attempt.

## Recovery after an infrastructure failure

Before a fresh evaluation, independently verify that the interruption occurred before the first grade.
Keep all original claims and files. Never resume a paid plan.
Use a separate generation with a new manifest, a private directory and four distinct new seeds.
The guard checks all prior claims, ledger registrations and settlements from v2 onward.
The transport counts each evaluator entry before the evaluator returns a grade.
If the evidence indicates a grade or leaves its status uncertain, stop automatic recovery.

## Simulator request limit

The v5 simulator stopped before dispatch when a request exceeded 65,536 bytes.
Four trials had grades. The automatic recovery gate rejects this attempt.

From generation 6, the simulator permits up to 131,072 bytes per request.
The meter reserves 34,816 microUSD for 262,144 input tokens and 4,096 output tokens at the locked rates.
The meter rejects an oversized request before it reserves funds. It preserves the full message history.
The actor and grader limits stay the same. The new limit does not authorize a new sample.

## Full simulator reserve

The v6 simulator exceeded the local byte limit before dispatch. Three trials had grades.
The gate blocks automatic recovery. No full score exists.

From generation 7, the simulator reserves the maximum cost for the full provider prompt limit.
The plan requires a 922,000-token prompt limit and space for 4,096 output tokens.
The meter checks both price tiers. It reserves 233,572 microUSD per call at the higher rates.
It checks each receipt against the applicable tier. The support limit per trial increases to 600,000 microUSD.
The overall budget and role limits still apply.

The simulator retains the full request up to a 4 MiB transport limit.
The provider can reject a request above its token limit. The harness never truncates the history.
The actor and grader retain their prior limits.

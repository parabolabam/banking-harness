# Isolated text acceptance runner

This is an opt-in integration for the [pinned 1.x protocol](../experiments/upstream.md).
The offline tests exercise synthetic messages, registration doubles and process
cleanup. No official compatibility or benchmark score is established by these tests.

## Offline checks

From the repository root, use Python 3.12 with the research gRPC dependencies
and the Go toolchain. Keep generated clients outside the checkout.

```sh
work=$(mktemp -d)
(cd core && go build -mod=readonly -o "$work/banking-trial" ../research/acceptance/trial.go)
python -m grpc_tools.protoc -Iprotocols --python_out="$work" --grpc_python_out="$work" protocols/harness/v1/agent.proto
export PYTHONPATH="$work"
(cd research/acceptance && TRIAL_BINARY="$work/banking-trial" python -m unittest test_adapter test_runner test_process)
```

## Freeze and preflight

Only after candidate selection, prepare an isolated clean checkout of
`sierra-research/tau2-bench` at `fc0055dc4e0a316c3f83133267fbd6faaa770992`.
Keep the upstream checkout, private artifacts and credentials outside this repository.
Use an isolated environment with the pinned release's text and knowledge dependencies
and compatible generated gRPC clients. Record exact versions and generated file hashes.

Prepare a private JSON object with exactly the keys below. Example values are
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
  "tools": {"example_lookup": "read", "example_transfer": "write"},
  "harness": {
    "timeout_seconds": 900,
    "max_iterations": 60,
    "max_tool_calls": 100,
    "max_tool_corrections": 5,
    "max_retries": 5,
    "max_output_retries": 1,
    "max_output_tokens": 8192,
    "tolerant": true,
    "reasoning_effort": "",
    "prices": {"input": 0.15, "cached_input": 0.03, "output": 0.5}
  },
  "max_concurrency": 4,
  "budget_usd": 100
}
```

The `harness` limits apply to one turn, from a user message to the answer. Prices are USD
per million tokens. `tolerant` accepts [reply shapes of open-weight providers](../../README.md#provider-compatibility).
An empty `reasoning_effort` leaves the provider default.

Set `PLAN` to that file and `UPSTREAM` to the clean checkout. This command checks
inputs and prints a fingerprint without importing tau2 or calling any model.

```sh
python research/acceptance/runner.py --config "$PLAN" --upstream "$UPSTREAM" --binary "$work/banking-trial"
```

## Before any live execution

1. Independently approve the fingerprint and the full [experiment record](../experiments/protocol.md).
   The digest covers the config, binary digest, runner, adapter, budget and selected
   upstream options. It cannot attest to provider behavior, dependency state or effective tool semantics.
2. Review whether each supplied tool changes state and freeze it as `read` or `write`.
   The adapter compares the frozen effects with the declarations that tau2 uses to replay
   state. A missing tool, an extra tool or a different effect aborts the run. The
   environment runs each yielded call once, and the adapter never yields the same call
   twice. Do not filter tools or cases.
3. Verify initial history is a complete serial transcript and grouped results contain
   one reply. Resolve incompatibilities with independent fixtures before acceptance.
   The launcher prepends the fixed prompt to the domain policy, gives each trial
   a private temporary config and replaces the worker's loopback Go process on its next trial.
4. Arrange explicit funding, external spending limits, an overall timeout and protected
   logs. Inject HARNESS_API_KEY plus separate upstream simulator, grader and retrieval
   credentials where required. `budget_usd` stops new trials once the recorded agent and
   simulator spend reaches it. Trials in progress finish, so allow for an overshoot of up
   to `max_concurrency` dialogs. Replies without an exact cost are priced from their known
   tokens at the full input rate. The budget misses grader calls, the last simulator
   message of each dialog, failed requests without usage and simulator models that LiteLLM
   cannot price. Keep the provider limit as the hard stop.
5. Only an authorized operator may add both `--execute` and `--approved-sha256 HEX`
   to the preflight command. Use one runner process. `max_concurrency` sets its workers. Never run parallel copies.
   The upstream seed controls scheduling and cannot guarantee model determinism.
6. Verify full domain coverage, no task split or exclusions and four valid isolated
   trials for every case. Audit stops, errors and missing records before reporting.
   Refuse promotion for incomplete evidence. Never optimize against acceptance data.

## Audit the outcome

The runner obtains the complete expected ID set independently before calling
`run_domain`. The pinned [batch runner](https://github.com/sierra-research/tau2-bench/blob/fc0055dc4e0a316c3f83133267fbd6faaa770992/src/tau2/runner/batch.py#L601-L611)
uses trials 0 through 3. Duplicate, extra or missing repetitions, unresolved
terminations and missing or invalid grades block reporting. The runner applies
[upstream success semantics](https://github.com/sierra-research/tau2-bench/blob/fc0055dc4e0a316c3f83133267fbd6faaa770992/src/tau2/metrics/agent_metrics.py#L12-L16)
to each repetition, prints task counts, the observed fraction passing all four (`pass_4`)
and the fraction of passed trials (`pass_1`), and exits unsuccessfully below 95% `pass_4`.
A trial that ended in an infrastructure error, including every harness stop, counts as a
failure and is reported in `infrastructure_errors`. Upstream metrics drop such trials, so
its numbers can be higher. An aborted or underfunded run prints its spend and no score. Verify the effective domain and model identities
separately. The adapter reports usage deltas per reply. Missing prices remain unknown.
Do not infer free inference from upstream aggregates or incomplete usage.

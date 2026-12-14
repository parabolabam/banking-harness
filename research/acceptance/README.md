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
   options. It cannot attest to provider behavior, dependency state or effective tool semantics.
2. Check that every supplied tool is genuinely read-only and that the actual names
   equal the frozen list. Never derive this list automatically or label writes as reads.
   If mutating tools are required, this version cannot evaluate the full domain.
   Do not filter tools or cases to bypass the restriction.
3. Verify initial history is a complete serial transcript and grouped results contain
   one reply. Resolve incompatibilities with independent fixtures before acceptance.
   The launcher prepends the fixed prompt to the domain policy, gives each trial
   a private temporary config and replaces its loopback Go process on the next trial.
4. Arrange explicit funding, external spending limits, an overall timeout and protected
   logs. Inject HARNESS_API_KEY plus separate upstream simulator, grader and retrieval
   credentials where required. The launcher does not enforce a dollar budget.
5. Only an authorized operator may add both `--execute` and `--approved-sha256 HEX`
   to the preflight command. Use one process and one worker. Never run parallel copies.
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
to each repetition, prints task counts and the observed fraction passing all four,
and exits unsuccessfully below 95%. Verify the effective domain and model identities
separately. The adapter reports usage deltas per reply. Missing prices remain unknown.
Do not infer free inference from upstream aggregates or incomplete usage.

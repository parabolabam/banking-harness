# Reproducible development controls

Use a **clean Git checkout** and a dedicated output directory outside it. All suites are offline after setup. The runner supports POSIX hosts and one local SQLite database per run.

| Suite | Intervention | What a pass means |
| --- | --- | --- |
| bank | Scripted reference actor and a fresh fictional bank | All state, action, disclosure, policy and retry assertions hold |
| retrieval | Scripted provider forces one BM25 search through the Go gRPC server | A relevant public Plata passage ranks first |
| dialogue | Seeded Spanish customer, scripted Responses endpoint and isolated Go agent service | Bank state, tool actions, disclosure, cited evidence and the final answer satisfy independent assertions |

All three suites use scripted controls, are ineligible for promotion and schedule four repetitions per scenario. Repetitions of deterministic controls test repeatability and do not supply independent evidence of model reliability.

## Docker

From the repository root, use Docker BuildKit with a Linux amd64 builder. Build once with network access. Mount only a clean development checkout with its own Git metadata, free of credentials and private files.

```sh
docker build --platform linux/amd64 --build-context core=./core -t banking-experiments ./research/experiments
out=$(mktemp -d)
docker run --rm --platform linux/amd64 --network none --read-only --tmpfs /tmp:exec \
  --user "$(id -u):$(id -g)" -v "$PWD:/repo:ro" -v "$out:/out" \
  --entrypoint sh banking-experiments research/experiments/check.sh /out
echo "$out"
```

## Native setup

Use Go 1.25 and CPython 3.12 on Linux amd64 or macOS arm64. The lock lists allowed wheels for those targets.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r research/experiments/requirements.txt
(cd core && go mod download && go mod verify)
out=$(mktemp -d)
sh research/experiments/check.sh "$out"
```

## Run the development tests

After native setup, run from the repository root. Discovery loads [tests/](tests/) with the experiment modules on the import path.

```sh
python -m unittest discover -s research/experiments
```

## Run, pause, resume and verify

```sh
out=$(mktemp -d)
runner=research/experiments/run.py
python "$runner" retrieval --plan
python "$runner" retrieval --out "$out" --limit 3
python "$runner" retrieval --out "$out"
python "$runner" verify --out "$out"
```

Use `bank` for the isolated simulator or [`dialogue` for end-to-end conversations](simulation.md). The default seed is 1729. Supply the same `--seed` for matched runs. A different seed, revision or runtime requires a fresh directory. A file lock prevents overlapping writers. The runner recovers interrupted zero-cost reservations locally. Settled trials remain unchanged. Avoid network shares.

| Artifact | Use |
| --- | --- |
| manifest.json | Public plan, exact Git revision/tree, file hashes, runtime inventory and trial seeds |
| ledger.sqlite | Local restart state and atomic spend reservations in millionths of a US dollar |
| trials.jsonl | Ordered outcomes, latency, synthetic actions and diagnostics |
| report.json | Counts, descriptive scores, budget, latency and stable outcome digest excluding timing |
| SHA256SUMS | Accidental corruption detection for the three portable JSON artifacts |

Verify checksums and recompute metrics with `verify`. The checksum list is unsigned. Keep a trusted external copy. Compare `outcome_sha256` across fresh executions of the same plan. CI stores synthetic reports for 30 days. Archive durable evidence separately for any published experiment. Retain the database locally for continuation.

[Research protocol](protocol.md) · [Upstream compatibility](upstream.md) · [Storage and reproducibility decision](../../docs/decisions/0002-experiment-records.md)

## Model experiments

See the [local model setup and registered design](models.md), [Plata pilot results](pilot.md) and [isolated acceptance preflight](../acceptance/README.md). The pilot stopped before both validation gates. The synthetic integration tests require no provider or benchmark credentials.

# Reproducible development controls

For Spanish questions from six jurisdictions, see the [public banking development set](datasets/public_bank/README.md) and its offline retrieval check.
See the [financial simulator and matched pilot](finance.md) for fee, hold and linked refund cases. The [native dialogue experiment](native-finance.md) measures four-trial reliability.

Use a **clean Git checkout** and a dedicated output directory outside it. The four controls below are offline after setup. The runner supports POSIX hosts and one local SQLite database per run.

| Suite | Intervention | What a pass means |
| --- | --- | --- |
| bank | Scripted reference actor and a fresh fictional bank | All state, action, disclosure, policy and retry assertions hold |
| retrieval | Scripted provider forces one BM25 search through the Go gRPC server | A relevant public Plata passage ranks first |
| dialogue | Seeded Spanish customer, scripted Responses endpoint and isolated Go agent service | Bank state, tool actions, disclosure, cited evidence and the final answer satisfy independent assertions |
| plata | Two local Qwen snapshots, six development questions, four trials each | Required content and citations backed by observed searches |

The first three suites use scripted controls, are ineligible for promotion and schedule four repetitions per scenario. Repetitions of deterministic controls test repeatability and do not supply independent evidence of model reliability.

## Plata in one place

For opt-in [paid runs](paid.md), choose [OpenAI Direct](configs/paid.toml) or [OpenRouter](configs/openrouter.toml). The following commands use local models.

Edit [settings](configs/plata.toml) and the [prompt](prompts/instruction.txt). The [development questions](datasets/plata_dev.json) and [corpus membership](datasets/corpora.json) are versioned inputs. Commit changes before planning. The [historical results](results/pilot.md) retain their original configuration.

After [native setup](#native-setup), preview the resolved configuration and schedule without model weights. Install [local snapshots](models.md) before execution.

```sh
python research/experiments/run.py plata --plan
out=$(mktemp -d)
python research/experiments/run.py plata --out "$out" --limit 3
python research/experiments/run.py plata --out "$out"
python research/experiments/run.py verify --out "$out"
python research/experiments/screen.py "$out"
```

The same command resumes from SQLite. Use an empty output directory for a different prompt or revision. An optional `--prompt FILE` supplies complete plain text. Its text and hash enter the private manifest. Keep secrets out of prompts.

`run.py plata` replaces the former `compare.py --out` command. [Comparison](compare.py) only computes paired statistics. [GEPA](tune.py) remains a separate optimization step. Both use [the same grading and corpus code](plata.py). The local runner authorizes zero external spend.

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

See the [local model setup and registered design](models.md), [Plata pilot results](results/pilot.md) and [isolated acceptance preflight](../acceptance/README.md). The pilot stopped before both validation gates. The synthetic integration tests require no provider or benchmark credentials.

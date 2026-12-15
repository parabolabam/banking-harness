# Local CPU snapshots

Use Linux x86-64 with Python 3.12, OpenSSL 3, curl, and an executable temporary directory. Allow 2 GB for the downloads and additional RAM for inference. Keep the files outside the checkout, in a private directory. Review the upstream licenses for [Qwen2.5 0.5B](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF), [Qwen2.5 1.5B](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) and [llama.cpp b8190](https://github.com/ggml-org/llama.cpp/releases/tag/b8190).

## Install once

From the directory containing `models.py`, fetch the snapshots using the revision and SHA-256 pins in that module. Downloads use anonymous public URLs. The launcher verifies the hashes again on each start, then extracts only the verified server and libraries. Do not extract the runtime manually.

```sh
export LOCAL_MODEL_DIR="$HOME/.cache/banking-harness"
python - <<'PY'
import os, subprocess
from pathlib import Path
from models import SNAPSHOTS, RUNTIME_SHA256, _verify

cache = Path(os.environ["LOCAL_MODEL_DIR"])
cache.mkdir(mode=0o700, parents=True, exist_ok=True)

def fetch(name, url, digest):
    path = cache / name
    if path.exists():
        with path.open("rb") as f:
            _verify(f, digest)
        return
    temp = path.with_suffix(".part")
    subprocess.run(["curl", "-fSL", "--proto", "=https", "--retry", "2",
                    "--max-time", "1800", "-o", temp, url], check=True)
    with temp.open("rb") as f:
        _verify(f, digest)
    temp.replace(path)

fetch("bin.tar.gz", "https://github.com/ggml-org/llama.cpp/releases/download/b8190/"
      "llama-b8190-bin-ubuntu-x64.tar.gz", RUNTIME_SHA256)
for size, (revision, digest) in SNAPSHOTS.items():
    name = f"qwen2.5-{size}b-instruct-q4_k_m.gguf"
    fetch(name, f"https://huggingface.co/Qwen/Qwen2.5-{size}B-Instruct-GGUF/resolve/{revision}/{name}", digest)
PY
```

## Smoke check

```sh
python - <<'PY'
import json
from urllib.request import Request, build_opener, ProxyHandler
import models
http = build_opener(ProxyHandler({}))
for size in models.SNAPSHOTS:
    with models.server(size) as (endpoint, model):
        data = json.dumps(dict(model=model, input="2+3? Give the number only.",
                               store=False, max_output_tokens=16)).encode()
        request = Request(endpoint, data, {"Content-Type": "application/json"})
        with http.open(request, timeout=30) as response:
            print(model, json.load(response)["output"])
PY
```

The launcher binds an ephemeral IPv4 loopback port and returns the full Responses endpoint. Keep the client and server in the same network namespace. In containers mount the cache read-only, set `LOCAL_MODEL_DIR` to the mount path, and provide writable executable temporary storage. Local inference requires no paid API or outbound connection. Use a trusted host because other local users can reach the unauthenticated port.

## Repeating trials

Both Q4_K_M models use the same server build, four CPU threads, one slot, a 4096-token context, the embedded Jinja template and disabled prompt caching. Generation defaults to temperature 0.35, top-k 40, top-p 0.9 and random per-request seeds (`-1`). Explicit request parameters override those defaults, including greedy reflection. Capture `models.metadata(size)` with the results. These settings reproduce the experiment configuration. Individual answers and token counts can vary. Identical answers across trials are possible. The smoke check measures connectivity only.

## Current development comparison

The [configuration](configs/plata.toml) controls sampling, request bounds and the search limit. Before launching local models, the Go replay checks the original six questions against the 15-document pilot corpus. Limit 2 retrieved every required ID for five questions. The lost-card passage ranked third. Limit 3 covers all six. This development-set choice says nothing about unseen cases or the queries a model actually issues.

Schema 2 records the resolved prompt, sampling, model hashes and matched schedule. The combined report uses nearest-rank latency and excludes outages from capability. Operational scores count outages as failures. Per-model paired statistics preserve the original median and count all stops as failures. Local compute prices remain unknown. Use a new directory for this version.

## Local commands

From a clean checkout with Go modules cached and the hash-locked Python environment installed, choose fresh private output paths outside the repository.

```sh
python research/experiments/run.py plata --out /tmp/plata-baseline
python research/experiments/tune.py --out /tmp/plata-pilot --budget 16 --seed 42
```

First measure the effect of model size on coverage of six distinct development questions, four fresh conversations each. This exhausts the development set. Count every stop as a failure. Both models see the same 15-document index, BM25 search and prompt. Size order is fixed, so latency is descriptive only. Random sampling and machine load prevent exact replication. The bootstrap seed controls resampling only.

Then test whether choosing one of three bank-neutral additions improves the small model's development score. GEPA 0.1.4 sees training diagnostics for reflection and validation scores for selection. Cap student evaluations at 16, stopping before a full iteration could exceed the cap. Invalid selections preserve the original prompt. Each student turn allows three model calls, two tool calls and 128 requested output tokens per call. The reflector requests 128 at temperature zero. All inference is local with zero external spend authorized. CPU and energy prices are unknown.

Score 75% required-pattern coverage and 25% citation completeness, with a veto on forbidden patterns or stops. The weight favors answer content for optimization. Binary success requires both components in full. This screen cannot certify factuality, tool order or safety. No model here qualifies as a strong reference. No holdout, Nu or official tasks enter either command. Do not promote from these scores.

## Prospective evidence checks

The original registration and evidence above refer to commit 7b2561d. For new runs, require one completed search and each relevant ID in a separate pair of square brackets. Reject unrelated or missing citations, missing evidence and recognizable raw tool output. Invalid evidence earns zero. This change addresses three false positives in the [original pilot](results/pilot.md). The seed wording also changes to specify the citation format, so a new run cannot isolate a prompt effect against the historical baseline.

The local serial worker observes the harness replay on loopback, retaining only ranked document IDs per completed search in the trial result. It never infers search activity from answer text. An interrupted call without a replay may be absent. Keep the private trial directory protected. These checks cannot establish semantic correctness. The original grades remain available through original_score for historical audits.

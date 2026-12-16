#!/bin/sh
# Run from a clean Git checkout. Outputs stay outside tracked files.
set -eu
root=$(git rev-parse --show-toplevel)
cd "$root"
out=${1:?provide an empty output directory}
mkdir -p "$out"
script=research/experiments/run.py
(cd core && go test -mod=readonly ../research/experiments/simserver.go ../research/experiments/simserver_test.go)
python -m unittest discover -s research/experiments
for suite in bank retrieval dialogue; do
    python "$script" "$suite" --plan > "$out/$suite-plan.json"
    python "$script" "$suite" --out "$out/$suite" --limit 3 >/dev/null
    python "$script" "$suite" --out "$out/$suite" >/dev/null
    python "$script" verify --out "$out/$suite"
    python "$script" "$suite" --out "$out/$suite-repeat" >/dev/null
done
python - "$out" <<'PY'
import json
import sys
from pathlib import Path

out = Path(sys.argv[1])
for suite in ("bank", "retrieval", "dialogue"):
    def read(folder):
        return json.loads((out / folder / "report.json").read_bytes())
    a, b = read(suite), read(suite + "-repeat")
    assert a["data_valid"] and a["outcome_sha256"] == b["outcome_sha256"]
    assert a["budget"]["spent"] == 0 and not a["promotion_eligible"]
    if suite in ("bank", "dialogue"):
        assert a["counts"]["fail"] == 0
    else:
        baseline = json.loads(Path("research/retrieval/results.json").read_bytes())
        assert a["capability"]["pass1"] == baseline["bm25"]["hit_at_1"]
PY

# Exercise only synthetic adapter doubles. Never install or import the benchmark in CI.
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
python -m grpc_tools.protoc -Iprotocols --python_out="$work" --grpc_python_out="$work" protocols/harness/v1/agent.proto
(cd core && go test -mod=readonly ../research/acceptance/trial.go ../research/acceptance/trial_test.go)
(cd research/acceptance && PYTHONPATH="$work" python -m unittest test_adapter test_runner)
(cd core && go build -mod=readonly -o "$work/trial" ../research/acceptance/trial.go)
(cd research/acceptance && PYTHONPATH="$work" TRIAL_BINARY="$work/trial" python -m unittest test_process test_actor_meter test_completion test_transport)

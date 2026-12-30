#!/usr/bin/env bash
# Prepare an isolated workspace and compare the candidates of a plan.
#
#   research/tuning/probe.sh              free checks only
#   research/tuning/probe.sh --execute    free checks, then the paid comparison
#
# ENV_FILE and KEY_NAME locate the OpenRouter key. The key is never printed.
set -euo pipefail

PIN=fc0055dc4e0a316c3f83133267fbd6faaa770992
root=$(cd "$(dirname "$0")/../.." && pwd)
work=${WORK_DIR:-$HOME/.cache/banking-harness-probe}
plan=${PLAN:-$root/research/tuning/probe.json}
env_file=${ENV_FILE:-$root/.env}
key_name=${KEY_NAME:-OPENROUTER_API_KEY}

for tool in git go uv; do
  command -v "$tool" >/dev/null || { echo "Install $tool first" >&2; exit 1; }
done
mkdir -p "$work/gen"

if [ ! -d "$work/upstream/.git" ]; then
  git clone -q --filter=blob:none https://github.com/sierra-research/tau2-bench "$work/upstream"
fi
git -C "$work/upstream" checkout -q "$PIN"
export UV_PROJECT_ENVIRONMENT="$work/venv"
(cd "$work/upstream" && uv sync -q --frozen --python 3.12 --extra knowledge)
python=$work/venv/bin/python
uv pip install -q --python "$python" grpcio==1.76.0 grpcio-tools==1.76.0 protobuf==6.33.5
(cd "$root/core" && go build -mod=readonly -o "$work/banking-trial" ../research/acceptance/trial.go)
(cd "$root" && "$python" -m grpc_tools.protoc -Iprotocols --python_out="$work/gen" \
  --grpc_python_out="$work/gen" protocols/harness/v1/agent.proto)

export PYTHONPATH="$work/gen" TRIAL_BINARY="$work/banking-trial"
cd "$root/research/tuning"
"$python" -m unittest check_tasks check_compare > "$work/checks.log" 2>&1 ||
  { tail -n 30 "$work/checks.log" >&2; exit 1; }
echo "Free checks passed"

[ "${1:-}" = "--execute" ] || exit 0
[ -f "$env_file" ] || { echo "No file $env_file" >&2; exit 1; }
key=$("$python" -c 'import sys
from dotenv import dotenv_values
print(dotenv_values(sys.argv[1]).get(sys.argv[2]) or "")' "$env_file" "$key_name")
[ -n "$key" ] || { echo "No $key_name in $env_file" >&2; exit 1; }
out=$work/runs/$(date +%Y%m%d-%H%M%S)
mkdir -p "$work/runs"
HARNESS_API_KEY="$key" OPENROUTER_API_KEY="$key" "$python" compare.py --plan "$plan" \
  --binary "$TRIAL_BINARY" --out "$out" --execute
echo "Results: $out"

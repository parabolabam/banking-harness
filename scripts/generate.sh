#!/bin/sh
# Run with Go 1.25+ and protoc 25.5 on PATH.
set -eu
cd "$(dirname "$0")/.."
if [ "$(protoc --version)" != "libprotoc 25.5" ]; then
    echo "Install protoc 25.5 to regenerate the checked-in Go bindings" >&2
    exit 1
fi

tools=$(mktemp -d)
trap 'rm -rf "$tools"' EXIT
export GOBIN="$tools" PATH="$tools:$PATH"
go install google.golang.org/protobuf/cmd/protoc-gen-go@v1.36.6
go install google.golang.org/grpc/cmd/protoc-gen-go-grpc@v1.5.1

module=github.com/parabolabam/banking-harness/core
protoc -I protocols \
    --go_out=core --go_opt=module="$module" \
    --go-grpc_out=core --go-grpc_opt=module="$module" \
    protocols/harness/v1/agent.proto

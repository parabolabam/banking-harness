# Banking Harness

A Go service for running banking support agents over gRPC. The service supports a stateful conversation over a stateless Responses endpoint. It starts in health-only mode unless a model is configured.

## Try an agent conversation offline

With Go 1.25 or later, run the black-box smoke test from the repository root.

```sh
cd core
go test -count=1 -v ./agent -run '^TestConversation$'
```

The test starts local gRPC and HTTP servers. A scripted model asks for a read-only echo call. The caller executes it and returns its result. The test checks the final answer, replay of the next turn and isolation from a second client. It uses no credentials. The shipped binary has no echo tool.

## Find your way around

| Task | Start here |
| --- | --- |
| Configure models, tools, retrieval and tracing | [Runtime guide](docs/runtime.md) |
| Change the agent loop or gRPC contract | [Go agent](core/agent/) · [Protobuf](protocols/harness/v1/agent.proto) |
| Run offline experiments | [Setup and commands](research/experiments/README.md) · [Tests](research/experiments/tests/) |
| Review paid inference settings | [Plan and recovery](research/experiments/paid.md) · [OpenAI Direct](research/experiments/configs/paid.toml) · [OpenRouter](research/experiments/configs/openrouter.toml) |
| Test two-turn banking knowledge | [Development protocol](research/experiments/paid.md#two-turn-banking-knowledge) · [Scenarios](research/experiments/datasets/banking.json) · [Scorer](research/experiments/banking.py) |
| Inspect the Plata pilot | [Prompt](research/experiments/prompts/instruction.txt) · [Config](research/experiments/configs/plata.toml) · [Snapshots](research/experiments/models.py) · [Recorded configurations](research/experiments/results/pilot.json) · [Results](research/experiments/results/pilot.md) |
| Understand evaluation boundaries | [Research protocol](research/experiments/protocol.md) · [Frozen acceptance](research/acceptance/README.md) |
| Review design and planned changes | [Architecture](docs/architecture.md) · [Decisions](docs/decisions/) · [OpenSpec](openspec/changes/) · [Roadmap](https://github.com/parabolabam/banking-harness/milestones) |

## Research objective

The target is at least **95% Pass⁴** on the full held-out τ-bench `banking_knowledge` domain. A task counts only if all four isolated trials succeed. No benchmark result is claimed.

Develop with independently authored scenarios, synthetic customers and public banking documentation. Freeze the candidate before evaluating it. Among reliable configurations, minimize inference cost per successful resolution.

## Verify the service

Install Docker with a running Linux container engine, Make and a POSIX shell. A first build needs network access for the Go image and dependencies. From the repository root run

```sh
make verify
```

The check builds the image, publishes port 50051 on a temporary loopback port and runs the probe in the server's network namespace. It expects `SERVING`, then verifies that the probe fails on an unreachable port. The temporary server is removed on exit. No model key, Python environment or bank account is required.

For local development with Go 1.25 or later, run the server from `core/` and use a second terminal for the probe.

```sh
cd core
go run ./cmd/harness
```

```sh
cd core
go run ./cmd/probe 127.0.0.1:50051
go test ./...
go vet ./...
```

The development server binds all interfaces and uses plaintext gRPC. Keep it on a trusted local network.

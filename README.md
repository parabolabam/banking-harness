# Banking Harness

A Go service for running banking support agents over gRPC. The service supports a stateful conversation over a stateless Responses endpoint. It starts in health-only mode unless a model is configured.

## Verify the bootstrap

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

## Research objective

The target is at least **95% Pass⁴** on the full held-out τ-bench `banking_knowledge` domain. A task counts only if all four isolated trials succeed. No benchmark result is claimed.

Develop with independently authored scenarios, synthetic customers and public banking documentation. Freeze the candidate before evaluating it. Among reliable configurations, minimize inference cost per successful resolution.

[Roadmap](https://github.com/parabolabam/banking-harness/milestones) · [Bootstrap issue](https://github.com/parabolabam/banking-harness/issues/1) · [Design](docs/architecture.md) · [OpenSpec proposal](openspec/changes/bootstrap-harness/proposal.md)

## Try an agent conversation offline

With Go 1.25 or later, run the black-box smoke test from the repository root.

```sh
cd core
go test -count=1 -v ./agent -run '^TestConversation$'
```

The test starts local gRPC and HTTP servers. A scripted model asks for a read-only echo call. The caller executes it and returns its result. The test checks the final answer, replay of the next turn and isolation from a second client. It uses no credentials. The shipped binary has no echo tool.

## Configure a local instance

Set `HARNESS_MODEL` and `HARNESS_ENDPOINT` together. The endpoint is the complete URL ending in `/v1/responses`. Use HTTPS. Plain HTTP is accepted only for a credential-free loopback fixture. Keep the unauthenticated gRPC listener on a trusted network. Conversation IDs are opaque identifiers, not access controls.

| Environment variables | Default |
| --- | --- |
| HARNESS_API_KEY, HARNESS_INSTRUCTIONS | Empty |
| HARNESS_MAX_SESSIONS, HARNESS_IDLE_TIMEOUT | 100 sessions, 30m |
| HARNESS_MAX_ITERATIONS, HARNESS_MAX_TOOL_CALLS | 20 model calls and 50 tool calls per execution |
| HARNESS_TIMEOUT | 1m including time spent waiting for a tool |
| HARNESS_INPUT_USD_PER_MILLION, HARNESS_OUTPUT_USD_PER_MILLION | Both absent. Cost is unknown until both prices and token counts are available. |

[Agent.Step](protocols/harness/v1/agent.proto) accepts one user message or tool result per RPC. Omit IDs on the first message. For the next user message send only the conversation ID and message. To resume a pending call send the conversation ID, execution ID and result with the matching call ID. Each accepted step makes at most one inference. Responses contain cumulative usage for the turn and one outcome.

- An answer commits the whole turn.
- A call pauses the turn. Only read-only tools registered by trusted Go code at construction can be requested. Calls are serial.
- A stop discards the incomplete turn. Reasons include `deadline`, `iteration_limit`, `tool_limit`, `invalid_tool` and `provider_error`. Reuse the returned conversation ID for a fresh message even if the first turn failed.

The process holds history in memory. It reclaims idle sessions on subsequent requests. Pending calls stay active until their execution deadline. A restart clears all sessions. Only use synthetic data in this development setup. Long histories are replayed in full.

To regenerate the checked-in bindings install protoc 25.5 and Go 1.25+, then run `sh scripts/generate.sh` from the repository root. The script installs pinned Go generators into a temporary directory.

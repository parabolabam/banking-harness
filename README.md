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
| HARNESS_LISTEN | `:50051` |
| HARNESS_API_KEY, HARNESS_INSTRUCTIONS | Empty |
| HARNESS_MAX_SESSIONS, HARNESS_IDLE_TIMEOUT | 100 sessions, 30m |
| HARNESS_MAX_ITERATIONS, HARNESS_MAX_TOOL_CALLS | 20 model calls and 50 tool calls per execution |
| HARNESS_TIMEOUT | 1m including time spent waiting for a tool |
| HARNESS_INPUT_USD_PER_MILLION, HARNESS_OUTPUT_USD_PER_MILLION | Both absent. Cost is unknown until both prices and token counts are available. |

[Agent.Step](protocols/harness/v1/agent.proto) accepts one user message or tool result per RPC. Omit IDs on the first message. For the next user message send only the conversation ID and message. To resume a pending call send the conversation ID, execution ID and result with the matching call ID. One Step can perform several inferences and local tool calls before returning. Responses contain cumulative usage for the turn and one outcome.

- An answer commits the whole turn.
- A call pauses the turn. Only registered external tools yield this outcome. Resume with the matching IDs.
- A stop discards the incomplete turn. Reasons include `deadline`, `iteration_limit`, `tool_limit`, `invalid_tool`, `provider_error`, `context_error` and `tool_error`. Reuse the returned conversation ID for a fresh message even if the first turn failed.

The process holds history in memory. It reclaims idle sessions on subsequent requests. Pending calls stay active until their execution deadline. A restart clears all sessions. Only use synthetic data in this development setup. Long histories are replayed in full.

To regenerate the checked-in bindings install protoc 25.5 and Go 1.25+, then run `sh scripts/generate.sh` from the repository root. The script installs pinned Go generators into a temporary directory.

## Plug in a bank tool

Start with the [two executable examples](core/examples/tools_test.go). One searches titles with optional nested filters. The other reads a numbered article in the language supplied by the bank. Run both and the local-to-external handoff without a provider account.

```sh
cd core
go test -v ./examples ./agent -run 'TestBankTools|TestMixedToolsPreservePrivateContext|TestNestedOptionalFilters'
```

1. Define an `agent.Tool` with a unique name, description, object JSON Schema and explicit `Effects`. Add a Go `Handler` for local execution. Leave the handler nil for an external tool. Supply `Validate` only for additional business rules.
2. Pass the definitions in `agent.Config.Provider.Tools` to `agent.New` in your own Go entry point. Register the resulting service with `v1.RegisterAgentServer`. The default binary registers only the optional knowledge tool.
3. Optionally supply `Config.ResolveContext` to derive trusted JSON from your authenticated caller. The resolver runs once per execution. Local handlers receive immutable IDs and a fresh copy from `Execution.Data()`. Return only model-safe output. The harness forwards successful tool outputs to the provider.

Schemas compile at registration with external references disabled. The harness sends `strict: true` for every tool and validates the entire batch locally before dispatch, because some providers treat strict mode as a hint. Registration rejects a schema that strict mode cannot enforce: close every object with `additionalProperties: false`, list every property in `required` and make optional ones nullable. Handlers then receive `null` for an omitted value. Handlers receive normalized JSON. Do not use the original byte formatting as business identity. Resolution and handler failures stop the turn without leaking raw errors or retrying. Callbacks must honor context cancellation.

All tools are serial by default. Only local `ReadOnly` tools may opt into `Parallel`. Adjacent opted-in reads can overlap, with outputs replayed in request order. An external definition disables batching for the registry because Step carries a single pending call.

Local `Mutating` tools require a synchronous `Idempotency` wrapper. It can return an existing result or invoke the supplied operation once. The bank must enforce authorization, durable deduplication and reconciliation of uncertain outcomes. A discarded turn cannot undo a completed operation.

An external `Mutating` tool has no handler or wrapper. Set `OwnerDeduplicates` only if the caller that executes it applies each pair of execution ID and call ID at most once. The harness yields one call at a time and does not repeat it. It cannot check the caller's promise.

## Provider compatibility

Set these `agent.Provider` fields in your own Go entry point. The default binary leaves them off.

| Field | Effect |
| --- | --- |
| `MaxRetries` | Repeats the same request after 429, 5xx or a transport failure, with backoff and `Retry-After`. No tool runs between attempts. |
| `MaxOutputRetries` | Asks again after a malformed, empty or truncated reply. Nothing from that reply was dispatched. |
| `Tolerant` | Replays reasoning without `encrypted_content`. Runs only the first call of a batch if the registry is serial and drops the rest from history. |
| `ReasoningEffort` | Sent as `reasoning.effort`. |

Retries stay within the execution deadline. Usage includes discarded replies. If a failed attempt may have been billed without reporting usage, the usage is marked incomplete and the cost stays unknown. `Prices.CachedInput` bills cached input tokens at their own rate.

With `MaxToolCorrections` above zero, the model also gets feedback on an unknown tool name and on invalid arguments of an external mutation. Neither call left the harness.

## Enable knowledge search

Mount a JSON array of passages up to 4 MiB. Each needs a unique string `id`, a `title`, `text` and an HTTPS source `url`. The image contains no bank data. For a local BM25 index, export the model settings above and run from the repository root with an endpoint reachable from the container.

```sh
docker build -t banking-harness .
docker run --rm -p 127.0.0.1:50051:50051 \
  -e HARNESS_MODEL -e HARNESS_ENDPOINT -e HARNESS_API_KEY \
  -v "$PWD/research/retrieval/plata.json:/knowledge.json:ro" \
  -e HARNESS_KNOWLEDGE_FILE=/knowledge.json \
  -e HARNESS_RETRIEVAL_MODE=bm25 banking-harness
```

With a snapshot mounted, omitting the mode selects `hybrid`. Both `dense` and `hybrid` require `HARNESS_EMBEDDING_MODEL` and `HARNESS_EMBEDDING_ENDPOINT` (full HTTPS embeddings URL). Pass `HARNESS_EMBEDDING_KEY` separately if required. These modes send passages at startup and queries at search time to that endpoint. Budget for embedding charges separately from generation.

The model can call `search_knowledge` with a query and optional limit of 1–10 (default 5). It can search again or skip retrieval. Treat retrieved content as untrusted data. Review the [local comparison and failure cases](research/retrieval/README.md) to experiment without a provider account.

## Trace an execution locally

Follow the [Langfuse Compose setup and ingestion test](deploy/langfuse/README.md). Tracing is off by default. Supply `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` together with the agent settings. Use a dedicated development project. Keep project credentials separate from inference credentials.

Each turn has an execution span, even when an external tool pauses it across RPCs. The session ID is the opaque conversation ID. Treat it as confidential. Use static, non-sensitive tool and model names. Spans omit messages, instructions, arguments, results and customer context. Each generation reports available token counts and an estimated USD total when both prices are configured. Missing usage or prices leave cost unspecified. Embedding costs are excluded.

The exporter buffers up to 512 spans and sends batches of up to 64 with a two-second timeout. It drops overflow and failed batches. Shutdown allows three seconds to flush completed spans. Pending tools expire lazily on later requests. Traces can be incomplete and should never serve as a financial ledger.

## Reproduce the first banking experiments

Run [the offline controls](research/experiments/README.md) to exercise the scripted bank and the real gRPC retrieval path. Each run freezes its inputs, checkpoints four repetitions per case and produces verifiable evidence. [The research protocol](research/experiments/protocol.md) describes the separation between prompt development, validation and frozen acceptance.

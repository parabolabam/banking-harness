## Context

The caller must be able to execute tools outside the service. The harness owns the transcript and decides when to yield control. This phase targets a single local instance and synthetic data.

## Decisions

1. Define `harness.v1.Agent/Step` under `protocols/`. Omit the conversation ID on the first message to allocate an opaque ID. Subsequent requests carry that ID and either a user message or a result with a call ID. Return the conversation ID, execution ID, cumulative usage and exactly one of answer, pending call or structured stop. Echo the execution ID on tool continuations.
2. Serialize updates per conversation. A user turn starts an execution. Stage its items privately until a final answer commits the turn. On failure discard the staged turn and invalidate pending calls. Reject stale or concurrent input without changing state. Bound idle session retention. Process restart drops sessions.
3. Send one model request per valid step to `/v1/responses`. Configure the endpoint, model, instructions and optional prices at startup. Read credentials from the environment. Replay ordered input and output items, including replayable encrypted reasoning when needed. Disable provider storage and parallel calls. Treat unsupported response shapes as explicit errors. Never log raw bodies or credentials.
4. Exercise one read-only echo schema in tests only. The fixture caller executes it. The production binary must not register fake tools. Phase 2 generalizes tool registration and dispatch.
5. Check remaining time and iteration allowance before inference and remaining tool allowance before dispatch. Carry an absolute execution deadline across RPCs. Apply the shorter of remaining time and caller timeout to HTTP. Avoid retries. Preserve provider-reported token counts and mark cost unknown when rates or usage are missing.

## Trade-offs

Unary steps make interrupted tool calls testable. In-memory state requires a single instance. Serial tool calls simplify correlation while postponing concurrency. The offline suite tests protocol behavior. It cannot establish banking accuracy or provider compatibility beyond the scripted cases.

## Proposed session policy

Use a configurable 30-minute idle timeout and a maximum of 100 live sessions for the initial local deployment. Evict expired idle sessions before allocating new ones. Reject new sessions at capacity without evicting an active conversation. Apply the execution deadline to pending tool calls even when the idle timeout is longer. A returned tool request must leave budget for at least one more inference.

Accept tool definitions only from the trusted service configuration. In tests inject the echo schema at service construction. Treat model output as untrusted and validate the tool name and arguments before returning a pending call. Never dispatch an unknown tool. This phase permits only read-only tools. Dropping an incomplete turn cannot undo an external side effect.

## Review boundary

The first implementation proves the wire contract and state transitions offline. Do not submit data to a paid provider in CI. A live smoke test with synthetic data is a separate step once a provider and inference budget are available.

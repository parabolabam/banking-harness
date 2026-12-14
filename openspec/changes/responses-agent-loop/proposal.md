## Why

[Phase 1 issue #8](https://github.com/parabolabam/banking-harness/issues/8) should demonstrate a complete conversation through the Go service. The smallest useful proof is a scripted model that asks for an external result, receives it and answers a follow-up without relying on provider session storage.

## What Changes

- Add a versioned unary gRPC step for user messages and external tool results.
- Keep conversation history in the harness and replay typed items to one configured Responses-compatible model.
- Bound each execution across calls and report structured termination reasons and usage.
- Prove the flow with a fake HTTP endpoint and a caller-side echo fixture. Keep the health-only bootstrap usable without credentials.

## Capabilities

### New Capabilities

- `agent-loop` — A bounded, resumable conversation with isolated state.

### Modified Capabilities

None.

## Impact

Adds a Protobuf contract, Go client code, in-memory session state and independent tests. Real bank tools, a plugin registry, persistent storage, retrieval and benchmark evaluation are deferred. Approval is required before implementation.

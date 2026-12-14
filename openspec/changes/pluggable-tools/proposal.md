## Why

[Issue #10](https://github.com/parabolabam/banking-harness/issues/10) in [Phase 2](https://github.com/parabolabam/banking-harness/milestone/3) lets adopters change tool contracts and implementations without editing the agent loop. Two synthetic integrations will exercise this boundary independently of any bank or evaluation dataset.

## What Changes

- Register local handlers and external read-only definitions at startup.
- Resolve private execution context once per turn and validate tool arguments before dispatch.
- Run local calls inside Step with shared budgets, explicit concurrency and mandatory adopter idempotency for mutations.

## Capabilities

### New Capabilities

- `tool-dispatch` — Trusted tool registration and bounded local execution.

### Modified Capabilities

None. The external read-only continuation contract stays unchanged.

## Impact

Changes the Go embedding API and introduces JSON Schema validation. No wire changes, persistence layer or new runtime service.

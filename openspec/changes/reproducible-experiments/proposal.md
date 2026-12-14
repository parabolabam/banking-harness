## Why

[Phase 5](https://github.com/parabolabam/banking-harness/milestone/6) needs a reproducible first banking scenario before incurring inference costs. [Issue 16](https://github.com/parabolabam/banking-harness/issues/16) tracks the experiment records and independent controls.

## What Changes

- Add a Python runner with an offline bank simulation and gRPC retrieval control.
- Freeze versions and seeds and checkpoint trial outcomes and budgets.
- Document the experimental protocol, acceptance boundary and replay procedure.

## Capabilities

### New Capabilities

- `experiment-records` — Freeze, recover and verify a four-trial development run.

### Modified Capabilities

None.

## Impact

Only research dependencies and CI change. No official benchmark inputs, provider credentials or production data are needed.

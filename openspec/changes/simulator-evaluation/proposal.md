## Why

[Issue 18](https://github.com/parabolabam/banking-harness/issues/18) in [Phase 6](https://github.com/parabolabam/banking-harness/milestone/7) connects independent customer state and grading to the running Go agent loop. The earlier controls tested bank logic and single searches separately.

## What Changes

- Exercise multi-turn synthetic conversations with real registered tools and a scripted provider.
- Add independent final-state, conduct, retrieval and response checks.
- Test blind voting, retry behavior and calibration with synthetic inputs.

## Capabilities

### New Capabilities

- `dialogue-evaluation` — Simulate and grade isolated development conversations.

### Modified Capabilities

None.

## Impact

Only research code and documentation change. No external model endpoint, production banking service or official benchmark data is required.

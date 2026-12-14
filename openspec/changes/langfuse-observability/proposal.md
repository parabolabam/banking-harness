## Why

[Issue #14](https://github.com/parabolabam/banking-harness/issues/14) in [Phase 4](https://github.com/parabolabam/banking-harness/milestone/5) needs execution-level evidence for debugging and comparing inference cost without collecting customer payloads.

## What Changes

- Add optional OpenTelemetry spans across Step continuations.
- Ship a separate local Langfuse Compose stack and a synthetic ingestion test.

## Capabilities

### New Capabilities

- `execution-tracing` — correlate model and tool work with a conversation.

### Modified Capabilities

None.

## Impact

The Go entry point owns delivery. No protobuf changes or additional production sidecars are required.

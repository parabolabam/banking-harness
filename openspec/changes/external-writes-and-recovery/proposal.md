# Run external writes and survive cheap-model output

## Why

The acceptance domain needs tools that change state, but external mutations are rejected. One rate limit, one unmarked message or one truncated reply ends a turn. Such stops hide what a model can do and make a full run unreliable.

## What Changes

- Accept external mutations with an explicit deduplication promise from their owner
- Correct unknown tool names and invalid external write arguments within the existing bound
- Retry transient provider failures and ask again after unusable output
- Accept reply shapes of open-weight providers by opt-in
- Price cached input tokens
- Send every tool with `strict: true` and reject schemas that strict mode cannot enforce
- Freeze tool effects, limits, prices, concurrency and budget of the acceptance run
- Count failed trials and report pass^1 next to pass^4

## Capabilities

### New Capabilities

- `external-writes` covers mutations executed by the gRPC caller.
- `provider-recovery` covers retries, tolerant decoding and their accounting.
- `acceptance-runner` covers the frozen plan, concurrency, budget and scoring.

### Modified Capabilities

None archived. This replaces the rejection of external mutations and the disabled strict mode described in the pluggable-tools change.

## Impact

Changes the Go runtime, the trial service and the acceptance runner. The wire contract stays compatible. The plan format changes: `tools` replaces `read_only_tools`. Related to #26.

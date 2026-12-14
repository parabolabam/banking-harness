# Bound autonomous turns and protect tool execution

## Why

A malformed read can be corrected cheaply. Repeating a mutation with an unknown outcome can duplicate a side effect.

## What Changes

- Authorize batches
- Bound correction
- Limit provider work
- Isolate initial history

## Capabilities

### New Capabilities

- `safeguards` covers bound autonomous turns and protect tool execution.

### Modified Capabilities

None.

## Impact

Changes the Go runtime and optional startup configuration. The wire contract stays compatible. See #20.

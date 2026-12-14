## Why

A bank needs to supply its own public knowledge without editing the agent loop. [Issue #12](https://github.com/parabolabam/banking-harness/issues/12) in [Phase 3](https://github.com/parabolabam/banking-harness/milestone/4) tests whether combining lexical and semantic rankings improves document retrieval on a small independent Spanish development set.

## What Changes

- Add a replaceable read-only search tool with BM25, dense cosine and hybrid reciprocal rank fusion.
- Allow operators to mount a versioned document snapshot. Configure a separate embedding endpoint explicitly for dense and hybrid modes.
- Exercise the running service with scripted tool requests and independently defined relevance labels. Exclude all held-out benchmark data.

## Capabilities

### New Capabilities

- `knowledge-search` — Rank and cite bank-supplied documents on demand.

### Modified Capabilities

None. Tool registration and Step stay compatible.

## Impact

The Go runtime gains an optional in-memory index. Python evaluation, public passages and embedding weights stay outside the production image. No live provider call is required for verification.

## Context

A single run must keep its identity across interruption while permitting independent reproduction. The first tests need known outcomes.

## Decisions

Use [ADR 0002](../../../docs/decisions/0002-experiment-records.md) for evidence and storage trade-offs. A public preflight plan binds the schedule to input hashes and a clean revision. One runner holds the directory lock. Brief SQLite write transactions guard spending. Once trials are checkpointed, export ordered evidence atomically per file with checksums last.

Use an isolated scripted bank for state transitions and a scripted Responses fixture for gRPC retrieval. Keep the two estimands separate. Require exact fixture outcomes on replay and check the earlier BM25 baseline. Use neither for agent promotion.

## Risks

The database is local. Hashes detect accidental corruption but cannot establish authenticity. Rebuild and rerun with a new output directory after changing software. Explicit approval and tested cost bounds are still required for any paid run.

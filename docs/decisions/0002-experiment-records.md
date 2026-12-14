# ADR 0002 — Reproducible experiments on one host

Accepted for [issue 16](https://github.com/parabolabam/banking-harness/issues/16).

## Evidence

- [SQLite isolation](https://www.sqlite.org/isolation.html) describes how BEGIN IMMEDIATE acquires the write transaction before checking shared state. [SQLite's WAL guidance](https://www.sqlite.org/wal.html) documents same-host requirements. We use the default rollback journal on a local filesystem.
- [pip secure installs](https://pip.pypa.io/en/stable/topics/secure-installs/) documents transitive hash checking and binary-only installs. We pin wheel hashes, base images, Go module checksums and Git identities.
- [NIST's binomial interval discussion](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm) motivates Wilson intervals. The scenario is the unit for four-trial success. Correlated scenarios and convenience samples limit inference.
- [Cawley and Talbot](https://jmlr.org/papers/v11/cawley10a.html) discuss selection bias from repeatedly evaluating candidates on the same data. Separate optimization, validation gates and final acceptance.
- [Lost in Simulation](https://arxiv.org/abs/2601.17087) motivates simulator controls. [PoLL](https://arxiv.org/abs/2404.18796) and [research on correlated errors](https://arxiv.org/abs/2605.29800) motivate testing judge diversity and shared errors before trusting voting.

## Decision and trade-offs

Use SQLite behind the Ledger API for reservations, settlements and resumable outcomes. A single transaction records completion and the final charge. Keep portable JSON exports and checksums beside it. JSONL alone needs custom concurrency and recovery logic. A separate PostgreSQL database adds operational requirements for a single-machine pilot. Do not couple records to Langfuse availability or share its database.

A clean Git tree, input digests, exact observed runtime and deterministic seeds identify a plan. An explicit config and recorded schedule make a replay auditable. Pair seeds by suite, scenario and repetition across candidate revisions. A revision change still forces a fresh run. Timing is observational. Do not expect bitwise reproduction from future hosted APIs.

## Validation and limits

Race competing reservations, interrupt runs, corrupt exports and compare independent replays. Use integer microUSD for planned costs. Validate model-specific upper bounds and account for embedding calls before enabling spend. Revisit storage for distributed workers or measured contention. Revisit the statistical design before treating a small synthetic suite as population evidence. The [protocol](../../research/experiments/protocol.md) distinguishes current controls from future live experiments.

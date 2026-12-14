## ADDED Requirements

### Requirement: Immutable plan

A development experiment MUST freeze its clean revision, input hashes, runtime, configuration, seeds and four repetitions per scenario.

#### Scenario: Changed candidate

- **WHEN** a run resumes with changed inputs or a changed seed
- **THEN** it rejects the old checkpoint

### Requirement: Recovery and cost

The ledger MUST reserve spending atomically before work and record completion once.

#### Scenario: Simultaneous workers

- **WHEN** reservations compete for a finite budget
- **THEN** committed charges plus pending reservations constrain the next request

#### Scenario: Interrupted run

- **WHEN** an offline trial is interrupted
- **THEN** the runner recovers the zero-cost reservation and preserves finished outcomes

### Requirement: Independent controls

The runner MUST keep scripted banking assertions and retrieval checks separate from live model scoring.

#### Scenario: Reference experiment

- **WHEN** the bank self-test or forced gRPC retrieval runs
- **THEN** it records per-trial evidence without paid inference or held-out data
- **AND** the report is ineligible for candidate promotion

#### Scenario: Replay

- **WHEN** the same plan is repeated from fresh state
- **THEN** the outcome digests agree independent of elapsed time
- **AND** accidental changes to portable artifacts fail verification

## ADDED Requirements

### Requirement: Authorize batches
The system MUST reject denied calls before dispatch.

#### Scenario: Denied sibling
- **WHEN** one authorization fails
- **THEN** no sibling executes

### Requirement: Bound correction
The system MUST allow only bounded single read argument repair.

#### Scenario: Uncertain mutation
- **WHEN** a write returns ErrOutcomeUnknown
- **THEN** the turn stops without retry

### Requirement: Limit provider work
The system MUST enforce configured request size and reject ambiguous results.

#### Scenario: Oversized input
- **WHEN** serialized input exceeds the limit
- **THEN** no HTTP request is sent

### Requirement: Isolate initial history
The system MUST copy trusted initial history at startup.

#### Scenario: Caller mutation
- **WHEN** startup bytes change after construction
- **THEN** the original prefix remains intact

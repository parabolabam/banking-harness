## ADDED Requirements

### Requirement: Audit development outcomes
The system MUST preserve unknown cost and include failures.

#### Scenario: Missing price
- **WHEN** one charge is unavailable
- **THEN** cost per success is unknown

### Requirement: Isolate evaluation
The system MUST reject unapproved tools and binary drift.

#### Scenario: Changed binary
- **WHEN** the executable differs from the plan
- **THEN** trial startup fails

### Requirement: Check full coverage
The system MUST require four distinct grades per expected case.

#### Scenario: Missing trial
- **WHEN** one grade is absent
- **THEN** no passing result is reported

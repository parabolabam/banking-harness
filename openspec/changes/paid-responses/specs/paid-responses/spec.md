## ADDED Requirements

### Requirement: Explicit spending approval
The paid runner MUST require the frozen plan fingerprint and a positive finite cap before sending a request.

#### Scenario: Plan changed
- **WHEN** approval is absent or stale
- **THEN** no remote inference is issued

### Requirement: Charge every inference
The runner MUST reserve before every billable request, account for usage and stop on uncertain costs.

#### Scenario: Tool continuation
- **WHEN** the model requests a search
- **THEN** the follow-up has its own reservation within the same trial

#### Scenario: Interrupted request
- **WHEN** a provider times out or omits usage
- **THEN** restarting the run cannot silently repeat the payment

### Requirement: Matched reasoning comparisons
The runner MUST derive each model and effort pair from the ordered plan and distinguish cached reads from writes.

#### Scenario: Same API model at multiple efforts
- **WHEN** a model appears with two configured efforts
- **THEN** each effort receives the same cases and seeds with separate scores and costs

#### Scenario: Missing cache usage
- **WHEN** the response omits the billed cache write count
- **THEN** the adapter retains the reservation and pauses

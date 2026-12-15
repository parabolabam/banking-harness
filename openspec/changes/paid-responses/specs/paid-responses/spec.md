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

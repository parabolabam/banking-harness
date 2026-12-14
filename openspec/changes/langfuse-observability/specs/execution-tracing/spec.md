## ADDED Requirements

### Requirement: Execution correlation

Tracing MUST be optional and maintain a single root per execution.

#### Scenario: External tool continuation

- **WHEN** the caller returns a matching result and the agent finishes
- **THEN** both generations and the intervening tool share the original execution trace
- **AND** only generations report token counts and known costs

#### Scenario: No configuration

- **WHEN** all Langfuse settings are absent
- **THEN** the process does not initialize an exporter

### Requirement: Metadata isolation

Export MUST exclude payloads, raw errors, credentials and ambient host attributes.

#### Scenario: Callback failure

- **WHEN** a tool records a private error and fails
- **THEN** the harness reports a static failure category without the error text

### Requirement: Independent delivery

The harness MUST bound the asynchronous queue and shutdown wait.

#### Scenario: Unavailable receiver

- **WHEN** the receiver stalls and the queue fills
- **THEN** new spans can be dropped while agent execution continues

#### Scenario: Local ingestion

- **WHEN** a synthetic conversation completes with local Langfuse available
- **THEN** the local project receives the execution and generation under the same session

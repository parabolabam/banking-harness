## ADDED Requirements

### Requirement: Bound provider retries
The system MUST retry only rate limits, server errors and transport failures within the configured limit and execution deadline.

#### Scenario: Rate limit
- **WHEN** the provider returns 429 and then a valid reply
- **THEN** the turn continues with that reply

### Requirement: Ask again after unusable output
The system MUST discard a malformed, empty or truncated reply before dispatch and repeat the request within a separate limit.

#### Scenario: Truncated reply
- **WHEN** the first reply is incomplete and the second is valid
- **THEN** only the second is used and usage covers both

### Requirement: Report uncertain charges
The system MUST leave the cost unknown if a discarded attempt may have been billed without usage.

#### Scenario: Lost connection
- **WHEN** the connection fails after the request was sent
- **THEN** usage is marked incomplete

### Requirement: Accept open-weight reply shapes
The system MUST replay plain reasoning and reduce an unsupported batch to its first call only if tolerant decoding is enabled.

#### Scenario: Several calls on a serial registry
- **WHEN** a tolerant provider returns two calls
- **THEN** the first runs and the second is absent from history

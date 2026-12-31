## ADDED Requirements

### Requirement: Declare external mutations
The system MUST accept an external mutation only with an explicit owner deduplication promise and serial execution.

#### Scenario: Missing promise
- **WHEN** a mutating tool has no handler and no promise
- **THEN** service construction fails before inference

#### Scenario: Write round trip
- **WHEN** the model calls a declared external mutation
- **THEN** Step yields it once and resumes with the matching result

### Requirement: Correct undispatched calls
The system MUST return feedback on an unknown tool or invalid external arguments only within the configured correction limit.

#### Scenario: Unknown tool
- **WHEN** the model names an unregistered tool and corrections remain
- **THEN** it receives `unknown_tool` and no call leaves the harness

### Requirement: Enforce strict schemas
The system MUST send every tool in strict mode and reject a schema that strict mode cannot enforce.

#### Scenario: Optional property
- **WHEN** a schema omits a property from its required list
- **THEN** service construction fails before inference

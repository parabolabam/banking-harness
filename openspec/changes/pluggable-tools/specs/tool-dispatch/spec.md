## ADDED Requirements

### Requirement: Trusted registration and effects

The harness MUST require explicit effects, reject unsafe definitions and route every local mutation through the registered adopter idempotency wrapper.

#### Scenario: Unsafe registration

- **WHEN** a definition omits its effects, declares an external mutation or lacks the required local mutation wrapper
- **THEN** service construction fails before inference

#### Scenario: Repeated logical operation

- **WHEN** a local mutation is requested twice
- **THEN** the wrapper controls whether the handler executes for each request

### Requirement: Context and input validation

The harness MUST resolve configured context once per execution, isolate its contents and validate each invocation before dispatch.

#### Scenario: Continued execution

- **WHEN** a local tool runs after an external result resumes the execution
- **THEN** it receives the same identifiers and immutable context as before suspension without automatically exposing private context to the model

#### Scenario: Invalid arguments

- **WHEN** the registered JSON Schema or optional business validator rejects the arguments
- **THEN** the harness returns a sanitized structured stop without dispatching that call or retrying

### Requirement: Local execution and concurrency

The harness MUST preserve result order and charge every inference and tool call against cumulative execution limits.

#### Scenario: Local round trip

- **WHEN** the model requests a local read and then answers
- **THEN** one Step returns the answer with usage from both inferences and the model receives a result correlated to its call ID

#### Scenario: Parallel eligibility

- **WHEN** the registry contains only local tools
- **THEN** only contiguous groups of explicitly parallel read-only tools may overlap and results retain request order

#### Scenario: External registration

- **WHEN** the registry contains an external tool
- **THEN** parallel requests are disabled and external calls yield one pending read-only request at a time

#### Scenario: Exhausted budget or handler failure

- **WHEN** the next action exceeds an execution limit or a handler reports a failure
- **THEN** Step returns a sanitized structured stop without automatic retry or further inference

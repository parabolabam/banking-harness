## ADDED Requirements

### Requirement: Isolated conversations

The service MUST expose a versioned gRPC step, isolate conversation history and retain committed turns across executions within a live session.

#### Scenario: Follow-up

- **WHEN** two clients start conversations and one submits a follow-up
- **THEN** the next model request includes only that conversation's committed turns and the new message

#### Scenario: Unknown or busy session

- **WHEN** a client targets an expired session or submits a conflicting step while inference is running
- **THEN** the service rejects that request without additional inference or state mutation

### Requirement: Stateless model interaction

The harness MUST pin one configured model per execution, send explicit input items with `store: false` and omit provider conversation references.

#### Scenario: External tool round trip

- **WHEN** the scripted endpoint returns a reasoning item and a single echo call, and the caller returns its result
- **THEN** the service yields the call once and resumes with the original ordered items, replayable reasoning, call and matching `function_call_output`, then returns the final answer

#### Scenario: Invalid continuation

- **WHEN** a caller submits a duplicate, foreign or mismatched result or starts a new turn with a call outstanding
- **THEN** the service rejects the input without consuming the valid pending call or contacting the model

### Requirement: Bounded execution

Each execution MUST enforce iteration, tool-call and elapsed-time limits across all steps, report cumulative usage and terminate safely on failure.

#### Scenario: Budget exhausted

- **WHEN** the next inference or dispatch would exceed its limit or the execution deadline expires between steps
- **THEN** return a structured stop identifying the limit without further inference or dispatch

#### Scenario: Provider failure

- **WHEN** the provider fails or returns malformed or unsupported output
- **THEN** return a sanitized failure without retry, discard the incomplete turn and reject late results

#### Scenario: Cancelled request

- **WHEN** the caller cancels an in-flight RPC
- **THEN** cancel the upstream request and leave committed history intact

#### Scenario: Accounting

- **WHEN** two model calls report token counts and pricing is unavailable
- **THEN** return the summed counts and report unknown cost

### Requirement: Safe tool requests

The service MUST validate each proposed call against its configured read-only tool definitions and reserve a follow-up inference before yielding control.

#### Scenario: Unknown tool or invalid arguments

- **WHEN** the model requests an unregistered tool or arguments that violate the registered schema
- **THEN** the harness returns a sanitized structured error and exposes no executable call to the caller

#### Scenario: Last iteration requests a tool

- **WHEN** the final allowed inference produces a tool request
- **THEN** the harness reports the iteration limit without yielding the tool request

### Requirement: Session capacity

The harness MUST bound live session count and expire idle sessions without displacing active conversations.

#### Scenario: Full session store

- **WHEN** a new conversation is requested at capacity and no idle session has expired
- **THEN** reject the request before inference and retain every existing session

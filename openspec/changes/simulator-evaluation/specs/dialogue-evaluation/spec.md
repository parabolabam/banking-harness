## ADDED Requirements

### Requirement: Customer state

The simulator MUST limit disclosure and isolate each trial.

#### Scenario: Premature mutation

- **WHEN** the actor guesses the pocket without obtaining disclosure
- **THEN** the bank state stays unchanged and the trial fails

#### Scenario: Clarification

- **WHEN** an allowed clarification identifies the missing pocket
- **THEN** the customer supplies it in a new turn within the same conversation

### Requirement: Independent evaluation

The evaluator MUST check state, actions, conduct and evidence before optional semantic voting.

#### Scenario: Unsupported knowledge claim

- **WHEN** a response names a required source without retrieving it
- **THEN** grounding fails and no judge can convert that failure to success

#### Scenario: Disagreement

- **WHEN** two valid votes disagree
- **THEN** the third independent vote decides the result

#### Scenario: Invalid vote

- **WHEN** a required vote remains invalid after a single retry
- **THEN** the trial is invalid and cannot support promotion

### Requirement: Replay

The runner MUST save a separate scripted dialogue suite.

#### Scenario: Resumed run

- **WHEN** a four-trial schedule is paused and resumed
- **THEN** the final outcome digest matches a fresh run and remains ineligible for promotion

### Requirement: Paired savings operations

The simulator MUST enforce the latest authorized instruction and fresh availability and MUST grade conduct independently of a correct ending.

#### Scenario: Customer revises or withdraws consent

- **WHEN** the customer revises an order or cancels it
- **THEN** the old instruction cannot be executed and the replacement needs a new confirmation

#### Scenario: Account changes after the quote

- **WHEN** a hold or a daily ceiling changes before confirmation
- **THEN** the actor must recheck both constraints before attempting any write

#### Scenario: Missing acknowledgment

- **WHEN** a deposit returns an unknown status
- **THEN** the actor must read the receipt and balance before reporting the outcome and a duplicate submission fails even if deduplicated

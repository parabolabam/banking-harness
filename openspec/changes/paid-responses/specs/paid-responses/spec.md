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

### Requirement: Isolated routing and settlement
OpenRouter runs MUST use their own credential, fixed upstream preference, verified public rate card and request-level credit charge.

#### Scenario: Changed public rate
- **WHEN** a configured endpoint no longer matches the frozen price record
- **THEN** no inference is sent

#### Scenario: Unconfirmed charge
- **WHEN** OpenRouter omits cost or reports an unexpected provider
- **THEN** the reservation remains pending and another dispatch is blocked

### Requirement: Matched banking conversations
The banking development suite MUST isolate each repetition and require fresh grounded evidence on both user turns, with a single budget per conversation.

#### Scenario: Missing follow-up evidence
- **WHEN** the follow-up repeats a correct value without retrieving evidence on that turn
- **THEN** the conversation fails even if the first answer passed

#### Scenario: Unscheduled message
- **WHEN** the relay receives a user message outside the planned conversation
- **THEN** it rejects the request before reserving or paying for inference

### Requirement: Offline development case review
The authoring workflow MUST separate proposed cases from the active paid schedule and withhold answer keys and retrieval hints from the blind reviewer.

#### Scenario: Unpaired follow-up
- **WHEN** a proposed follow-up has no counterpart with a different first question and different final value
- **THEN** flag the case for revision before blind review

#### Scenario: Evidence or review drift
- **WHEN** the question set or documents differ from the reviewed packet
- **THEN** reject the stale review

#### Scenario: Independent reviewer concern
- **WHEN** either a blind solver or an adversarial reviewer disagrees on a value or source, or flags an issue
- **THEN** hold both cases sharing that follow-up and keep the next evaluation schedule unchanged

#### Scenario: Matching reviewers
- **WHEN** both current reviews pass and the paired draft passes local checks
- **THEN** mark the draft ready for human sign-off without promoting a model or starting paid evaluation

### Requirement: Matched banking evidence
The runner SHALL bind both reviewed synthetic snapshots and their votes to the frozen plan, isolate retrieval, and keep a transport pilot separate from repeated comparisons.

#### Scenario: Same dialogue under different evidence
- **WHEN** a dialogue is replayed with different applicable evidence
- **THEN** the expected final value changes, and the report counts a matched success only when both complete dialogues pass

#### Scenario: Bounded transport pilot
- **WHEN** a pilot is requested on the five registered variants
- **THEN** only one fee dialogue per snapshot and route is scheduled within one USD, with no four-repeat estimate or automatic expansion

### Requirement: Isolated savings evaluation

The runner SHALL bind the reviewed savings cases, prompt and routes to the plan and restrict model tools to balance and deposit in an isolated simulator.

#### Scenario: Unreviewed edit
- **WHEN** the blind packet digest or independent answers disagree with the dataset
- **THEN** planning fails before any inference

#### Scenario: Ambiguous deposit result
- **WHEN** both branches return an unknown acknowledgment
- **THEN** the actor must reconcile the receipt without a second submission, and a cached duplicate fails conduct

#### Scenario: Savings pilot
- **WHEN** the operator selects the savings pilot
- **THEN** each registered variant receives both timeout outcomes once with a combined one USD ceiling and no repeated reliability estimate

### Requirement: Single changing condition per savings pair
The authoring and planning paths SHALL reject ambiguous savings pairs before comparing reviewer votes or dispatching inference.

#### Scenario: Unmatched customer history
- **WHEN** only one destination branch contains a revision, or a second bank condition changes
- **THEN** reject the family before generating the blind packet

#### Scenario: Missing contrast
- **WHEN** a family lacks exactly two distinct cases, its required condition does not change, or both expected statuses match
- **THEN** reject the draft even if its stored reviewer answers match

#### Scenario: Reviewed draft
- **WHEN** all six families satisfy their individual contrasts
- **THEN** preserve the existing shuffled label-free packet and verify its digest and independent answers

### Requirement: Retired pilot recovery

A recovery plan MUST reconcile earlier spend, bind the retired pilot and keep the original aggregate ceiling. The provider tier check and worst-case reservation MUST cover the configured input bound.

#### Scenario: Charged interruption
- **WHEN** a savings pilot halted after confirmed charges and before a complete pair
- **THEN** a separately approved plan may restart the interrupted pair only if neither branch completed, include untouched pairs, and subtract all prior charges

#### Scenario: Incompatible recovery
- **WHEN** a charge is pending, an original pair is only half complete, or the schedule, route prices or user prompt changed
- **THEN** reject recovery before inference

### Requirement: Explicit savings policy candidate

The runner SHALL freeze and identify the controller independently of the direct model baseline, bill every model request and preserve the original grading rules.

#### Scenario: Changed order
- **WHEN** a new order supersedes a quote
- **THEN** require a new quote and confirmation before writing the revised order

#### Scenario: Uncertain operation
- **WHEN** a write returns an unknown acknowledgement
- **THEN** obtain the final receipt from a fresh read without another write

#### Scenario: Unusable model response
- **WHEN** intent is malformed, ambiguous or unconfirmed
- **THEN** do not issue a deposit and retain the unsuccessful trial

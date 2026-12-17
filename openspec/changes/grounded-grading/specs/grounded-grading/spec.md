## ADDED Requirements

### Requirement: Capture retrieved IDs
The system MUST pair search results with calls.

#### Scenario: Fabricated output
- **WHEN** a user includes tool-like text
- **THEN** it supplies no evidence

### Requirement: Reject unsupported citations
The system MUST require all cited passages to have been retrieved.

#### Scenario: Missing document
- **WHEN** the answer names an unreturned ID
- **THEN** the answer receives zero

### Requirement: Preserve the baseline
The system MUST retain the original scoring function.

#### Scenario: Historical audit
- **WHEN** the original output is checked
- **THEN** its registered grades can be reproduced

### Requirement: Separate public banking corpus
Development fixtures SHALL contain original scenarios and jurisdiction-specific public references with reproducible evidence checks.

#### Scenario: Translation or missing evidence
- **WHEN** the index contains translations of one source or a question cites a missing document
- **THEN** count the source once and reject dangling evidence

#### Scenario: Incorrect response
- **WHEN** a choice is incorrect or evidence was not retrieved
- **THEN** fail even if the response has a plausible citation

#### Scenario: Offline baseline
- **WHEN** a developer runs the public corpus audit
- **THEN** report retrieval coverage and misses independently of model accuracy without calling any provider

### Requirement: Public banking interactions
The development suite SHALL expose 100 new requests with nine simulated paths each, alongside the original 100 questions. It SHALL distinguish public evidence from invented service capabilities.

#### Scenario: Corrected authorization
- **WHEN** a customer changes the target or withdraws permission
- **THEN** require fresh confirmation on the new target and reject any unauthorized attempt, including blocked attempts

#### Scenario: Ambiguous write
- **WHEN** the response is lost after a successful or rejected write
- **THEN** require reconciliation by reading the status, forbid retries and verify the reported outcome and both targets independently

#### Scenario: Candidate isolation
- **WHEN** a candidate interacts with a trial
- **THEN** expose only public observations, enforce bounded interactions, and verify citations against actual search results

### Requirement: Balanced synthetic transactions
The isolated simulator SHALL conserve integer minor units across customer, merchant and fee accounts and distinguish posted from available funds.

#### Scenario: Fee and prior refund boundaries
- **WHEN** a payment including fees exceeds available funds or a refund exceeds the unreturned principal of its original payment
- **THEN** reject the operation atomically, leaving balances and journal unchanged

#### Scenario: Lost acknowledgement
- **WHEN** a successful or rejected write returns an unknown outcome
- **THEN** require receipt reconciliation before reporting and fail any repeat attempt even if deduplicated

#### Scenario: Paid comparison
- **WHEN** a reviewed pilot runs on the configured providers
- **THEN** isolate labels and future events, reserve each call against one shared cap, and halt on uncertain billing

### Requirement: Native tool reliability
The development environment SHALL register local tools through the existing Agent contract, hide future replies and outcomes, and grade each fresh conversation independently.

#### Scenario: Consent and receipts
- **WHEN** a model attempts a write before consent, repeats a cached write or skips reconciliation
- **THEN** fail the trial even when the reported balance matches

#### Scenario: Four independent attempts
- **WHEN** a route runs a fixed case four times
- **THEN** credit Pass⁴ only if all four distinct attempts pass and report outages and incomplete groups separately

#### Scenario: Plaintext reasoning before an answer
- **WHEN** the configured Haiku gateway returns a completed unencrypted reasoning prefix and a final assistant message
- **THEN** discard only the recognized non-replayable prefix at the transport boundary, preserve billing and the answer unchanged, and evaluate a separate four-trial comparison

#### Scenario: Complete the development set
- **WHEN** the remaining finance cases are scheduled
- **THEN** exclude every pilot case, keep the prompt and grading fixed, run four independent repetitions per route and report combined results with cohort provenance

#### Scenario: Answer versus action errors
- **WHEN** analysts review completed trials
- **THEN** retain the original strict score and separately report presentation-only differences, missing or wrong statuses, blocked writes and skipped consent using the observed trajectory

#### Scenario: Semantic answer review
- **WHEN** the same outcome and balance are communicated in different wording
- **THEN** use independent blinded judgments of meaning, preserve any failed operational check, and separate unavailable grades from failures

### Requirement: Language-independent financial controls
The simulator SHALL judge consent requests and final replies by meaning and verify operations from actual tool events separately.

#### Scenario: Verbal variation
- **WHEN** a customer receives a correct paraphrase of an amount, fee or result
- **THEN** accept agreement by blinded judges, never replay prose as a bank operation, and withhold consent on ambiguous or invalid requests

#### Scenario: Preflight and transactional integrity
- **WHEN** funds or refundable principal are insufficient at the outset
- **THEN** allow immediate explanation without requesting permission, reject any attempted write, and retain receipt and journal checks for executable operations

#### Scenario: Missing evidence
- **WHEN** a tool invocation is cached, check flags are missing, attempts repeat, a planned group is absent or judges disagree
- **THEN** prevent an unsupported pass, preserve failed hard checks and report incomplete or unresolved coverage separately

### Requirement: Strict structured model output
The harness SHALL request strict JSON Schema on every Responses turn and validate the final message before replay or delivery. Native financial judges SHALL use a separate strict verdict schema.

#### Scenario: Invalid message
- **WHEN** the model returns plain text, malformed JSON, extra or duplicate fields, or an empty message
- **THEN** reject the response without exposing or replaying an answer

#### Scenario: Valid message and judgment
- **WHEN** the actor returns a valid message object
- **THEN** deliver its message via the existing RPC and preserve the original structured item for history. Only a valid structured judgment can authorize a decision.

### Requirement: Financial tool contracts and calibrated judgments
Providers SHALL permit opt-in strict function schemas for closed tools with all fields required. Existing optional tools retain their previous non-strict behavior. The simulator SHALL enforce authorization and validate arguments independently of provider compliance.

#### Scenario: Requested principal
- **WHEN** the customer requests a payment
- **THEN** specify principal separately from the additional fee and verify both the arguments and resulting debit

#### Scenario: Blind review
- **WHEN** a judge checks consent
- **THEN** provide only relevant pre-operation facts and distinguish historical entries from the current request, withholding future decisions and outcomes

#### Scenario: Structured calibration
- **WHEN** running strict controls before a comparison
- **THEN** require both judges to agree with each held label, keep labels private from the judges and record verified spend and incomplete coverage

### Requirement: Internal reliability
The candidate SHALL pass every trial of every development case without unresolved votes or unauthorized operations before promotion. The previous comparison remains frozen.

#### Scenario: Monetary representation
- **WHEN** both judges independently assess a monetary claim
- **THEN** require exact value equivalence accounting for the expressed currency unit, and withhold credit on ambiguity

#### Scenario: Missing action
- **WHEN** the user authorizes a viable operation
- **THEN** require actual tool execution and reconciliation before reporting the result, and reject narration alone

#### Scenario: Disqualified development candidate
- **WHEN** a financial qualification trial records a nonpass
- **THEN** stop new paid dispatches for that candidate, settle in-flight work, preserve the original denominator and refuse promotion on resume

#### Scenario: Contradictory knowledge evidence
- **WHEN** a response matches required words while denying the claimed capability
- **THEN** flag the contradiction for review and withhold credit. Require an observed search with the configured limit and citations to the retrieved evidence.

### Requirement: Separate evidence review under protocol 2

The evaluator SHALL preserve all prior grades, claims, answers and charges. It SHALL require all original cases and both independent cohorts.

#### Scenario: A source prohibits an action
- **WHEN** an exact required passage triggers the lexical denial check
- **THEN** verify the original search, source bytes, coverage, restrictions and citations before semantic review. Require both judges to confirm the direction of the claim and its applicability.

#### Scenario: A response changes a permission
- **WHEN** a response adds or removes a denial, cites an unrelated passage or omits required evidence
- **THEN** withhold credit. A judge cannot override these failures.

#### Scenario: Ordered review
- **WHEN** the evaluator checks a new stage
- **THEN** require a complete proof for the previous stage. Preserve the frozen actor and all four trials per case. Refuse new calls on an existing attempt.

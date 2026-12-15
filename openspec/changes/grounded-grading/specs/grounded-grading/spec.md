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

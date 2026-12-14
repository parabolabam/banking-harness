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

## ADDED Requirements

### Requirement: Split product families
The system MUST exclude reserved documents from development.

#### Scenario: Building the pilot
- **WHEN** the retrieval corpus is created
- **THEN** only training and development documents enter the index

### Requirement: Bound optimization
The system MUST stop before exceeding the evaluation budget.

#### Scenario: A new round cannot fit
- **WHEN** budget cannot cover a full iteration
- **THEN** optimization returns the best observed candidate

### Requirement: Compare local models
The system MUST record four results per question and model.

#### Scenario: One repetition fails
- **WHEN** a model solves three of four
- **THEN** that question fails Pass⁴

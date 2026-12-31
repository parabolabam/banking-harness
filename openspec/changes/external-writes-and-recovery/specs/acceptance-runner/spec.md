## ADDED Requirements

### Requirement: Freeze effects and limits
The system MUST compare tool names and effects with the frozen plan before a trial starts.

#### Scenario: Effect drift
- **WHEN** the environment declares a write that the plan calls a read
- **THEN** the run aborts and reports no score

### Requirement: Isolate workers
The system MUST give each concurrent trial its own process and retire it before the worker's next trial.

#### Scenario: Three workers
- **WHEN** three workers run successive trials
- **THEN** at most three trial processes are alive

### Requirement: Enforce the budget
The system MUST refuse new trials once the recorded spend reaches the budget.

#### Scenario: Exhausted budget
- **WHEN** a trial is refused
- **THEN** the runner prints the spend and reports no score

### Requirement: Count failed trials
The system MUST count an infrastructure error as a failed trial and report how many occurred.

#### Scenario: Harness stop
- **WHEN** one trial of a case ends in an infrastructure error
- **THEN** the case fails pass^4 and the trial lowers pass^1

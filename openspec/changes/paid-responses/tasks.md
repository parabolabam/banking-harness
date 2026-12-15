## 1. Implementation
- [x] 1.1 Exercise approval, tool continuations, uncertain charges and recovery offline.
- [x] 1.2 Add frozen pricing and serial per-request reservations.
- [x] 1.3 Verify reports and document recovery.
- [x] 1.4 Configure reasoning variants, audit matched comparisons and account for cache writes.
- [x] 1.5 Isolate OpenRouter discovery, price checks, credentials and metering with independent fixtures.
- [x] 1.6 Cover Gemini and DeepSeek response shapes and version the expanded OpenRouter development questions and grading rules.
- [x] 1.7 Restrict the active routes to OpenAI and Anthropic. Exercise two-turn synthetic evidence checks, isolation and metered continuations offline.
- [x] 1.8 Audit case design and scorer sensitivity offline, prepare a separate paired draft and compare blind reviews.
- [x] 1.9 Import independent blind and adversarial votes and block disputed pairs before candidate evaluation.
- [x] 1.10 Isolate reviewed policy snapshots, test shortcut answers and constrain the transport pilot (refs #26, #28).
- [x] 1.11 Bind blind-reviewed savings cases to a metered sandbox and verify ambiguous outcomes offline (refs #18, #28).

## 2. Savings case design
- [x] 2.1 Reproduce the missing revision and extra condition with failing checks before implementation.
- [x] 2.2 Reject structurally invalid pairs before blind packet generation and planning.
- [x] 2.3 Verify packet compatibility, negative controls, test suites and the strict change status.
- [x] 2.4 Test paid interruption, old charges, remaining pairs and long continuations before implementation.
- [x] 2.5 Validate prices and a separate recovery fingerprint before continuing the approved pilot.

## Validation record

- Draft tests failed against the original checks. All six malformed pairs now fail before packet generation. The original reviewed packet still matches.
- The first linked worktree had Go VCS stamping errors. A clean clone passed 143 tests before recovery changes. The final checkout passed 144 Python tests, Go tests, go vet and simulator Go tests. Docker was unavailable for make verify.
- The authorized pilot ran on 25cf4fa and recovery on 95fb7be. The first ledger recorded 65,972 microUSD including 332 for a partial Luna Low dialogue. The second spent 2,488 of the remaining 934,028 microUSD. Both ledgers had zero pending charges. The ten recorded dialogues include six passes, one conduct failure and three provider errors. Only six reached an unknown receipt. Reliability and promotion remain unassessed.
- Follow up on Anthropic response handling before further paid comparisons. No merge to the default branch or archive.

## 3. Controller comparison, issue #28
- [x] 3.1 Test the new candidate on independent synthetic orders before implementation.
- [x] 3.2 Freeze the policy and parser separately from direct execution. Verify metering, isolation and unchanged grading.
- [x] 3.3 Compare the entire reviewed suite on Luna High, seed 1729, one attempt per branch. Target 12/12 and six pairs. Retain all failures. Combined development ceiling USD 0.20, including the first run. No official benchmarks or validation data during development.

### Development results

[Audited run summary](../../../research/experiments/results/savings-luna.json). Direct Luna High scored 8/12 with one redundant confirmation and three provider errors. The separate controller scored 12/12 on the same schedule, including 6/6 pairs. One sample per case. Total ledger spend was 5,491 microUSD with zero outstanding reservations. Both plans ran in separate local checkouts with the selected route only. The main configuration remains unchanged.

147 Python tests, Go tests, vet and strict OpenSpec validation passed. Docker was unavailable for make verify. Nine synthetic acceptance adapter tests passed. A separate synthetic compatibility check used the pinned v1.0.1 message, tool and base-agent classes with a simulated registry and local provider. Both single and grouped tool replies passed. No official scenarios, validation data or scores were used. The knowledge candidate, validation gates and full acceptance budget remain separate work under #26.

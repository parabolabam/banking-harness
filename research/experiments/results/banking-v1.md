# Two-turn banking knowledge, 15 December 2026

[Phase 9](https://github.com/parabolabam/banking-harness/issues/26) · [Run issue](https://github.com/parabolabam/banking-harness/issues/28) · [Evidence](banking-v1.json) · [Case critique](../case-review.md)

**Do not release either validation gate.** Sonnet passed all six synthetic scenarios four times. The three graded misses across the other two scorable configurations concern citation selection and formatting. These cases offer little evidence about differences in factual accuracy. Keep Sonnet as a reference for further development and Luna as a low-cost comparator.

| Configuration | Passed / attempted | Tasks passing 4/4 | Outages | Usage USD |
|---|---:|---:|---:|---:|
| Sonnet 5.5 low | 24/24 | 6/6 | 0 | 0.269026 |
| GPT-6.3 Astra high | 23/24 | 5/6 | 0 | 0.506432 |
| GPT-6 Luna low | 22/24 | 5/6 | 0 | 0.0060594 |
| Haiku 5.5 low | 0/24 | 0/6 | 24 | 0.0068479 |

The registered grader rejected one Astra response on bank-dev-04 for adding s2 to s1. The second source refers readers to the first. Luna used “la app” twice on bank-dev-01. The prompt requires a single word. Preserve all three failures. Every other completed conversation passed both turns.

Haiku stopped on the first turn 12 times and on the second turn 12 times. Each last response contained an unencrypted reasoning item before a tool call. The route delivered no complete conversation. This does not measure Haiku's factual accuracy. The compatibility patch was tested offline after freezing the run. No paid reruns.

## Checks and limits

Commit 610ec7f, six independently authored scenarios, four fresh conversations per configuration and scenario. No acceptance data. Checksums, costs and reconstructed grades matched. Outages leave data_valid false. OpenRouter billed $0.7883653 for 336 responses. Upward rounding for each response produced $0.788435 in the ledger with no pending requests.

The original six distinct follow-ups require only three distinct final values. The paired draft separately challenges history use. It has no independent review or model results yet. All 119 Python tests, Go tests, vet and strict paid-responses validation passed in the development worktree. Docker was unavailable for make verify.

# OpenRouter v3 development results, 15 December 2026

[Phase 9 issue #28](https://github.com/parabolabam/banking-harness/issues/28) · [Audited totals](openrouter-v3.json) · [Questions](../datasets/plata_dev_v3.json)

Luna passed 47 of 48 attempts for $0.0055604. Astra passed 44 for $0.492552. Luna's only miss was a correctly cited instruction using “Bloquéala” where the regex expected “bloque”. Keep Luna as the low-cost candidate and Astra as the reference. These six additional questions share sources with the six questions used to refine the grader. They provide limited evidence about broader performance.

| Route | Original passes / attempts | Additional passes / attempts | Outages | Skipped | Usage USD |
|---|---:|---:|---:|---:|---:|
| Luna low | 24/24 | 23/24 | 0 | 0 | 0.0055604 |
| Astra high | 23/24 | 21/24 | 0 | 0 | 0.492552 |
| Haiku low | 14/24 | 22/24 | 0 | 0 | 0.0147683 |
| Sonnet low | 12/24 | 22/24 | 0 | 0 | 0.304686 |
| Gemini low | 12/17 | 11/12 | 6 | 19 | 0.187851 |
| DeepSeek Flash low | 1/24 | 1/24 | 44 | 0 | 0.003660736 |

## Interpretation and recovery

Outages count against each route. The 269 dispatched conversations yielded 186 passes, 33 graded failures and 50 outages. The incomplete matrix cannot qualify a candidate. The original scores stand.

Google returned HTTP 403 through a 502 gateway response, citing billing eligibility and region. Five interrupted paid trials were retained as outages after reconciliation, one denied trial had zero cost and 19 further slots were marked undispatched. The remaining schedule continued from a copy of the ledger preserving prior spending. The DeepSeek network interruption had zero incremental cost before resumption.

DeepSeek stopped after a message and tool call in 32 trials. Another 12 stopped after a reasoning item and a final message. Only four answers reached grading. The post-run adapter patch addresses an unencrypted reasoning prefix in a final response. It has no effect on these scores. The first-turn failure still needs investigation.

## Audit

The frozen run used commit 7acf712. The standard report rejected zero-cost rows with “Trial price mismatch”. This separate ledger audit matched the plan order and seeds, reproduced grades, checked all billed rows against the price lock and matched 499 distinct response receipts to the key usage delta of $1.009078436. Per-call rounding yielded $1.009185 in the ledger. No outstanding reservations remain. The $2 limit applied across all continuations.

After the run, all 107 Python tests, Go tests, vet and strict paid-responses validation passed. Docker was unavailable for make verify. No further paid calls tested the patch.

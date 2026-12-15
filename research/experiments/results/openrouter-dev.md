# OpenRouter development run, 15 December 2026

[Phase 9, issue #28](https://github.com/parabolabam/banking-harness/issues/28) · [Configuration](../configs/openrouter.toml) · [Evidence](openrouter-dev.json)

**Keep Astra as the reference and Luna as a low-cost candidate for further development.** Both passed four times on five of six synthetic Spanish questions. Luna cost about 88 times less across 24 attempts. The sample covers six questions and the reasoning settings differ. No configuration passed the six-task reliability screen.

| Model | Effort | Passes / 24 | Tasks with 4/4 | Outages | USD from API usage |
|---|---|---:|---:|---:|---:|
| GPT-6.3 Astra | high | 23 | 5 | 0 | 0.236512 |
| GPT-6 Luna | low | 20 | 5 | 0 | 0.0027004 |
| Claude Sonnet 5.5 | low | 14 | 3 | 0 | 0.151720 |
| Claude Haiku 5.5 | low | 11 | 2 | 1 | 0.007202 |
| Gemini 4 Neon | low | 11 | 2 | 13 | 0.161964 |
| DeepSeek V4.1 Flash | low | 0 | 0 | 24 | 0.001256964 |

## What the scores mean

The 144 scheduled attempts yielded 79 passes, 27 graded failures and 38 outages. The table counts outages against each route. All 11 scorable Gemini answers passed. DeepSeek produced no scorable answers. Neither route supports a reliable estimate of model quality here. Latency in the JSON excludes outages.

The original grader penalized all four Luna answers on question 04 despite correctly stating the monthly interval and citing the source. They omitted the app keyword. Astra missed once on question 06 using “operaciones” for transaction history. Sonnet triggered the daily-limit rule even when discussing what the sources did not say. Preserve these scores and add paraphrase and negation tests before another comparison.

## Execution and accounting

The run used commit 9a3a6eb and the plan recorded in the JSON. An external wrapper logged billing and response shapes. Two interrupted Gemini attempts were manually recorded as outages without replay. Generation receipts confirmed both charges. For the remaining 22 Gemini attempts the wrapper accepted Google's provisioned tier after checking usage against locked token rates and removed trailing reasoning on the two-item message/reasoning shape. It retained the existing route and budget checks. The plan fingerprint does not capture this wrapper. Treat the results as exploratory.

Eleven further Gemini errors coincided with unencrypted reasoning in multi-item responses. DeepSeek returned a message before the tool call 15 times and unencrypted reasoning before it nine times. Test these shapes offline before spending more. No holdout was used.

OpenRouter reported $0.561355364 across 261 calls. Rounding up per call produced a ledger total of $0.561410 against the $10 cap with no reservations outstanding. The key usage delta matched exactly after subtracting the earlier pilot.

Checksums and report recomputation matched. The verify command exited 2 because outages set data_valid to false. The independent screen reproduced grades and comparison metrics. Go tests, vet and strict paid-responses validation passed. The root verification script requires Docker, which was unavailable.

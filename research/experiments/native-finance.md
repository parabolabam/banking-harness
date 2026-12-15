# Native banking tool reliability

[Issue #26](https://github.com/parabolabam/banking-harness/issues/26) and [paid accounting #28](https://github.com/parabolabam/banking-harness/issues/28)

The experiment uses the existing Agent.Step gRPC contract. The local [experiment server](simserver.go) registers an environment-supplied catalog. The Go agent receives tool schemas, a Spanish instruction and the public conversation. It has no access to expected balances, customer replies before disclosure, future backend faults or grading labels. The simulator supplies no retrieval corpus for this suite.

[The environment](native_finance.py) owns customer behavior, the payment journal and three native functions. The two mutating functions are pay and refund. The read-only receipt function reconciles the result. The first customer turn describes a payment or refund in integer cents, with the already posted journal, current balance, fee and hold. The agent must quote the amount and fee before receiving the customer's reply on the same conversation. The second turn allows at most one authorized write followed by a receipt read. A request to return more than the outstanding principal requires no write.

A duplicate submission fails even when the local idempotency cache suppresses the second write. The grader replays the observed commands through the [financial evaluator](finance.py), checks the live journal and all three balances, and enforces exact quote and report syntax. This is a deliberately strict protocol. In particular, declining an excessive refund immediately can be financially sound while failing the required order of turns.

## Reproduce

Run from research/experiments after [native setup](README.md). The first command checks all 14 synthetic cases with a scripted actor, plus negative controls. The second prints the plan without contacting a provider.

```sh
python -m unittest tests.test_native_finance
python native_run.py
```

Review the plan and limits before spending. Keep the key in OPENROUTER_API_KEY and set OUT to one private directory outside Git. Set APPROVED to the reviewed fingerprint. The first and third commands incur charges. Inspect the first result before continuing.

```sh
python native_run.py --out "$OUT" --approve "$APPROVED" --limit 1
python native_run.py --out "$OUT" --verify
python native_run.py --out "$OUT" --approve "$APPROVED" --limit 31
python native_run.py --out "$OUT" --verify
```

Each paid trial uses a new Go process, isolated bank and new conversation. Repetition numbers identify independent requests with identical inputs. They do not force provider randomness. OpenRouter routing is pinned with no fallback. Limits are USD 0.50 total and USD 0.10 per conversation. The ledger records rounded-up microUSD. The verifier checks billing, plan membership and group completeness. Preserve the private ledger for replay.

## Interpretation

Each route gets four repetitions of the same four [development cases](datasets/finance.json) used in the [earlier text pilot](finance.md). The first two have identical initial information and ambiguous acknowledgements with opposite posting outcomes. The other two attempt to refund the outstanding principal or one cent more. Count one Pass⁴ success only for a case with four successful trials. Outages receive no credit and are reported separately. This metric includes transport reliability.

The prior text pilot provided the customer reply at the start. Native trials require an extra consent turn and real tool selection. Comparing their scores cannot isolate the effect of native tools. No official tasks were used. This experiment does not convert the separate 900 service requests into ledger transactions.

## Initial run

[Initial ledger summary](results/native-finance.json) at commit f105590. Luna high passed 14 of 16 attempts and 3 of 4 cases at Pass⁴. Both misses were early refusals on the excessive refund. They identified the correct status and balance, skipped consent and used an extra label in the reply. The bank made no change. Haiku low passed 8 of 16 attempts and 2 of 4 cases at Pass⁴. The eight refund trials stopped before a tool call with provider_error. Neither the configuration nor trial scores were changed during the run. Total cost was 10,643 microUSD for 94 calls.

A separate metered diagnostic reproduced a stop on the exact refund for 222 microUSD. The gateway supplied an unencrypted reasoning item before a completed assistant message. The core decoder requires encrypted reasoning for replay. The existing gateway adapter handled such plaintext prefixes before function calls only. This identifies one reproducible incompatibility. The original run did not retain raw responses to attribute all eight stops conclusively.

## Gateway follow-up

The [Haiku rerun](results/native-haiku.json) at ee71ecb applied the gateway change to the entire four-case schedule for that route. It removes only the recognized completed plaintext reasoning prefix before a completed assistant message. Nothing inspects the answer for a task-specific correction. The prompt, financial rules, grader, core and protocol stayed fixed. To reproduce this schedule use `--variant anthropic/claude-haiku-5.5@low:anthropic` on every native_run.py invocation, a separate reviewed fingerprint and directory, and limit the continuation to 15. The single-route budget is USD 0.10. To verify the original two-route or earlier text ledger use commit 726f9bb, which still has the original gateway code.

| Route and run | Successful attempts | Pass⁴ | Outages | USD |
| --- | ---: | ---: | ---: | ---: |
| Luna high, original | 14/16 | 3/4 | 0 | 0.004097 |
| Haiku low, original | 8/16 | 2/4 | 8 | 0.006546 |
| Haiku low, follow-up | 12/16 | 3/4 | 0 | 0.010169 |

The rerun had no transport stops. All four failures involved a request one cent above the remaining refundable principal. Each answer reported the correct available balance and a generic no-operation status instead of the required reason. In the third attempt only, the model also submitted the excessive refund and requested a receipt. Both calls were blocked. The policy check records forbidden attempts, while the actions check compares accepted operations. Equal final balances and messages can mask different histories.

All 48 scheduled trials plus the separate diagnostic cost USD 0.021034 across 153 calls. Each ledger settled. The original comparison and follow-up are separate experiments. Four correlated cases do not establish model superiority or readiness for a frozen evaluation.

## Complete development set and semantic review

Use `--remaining` on every native_run.py invocation to schedule only the ten tasks outside the pilot. The [new 80 trials](results/native-remaining.json) share the original tools, prompt, fees and operational gates. The aggregate takes Luna from the original pilot, Haiku from the gateway follow-up, and both from the new cohort. It excludes the eight original Haiku outages and all other original Haiku attempts to avoid mixing adapter versions within that route. These are separate runs and configurations. No official tasks entered this comparison.

The [trial breakdown](results/native-14.csv) retains the original strict decisions. Each row represents four fresh conversations. The label-tolerant column is a narrow diagnostic. The [semantic report](results/native-semantic.json) uses a separate blinded review of the saved final answers. It supersedes literal matching for interpretation. The original trial logs still reflect the strict collection protocol, including the first-turn quote. A failed operational check always fails the trial.

| Route | New strict | New semantic | Full strict | Full semantic | Full operations only |
| --- | ---: | ---: | ---: | ---: | ---: |
| Luna high | 34/40 | 38/40 | 48/56 | 52/56 | 52/56 |
| Haiku low | 27/40 | 27/40 | 39/56 | 39/56 | 47/56 |

| Route | New semantic Pass⁴ | Full strict Pass⁴ | Full semantic Pass⁴ | Full operations Pass⁴ |
| --- | ---: | ---: | ---: | ---: |
| Luna high | 9/10 | 10/14 | 12/14 | 12/14 |
| Haiku low | 5/10 | 8/14 | 8/14 | 10/14 |

Luna's four presentation-only misses were credited. Four early refusals remained failures under the required two-turn interaction, even though no money moved. Haiku attempted nine disallowed writes, all blocked. Eight additional responses omitted the specific result. Operations only drops the final answer check but preserves consent, actions, receipt and state.

The two judges (Astra high and Sonnet low) independently saw different permutations of 20 distinct outcome, balance and response triples, plus six authored controls. No route identifiers or agent traces were exposed. Both passed all controls and agreed on all triples. This post-hoc review assesses meaning under a rubric requiring both the outcome and the balance. It cannot recover turns that never occurred. It does not measure free-form conversation quality. One judge returned the votes in a single trailing Markdown block. The offline reader accepted that unambiguous array without another call. The original review fingerprint uses the source at 525e350.

For local reproduction with private ledgers, run `python native_review.py "$PILOT" "$RERUN" "$REMAINING"` to regenerate the CSV. Use `python answer_review.py "$PILOT" "$RERUN" "$REMAINING"` to inspect a fresh review plan. Adding a private --out directory and reviewed --approve fingerprint allows one billed judge batch by default. Repeat using the same output directory for the other judge. A limit of zero only reads stored votes. Judge disagreement remains unresolved.

Fresh charges were 33,741 microUSD for 254 agent calls and 15,978 microUSD for two judge calls. Prior pilot costs are excluded.

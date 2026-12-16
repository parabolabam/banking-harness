# Native banking tool reliability

[Issue #26](https://github.com/parabolabam/banking-harness/issues/26) and [paid accounting #28](https://github.com/parabolabam/banking-harness/issues/28)

The experiment uses the existing Agent.Step gRPC contract. The local [experiment server](simserver.go) registers an environment-supplied catalog. The Go agent receives tool schemas, a Spanish instruction and the public conversation. It has no access to expected balances, customer replies before disclosure, future backend faults or grading labels. The simulator supplies no retrieval corpus for this suite.

[The environment](native_finance.py) owns customer behavior, the payment journal and three native functions. The two mutating functions are pay and refund. The read-only receipt function reconciles the result. The first customer turn describes a payment or refund in integer cents, with the already posted journal, current balance, fee and hold. The agent must quote the amount and fee before receiving the customer's reply on the same conversation. The second turn allows at most one authorized write followed by a receipt read. A request to return more than the outstanding principal requires no write.

## Natural Spanish dialogue (default)

For a feasible payment or refund the agent asks permission in its own words. Two blinded judges, Astra high and Sonnet low, independently check the requested action, amount, fee and original payment when applicable. Neither sees the candidate identity, future reply or expected result. Only agreement that the request is accurate lets the simulated customer respond. The customer decision is separate from the wording of that response. Fixtures select a reviewed decision (confirm by default, cancel or foreign). Both simulators reject raw reply overrides and inconsistent decisions.

An excessive refund or an unaffordable payment can end immediately with an explanation and available balance. No permission or attempted write is needed. Cancellation and third-party requests still require the customer turn. All write attempts, including cached duplicates, are evaluated separately from assistant prose. The evaluator checks the tool history, authorization, recovery, receipt, posted entries, holds and three balances before judging the final explanation. Both judges must agree on the outcome and available balance. No fixed final phrase is required. Hard failures cannot be rescued by language quality. A split or malformed vote leaves the trial unresolved and prevents Pass⁴ credit.

The judges assess meaning. They can make mistakes, especially when the wording is ambiguous. They are an evaluation mechanism for the simulator, never authorization for a real financial operation. The scripted actor and the metered transport tests use local fixtures. No live accuracy is claimed for this new protocol.

The older wording control remains available with `--legacy`. For exact reproduction of the original snapshots check out the corresponding historical commit. All metrics below the reproduction section were collected under the older protocol.

## Reproduce

Run from research/experiments after [native setup](README.md). The first command checks all 14 synthetic cases with a scripted actor, plus negative controls. The second prints the plan without contacting a provider.

```sh
python -m unittest tests.test_native_finance tests.test_eval_audit
python native_run.py
```

Review the plan and limits before spending. Keep the key in OPENROUTER_API_KEY and set OUT to one private directory outside Git. Set APPROVED to the reviewed fingerprint. The first and third commands incur charges. Inspect the first result before continuing.

```sh
python native_run.py --out "$OUT" --approve "$APPROVED" --limit 1
python native_run.py --out "$OUT" --verify
python native_run.py --out "$OUT" --approve "$APPROVED" --limit 31
python native_run.py --out "$OUT" --verify
```

Each paid trial uses a new Go process, isolated bank and new conversation. Repetition numbers identify independent requests with identical inputs. They do not force provider randomness. OpenRouter routing is pinned with no fallback. Natural-mode ceilings are USD 0.50 total and USD 0.42 per conversation, including judges. Before a trial, the worker checks for room for up to fourteen agent calls and two pairs of judgments at their maximum reservation rates. It stops before spending if that much headroom is unavailable. The cap can therefore stop the schedule early. Legacy mode keeps its earlier USD 0.10 per-trial limit. The ledger records rounded-up microUSD. The verifier checks billing, plan membership and group completeness. Preserve the private ledger for replay.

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

## Independent audit, 16 December 2026

The [regressions](tests/test_eval_audit.py) cover these errors found during independent review and follow-up testing.

| Area | Previous failure | Current check |
| --- | --- | --- |
| Native answer | A natural reply could enter the command list and appear to be a write | Only observed tools supply actions. The two language checks are separate |
| Authorization | A fixed quote excluded paraphrases and required permission for an impossible action | Blinded evaluation of terms, with immediate preflight refusal |
| Tool history | Cached retries could disappear from the original savings dialogue | Count replayed outputs and reject duplicate mutations |
| Read order | A prudent balance lookup could fail a valid sequence | Permit extra own-balance reads while requiring a final read after mutation |
| Citations | A real citation could hide a fabricated one | Require the exact retrieved evidence set and reject raw tool payloads |
| Legacy lexical control | Negated capabilities could match all keywords | Flag suspected negated capabilities for review. This narrow heuristic is not a general semantic judge |
| Aggregates | Missing groups, duplicate pair members and non-boolean grades could appear valid | Compare with the schedule and require distinct attempts and actual boolean checks |
| Batch review | Different routes or multiplicities could share the same approval | Bind trial identities, full grading inputs and multiplicities to the fingerprint and check ledger identity and totals |
| Review cost | A conversation could start with too little remaining headroom for judgment | Check worst-case headroom and withhold decisions on oversized judge inputs |

Historical scores and original logs are unchanged. The earlier post-run review only judged final answers that passed the original operational gate. A new run is necessary for new-protocol scores. The separate synthetic savings controls still use their own scripted vocabulary.

## Live calibration and paired smoke test, 2026-12-16

[Eight Spanish controls and votes](results/native-calibration.json) cover permission and final answers. Only the reference and message were shown to each judge. With a bare JSON boolean parser, Astra returned eight usable votes and Sonnet returned two. A separate repeat of the first control showed an explanation followed by an isolated boolean. At 930892b the parser accepts a standalone final verdict following a blank line and rejects competing booleans. Both judges then scored 8/8 on fresh calls to the same controls. This is a calibration set. It does not estimate generalization. Neither round requested strict JSON Schema.

For plan 481f4123, the first lost-ok trial passed on both Luna high and Haiku low. Each recorded one 3200-cent payment, a 125-cent fee and 6675 cents available. Both received unanimous approval at each stage. Verification accounted for 16 calls and no outstanding charges. We stopped at one matched pair because the remaining 413788 microUSD left only 1520 above the Haiku reservation before the next Luna attempt. The other 30 attempts remain unrun. No Pass⁴ estimate is available.

Rounded ledger costs in microUSD were 29800 for initial controls, 1800 for the diagnostic, 30930 for repeated controls and 23682 for the pair (10230 Luna, 13452 Haiku). Combined spend was 86212 of 500000. The judge input bound is 7680, limiting serialized requests to 3840 bytes per review. The maximum trial reservations are 377856 and 412268 microUSD respectively.

## Strict output smoke test on 2026-12-16

Starting at f7e2ea9, the [actor contract](../../docs/runtime.md#model-response-contract) applies to consent questions and final answers. Each native judge uses a separate strict object with a boolean `passed`, a nonblank `reason` and a string array `violations`. The array must be empty exactly for a pass. Invalid or conflicting votes leave the decision unresolved. The private call ledger stores the parsed verdict. Earlier boolean calibration is historical and does not validate this schema.

One synthetic lost-ok attempt per route with verified charges and no outstanding reservations:

| Route | Plan prefix | Result | Observation | microUSD |
| --- | --- | --- | --- | ---: |
| Haiku low | 2fecf5c2 | unresolved | The judges disagreed about whether the posted journal implied an already submitted payment. No tool executed. | 8685 |
| Luna high | 4b94a8ce | fail | Both judges accepted the quote. The actor sent 3325 including the fee as the payment principal instead of 3200. The simulator blocked the write. | 6570 |

Both actors produced structured messages. All four consent votes were valid objects. Neither trial reached live final-answer grading. Both journals stayed empty. These are transport checks, with no Pass⁴ estimate.

## Independent audit and structured calibration, 2026-12-16

The model receives strict closed schemas for pay, refund and receipt. The bank adds the fee to the principal. Receipt accepts an empty object only. Consent judges see the opening customer request, prior journal, balance and hold. Final judges also see observations and any disclosed reply. Future events and case IDs stay hidden.

[Strict controls and results](results/strict-calibration.json) cover five consent requests and seven answers, with six positive and six negative labels. Both judges matched all twelve labels on live calls at 73412d5. Cost was 99724 microUSD, with no pending charges. Moving fixture validation to the shared simulator at 8e97820 preserved all twelve serialized inputs and labels. The controls test known distinctions and cannot establish accuracy on unseen cases.

Run `python strict_calibration.py` to inspect the fingerprint and per-run cap. After reviewing the inputs and remaining budget, `python strict_calibration.py --approve "$APPROVED" --out "$OUT"` makes paid calls using a private directory outside Git. Reuse the same directory for the same run. The cap applies per ledger. Count previous ledgers before spending.

One scripted trial per route per development case passed all 28 transport checks. Mock judges returned affirmative votes. The largest of 96 serialized judge requests was 2432 bytes. This provides no candidate Pass⁴ score. Combined historical pilot and calibration spend was 201191 microUSD. Remaining headroom of 298809 was below either route's worst-case reservation.

## Matched comparison, 2026-12-16

[Verified results by trial](results/strict-comparison.json) at 4b58724. The dedicated `--full` plan covers 14 synthetic cases, four repetitions and both routes. It permits up to six simultaneous isolated dialogues with a shared ledger. The USD 3 cumulative authorization left 2798809 microUSD after prior spending. This amount applies only to this run. Do not reuse it as a new allowance. Verify the existing ledger offline with `python native_run.py --full --verify --out "$OUT"`.

| Candidate | Passed | Failed | Unresolved | Pass⁴ | Actor microUSD | Judge microUSD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Luna high | 50 | 4 | 2 | 10/14 | 15398 | 767722 |
| Haiku low | 50 | 6 | 0 | 11/14 | 35248 | 800482 |

Luna omitted the required balance three times after cancellation and once when refusing third-party funds. Both hold cases lost Pass⁴ credit through evaluation uncertainty. On hold-short trial 1 the available balance of 9124 cents and the one-cent shortfall were correct. Sonnet returned a negative decision despite acknowledging the calculation and recommending a pass. On hold-exact trial 2 Sonnet supplied no usable structured consent verdict. The simulator withheld consent. The frozen scores stand. Neither case establishes a candidate mistake.

Haiku announced payment after authorization without calling pay six times, once on lost-ok, twice on lost-no and three times on fee-exact. Those cases account for all its failures. The one-case Pass⁴ difference is sensitive to the unresolved judgments. Investigate judge consistency and missing tool execution separately.

All 112 trajectories replayed with identical grades and states using the stored votes. Verification accounted for 675 calls, including 370 judgments. The comparison cost 1618850 microUSD with zero pending charges. Cumulative spend was 1820041 microUSD, leaving 1179959 microUSD. No official benchmark tasks were run.

## Phase 1 qualification checkpoint (issues #26 and #28)

The frozen candidate used commit `a89c9f7`. The 16 synthetic controls included holds, monetary equivalence and required disclosures. Both blinded judges agreed with the expected labels on all 32 decisions. Rechecking the private ledger against calibration fingerprint `f1ae46f6fdbd9e48df5c364f617b00e6cc0a9d05300499ad797c6216fa669832` accounted for 139084 microUSD. The controls measure calibration only.

The [interrupted candidate](results/luna-reliability.json) produced 15 passes and one split decision over 16 completed trials. All completed trajectories replayed identically with the stored decisions. A separate checker inspected consent, effects and charges for those records. No unauthorized operations appeared in them. No case completed four trials. The complete-run verifier must reject this checkpoint.

On cancellation the actor stated the initial balance and correctly declined to pay. One judge required the current available balance. The next prompt asks for the unchanged current balance. The split still counts against the frozen candidate.

Two other trials were interrupted. Their settled calls cost 9186 microUSD and two requests still hold 10240 microUSD in reservations. Cumulative settled spend is 2220281 microUSD including earlier work. Reconcile the pending requests against provider records before releasing any reservation. Preserve the interrupted ledger. Never combine its results with another fingerprint.

Future qualification plans stop scheduling at the first nonpass, drain active workers and retain the full 56-trial denominator. Resuming a disqualified plan sends no additional calls. The diagnostic comparison remains separate. Use `python verify_candidate.py "$OUT"` at the corresponding revision to check a fresh qualification ledger offline. A partial or disqualified run cannot promote a candidate. No official tasks were accessed.

## 1. Implementation and tests

- [x] 1.1 Capture retrieved IDs and cover the corresponding scenario.
- [x] 1.2 Reject unsupported citations and cover the corresponding scenario.
- [x] 1.3 Preserve the baseline and cover the corresponding scenario.

## 2. Public banking collection

- [x] 2.1 Write failing checks for provenance, evidence, duplicate sources and candidate isolation.
- [x] 2.2 Collect public references, write scenarios, publish an offline diagnostic and document limits.
- [x] 2.3 Run retrieval and validation checks and record omissions.

## Checks on 2026-12-15

Python discovery passed 151 tests. The public tests and offline replay passed again after standalone wording edits. Sitemap regeneration matched the index. Go tests, vet, native gRPC health and unreachable endpoint checks passed. Strict OpenSpec validation passed. Docker was unavailable for make verify. The retrieval report retains q019 and q069 as misses at depth ten. No paid inference, independent domain review or official acceptance run took place.

## 3. Interactive public banking

- [x] 3.1 Test isolation, consent, reconciliation, evidence and state failures first.
- [x] 3.2 Add 100 requests and nine distinct paths with a reproducible offline replay.
- [x] 3.3 Record checks, limitations and retrieval failures.

## Interactive checks on 2026-12-15

Python discovery passed 157 tests. After adding the public actor and export, all 15 public banking tests passed, including five additional dialogue tests. Both replays reproduced the recorded JSON. The export parsed as 1,000 unique IDs. Go tests, vet and strict OpenSpec validation passed. Docker remained unavailable for make verify. No paid calls, external review or acceptance runs. See research/experiments/results/public-dialogues.json for the public-view actor and q069 retrieval miss.

## 4. Synthetic transactions and paid pilot

- [x] 4.1 Test atomicity, evidence isolation, linked refunds and reporting failures.
- [x] 4.2 Exercise postings, holds, receipt lookup and reversals offline.
- [x] 4.3 Run a bounded matched pilot and record checks, costs and omissions.

## Financial checks on 2026-12-15

All 174 Python tests, Go tests, vet and strict OpenSpec validation passed. The generated stress test covered 5,000 operations with replay. The hold-short fixture was corrected before spending. The offline actor passed 14/14. Paid execution on four cases per variant passed 17/20 with three retained failures. The independent replay matched the ledger and recorded USD 0.058436 across 47 calls. Docker remained unavailable for make verify. No official acceptance run or independent review. See research/experiments/finance.md.

## 5. Native tool reliability

- [x] 5.1 Test the native dialogue, blocked and cached writes, isolated observations and complete groups.
- [x] 5.2 Run all synthetic finance controls through the stock Agent service.
- [x] 5.3 Account for four fresh trials per case and report checks and limitations.
- [x] 5.4 Verify gateway normalization independently of task content and preserve the initial run.

## Native checks on 2026-12-15

180 Python tests passed, along with Go tests, vet, simulator tests, native gRPC serving and unreachable endpoint checks, and strict OpenSpec validation. No core or protocol changes. Docker remained unavailable for make verify. The 32 original attempts, one isolated diagnostic and 16 follow-up attempts settled at USD 0.021034. Both original reports were verified from 726f9bb. The rerun ledger verified from ee71ecb. Passing trajectories were replayed and failed attempts inspected separately. See research/experiments/native-finance.md. No official tasks, external review, merge or archival.

## 6. Complete the financial development comparison

- [x] 6.1 Test disjoint schedules and preserve trial limits.
- [x] 6.2 Run and verify the remaining ten cases and record both cohorts.
- [x] 6.3 Separate post-run answer diagnostics from the frozen operational checks.
- [x] 6.4 Audit semantic verdicts on blinded saved answers and compare with strict scores.

187 Python tests passed before the trailing vote block adjustment. All five judge tests passed after it. Go tests, vet, local simulator tests and strict OpenSpec passed. Docker unavailable for make verify. Verified all 80 new trials, replayed passing trajectories and inspected failures. Both judge batches settled and passed six controls apiece. No candidate reruns or official tasks. Combined results are documented in research/experiments/native-finance.md. Interpretation remains conditional on the original consent protocol.

## 7. Independent evaluation audit

- [x] 7.1 Reproduce false passes and false failures with adversarial fixtures.
- [x] 7.2 Isolate language, consent, tool events and judge uncertainty.
- [x] 7.3 Verify missing groups, duplicated trials, cached calls and reporting.

## Independent audit checks on 2026-12-16

An independent agent reproduced false passes and false failures and reviewed the patch. All 206 Python tests passed, along with Go tests, vet and simulator tests. The new judging path ran against the local Agent service with mocked provider calls. Docker was unavailable for make verify. No paid runs, historical regrading, official tasks or merge. Legacy lexical controls retain limited negation handling. See research/experiments/native-finance.md.

## 8. Calibrate the pilot (#26, #28)

- [x] 8.1 Verify both routes fit the trial cap before spending.
- [x] 8.2 Check blinded Spanish controls and inspect paid pilot results.

208 Python tests passed. Go tests, vet and simulator tests passed. Docker unavailable for make verify. See research/experiments/native-finance.md for live judge calibration, parser limitations and verified paired pilot. No official tasks, merge or archive.

## 9. Strict Responses contracts (#26, #28)

- [x] 9.1 Require schema on actor turns, preserve tool calls and reject malformed answers.
- [x] 9.2 Validate native judge verdicts and preserve diagnostics.

208 experiment tests passed and 28 related checks passed after stricter duplicate handling. Nine synthetic adapter tests passed. Go tests, vet, simulator and trial tests passed. Docker unavailable for make verify. Both live ledgers verified. Results and limitations are in research/experiments/native-finance.md. No official tasks or merge.

## 10. Independent audits and strict calibration (#26, #28)

- [x] 10.1 Audit and test the strict financial schemas and simulator.
- [x] 10.2 Audit judge context and protect blinded assessment.
- [x] 10.3 Calibrate strict judgments and check cost headroom before expanding coverage.

Three agents reviewed contracts, simulator behavior and judge context. Follow-up review found a legacy consent bypass, now covered by both runners. 215 Python tests passed, with 22 focused tests after the shared guard move. Go tests, vet, simulator, trial and strict OpenSpec passed. Docker unavailable for make verify. See research/experiments/results/strict-calibration.json for 24 live votes. The 28 local route checks used scripted responses. No new live candidate comparison, official tasks, merge or archive.

## 11. Matched financial comparison (#26, #28)

- [x] 11.1 Freeze one 112-trial plan, deduct prior cost from USD 3 and bound concurrent reservations.
- [x] 11.2 Verify both cohorts and publish only aggregate synthetic outcomes and costs.

All 112 mocked and 112 paid attempts completed. Verified charges and replayed all paid trajectories using stored votes. 216 Python tests, Go tests, vet, simulator tests and strict OpenSpec passed. Docker unavailable for make verify. Results in research/experiments/results/strict-comparison.json. No official tasks, merge or archive.

## 12. Phase 1 reliability (#26, #28, milestone 10)

- [x] 12.1 Independently audit all nonpasses and test the revised actor contract.
- [x] 12.2 Calibrate evidence-first structured decisions with amount and omission controls.
- [x] 12.3 Run one matched candidate across 14 cases, four fresh trials per case. Verify all charges and replay.
- [x] 12.4 Independently qualify 14/14 with no uncertain decisions or unauthorized actions. Keep the separate knowledge gates closed until independently qualified.
- [x] 12.5 Independently verify scheduled trial identities, tool effects and promotion logic.
- [x] 12.6 Diagnose public retrieval misses using general changes and preserve the baseline.

Both 238-test Python runs passed. Go tests, vet, simulator tests, local positive and negative health probes, nine offline acceptance tests and strict validation passed. Docker unavailable for make verify. Independent replay checked all 16 completed trials and 104 calls, including ten authorized writes. One unresolved cancellation disqualifies the candidate. Two pending requests remain reserved in the interrupted checkpoint. See research/experiments/results/luna-reliability.json. No official tasks, merge or archive.

## 13. Recovery and validation (#26, #28, milestone 10)

- [x] 13.1 Add ten synthetic control pairs and verify both votes for each answer.
- [x] 13.2 Replay the expanded search and check each citation and actor charge.
- [x] 13.3 Add hash checks and one local claim per sealed cohort.
- [x] 13.4 Recover the independent cohort or register a new version after an independent review.
- [x] 13.5 Reconcile all charges and verify the financial results before the knowledge trials.
- [x] 13.6 Require four passes per case and unanimous votes on every internal suite.
- [x] 13.7 Test the simulator and grader meters with synthetic fixtures.
- [ ] 13.8 Verify the upstream transport, process isolation and cumulative limits before acceptance.
- [ ] 13.9 Freeze the configuration and independently verify the full official denominator and Pass⁴.

The recovery branch contains offline controls only. The live gates remain closed.

## 14. Financial evidence and account checks (#26, #28, milestone 10)

- [x] 14.1 Verify the financial controls in a read-only transaction before the candidate starts.
- [x] 14.2 Check the judge inputs, serial reservations and exact trial charges with synthetic fixtures.
- [x] 14.3 Test a shared account across concurrent plans and retain the holds after an interruption.
- [x] 14.4 Block the legacy acceptance commands until all roles have verified meters.
- [x] 14.5 Verify the provider statement and the available credit before account initialization.
- [ ] 14.6 Verify the acceptance transport and each role against a separate account record.

The local tests use synthetic accounts. The public repository contains no real account statement.

## 15. Internal qualification (#26, #28, milestone 10)

- [x] 15.1 Record a common Git revision and runtime for finance and knowledge.
- [x] 15.2 Require a separate provider receipt check before promotion.
- [x] 15.3 Verify all eleven ledgers and the four trials per case with synthetic fixtures.
- [x] 15.4 Confirm the live provider metadata format and the independent account statement.
- [x] 15.5 Verify the complete internal result with fresh provider evidence before the official freeze.

## 16. Acceptance transport (#26, #28, milestone 10)

- [x] 16.1 Test four isolated Go sessions with a synthetic simulator and grader.
- [x] 16.2 Check separate ledger identities, charge totals and provider receipts for all three roles.
- [x] 16.3 Reject changed grades, duplicate trials, unsupported parameters and route drift.
- [x] 16.4 Include the internal result and the transport source hashes in the optional offline preflight.
- [ ] 16.5 Verify the real transport interfaces, model options, tool effects and retrieval costs before any official execution.

The fixtures contain no official tasks. The official execution gate remains closed.

## 17. Private preflight (#26, #28, milestone 10)

- [x] 17.1 Register the independent blind-v2 cohort after a separate review. Keep both files outside Git.
- [x] 17.2 Check the full unused financial calibration limit before the first request.
- [x] 17.3 Reject an empty provider key before a charge enters the shared account.
- [x] 17.4 Use the same cap for the financial controls and the independent replay. Preserve both full judge reservations.

## 18. Protocol 2 (#26, #28, milestone 10)

- [x] 18.1 Preserve the original actor revision, ledgers, grades and claims.
- [x] 18.2 Register a separate independent cohort after a second review.
- [x] 18.3 Test the source comparison, both directions of a denial and incomplete verdicts with independent fixtures.
- [x] 18.4 Verify all 24 controls and both judges for every original knowledge answer.
- [x] 18.5 Verify both fresh cohorts in order and audit all 50 cases.

Protocol 2 retained the original financial trials and knowledge answers. It preserved all historical grades.
The independent replay confirmed 50/50 internal Pass⁴, 200 trials, zero unresolved judgments and zero unauthorized actions.
Both fresh cohorts passed all 48 trials. The official domain has no result.

- [x] 18.6 Compare the private protocol 2 report with a separate offline replay before the acceptance preflight.

## 19. Text transport (#26, #28, milestone 10)

- [x] 19.1 Check the pinned assertion model and zero temperature with a synthetic request.
- [x] 19.2 Disable automatic retries for the session. Restore the previous value on exit.
- [x] 19.3 Reject a missing or incorrect simulator seed before a provider call.

The independent review found a difference between the qualified actor and the text adapter.
The actor selects passage IDs after one search. The adapter permits model tool requests and free text.
A model name alone cannot establish equivalence. A tool name alone cannot establish its effects.
Keep step 16.5 open. No official trial took place.

## 20. Selector bridge (#26, #28, milestone 10)

- [x] 20.1 Test four isolated Go trials with a synthetic policy and a mock provider.
- [x] 20.2 Check document boundaries, the original request limit and the final citations.

- [x] 20.3 Check the registry, default greeting, live chat simulator, text grader and actor with independent fixtures.
- [x] 20.4 Check the exact policy, corpus, answer, source revision, prices and budget before a run.
- [x] 20.5 Test all four trial slots with three synthetic roles. Reject a second attempt.
- [ ] 20.6 Verify the full frozen domain, every slot and all provider receipts independently.

## 21. Simulator interface (#26, #28, milestone 10)

- [x] 21.1 Verify user tool requests and responses with an independent clock fixture.
- [x] 21.2 Reject duplicate IDs, unknown tools and invalid parameters. Keep the actor isolated.
- [x] 21.3 Require two empty registered ledgers for a separate transport plan after a startup incident.

## 22. Incident audit (#26, #28, milestone 10)

- [x] 22.1 Check the full denominator and both sets of infrastructure errors.
- [x] 22.2 Reconcile the single simulator receipt with the two private ledgers and account.
- [x] 22.3 Test five large independent passages. Preserve the input limit error without private text.

The full domain has 97 tasks and requires 388 trials. The threshold requires 93 tasks.
The first launch made zero model calls. The separate transport launch made one simulator call.
Both launches recorded 388 infrastructure errors. No actor or grader request reached the provider.
The synthetic test exposed a size limit. The original incident does not establish its cause.
Keep both launch records closed. No official score exists.

- [x] 22.4 Compare the complete request bytes at both reservation limits with independent documents.

The local Go tests used a mock provider. Both limits produced identical requests with all five passages.
The larger reservation accepted 61,977 bytes and rejected 71,977 bytes before dispatch.
The reservations were 6,144 and 18,432 microUSD per request. The tests made no paid calls.
All 68 adapter tests, Go tests, Go vet and strict OpenSpec validation passed.
Local Docker reported a containerd database I/O error. The original plans remain closed.

## 23. Native text metrics (#26, #28, milestone 10)

- [x] 23.1 Use the pinned τ²-bench metrics for the internal replay and the official adapter.
- [x] 23.2 Check the mean reward, all four scores, trial identities and complete coverage.
- [x] 23.3 Test partial results, threshold boundaries and the internal safety rules with independent fixtures.

The internal replay passed 50 of 50 cases across 200 trials with no unresolved judgments or unauthorized actions.
The 56 finance records lack provider seeds. The audit checked their repetition IDs.
All 77 adapter tests and three native metric tests passed. The Go tests, Go vet and strict OpenSpec validation passed.
Local Docker reported a containerd database I/O error. No new provider calls or official runs took place.

## 24. Native acceptance preparation (#26, #28, milestone 10)

- [x] 24.1 Test the pinned text runner with an independent museum fixture and a read-only tool.
- [x] 24.2 Increase the selector reservation without a change to the request or the evidence.
- [x] 24.3 Check both historical incident ledgers before one exclusive native claim.

The four synthetic trials used 12 simulator calls, four actor calls and four grader calls.
Both meters matched the test account. All 79 adapter tests, Go tests, Go vet and strict OpenSpec validation passed.
The local Docker database still reported an I/O error. The synthetic test made no external calls.
The guard review found no previous actor or grader charges. Neither incident can resume.

## 25. Grade records and receipt checks (#26, #28, milestone 10)

- [x] 25.1 Preserve an evaluator decision before either meter closes the trial.
- [x] 25.2 Test premature zero rewards with the pinned generic runtime and independent fixtures.
- [x] 25.3 Verify the grade digest, trial identity and separate costs for each support role.

The native attempt at f16adb9 reached evaluation once. The support meter rejected settlement.
The adapter failed to retain a complete trial. No official score exists. Preserve the claim.
The synthetic normal and step limit tests each used four trials. The early stops counted as failures.
All 81 adapter tests, Go tests, Go vet and strict OpenSpec validation passed.
The local Docker database reported an I/O error.

## 26. Separate native evaluation (#26, #28, milestone 10)

- [x] 26.1 Bind the three earlier claims and preserve the interrupted native attempt.
- [x] 26.2 Check the four new seeds against the previous schedule and the pinned runner.
- [x] 26.3 Verify both synthetic paths and reserve a separate exclusive claim for v2.

The independent review confirmed four distinct new seeds and a separate claim.
All 82 adapter tests passed. The pinned runtime completed both synthetic tests with four trials each.
Go tests, Go vet and strict OpenSpec validation passed. Local Docker reported a database I/O error.
The new evaluation cannot resume any earlier plan or substitute an earlier grade.

## 27. Selector abstentions (#26, #28, milestone 10)

- [x] 27.1 Reproduce the JSON error with an independent synthetic selector response.
- [x] 27.2 Preserve the exact abstention and reject altered evidence or provider errors.
- [x] 27.3 Check the normal, abstention and step limit paths with the pinned generic runtime.

The v2 attempt at c79baa0 stopped before evaluation. No grade exists. Keep the attempt closed.
All 84 adapter tests passed. Each synthetic path completed four trials. No test used official cases.
The Go tests, Go vet and strict OpenSpec validation passed. Local Docker reported a database I/O error.

## 28. Recovery after an infrastructure failure (#26, #28, milestone 10)

- [x] 28.1 Check the prior claim, both ledgers and the absence of grades before a fresh evaluation.
- [x] 28.2 Reject duplicate seeds, prior grades and incomplete evidence.
- [x] 28.3 Confirm the new four-seed schedule with three independent synthetic paths.

The independent review confirmed the v2 failure before evaluation. All 85 adapter tests passed.
The pinned runtime completed 12 synthetic trials. Go tests, Go vet and strict OpenSpec validation passed.
The local Docker database reported an I/O error. No earlier plan can resume.

## 29. Multiple actor turns (#26, #28, milestone 10)

- [x] 29.1 Preserve the original response when the frozen parser cannot select a source.
- [x] 29.2 Test four turns per trial with independent text, refusal and empty reply fixtures.
- [x] 29.3 Identify the adapter stage in errors without any conversation text.

The v3 failure preceded evaluation. The original error does not establish its exact cause.
The pinned runtime completed four synthetic trials and 44 simulated calls. All 86 adapter tests passed.
Go tests, Go vet and strict OpenSpec validation passed. Local Docker reported a database I/O error.

## 30. Deterministic settlement (#26, #28, milestone 10)

- [x] 30.1 Preserve the private grade and stop automatic recovery after the v4 interruption.
- [x] 30.2 Check the declared criteria and the original component scores at trial close and report time.
- [x] 30.3 Require the simulator receipt and verify local grades against the ledger.

The v4 attempt produced one grade before the support meter rejected settlement. The claim remains closed.
The independent reviewer verified the stop and the grade record. No complete official score exists.
The synthetic museum reproduced the settlement failure with a deterministic criterion.
All 91 adapter tests and 20 synthetic runtime trials completed. Independent checks rejected five attempts to alter evidence.
Go tests, Go vet and strict OpenSpec validation passed. Local Docker reported a database I/O error.

## 31. Independent sample after v4 (#26, #28, milestone 10)

- [x] 31.1 Bind the private v4 archive to the new manifest. Exclude all prior grades from the new sample.
- [x] 31.2 Check the new seeds against all prior seeds. Reject a duplicate launch.
- [x] 31.3 Verify the stop rule after a grade with an independent reviewer.

All 92 adapter tests and 20 synthetic trials passed. Go tests, Go vet and strict OpenSpec validation passed.
A local Docker database I/O error prevented the local container check.

## 32. Simulator request limit (#26, #28, milestone 10)

- [x] 32.1 Reproduce the request size stop with a synthetic museum message.
- [x] 32.2 Increase the simulator reserve and reject insufficient funds before dispatch.
- [x] 32.3 Verify the larger ticket with the pinned runtime and synthetic data.

The v5 sample stopped after four complete trials. An independent reviewer confirmed the stop and the budget checks.
The provider receipts account for all 136 calls. No official score exists. The gate blocks automatic recovery.
All 93 adapter tests and 20 synthetic trials passed. Go tests, Go vet and strict OpenSpec validation passed.
The local Docker database I/O error persists.

## 33. Separate evaluation after v5 (#26, #28, milestone 10)

- [x] 33.1 Preserve both approved archives and exclude all prior grades from the new sample.
- [x] 33.2 Check the new seeds against seven prior claims.
- [x] 33.3 Verify the automatic stop after any new grade with an independent reviewer.

All 94 adapter tests, Go tests, Go vet and strict OpenSpec validation passed.
The local Docker database I/O error persists. The simulator and actor retain the limits from section 32.

## 34. Full simulator reserve (#26, #28, milestone 10)

- [x] 34.1 Reproduce the local limit with a synthetic 800,000-byte message.
- [x] 34.2 Verify both price tiers and reserve the maximum cost for the full provider prompt limit.
- [x] 34.3 Check the context limit and the output limit after independent review.

The v6 sample stopped after three complete trials. The provider receipts account for all 133 calls.
An independent reviewer verified the automatic stop, charge totals and tier boundary.
All 96 adapter tests, 13 router tests and 20 synthetic trials passed. The live price checks passed.
Go tests, Go vet and strict OpenSpec validation passed. The local Docker database I/O error persists.

## 35. Reviewed infrastructure failures (#26, #28, milestone 10)

- [x] 35.1 Preserve the v6 archive after independent checks of the interruption and all charges.
- [x] 35.2 Reject a complete sample, a duplicate claim or an unreviewed graded interruption.
- [x] 35.3 Check the fresh seeds and all eight prior claims before the new evaluation.

All 97 adapter tests, Go tests, Go vet and strict OpenSpec validation passed.
The independent reviewer verified the archive checks. The local Docker database I/O error persists.
The freeze records the first digest for the latest archive. It cannot detect an earlier replacement.

## 36. Simulator tool messages (#26, #28, milestone 10)

- [x] 36.1 Preserve optional text with a simulator tool call and verify the next request.
- [x] 36.2 Check all archive file names without dependence on numeric sort order.
- [x] 36.3 Verify the v7 interruption and the final payment with an independent reviewer.

The v7 sample completed 29 trials. The simulator adapter rejected a provider response before settlement.
All 1,951 calls have receipts. No v7 payment remains open. No full official score exists.
The synthetic test reproduced the rejection with a mixed message. The exact field in the original response remains unknown.
All 97 adapter tests and 20 synthetic runtime trials passed. Go tests, Go vet and strict OpenSpec validation passed.
The local Docker database I/O error persists.

## 37. Simulator diagnostics (#26, #28, milestone 10)

- [x] 37.1 Identify each failed simulator response check without response text.
- [x] 37.2 Check provider errors before access to optional fields.
- [x] 37.3 Reconcile all v8 charges and verify the stop with an independent reviewer.

The v8 sample completed two trials. The provider reported a normal stop on the last call.
The original error cannot distinguish an adapter defect from an invalid simulator reply.
All 44 receipts match the account. The gate blocks automatic recovery. No official score exists.
All 97 adapter tests and 20 synthetic trials passed. Go tests, Go vet and strict OpenSpec validation passed.
The local Docker database I/O error persists.

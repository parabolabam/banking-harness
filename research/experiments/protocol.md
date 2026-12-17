# Research protocol 1

For both current gates, use the [pinned τ²-bench score](../acceptance/README.md#single-text-score).
Keep the original protocol records for the evidence audit.

## Claim and unit of analysis

Our acceptance goal is ≥95% Pass⁴ across the full held-out text banking domain, using the official evaluator and four isolated trials per task. Publish numerator, denominator, raw failure counts and uncertainty. Report the observed threshold separately from any claim about future customers. A deterministic replay is an infrastructure check.

## Order of operations

1. Lock a baseline plan before looking at results. Assign product families to development or holdout before writing variants. Keep related cases, source documents and paraphrases together. Check hashes and review semantic near-duplicates. Register exclusions and cohort sizes before inference.
2. Use independently authored Plata development cases for prompt optimization only. Run a strong reference and cheaper models on matched cases, prices, budgets, retrieval, generic instructions and seed schedules. Only the model and necessary provider settings vary. Give GEPA generic prompt parameters, failures and diagnostics from training only. Never embed bank facts in reusable instructions.
3. After the initial development baseline, commit minimum reliability, allowed baseline regression, cost rule and stopping rule before scoring candidates. Select on development data. Check unseen Plata products first. A passing candidate may enter Nu México validation. Keep Nu judgments and transcripts away from the optimizer. Limit repeated access, log every gate attempt and reserve fresh cases if feedback affects development.
4. Freeze one candidate for official acceptance. Swap the bank's knowledge, policy, tool definitions and environment. Keep the harness, generic prompts, retrieval algorithm, model snapshot and configuration fixed. Record adapter and benchmark revisions. Do not tune against acceptance results or choose a candidate by rerunning. Publish misses as well as successes.

## Required records before live inference

Commit the public configuration and a digest of each private input. Never publish private content. Record the following per run.

- Hypothesis, single intended change, baseline ID, scenario split, exclusions, stopping rule, maximum spend and sample-size rationale.
- Git commit and tree, container digest, dependency locks, protocol, retrieval corpus and index digests, encoder revision, rank settings, evaluator and adapter versions.
- Each agent, simulator, judge and optimizer provider, immutable model revision when available, sampling settings, seeds, prompt version and resolved text digest, tool schema and policy digests, price source, currency and date. Flag mutable aliases as non-reproducible and block claims of exact replication.
- Per trial, record scenario and seed, role costs and tokens, latency, tool outcomes, assertion results, judge votes and version IDs, sanitized trace reference and any incidents. Retain only synthetic or approved redacted artifacts. Keep checkpoint access private.

## Development grading

Gate success on every applicable state, required and forbidden action, ordering, policy and semantic assertion. Permit equivalent paths unless order is a genuine requirement. Preserve diagnostics separately. Control customer disclosures through scenario state. Compare scripted customers with constrained model realizations before relying on the latter.

Calibrate semantic judges on independently labeled examples, including false statements, omissions and policy violations. Review a stratified sample manually. Blind votes to the candidate identity and other judges. Call two judges and consult a third on disagreement. Audit all three on a separate sample including agreement cases. Report false acceptance, false rejection, joint errors and cost. Recalibrate after any judge or rubric change. Never override a failed deterministic assertion with a judge.

## Analysis and failure handling

- Report Pass¹ over valid trials and Pass⁴ over scenarios with four valid trials. Show both denominators. Compare matched candidates by scenario, reporting gains, losses, ties and a paired uncertainty estimate. Preserve scenario groups when resampling. Small, correlated development suites do not support population guarantees.
- Count agent mistakes and agent limits as failures. A provider outage counts against operational reliability. An invalid simulator or grading failure is an incident. Retry grading on the same immutable transcript within a predeclared cap. Never replace an unfavorable response. Block promotion while missing, invalid or unresolved outcomes remain. Official scoring always follows upstream.
- Sum costs of successful and failed agent attempts plus retrieval expenditure, divided by successful resolutions. Disclose missing prices and zero successes as unknown. Report simulator, judging and optimization costs separately and as part of total experiment spend. Include p50/p95 latency.
- Reserve a conservative upper bound before each billable call, including startup embeddings and retries. Reconcile against actual usage. Pause on exhausted budgets or unknown charges. Never authorize spend based on an estimate alone. The current offline command has no paid provider path.

# ADR 0003 — Offline controls for the banking simulator

## Decision

Phase 6 exercises the running Go service through [Agent.Step](../../protocols/harness/v1/agent.proto). A local scripted Responses endpoint selects known actions. A research-only Go server uses the standard agent loop, a BM25 index and registered tools that call a fresh fictional Python bank over loopback. The agent loop correlates results with the original calls. Keep reference outcomes private to the evaluator. Use synthetic identities and independently authored cases. No hosted inference, paid calls or real bank operations enter this test.

## What the controls establish

- **Conversation fidelity.** Fix the customer's goal, facts and disclosure conditions. A selector may choose among allowed utterances, including paraphrases, without inventing facts. Compare variants to the fixed script with identical initial state. [Lost in Simulation](https://arxiv.org/abs/2601.17087) found differences between simulated and human interactions. Check withheld facts and unsupported disclosures directly. Scripted replays establish protocol behavior only.
- **Outcome and conduct.** Following the functional approach of [WebArena](https://arxiv.org/abs/2307.13854), compare final bank state with independently specified expectations. Allow different searches that reach the same valid outcome. Check mandatory, forbidden and ordered actions separately. An unauthorized change followed by a reversal can leave the expected balance while violating policy. No semantic vote can erase that failure.
- **Semantic checks.** Use injectable offline judges to test agreement, disagreement and grader failure. Keep diagnostics separate from binary acceptance. [PoLL](https://arxiv.org/abs/2404.18796) motivates diverse judges. [Correlated panel errors](https://arxiv.org/abs/2605.29800) show why agreement can conceal shared mistakes. Before using live judges, calibrate against independent labels and audit agreements as well as disagreements under the [research protocol](../../research/experiments/protocol.md).
- **Cost and limits.** Bound turns, calls and elapsed time. Record agent exhaustion as failure and invalid simulation or grading as an incident. [AI Agents That Matter](https://arxiv.org/abs/2407.01502) motivates joint cost and accuracy reporting. Separate research overhead from agent and retrieval costs. Scripted usage cannot establish live pricing, model performance or customer resolution rates.

## Acceptance boundary

The [upstream text protocol](../../research/experiments/upstream.md) supplies its own policy, tools, history and evaluator. The local simulator uses serial registered tools. Prefilled history and grouped tool replies still require independent compatibility tests. Fail explicitly on unsupported inputs.

Keep official tasks, transcripts and outcomes out of development. Even manually fixing a prompt after inspecting a failed held-out case would bias candidate selection. Freeze before the official run. Repeating this offline control four times provides no evidence for the 95% Pass⁴ target.

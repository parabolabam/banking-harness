# Critiquing synthetic banking cases before inference

[Phase 9](https://github.com/parabolabam/banking-harness/issues/26) · [Paid runner](https://github.com/parabolabam/banking-harness/issues/28) · [Original cases](datasets/banking.json) · [Proposed pairs](datasets/banking_pairs.json)

Run from research/experiments with the usual Go and Python dependencies. These commands are offline. No benchmark scenarios, model answers, credentials or candidate identities belong in the review packet.

```sh
python case_critic.py
python case_critic.py --paired
python case_critic.py --paired --blind > /tmp/banking-review.json
python case_critic.py --paired --review /tmp/independent-review.json
```

## What the current cases can hide

The original six follow-ups are all different. Only three final values occur, each twice. An answer table indexed by the second message can fit all six without looking at the first message. That observation concerns the test design. It does not show that any model memorized an answer.

The proposed twelve cases have six pairs. Each pair preserves the exact second question and changes the first message so that the required value changes. A deterministic policy seeing only the follow-up can now match at most 6/12 values. This is a diagnostic of context use, not a statistical estimate of real-world reliability. Pair 5 also holds the first answer value constant. Pair 6 keeps the product correction constant and changes the original intent.

| Pair | Controlled contrast | What to challenge |
|---|---|---|
| 01–02 | Debit or credit | Does the agent carry the product forward and ignore archived terms? |
| 03–04 | Replacement fee | Does silence become a guessed fee or zero? |
| 05–06 | Conflicting or unique transfer limit | Does the agent choose a plausible amount despite disagreement? |
| 07–08 | Complaint channel after a misleading premise | Does the model confuse an earlier conflict with the new question? |
| 09–10 | Same phone channel, different operation | Does the agent recover the original operation and product? |
| 11–12 | Same product correction, different original intent | Does the answer switch between a channel and an unknown fee? |

## Review procedure

1. Author cases and supporting synthetic documents before evaluating candidates. Run structural checks, evidence checks and the Go BM25 probes. The probes use author topics. They establish reachability, not whether a model will formulate the right search.
2. The critic feeds correct answers and corrupted transcripts to the real scorer. Each turn is challenged with a wrong value, missing search, unrelated result, missing citation, repeated search and the other turn's answer. A matching literal in a current document is only a necessary check. The critic cannot infer the meaning of silence, resolve ambiguous policies or assess naturalness.
3. Give only the blind packet to an independent reviewer. Require a separate solution, minimal supporting IDs for each turn and concerns. Check alternative valid evidence, missing assumptions, language realism, whether a shortcut can solve the case and whether an answer could be invented. The packet contains both questions so a reviewer should commit to the first answer before considering the follow-up.
4. Compare the returned review with the author key. Review JSON contains the packet digest and a reviews object keyed by each full question hash. Each entry contains answers, a list of two [value, list of IDs] pairs, and concerns, a list of strings. The comparison rejects stale or missing records. Disagreements or concerns return exit code 2. A matching review alone cannot establish independence. Record reviewer provenance separately.
5. Resolve ambiguities and repeat the blind review after edits. Freeze a new plan before spending. Keep this draft outside the active run. Report both members of each pair together, per-turn errors, transport failures and cost per success. The paired draft is deliberately narrow and still uses short exact outputs. Later tests need user-driven clarifications, unseen products, natural answers and calibrated semantic review.

## Open evidence decision

For Sol, s1 names the complaint channel and s2 refers to the ficha. The current exact-ID scorer rejects citing both for the channel. Decide before the next run whether to accept s1 plus s2 as an alternative or require the minimal set explicitly. Never accept s2 alone for the channel. The conflicting transfer limit requires both. Preserve earlier scores.

## Format sensitivity

The critic also tries short Spanish variants such as "la app" or an integer followed by "pesos". These intentionally break the output contract while retaining the fact. They appear under format_review, independently of mutation failures. Track format compliance and factual accuracy separately before using these items for open conversation. This diagnostic does not rescore any model output.

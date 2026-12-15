# Local feasibility decision, 14 December 2026

**Stop before either holdout.** No candidate met the reliability screen. Keep the original instructions as a control. The two sizes of one model family cannot substitute for a strong reference.

[Registered protocol](../models.md) · [Exact run commit](https://github.com/parabolabam/banking-harness/commit/7b2561d02fb4882b5bd1c42a2c88ce516403d756) · [Sanitized evidence](pilot.json)

| Qwen2.5 Q4_K_M | Lexical passes | Pass⁴ | Input / output tokens | p50 / p95 seconds |
|---|---:|---:|---:|---:|
| 0.5B | 3/24 | 0/6 | 13,380 / 1,885 | 3.58 / 5.91 |
| 1.5B | 0/24 | 0/6 | 7,452 / 1,428 | 4.04 / 6.54 |

All 48 calls to the agent produced answers. No stops or missing usage. The paired Pass¹ difference for 1.5B minus 0.5B was −12.5 percentage points (exploratory task bootstrap interval −37.5 to 0). All six Pass⁴ comparisons tied at zero. The degenerate bootstrap interval cannot establish equivalence. Questions share families. Timing includes host contention. The runs used native Linux, with unseeded model sampling. No paid calls were made. Compute prices and economic cost per successful resolution remain unknown.

## Failure investigation

All three lexical passes came from the spending-limit question. All three exposed raw tool responses including embedded document IDs. This is a post-hoc finding. Preserve the registered metric and count zero of those three as acceptable customer answers. Future grading should reject raw payloads before applying coverage rules, record actual tool execution, and use independently calibrated semantic review.

Replaying the six original questions against the same BM25 index returned all required passages in the top two for five cases. The lost-card question returned unrecognized-charge and rejected-credit passages. This diagnostic does not establish which queries the models actually issued. Fix retrieval and instrument evidence use before another comparison.

GEPA evaluated the initial prompt on six validation cases (mean partial score 0.2917). The reflector chose option A twice. The paired training scores were 0.25 versus 0.25 and 0 versus 0. Neither proposal advanced. Ten student evaluations and two reflections finished within the 16-evaluation budget. The remaining six could not cover another paired comparison and full validation. This tiny search provides no evidence of prompt improvement.

## Reproduction and stopping rule

Use the commands in models.md at the recorded commit. On this revision run the following against the resulting private output.

```sh
python research/experiments/screen.py /tmp/plata-baseline
(cd core && go run ../research/experiments/replay.go /tmp/plata-baseline/pilot.json)
```

The public record includes response hashes and grades. Regrading requires the local answers. The pilot never loaded holdout cases for inference. For the next comparison require 6/6 development Pass⁴, no regression against a strong matched reference, no unresolved incidents, calibrated review, and known cost per resolution including failures and retrieval. Prefer the least expensive qualifying configuration. These are prospective rules set after observing baseline failures. Run unseen Plata products once, then Nu only on success, and keep all gate feedback outside GEPA. The [offline acceptance adapter](../../acceptance/README.md) is separate. No official result exists.

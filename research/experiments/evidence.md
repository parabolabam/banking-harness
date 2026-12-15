# Matched banking evidence

[Phase 9](https://github.com/parabolabam/banking-harness/milestone/10) · [#26](https://github.com/parabolabam/banking-harness/issues/26) · [#28](https://github.com/parabolabam/banking-harness/issues/28)

## What the pilot can tell us

Run from research/experiments after [native setup](README.md#native-setup).

```sh
python evidence.py
python -m unittest discover -s tests
python run.py evidence --pilot --plan
```

The last command only prints a plan. The ten-dialogue pilot includes Luna Low and High. It runs paired-04 once against each snapshot on each [route](configs/openrouter.toml). The replacement fee changes from missing to 35 pesos. Inspect both strict answers, retrieved IDs, continuation handling and recorded charges per route. Pause for any outage, billing discrepancy, unsupported citation or unchanged final answer before considering a larger experiment. Review format failures separately. A successful pilot gives no estimate of repeated reliability or broader banking capability.

Use the [approval and replay procedure](paid.md) with suite `evidence` and flag `--pilot` when executing. The pilot directory is capped at USD 1 including outstanding reservations. The 480-dialogue schedule requires its own fingerprint and directory. Re-estimate costs before considering that schedule. The default USD 2 ceiling can stop it early.

## Offline checks

The [original dialogues](datasets/banking_pairs.json) provide six pairs with identical follow-ups and different histories. [Snapshot B](datasets/evidence_b_docs.json) changes the applicable evidence while preserving the dialogue. Both snapshots require matching blind and adversarial [reviews](results/reviews) and mutation checks. These are model reviews, with possible shared biases. They do not establish human sign-off.

[Controls](results/evidence-readiness.json) keep the first answer, searches and citations correct. Copying A's final value into B passes 12 of 24 dialogues but zero of 12 snapshot pairs. Copying the first history's value into the second passes 12 of 24 but zero of 12 history pairs. The archived instruction's value 9999 fails all 24. This checks scoring only. The integration test uses a scripted provider with actual Go retrieval, metering, interruption and replay.

Full comparisons require both members to pass in the same repetition. Perfect pairs require all four repetitions. The bootstrap keeps both histories, both snapshots and all repetitions together for each follow-up. Six groups share documents, so intervals are exploratory. Seeds match the schedule and cannot guarantee provider determinism. Strict grading stays unchanged. This development set excludes benchmark tasks and does not test banking actions or customer simulation.

## Previous four-variant validation record

133 Python tests passed, including 384 simulated dialogues with 1,536 provider calls and a separate eight-dialogue pilot. Go tests, go vet, native positive and negative gRPC probes and strict paid-responses validation passed. Docker was unavailable for make verify. No paid inference was used for this check.

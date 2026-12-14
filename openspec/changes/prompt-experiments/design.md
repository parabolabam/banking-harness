# Run reproducible local prompt experiments

## Context

Measure whether small models can retrieve evidence and cite the right bank documents before spending on larger models.

## Decisions and tradeoffs

Use [GEPA](https://github.com/gepa-ai/gepa) with a constrained choice of generic prompt edits. The local model may choose wording but cannot inject bank facts. Use distinct training and validation cases and exclude unseen products from the index. See research/experiments/models.md for the registered sample size, budget and scoring rule. This pilot tests feasibility only. It lacks calibrated semantic grading.

## Verification

Run the checks in AGENTS.md. Docker verification runs on GitHub Actions when Docker is unavailable locally. Keep official acceptance disabled during development.

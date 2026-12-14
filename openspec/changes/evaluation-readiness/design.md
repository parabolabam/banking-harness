# Audit development outcomes and isolate official evaluation

## Context

A cheap model that cannot resolve a case reliably has no demonstrated economic advantage. The official task set must stay unavailable until the candidate is frozen.

## Decisions and tradeoffs

The CPU pilot is exploratory. Compute cost per resolution from all attempts, including retrieval, and preserve unknowns. Require all six development cases to pass four times for further review. One failed case produces 83.3% on this suite. This is a feasibility rule with no population guarantee. See research/experiments/protocol.md for semantic calibration and later gates.
Follow the [pinned release](https://github.com/sierra-research/tau2-bench/tree/fc0055dc4e0a316c3f83133267fbd6faaa770992) via in-process registration. Keep evaluation serial, replace the server per trial, use only explicitly approved reads, and bind execution to an approved SHA-256. Upstream owns task selection, customer simulation and grades. Offline tests do not certify live compatibility or reserve provider spend.

## Verification

Run the checks in AGENTS.md. Docker verification runs on GitHub Actions when Docker is unavailable locally. Keep official acceptance disabled during development.

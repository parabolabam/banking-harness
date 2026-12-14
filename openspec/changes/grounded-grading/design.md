# Require citations backed by observed retrieval

## Context

Three out of three lexical passes in the CPU pilot contained a raw tool response.

## Decisions and tradeoffs

Use a bounded local HTTP relay to inspect the actual Responses replay of one sequential, credential-free worker. Only ranked document IDs cross into the evidence record. Require the one completed search specified in the pilot instructions. Reject recognizable raw output or absent evidence. These deterministic checks cannot substitute for semantic review. See research/experiments/pilot.md and models.md.

## Verification

Run the checks in AGENTS.md. Docker verification runs on GitHub Actions when Docker is unavailable locally. Keep official acceptance disabled during development.

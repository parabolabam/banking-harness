# Require citations backed by observed retrieval

## Context

Three out of three lexical passes in the CPU pilot contained a raw tool response.

## Decisions and tradeoffs

Use a bounded local HTTP relay to inspect the actual Responses replay of one sequential, credential-free worker. Only ranked document IDs cross into the evidence record. Require the one completed search specified in the pilot instructions. Reject recognizable raw output or absent evidence. These deterministic checks cannot substitute for semantic review. See research/experiments/pilot.md and models.md.

## Verification

Run the checks in AGENTS.md. Docker verification runs on GitHub Actions when Docker is unavailable locally. Keep official acceptance disabled during development.

# Public banking collection

## Context

A public repository needs evidence that readers can inspect without privileged access. Similar terms across countries can refer to different procedures.

## Goals / Non-Goals

Collect public references and author original synthetic banking questions linked to source-specific facts. Exclude paid inference, production policies, evaluation holdouts and benchmark tasks.

## Decisions

- Keep a link index separate from the scored set. Pair translations under one source key to avoid double counting. Count only original cases with explicit evidence as test cases.
- Use original Spanish wording and short factual summaries. No scraped page bodies or individual complaint records. Keep attribution and jurisdiction beside evidence.
- Require citations from observed retrieval. Use exact closed decisions as a reproducible diagnostic and keep retrieval coverage separate from reader accuracy. Candidate prompts must not contain answer keys.
- Verify a real BM25 baseline over the mixed corpus. Retain misses in the report.

## Risks / Trade-offs

Source links and rules may change. Record snapshot dates, scope and review status. A discovery link is not an independently checked solution. Public cases are unsuitable as a blind acceptance set.

## Migration Plan

Publish an opt-in collection and offline checks under research. No existing schedule changes. Removing this collection leaves prior experiments unchanged.

## Interactive extension

Each original question identifies evidence for one new synthetic operation. Keep requests and branch definitions separate to avoid repeating the corpus. Use an isolated pair of owned records per trial. Treat consent, concurrency and receipts as fictional simulator rules. Run a privileged fixture control separately from raw retrieval and exclude it from model scores.

## Financial state

Use a separate synthetic finance suite. The entry point follows the quote and customer reply. A model selects a command against the current public observation. The sandbox owns the transaction key. Reconcile uncertain submissions by receipt. Keep all minor units integral and never refund the fictional fixed processing fee. Freeze the pilot plan, record each charge and distinguish development scores from the original 900 dialogues.

## Native tools

Register an explicit local tool catalog in the experiment server without loading a knowledge corpus. The environment owns the customer, information boundary, authorization and journal. Use the original financial evaluator to replay tool traces. Compare Luna high with Haiku low at the same four development cases and four repetitions each. Keep the earlier text pilot separately reproducible.

## Semantic review

Re-evaluate the final answer independently from operational checks. Give two non-candidate configurations shuffled, anonymous answer and reference pairs, with controls. Share assessments only for identical semantic inputs. Require agreement or report unresolved. Do not re-run candidates or grant credit for unobserved turns. This is a post-hoc diagnostic on responses collected under the original protocol.

## Independent audit

The new default native CLI protocol uses a private judge callback on both turns. The consent assessment receives the public opening, requested operation, amount, fee, original link and assistant text. The final assessment also receives disclosed customer decisions and observed tools. Two independent affirmative votes permit disclosure of the scripted customer response. The final assessment follows successful operational checks. A rejected request cannot authorize mutation. An infeasible order can terminate before consent. Preserve the former textual protocol for replication. Never infer a tool attempt from prose.

The new explicit strict option supersedes the earlier blanket non-strict setting from pluggable-tools for closed financial functions only. Optional tools keep their existing default. Local validation and authorization remain mandatory.

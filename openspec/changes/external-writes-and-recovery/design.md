# Run external writes and survive cheap-model output

## Context

The benchmark environment owns its tools and state, so writes must run there and appear in its trajectory. A local idempotency wrapper cannot reach them.

## Decisions and tradeoffs

`Tool.OwnerDeduplicates` makes the promise visible at registration. The harness yields one call at a time under unique IDs. The benchmark adapter refuses to yield the same execution and call ID twice, and the environment runs each yielded call once.

Provider retries repeat an identical request before anything is dispatched, so they cannot duplicate a write. Transient failures and unusable output have separate limits because the second kind is usually billed. An attempt that may have been billed without usage makes the turn's cost unknown instead of too low.

A reply with several calls keeps only the first one when the registry is serial. The model sees the first result and can ask for the rest. Text before a call counts as commentary if the provider omits the phase. A final answer after a call is still rejected.

Every tool goes out with `strict: true`. Registration rejects an open object, an optional property and keywords that strict mode does not support, so nobody relies on a schema that the provider would ignore. Optional values are nullable. Some providers treat strict mode as a hint, so local validation stays. The benchmark passes the arguments of many bank operations as a JSON string, which no schema covers. The adapter checks that string against the parameters declared when the tool was unlocked and returns the errors to the model before the environment sees the call.

Every trial limit is explicit in the frozen plan. Each worker thread owns one process. The budget stops new trials and leaves running ones to finish, because ending a dialog halfway would waste its cost. A run that hits the budget or drifts from the plan yields no score.

An infrastructure error counts as a failed trial. The upstream metrics exclude it, which would reward an agent that crashes on hard cases.

## Verification

Run the checks in AGENTS.md. The process test exercises real gRPC and HTTP boundaries with synthetic data. No benchmark task or paid model is used.

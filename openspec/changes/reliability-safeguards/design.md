# Bound autonomous turns and protect tool execution

## Context

A malformed read can be corrected cheaply. Repeating a mutation with an unknown outcome can duplicate a side effect.

## Decisions and tradeoffs

Set HARNESS_MAX_TOOL_CORRECTIONS, HARNESS_MAX_REQUEST_BYTES and HARNESS_MAX_OUTPUT_TOKENS independently. Zero disables each. The byte check runs before HTTP. Output tokens are requested per model call and depend on provider compliance. Corrections consume existing turn limits. Preserve intermediate commentary during replay and reject ambiguous provider fields. A trusted adapter may seed complete Responses items via Config.InitialHistory. Each server applies that prefix to all sessions, so isolate private transcripts by process. Adapters own semantic validation.
Tool.Authorize lets adopters enforce policy against trusted context before any call in the batch executes. A missing callback preserves existing behavior. Never expose unauthorized tools to begin with. See [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html). Keep [gRPC deadlines](https://grpc.io/docs/guides/deadlines/) and require durable adopter idempotency for writes. Signal ErrOutcomeUnknown for uncertain commits and reconcile outside this loop per [AWS retry guidance](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/).

## Verification

Run the checks in AGENTS.md. Docker verification runs on GitHub Actions when Docker is unavailable locally. Keep official acceptance disabled during development.

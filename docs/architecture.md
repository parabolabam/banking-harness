# Banking Harness design

This is the target architecture. Phase 4 includes a single-instance Step service, explicit item replay, in-process handlers and external tools. An optional in-memory index provides knowledge search. The evaluation client runs separately. [ADR 0001](decisions/0001-component-boundaries.md) records the planned separation of repositories.

## Execution

A bank builds an image with its in-process tools and configuration. Trusted startup code registers the schemas. A gRPC caller can execute registered external tools and return the corresponding results. Correlate every result with its original call and isolate each conversation. The Go harness owns history. Each execution has immutable bank-defined context and one configured model. Inject typed memory dependencies into components. Adopters define memory operations, persistence, retention and access policy.

Resolve instructions from a local or remote prompt provider and retain the resolved version for tracing. Send explicit input items to a Responses-compatible endpoint with storage disabled. Preserve required reasoning items, tool calls and results across iterations. Avoid provider conversation IDs. Validate arguments against registered schemas, invoke tools and append results until the model answers or a limit ends the execution.

- Let the model choose when to retrieve knowledge. Banks supply schemas, filters and backends. The default search tool combines BM25 and dense results by reciprocal rank fusion.
- Default to sequential tools. Require explicit opt-in for safe parallel calls. Reject mutating registrations without adopter-provided idempotency handling. An external mutation needs an explicit declaration that its owner applies each call at most once. Distinguish unknown outcomes from definite failures.
- Leave authorization and required consent with the bank. Keep automatic retries off unless explicitly configured. Return correctable validation errors and sanitized failures.
- Limit model iterations, total tool calls and elapsed time. Return a structured stop by default. Record usage and cost.
- Separate read-only observers from middleware that changes behavior. The optional [local Langfuse integration](../deploy/langfuse/README.md) exports metadata asynchronously through OpenTelemetry. Exclude payloads from traces. Trace export failure must not stop execution.

## Independent evaluation

The Python simulator uses synthetic state and public Banco Plata material. Scenario rules control disclosure while a model generates natural conversation. Verify expected outcomes independently. Combine state, mandatory action and policy assertions with semantic grading. Report binary task success separately from diagnostic feedback.

Use declarative experiments. Begin GEPA with system prompts only on independent development data. Keep evaluation criteria fixed. Compare models against matched baselines and record reliability, cost per resolution and latency separately from simulator, judge and optimizer expenses.

Freeze source, prompt versions, retrieval setup, model parameters, simulator configuration and evaluator version before the held-out run. Only the benchmark adapter translates between the simulator and gRPC. Keep τ-bench tasks and traces out of development, tuning and model selection. Record the outcome even if the candidate misses the target.

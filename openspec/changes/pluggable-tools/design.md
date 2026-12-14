## Context

Phase 1 yields one read-only request to the caller. Phase 2 adds local execution inside the same unary Step. External tools retain the existing call ID and execution ID checks.

## Decisions

- Build the registry at `agent.New` from trusted `Provider.Tools`. Expose only model-facing definitions. The adopter owns required and optional parameters, filters, handlers and optional business validation. Validate JSON Schema before business rules.
- Use `Config.ResolveContext` to obtain adopter JSON once per execution. Supply immutable data and conversation and execution IDs to local tools. Retain the snapshot across continuations and keep it out of provider inputs.
- Continue inference after local results, charging the same execution budgets. Reserve a follow-up inference before dispatch. Yield an external request through the existing protocol. Disable parallel calls when any external definition exists because the protocol tracks one pending call.
- Default to serial execution. Only adjacent, opted-in local reads may overlap. Preserve result order and finish each group before crossing a serial call.

## Risks / Trade-offs

A failed turn can discard staged messages but cannot reverse a bank operation. Every local mutation must run through an adopter-supplied idempotency wrapper. Adopters define business identity, durable deduplication and recovery after an unknown outcome. Registration checks and wrapper invocation cannot prove business correctness. Never retry dispatch automatically.

## Review notes

Send strict mode off explicitly on each provider tool definition. The harness compiles schemas locally without loading external resources, validates the complete batch and normalizes each JSON object before invoking business validators or handlers. This prevents consumers with different duplicate-key rules from interpreting unvalidated arguments. The provider's original output items remain intact in the conversation transcript.

A resolver or handler must cooperate with cancellation. Only successful handler output reaches the model. The trusted application owns output redaction. The stock binary remains free of bank-specific registrations.

## 1. Registration and dispatch

- [x] 1.1 Write failing tests for local execution, unsafe registrations, invalid arguments and context isolation.
- [x] 1.2 Implement trusted registration, JSON Schema checks and optional adopter validation.
- [x] 1.3 Resolve execution context and route mutations through mandatory idempotency wrappers.
- [x] 1.4 Continue local results inside Step with cumulative limits, ordered parallel reads and unchanged external continuations.

## 2. Adoption and verification

- [x] 2.1 Demonstrate two independent synthetic integrations using distinct contracts without core changes.
- [ ] 2.2 Verify limits, cancellation, sanitized failures, concurrency and external compatibility. Run Go race tests, vet, strict OpenSpec validation and Docker verification. Record omissions and obtain independent review.

Independent review identified duplicate JSON keys and optional-field handling. Regression tests reproduced both issues before the fixes. Local checks include three race-tested runs, vet, a static build and dependency verification. Docker verification runs on the clean GitHub Actions runner. No benchmark or live account data is required.

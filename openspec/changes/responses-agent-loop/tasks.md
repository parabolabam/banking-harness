## 1. Review and contract

- [ ] 1.1 Review [issue #8](https://github.com/parabolabam/banking-harness/issues/8) and approve the proposal and design.
- [ ] 1.2 Define the v1 Step contract and reproducible Go client generation. Write failing black-box scenarios using a scripted HTTP endpoint, fake clock and external echo caller.

## 2. Implementation

- [ ] 2.1 Implement the Responses client, item replay and usage accounting. Keep credentials out of requests from gRPC clients and out of logs.
- [ ] 2.2 Add isolated sessions, guarded transitions, cumulative limits, cancellation and bounded cleanup.
- [ ] 2.3 Wire the gRPC service and document a credential-free smoke test. Preserve health-only startup and include CA roots for HTTPS in the production image.

## 3. Verification

- [ ] 3.1 Exercise positive, invalid, concurrent, expired and interrupted flows. Use independent fixtures only. Exclude all τ-bench tasks, traces and scores.
- [ ] 3.2 Run strict OpenSpec validation, Go race tests, vet and Docker verification from a clean checkout. Record results and request independent review before merging and archiving.

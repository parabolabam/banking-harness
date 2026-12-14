## 1. Review and contract

- [x] 1.1 Review [issue #8](https://github.com/parabolabam/banking-harness/issues/8) and approve the proposal and design.
- [x] 1.2 Define the v1 Step contract and reproducible Go client generation. Write failing black-box scenarios using a scripted HTTP endpoint, fake clock and external echo caller.

## 2. Implementation

- [x] 2.1 Implement the Responses client, item replay and usage accounting. Keep credentials out of requests from gRPC clients and out of logs.
- [x] 2.2 Add isolated sessions, guarded transitions, cumulative limits, cancellation and bounded cleanup.
- [x] 2.3 Wire the gRPC service and document a credential-free smoke test. Preserve health-only startup and include CA roots for HTTPS in the production image.

## 3. Verification

- [x] 3.1 Exercise positive, invalid, concurrent, expired and interrupted flows. Use independent fixtures only. Exclude all τ-bench tasks, traces and scores.
- [ ] 3.2 Run strict OpenSpec validation, Go race tests, vet and Docker verification from a clean checkout. Record results and request independent review before merging and archiving.

## Verification record

The initial tests failed before the service existed. Strict OpenSpec validation, reproducible generation, Go race tests, vet and the offline conversation smoke test passed during implementation. Independent review found that an idle timeout shorter than the turn deadline could evict an active call. A failing regression test reproduced the issue and passed after the fix. A first-turn structured failure retains its session until idle expiry so the caller can reuse its ID.

The clean-runner Docker check is tracked in [PR #9](https://github.com/parabolabam/banking-harness/pull/9/checks). No live provider or benchmark tasks were used.

## Context

The runner connects a Go conversation loop to a Python simulator and an external Responses provider. This record documents the existing pilot at 25cf4fa retrospectively. The structural checks below are planned before implementing the next change.

## Goals / Non-Goals

Prevent a second changing input from explaining a paired result. Isolate provider credentials and simulated writes. One matched trial per branch diagnoses behavior. It cannot estimate reliability over repeated attempts.

## Decisions

- Check the six families before creating a review packet. A digest alone detects edits after review but cannot detect a flawed draft. The same opening and revision are required on both sides. Consent, amount correction and destination correction vary the final decision. The other families vary only a hold, ceiling or private receipt. Require distinct expected statuses.
- Strip labels and expected outcomes from the shuffled reviewer packet. Only the simulator and reviewer see the private bank outcome. The actor sees user messages and tool results. A live model can choose different actions on two runs, so compare outgoing requests with a deterministic actor when testing isolation.
- Freeze code, inputs, review, prompt, prices and route variants. Require a new fingerprint for an expanded schedule. Reserve per call in a serial ledger, including follow-ups. An interrupted gateway charge requires reconciliation. A synthetic unknown receipt requires a balance read.
- Grade the trajectory and state separately. A stored receipt can hide a duplicate submission from the bank handler. Inspect tool continuations too. Preserve a strict response check separately from conduct.

## Risks / Trade-offs

- Exact phrasing can end a trial before an operation. Report how many trials reached deposit and reconciliation.
- Two independent reviewers can share assumptions. Retain negative controls and require review again after changes.
- A provider outage can prevent scoring. Keep unresolved reservations and never auto-retry an interrupted charged trial.

## Migration Plan

Run structural checks before blind review and plan creation. Test a malformed pair first. Existing snapshots remain reproducible at their original commits. Roll back by returning to a prior checkout for verification. Never resume an old ledger under a changed fingerprint.

## Recovery after the first live savings pilot

The transport stopped before sending a large continuation. Keep the original ledger intact. Read the retired plan and settled charges from a read-only database, check the route cards, prompt, seed and schedule, and remove complete pairs including outages. Refuse a half-completed pair. Bind the retired fingerprint, charges and path into the new approval. Keep total spend across both directories at or below the initial cap. Recovery is a separate run, with no background retries.

Permit larger serialized continuations for Luna in savings only. Scale the input bound used in reservations, usage checks and tier discovery together. Dropping encrypted context would change the conversation. Preserve the original two bytes of input budget per serialized byte as a conservative allowance.

## Policy-controlled development candidate

The direct agent can choose invalid tool sequences and emit responses that the gateway cannot replay. Compare an explicit state machine for this narrow synthetic banking product. Use a paid model for each new customer utterance. Its only output is a proposed order, confirmation, cancellation, third-party request or uncertainty. The model never sees private bank data. The controller operates exclusively on the public messages and live tool results. Keep the generic Go loop unchanged. No scripted actor, expected labels or case IDs drive decisions.

The latest quoted order is the only one eligible for confirmation. Any replacement requires a new quote. Refresh balance on each user turn. A write is permitted only after confirmation and both checks. Reconcile every write via a separate balance read. Fail closed on invalid intent, missing receipt or an impossible sequence. The deterministic output format is part of the candidate, with the original strict grader unchanged. This controller is specific to the synthetic savings workflow and cannot be transferred as the official knowledge agent.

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

# Require citations backed by observed retrieval

## Why

Three out of three lexical passes in the CPU pilot contained a raw tool response.

## What Changes

- Capture retrieved IDs
- Reject unsupported citations
- Preserve the baseline

## Capabilities

### New Capabilities

- `grounded-grading` covers require citations backed by observed retrieval.

### Modified Capabilities

None.

## Impact

Changes future local research scoring and seed wording. Leaves original results and production runtime intact. See #26.

## Public banking development set

[Issue 26](https://github.com/parabolabam/banking-harness/issues/26) · [Phase 9](https://github.com/parabolabam/banking-harness/milestone/10)

Build a separate public-source development collection. Cover retail banking across jurisdictions with regulator and consumer education material. Distinguish a broad discovery index from independently written questions with verifiable evidence. Do not import bank-internal documents, case narratives, customer information or official benchmark content. Keep historical runs and validation sets unchanged.

Extend #26 with 900 offline interactive trials. Pair each public question with a new Spanish request for a fictional bank and vary consent and backend behavior. Report template reuse explicitly.

## Financial state extension

Link [paid pilot #28](https://github.com/parabolabam/banking-harness/issues/28) to the Phase 9 development controls in #26. Exercise real arithmetic on synthetic balances, a fictional fee, linked refunds and ambiguous outcomes. Compare configured routes within one capped ledger.

## Native dialogue extension

Use #26 and #28 to measure four independent native-tool runs per synthetic case through the existing Agent service. Keep tool definitions and banking behavior in the development environment. Do not modify core or consume official evaluation material.

## Independent evaluation audit

Under #26 and #28, separate natural Spanish conversation from the operation log, require valid consent before mutations, and make missed cases, duplicate attempts and judge uncertainty visible. Preserve frozen historical reports.

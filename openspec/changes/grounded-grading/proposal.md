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

## Why

A developer needs a reproducible way to prove that the Go service starts and answers gRPC calls before adding any banking or model dependencies. [Issue #1](https://github.com/parabolabam/banking-harness/issues/1) tracks this first change.

## What Changes

- Package a minimal Go service in Docker and expose the standard gRPC health check.
- Provide a single command that exercises the running container from a clean checkout.
- Record the conventions and component boundaries needed to split the repository later.

## Capabilities

### New Capabilities

- `service-health` — Start the service, verify readiness and release test resources.

### Modified Capabilities

None.

## Impact

Adds the initial Go module, Docker build, test workflow and development documentation. The production image requires no model credentials, Python runtime or research services. Agent inference, retrieval, tools, memory, tracing and benchmark evaluation remain outside this change.

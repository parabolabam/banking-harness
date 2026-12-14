## Context

Design review is pending in [#2](https://github.com/parabolabam/banking-harness/issues/2). The first independently verifiable boundary is a Dockerized service reachable over gRPC.

## Goals / Non-Goals

Prove the service can be built, reached and stopped from a clean checkout. Keep the first test independent of external APIs. Banking request types and production deployment settings are deferred.

## Decisions

- Reuse the standard `grpc.health.v1.Health/Check` Protobuf contract. A custom ping endpoint would require extra generated clients and would duplicate the standard probe.
- Use an empty service name for overall health. Require a successful RPC and a `SERVING` payload. A listening TCP socket alone cannot verify either condition.
- Bind container port 50051 to a dynamically assigned loopback port during verification. Parallel checks can then run without competing for a fixed host port.
- Bound readiness checks and clean up the test container on success and failure. Cover negative paths with controlled targets so they never require an external outage.

## Risks / Trade-offs

A slow host can exhaust the readiness deadline. Keep image build time separate from the readiness window and return a diagnostic on failure. A passing check establishes process health only. It gives no evidence about model quality or banking correctness.

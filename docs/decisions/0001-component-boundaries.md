# ADR 0001 — Keep components independently extractable

Accepted for the initial architecture.

The service and its research clients will evolve together initially. We plan to split them into separate repositories when release ownership diverges. Use one repository now and keep these boundaries from the first change.

| Component | Owns | Independent verification |
| --- | --- | --- |
| core | Go runtime and production image | Go tests and container health check |
| protocols | Future versioned Protobuf contracts | Compatibility and client conformance tests |
| research | Python simulator, experiments and benchmark adapters | Synthetic fixtures and black-box gRPC tests |

Phase 0 reuses the standard gRPC health protocol. Introduce the first project-specific schema when a conversation crosses this boundary. Keep generated clients consumable by version. Components may share contracts but must not import each other's internals or read each other's databases.

Before extraction, publish the contracts, pin consumer versions and verify the component from an isolated checkout with documented dependencies. Move its source, tests, build instructions and CI together. Re-run the same conformance suite against the unchanged service. This costs extra contract maintenance and keeps the production build independent of research tooling.

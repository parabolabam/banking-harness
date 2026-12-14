## ADDED Requirements

### Requirement: Whole-service readiness

The container MUST expose the standard gRPC health service on TCP port 50051 and report readiness for the empty service name.

#### Scenario: Ready service

- **WHEN** a client calls `grpc.health.v1.Health/Check` with `service = ""` after startup
- **THEN** the RPC succeeds and returns `SERVING`

### Requirement: Repeatable container verification

From a clean checkout, `make verify` MUST build and launch the image, publish its gRPC port on a dynamically assigned loopback port, bound the readiness wait and remove the test container before returning.

#### Scenario: Healthy container

- **WHEN** a developer runs verification without model credentials or research services and the probe receives `SERVING`
- **THEN** verification exits with status zero and the test container is gone

#### Scenario: Non-serving response

- **WHEN** the endpoint responds but never reports `SERVING` within the readiness window
- **THEN** verification exits with a nonzero status, reports the failure and removes the test container

#### Scenario: Unreachable endpoint

- **WHEN** the endpoint remains unreachable through the readiness deadline
- **THEN** verification exits with a nonzero status, reports the failure and removes the test container

# Banking Harness

A Go service for running banking support agents over gRPC. The first change implements service health only. Model inference and banking workflows are planned.

## Verify the bootstrap

Install Docker with a running Linux container engine, Make and a POSIX shell. A first build needs network access for the Go image and dependencies. From the repository root run

```sh
make verify
```

The check builds the image, publishes port 50051 on a temporary loopback port and runs the probe in the server's network namespace. It expects `SERVING`, then verifies that the probe fails on an unreachable port. The temporary server is removed on exit. No model key, Python environment or bank account is required.

For local development with Go 1.25 or later, run the server from `core/` and use a second terminal for the probe.

```sh
cd core
go run ./cmd/harness
```

```sh
cd core
go run ./cmd/probe 127.0.0.1:50051
go test ./...
go vet ./...
```

The development server binds all interfaces and uses plaintext gRPC. Keep it on a trusted local network.

## Research objective

The target is at least **95% Pass⁴** on the full held-out τ-bench `banking_knowledge` domain. A task counts only if all four isolated trials succeed. No benchmark result is claimed.

Develop with independently authored scenarios, synthetic customers and public banking documentation. Freeze the candidate before evaluating it. Among reliable configurations, minimize inference cost per successful resolution.

[Roadmap](https://github.com/parabolabam/banking-harness/milestones) · [Bootstrap issue](https://github.com/parabolabam/banking-harness/issues/1) · [Design](docs/architecture.md) · [OpenSpec proposal](openspec/changes/bootstrap-harness/proposal.md)

# Working on Banking Harness

Work on one approved OpenSpec change at a time. Link it to a GitHub issue and milestone. Write the failing acceptance test before implementing behavior. Keep patches small enough for a reviewer to trace a complete execution. Record the checks you ran and any omissions. Ask for independent review before merging and archiving.

- Keep the Go runtime independent of Python, research data, specific banks and observability vendors. Use versioned Protobuf contracts across processes.
- Use standard Go formatting, explicit dependencies and bounded I/O. Avoid adding a framework for a single use case.
- Run `cd core && go test ./... && go vet ./...` and run `make verify` at the repository root. Validate the active change with `openspec validate <change> --strict`.
- Never commit credentials, private policies, real customer data or raw production traces. Use public sources and synthetic identities for development.
- Reserve all τ-bench scenarios, rewards and trajectories for frozen acceptance runs. Never use them for development, examples, tuning, GEPA, regression tests or candidate selection. Test adapters with independent fixtures.

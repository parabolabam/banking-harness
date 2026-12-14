## 1. Design review

- [ ] 1.1 [#2](https://github.com/parabolabam/banking-harness/issues/2) Validate the proposal and obtain approval of the design.

## 2. Build and verify

- [x] 2.1 [#3](https://github.com/parabolabam/banking-harness/issues/3) Initialize the Go module, agent instructions and decision record for extracting components.
- [x] 2.2 [#4](https://github.com/parabolabam/banking-harness/issues/4) Test the standard health contract against serving, non-serving and unreachable targets. Record the initial failing check.
- [x] 2.3 [#5](https://github.com/parabolabam/banking-harness/issues/5) Implement startup, health and shutdown in Go and package the service in Docker.
- [ ] 2.4 [#6](https://github.com/parabolabam/banking-harness/issues/6) Run `make verify` from a clean clone, confirm cleanup on both paths and document the result. Request independent review before archiving.

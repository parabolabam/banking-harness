# Banking harness recovery

Start with AGENTS.md and openspec/changes/grounded-grading. Track #26 and #28.

The restored branch ends at af7f3a0. The recovery branch preserves eleven unfinished files in a353efd and reconstructs judge concurrency and safe HTTP diagnostics in c2c55b5. The later historical commit daee9cb remains missing. Never resume interrupted ledgers or treat a historical score as verified by the restored checkout.

1. Reconcile private evidence outside Git. Run Go tests and vet, research/experiments/check.sh with a fresh output directory, synthetic acceptance tests including test_actor_meter, strict OpenSpec validation and make verify with Docker.
2. Restore blinded calibration, simulator accounting, expanded retrieval, citation rendering, actor ledger checks and the separate blind gate. Requalify financial and knowledge suites with four independent trials, zero unresolved judgments and zero unauthorized operations. Plata is now a regression set. Keep Nu and independent validation sealed.
3. Freeze the validated configuration before evaluating the full banking_knowledge domain. Require independently verified Pass⁴ of at least 95%. Never use official acceptance tasks or trajectories for development. See research/experiments/upstream.md.


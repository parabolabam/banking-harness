# Banking harness recovery

Start with AGENTS.md and openspec/changes/grounded-grading. Track #26 and #28.

The restored branch ends at af7f3a0. The recovery branch preserves eleven unfinished files in a353efd and reconstructs judge concurrency and safe HTTP diagnostics in c2c55b5. The later historical commit daee9cb remains missing. Never resume interrupted ledgers or treat a historical score as verified by the restored checkout.

1. Reconcile private evidence outside Git. Run Go tests and vet, research/experiments/check.sh with a fresh output directory, synthetic acceptance tests including test_actor_meter, strict OpenSpec validation and make verify with Docker.
2. Restore blinded calibration, simulator accounting, expanded retrieval, citation rendering, actor ledger checks and the separate blind gate. Requalify financial and knowledge suites with four independent trials, zero unresolved judgments and zero unauthorized operations. Plata is now a regression set. Keep Nu and independent validation sealed.
3. Freeze the validated configuration before evaluating the full banking_knowledge domain. Require independently verified Pass⁴ of at least 95%. Never use official acceptance tasks or trajectories for development. See research/experiments/upstream.md.


## Offline recovery checkpoint

The knowledge route uses one serial actor call per trial. The actor selects IDs from five search results.
The renderer copies each passage with its own citation. The verifier repeats the search and checks each charge.
The synthetic calibration requires both judges to classify all 20 answers correctly.

Keep the private finance and calibration directories beside the development output directory.
Use the names `finance` and `calibration`. The knowledge review CLI uses `--calibrate` for the controls.
A future approved development plan needs both `--plan` and `--out` to bind the evidence.
The Plata regression suite follows development. Nu follows Plata. The independent cohort follows Nu.

An independent reviewer must register the blind version, case count and file hashes in `sealed.py` before the freeze.
Keep `cases.json` and `docs.json` outside Git in `BANKING_BLIND_DIR`.
The registry at `~/.banking-harness/claims` permits one complete attempt per case file on this account.
The registry cannot prevent a reset or a second attempt on another host.
The support meter lacks a verified upstream transport. Keep official execution closed.

## Account and finance checks

The account file is `~/.banking-harness/account.sqlite`. The HTTP transports require a private account.
The initial record requires the prior charges, held amounts, available credit and the SHA-256 digest of the reconciliation statement.
The code checks the digest format only. An independent reviewer must verify the statement and the provider receipts.
Never initialize the account from the recovery snapshot.

Each approved run registers a fresh ledger before the first call.
The shared account checks the plan, the ledger path and each prior charge before a request.
A transport failure retains the full reservation. A local settlement precedes the shared settlement.
An interruption between those operations requires an independent account review.
The account covers one local installation. It cannot track charges from another device or detect a rollback of both databases.

The financial candidate requires a separate `finance-calibration` directory beside `finance`.
The verifier checks 16 controls and 32 votes with the default cap of 250000 microUSD.
The candidate uses one worker. Each judge receipt includes the hash of its input.
The verifier reconstructs each input from the financial events. These checks do not authenticate the provider receipts.

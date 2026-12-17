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

An independent author supplied blind-v2. A separate reviewer approved six cases and 18 documents.
The registry in `sealed.py` contains the version, case count and file hashes. The original blind-v1 remains unavailable.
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
The verifier checks 16 controls and 32 votes with the default cap of 300000 microUSD.
This cap allows a full final pair reservation after 15 pairs at 10000 microUSD each.
Keep each incomplete plan closed. Use a fresh fingerprint and a new directory for a new cap.
The candidate uses one worker. Each judge receipt includes the hash of its input.
The verifier reconstructs each input from the financial events. These checks do not authenticate the provider receipts.

## Independent provider checks

The account stores each provider generation ID outside Git. The trial reports exclude these IDs.
The receipt check uses the [OpenRouter generation metadata](https://openrouter.ai/docs/api/api-reference/generations/get-generation).
It compares the provider, model, native token counts and exact cost for every charge.
It rejects duplicate IDs, partial results and different ledger contents.
The [credit balance](https://openrouter.ai/docs/api/api-reference/credits/get-credits) alone cannot establish the project cost.

1. Use a new account only after independent reconciliation.
2. After each complete phase, check the private ledger with the command below.
3. For a local replay, omit `--fetch`.
4. After the blind review, run the internal verifier.

```sh
python research/experiments/receipts.py "$ledger" "$fingerprint" --fetch
python research/experiments/qualification.py "$blind_folder"
```

Use the exact plan fingerprint for each ledger. The financial controls and the candidate each have a separate `ledger.sqlite`.
The knowledge calibration uses `knowledge-review.sqlite`. Each knowledge suite has both files.
Check the actor receipts before the judge phase. Check the judge receipts before the next suite.

The verifier checks all eleven ledgers under one Git revision and runtime.
The provider metadata confirms usage. It cannot prove the content of an answer or prevent a local database forgery.
The verifier reports only the cost of the selected runs. The account also covers prior charges and other attempts.
A successful report gives no authority to start the official evaluation.

The account also records a hash of each result before the local trial ends.
A later receipt check cannot replace the first approved digest.
Use the same judge concurrency for calibration and all knowledge suites.
The sealed actor cap must cover the maximum cost of all four trials per case.

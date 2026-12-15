# Paid Plata development runs

[Issue 28](https://github.com/parabolabam/banking-harness/issues/28) · [Native setup](README.md#native-setup) · [Prices and caps](configs/paid.toml)

This command sends synthetic development questions, the versioned prompt and retrieved public passages to OpenAI. Run on a trusted single-user machine from a clean checkout. The key belongs in the runner environment only. Do not paste it into a prompt, TOML file, shell history or issue.

## Review without spending

```sh
python research/experiments/run.py paid --plan
```

Check the model IDs and reasoning levels, [standard text prices](https://developers.openai.com/api/docs/pricing/), applicable account terms and output directory before authorizing. The plan fixes 6 questions × 4 conversations × 7 variants (168 conversations), reference first. Each conversation can make up to three Responses calls. Search runs locally. No paid judge, GEPA or acceptance evaluation is enabled.

Edit the ordered `[[models]]` entries in [paid.toml](configs/paid.toml) and commit changes before planning. Each model has one price card and a list of distinct efforts. The first model and its first effort define the reference. The runner sends the API ID only and groups results by `id@effort`. Verify support for each combination in the [model catalog](https://developers.openai.com/api/docs/models/). The IDs in this example have no date suffix. A frozen plan cannot guarantee identical provider weights over time. Only the exact configured response model ID is accepted.

The example caps are $10 per output directory and $0.60 per conversation. Amounts in the ledger are integer microUSD. Prices are USD per million tokens. The config assumes standard global text pricing without taxes, regional surcharges or negotiated discounts. These are internal controls based on the frozen price card. They do not enforce an account-wide spending limit.

## Execute only after approval

Supply OPENAI_API_KEY through your secret manager. Set APPROVED to the reviewed fingerprint and OUT to a dedicated private directory outside Git. Never auto-approve the output of the planning command. The following commands can incur costs.

```sh
python research/experiments/run.py paid --out "$OUT" --approve "$APPROVED" --limit 1
python research/experiments/run.py verify --out "$OUT"
```

Inspect the first conversation and charges. To continue, repeat the paid command with the same directory and fingerprint, omitting the limit. A limit counts additional conversations. A new directory starts a new budget. Changing code, inputs, prices, or runtime changes the fingerprint. Keep raw answers and the database private.

## Accounting and recovery

The adapter forces standard service, store=false and the configured effort. Each call reserves 32,768 input tokens at the default 30-minute cache write rate plus the configured output maximum (4,096 including reasoning) before dispatch. The input allowance includes a margin above the 16 KiB serialized text request ceiling. This is a conservative assumption about provider formatting. Settlements use ordinary input, cache reads, [cache writes](https://developers.openai.com/api/docs/guides/prompt-caching/) and output counts, rounded up once per call to a microUSD. Astra reserves $0.49152 per call. A continuation can pause if earlier charges leave less than that amount in the trial budget. Missing write counts or unexpected cache lifetimes require review. The reports include failed attempts. Paired comparisons use the first model as reference and count every stop as failure.

No redirects or automatic HTTP retries. Ambiguous responses, timeouts, unknown usage, tier mismatches and excessive usage leave a pending reservation. A charged but unfinished trial also blocks replay. Stop the worker and inspect the private ledger before deciding whether to resume.

```sh
sqlite3 -readonly "$OUT/ledger.sqlite" 'SELECT trial, token, amount, actual, reason FROM calls ORDER BY rowid'
```

Reconcile a pending token only with independently confirmed provider charges using Ledger.reconcile(token, actual_micro_usd, reason) on the original ledger. A verified zero charge permits retry if no other charge exists for that trial. Preserve a partially charged trial for accounting and retire that run. Never delete reservations or reuse the original full cap without deducting earlier spend. After interruption, the database is authoritative until all exports are sealed again.

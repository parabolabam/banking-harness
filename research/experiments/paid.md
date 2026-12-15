# Paid Plata development runs

[Issue 28](https://github.com/parabolabam/banking-harness/issues/28) · [Native setup](README.md#native-setup) · [OpenAI Direct](configs/paid.toml) · [OpenRouter](configs/openrouter.toml)

Both suites send synthetic development questions, the versioned prompt and retrieved public passages to the selected gateway and upstream provider. Run on a trusted single-user machine from a clean checkout. The key belongs in the runner environment only. Do not paste it into a prompt, TOML file, shell history or issue.

## Two-turn banking knowledge

[Matched evidence pilot](evidence.md) covers the reviewed pairs and the offline controls.

[Offline case critique and blind review](case-review.md) covers the current six cases and a separate paired draft.

[Issue 26](https://github.com/parabolabam/banking-harness/issues/26) and [issue 28](https://github.com/parabolabam/banking-harness/issues/28) track this development work. The active OpenRouter comparison uses GPT-6.3 Astra high as reference, GPT-6 Luna low and high, Claude Sonnet 5.5 low and Claude Haiku 5.5 low. Efforts differ, so compare configurations.

Run from the repository root without a key to inspect the plan.

```sh
python research/experiments/run.py banking --plan
```

The [six synthetic dialogues](datasets/banking.json) use [fictional documents](datasets/banking_docs.json) and a [fixed prompt](prompts/banking.txt). Four fresh conversations per scenario and route give 96 conversations and up to 192 customer turns. Each conversation shares a single spending limit across both turns. The reference and candidates receive the same questions. Only questions and retrieved passages enter the conversation. Test-only topics check retrieval coverage before spending. The model supplies its own search query on each turn.

Check whether follow-ups preserve context when a customer corrects a product, an archived document conflicts with a current one, two current documents disagree or a fee or deadline is missing. Each turn requires one search, the exact supporting IDs among that turn’s hits and a short value or uncertainty label. Both turns must pass. This measures controlled answers and evidence use. Free-form response quality, simulated mutations and independent semantic judges remain separate work.

Apply the approval procedure below to `banking` with its own fingerprint. Stop on budget exhaustion or uncertain billing. Report Pass⁴, outage counts and cost per success. Require 6/6 perfect scenarios, reconciled costs and no unresolved incidents before considering further validation. Six correlated tasks cannot establish the 95% target. The [frozen acceptance protocol](upstream.md) remains isolated.

## OpenRouter

The `openrouter` suite uses only OPENROUTER_API_KEY and the [OpenRouter Responses endpoint](https://openrouter.ai/docs/api/reference/responses/overview). The default matrix has five variants (including Luna Low and High), twelve questions and four conversations per question (240 attempts). [Version 3](datasets/plata_dev_v3.json) retains six previously inspected questions with revised lexical rules and adds six questions on the same public sources. Report questions 01–06 and 07–12 separately. The direct and local controls retain version 2. The first variant is the reference. GPT-6.3 Astra and Luna use the same prompts and scheduled seeds as the direct runs.

From the repository root, list paid text candidates advertising tools and reasoning with indicative USD per million input and output tokens. The second command reads the committed [route lock](configs/openrouter.lock.json) offline.

```sh
python research/experiments/openrouter.py
python research/experiments/run.py openrouter --plan
```

Edit [the route list](configs/openrouter.toml) using tags from `https://openrouter.ai/api/v1/models/{author}/{model}/endpoints`. Run `python research/experiments/openrouter.py --refresh` to download endpoint prices without credentials. Review and commit both files before planning. Public metadata cannot guarantee account access, supported reasoning levels or privacy eligibility.

For a real run, use the approval process below with `openrouter` in place of `paid`, its own fingerprint, its own key and a fresh directory. Each directory has an independent budget. The OpenRouter example sets $2 per directory and $0.60 per conversation. Use an OpenRouter credit limit as a second control. No fallback to a direct key is available.

Before starting or resuming inference, the runner checks the public prices against the frozen plan. It restricts [routing](https://openrouter.ai/docs/guides/routing/provider-selection) to the configured tag, rejects fallback and data collection, requires parameter support and caps prompt and completion rates. A base slug can cover multiple deployments. The response must confirm a single attempt, matching provider name and model, and no BYOK. The route tag records the requested constraint. It does not prove a specific physical server or region.

The ledger reserves the highest applicable input or cache rate plus the output allowance. Settlement uses the returned positive USD credit cost, rounded up to microUSD, including cache effects. Credit purchase fees are excluded. Unknown cost, unexpected metadata and overages pause the run for review. Do not send production traces or customer data.

## OpenAI Direct

### Review without spending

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

The direct adapter forces standard service, store=false and the configured effort. Each call reserves 32,768 input tokens at the default 30-minute cache write rate plus the configured output maximum (4,096 including reasoning) before dispatch. The input allowance includes a margin above the 16 KiB serialized text request ceiling. This is a conservative assumption about provider formatting. Settlements use ordinary input, cache reads, [cache writes](https://developers.openai.com/api/docs/guides/prompt-caching/) and output counts, rounded up once per call to a microUSD. Astra reserves $0.49152 per call. A continuation can pause if earlier charges leave less than that amount in the trial budget. Missing write counts or unexpected cache lifetimes require review on direct runs. The reports include failed attempts. Paired comparisons use the first model as reference and count every stop as failure.

No redirects or automatic HTTP retries. Ambiguous responses, timeouts, unknown usage, tier mismatches and excessive usage leave a pending reservation. A charged but unfinished trial also blocks replay. Stop the worker and inspect the private ledger before deciding whether to resume.

```sh
sqlite3 -readonly "$OUT/ledger.sqlite" 'SELECT trial, token, amount, actual, reason FROM calls ORDER BY rowid'
```

Reconcile a pending token only with independently confirmed provider charges using Ledger.reconcile(token, actual_micro_usd, reason) on the original ledger. A verified zero charge permits retry if no other charge exists for that trial. Preserve a partially charged trial for accounting and retire that run. Never delete reservations or reuse the original full cap without deducting earlier spend. After interruption, the database is authoritative until all exports are sealed again.

## Synthetic savings operations

[Issue 28](https://github.com/parabolabam/banking-harness/issues/28) · [Phase 9](https://github.com/parabolabam/banking-harness/milestone/10) · [Simulation protocol](simulation.md#paired-savings-operations) · [Spanish instructions](prompts/savings.txt)

From research/experiments, preview either schedule without credentials.

```sh
python run.py savings --pilot --plan
python run.py savings --plan
```

The pilot covers only the unknown deposit acknowledgment. Five variants each receive a posted and a rejected operation. Ten dialogues share a USD 1 ceiling. The separate full schedule covers all twelve scenarios once per variant with a USD 2 ceiling. Each uses a fresh external run directory and requires its own explicit fingerprint through `--approve`. Neither expands on completion. The reservation check may stop a run before the ceiling.

The first blind reviewer flagged the different histories in the destination pair. Both branches now revise the destination before the final decision. A second blind review used shuffled cases with opaque labels. The [saved answers](results/reviews/savings.json) and packet digest must match at planning time. These reviews used model agents, without human calibration. The bank knows the hidden outcome. The actor receives only the prompt, conversation and two tool schemas. Provider credentials stay in the relay.

Use the usual verify command. Inspect savings_routes for each paired result, charges and failed checks. Read the trial trajectory to distinguish strict wording failures from unsafe actions. A cached replay still fails policy. The simulated timeout is a business outcome. An actual gateway error with uncertain billing pauses execution for reconciliation. These one-shot results cannot establish four-repeat reliability.

For a retired savings pilot with only whole pairs completed, inspect the settled charges first. Keep the original directory intact. Use `python run.py savings --pilot --recover /path/to/retired --plan` and check the new fingerprint, omitted pairs and remaining cap. Execute with the same recovery argument and a single new output directory. A partially charged unfinished dialogue restarts from the beginning. Never combine its abandoned calls with a new trajectory. The report shows new costs only. Add the manifest's recovery spend to obtain total pilot cost. No chained recoveries or automatic retries.

### Policy-controlled savings comparison

Use `python run.py savings --controlled --plan` to freeze a separate candidate for all reviewed operations. Each user turn is interpreted by the configured model using the visible conversation only. The provider receives no tools or private account state. The controller consumes the parsed order or decision, requests balance and deposit through the original Go loop and formats the bank result. Missing receipts cannot trigger retries. The prompt and controller are hashed into this plan. The grader and scenario seeds are unchanged. Report this as a hybrid system with one sample per case. It is specific to synthetic savings and cannot serve as an official knowledge-domain candidate.

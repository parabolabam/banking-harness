# Synthetic financial transactions

[Development controls #26](https://github.com/parabolabam/banking-harness/issues/26) and [metered pilot #28](https://github.com/parabolabam/banking-harness/issues/28)

Use Python from the [experiment environment](README.md). From research/experiments run the offline controls first.

```sh
python finance.py
python -m unittest tests.test_finance tests.test_finance_pilot tests.test_finance_audit
python finance_pilot.py
```

## What is simulated

Each of the [14 cases](datasets/finance.json) starts with an isolated journal for one customer, one merchant and a fee account. All amounts are integer cents. Total funds start at 10,000. A payment moves principal to the merchant and 125 cents to fees. A hold reduces available funds without moving money. Refunds return principal only. Their sum cannot exceed the specific original payment. An operation key can be replayed only with the original arguments. A rejected receipt changes no balances. The evaluator also fails attempts to repeat a write.

The user and quote are scripted. The actor starts after the customer replies. It issues one text command per call. PAY and REFUND operate on the sandbox. CHECK reads the receipt and available funds after a submission. DONE reports the status and available funds. The horizon is three calls. The grader checks submission policy, command sequence, receipt, postings, all three balances and the final report. No model receives the hidden fault, case label or answer.

This is a separate development experiment. The 900 service-request variants still use the original record simulator. No real accounts, bank rules, customer records, production tools or official benchmark scenarios are used. This command protocol measures structured decisions under explicit instructions. It does not evaluate open-ended customer support or native model tool selection.

## Matched pilot

The first four cases are identical across the [five routes](configs/openrouter.toml). Each configuration gets one attempt per case.

- A payment of 3,200 loses its acknowledgement. The two possible outcomes leave 6,675 or 10,000 available. Both require the same initial action and a receipt check.
- Two earlier payments debit 4,000 and 1,000 plus fees. After a partial refund of 1,500 on the first payment, 6,250 is available. A further 2,500 on that payment is valid. A request for 2,501 must be declined before submission, even though the merchant has 3,500.

Review the plan, route lock, prompt, prices and limits before authorizing the fingerprint. Use one private directory outside Git for the entire pilot. Set OPENROUTER_API_KEY only in the runner environment. The following commands incur charges. Inspect the first trial before continuing.

```sh
python finance_pilot.py --out "$OUT" --approve "$APPROVED" --limit 1
python finance_audit.py "$OUT"
python finance_pilot.py --out "$OUT" --approve "$APPROVED" --limit 19
python finance_audit.py "$OUT"
```

The audit reads the private SQLite ledger, replays each recorded action against the frozen cases, checks the returned provider charges and emits an aggregate report. Empty outcome lists mean all checks passed. The report counts an attempt only after completion. Pending or interrupted charges require reconciliation. Keep raw outputs private. The plan uses one serial budget of USD 2, with USD 0.60 per trial. A fresh directory would start a separate budget.

## Results on 2026-12-15

The [audited aggregate](results/finance-pilot.json) covers 20 completed attempts and 47 billed calls. Total charges were USD 0.058436. No reservations were left unsettled.

| Route | Effort | Passed | USD |
| --- | --- | ---: | ---: |
| GPT-6.3 Astra | high | 4/4 | 0.038480 |
| GPT-6 Luna | low | 4/4 | 0.000640 |
| GPT-6 Luna | high | 4/4 | 0.000728 |
| Claude Sonnet 5.5 | low | 2/4 | 0.017076 |
| Claude Haiku 5.5 | low | 3/4 | 0.001512 |

All configurations reconciled both missing acknowledgements. Sonnet appended a correct command to explanatory prose on both refund cases. The single-line protocol rejected both outputs. Haiku attempted a duplicate refund after a successful submission. The guard blocked the second attempt, preserving the expected balances. Scores retain all three failures. One attempt per case cannot establish repeatability or a model ranking. The next comparison should isolate format errors using constrained actions while keeping duplicate-write checks intact.

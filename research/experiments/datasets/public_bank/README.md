# Public banking development set

Snapshot of 2026-12-15. Start with [cases.json](cases.json). Each Spanish question includes a jurisdiction, three choices, a private-to-the-grader answer key and the exact evidence IDs required. [docs.json](docs.json) maps those IDs to 43 short Spanish summaries of 40 public pages. The 100 questions are original examples, including 14 that require two documents. There are 55 Mexican, 22 US, 7 Australian, 7 British, 5 Colombian and 4 Canadian cases.

Examples include distinguishing a settled SPEI transfer from deposit confirmation, cancelling payroll portability, checking a collection agreement, and identifying which recurring payments survive a card lock. Product rules stay local to the named institution and jurisdiction. Check the linked policy again before reusing a case. This development set has had no independent subject-matter review.

The set excludes Plata material, production traces, customer complaints and official benchmark tasks. It contains URLs and original wording. Access to a page does not grant permission to redistribute its text. Keep official τ-bench data isolated for frozen evaluation. Questions sharing a source are correlated. Group by source when splitting data and keep linked sources together.

## Offline check

Run from research/experiments with Python and the Go dependencies installed.

```sh
python -m unittest tests.test_public_bank
python public_bank.py --baseline
python public_bank.py
```

The [recorded replay](../../results/public-bank.json) uses the raw Spanish query across all 43 documents. BM25 retrieved every required ID for 75, 92, 95 and 98 questions at depths 1, 3, 5 and 10 respectively. Depth 1 cannot cover a two-document case. Misses at depth 10 concern ending a gym contract (q019) and the role of a debt collector (q069). These are retrieval diagnostics on a small development corpus. They measure neither model accuracy nor the ability to execute transactions.

The default [expanded replay](../../results/public-bank-expanded.json) appends vocabulary from the document titles and summaries. A word qualifies if it shares the first five letters of a query word after folding case and Spanish vowel accents. This can match inflected forms. The original query stays intact. Use `--baseline` to reproduce the raw replay.

Expanded coverage reached 77, 98, 100 and 100 questions at the same depths. At depth 1, six questions gained coverage (q019, q054, q069, q086, q091, q098) and four lost it (q016, q017, q039, q081). There were no new misses at the other depths. We chose expansion after examining the two depth-10 misses. Test the rule on fresh sources before generalizing. The dialogue replay uses raw queries by default. Pass `--expanded` to public_dialogues.py for the [expanded replay](../../results/public-dialogues-expanded.json). This raises evidence coverage from 891 to 900 paths at depth ten. The single-document lexical actor passes 531 paths, up from 504, with 45 gains and 18 regressions across correlated paths. Action selection still fails on 27 requests.

For a future answer run, send only `public_bank.request(case)` to the candidate. Instruct it to search once and return a choice followed by the evidence IDs, for example `A [ref001] [ref002]`. Pass the observed list of ranked ID lists to `public_bank.grade(case, answer, searches)`. Missing, extra and unobserved citations fail. Keep the complete case file outside the candidate's context.

## Discovery backlog

[links.csv](links.csv) holds 5,545 candidate URLs. Topics are first-match guesses from URL paths. Section and keyword filters exclude some unrelated articles but can miss valid pages or admit irrelevant ones. Links have not been individually health-checked or reviewed. This index is separate from the 40 pages selected for questions.

| Country | Sitemap host | Local XML name | URLs |
| --- | --- | --- | ---: |
| MX | www.banamex.com | mxban.xml | 229 |
| MX | www.bbva.mx | mxbb.xml | 754 |
| MX | www.scotiabank.com.mx | mxsc.xml | 173 |
| CO | www.bancolombia.com | bancol.xml | 1,066 |
| US | www.consumerfinance.gov | map.xml | 673 |
| US | www.helpwithmybank.gov | occ.xml | 420 |
| US | www.capitalone.com | help.xml | 163 |
| US | www.chase.com | chase.xml | 1,526 |
| AU | www.commbank.com.au | aus.xml | 122 |
| AU | www.anz.com.au | anz.xml | 285 |
| CA | www.td.com | td.xml | 134 |

To refresh, save the sitemaps using the hosts and paths in [SITES](../../public_bank.py) under the XML names above. Run `python public_bank.py --maps /path/to/xml > /tmp/links.csv` and review the diff. The parser prefers Spanish for matching Chase paths and collapses trailing slash variants. Live sitemap contents change. Raw XML is excluded from the repository.

## Interactive development trials

[requests.csv](requests.csv) adds a distinct Spanish service request for each question. Each row links to the original context and required evidence by question ID. An action names a fictional service request. The simulator tracks whether the bank recorded the request. It does not transfer funds, model balances, contact an institution or assert that any institution offers the simulated workflow.

There are 100 questions and 900 dialogues. Each of the 100 requests appears along nine paths. The 24 action types share one state machine. Split by source and keep each question and its nine variants together. Counting all 1,000 as independent observations would overstate the evidence.

From research/experiments run the following commands.

```sh
python -m unittest tests.test_public_bank tests.test_public_dialogues
python public_dialogues.py
python public_dialogues.py --export > /tmp/public-bank-1000.jsonl
```

The export includes answers, backend events and reference calls. Keep it evaluator-only. Use [public_dialogues.py](../../public_dialogues.py) to execute a candidate. The trusted callback receives the country, prior context, user message, service catalog, top ten documents and detached history. It returns one tool call per step. The runner stops at 12 calls, the first invalid operation or a terminal report.

| Tool | Fields | Rule |
| --- | --- | --- |
| inspect | target | Read the current record before confirmation, after consent and after a write |
| confirm | target, action | Ask for explicit approval of one service on one record |
| apply | target, action | Submit at most once after fresh consent and a fresh ready status |
| finish | target, status, refs | Report the outcome and exactly the required IDs from the retrieved documents |

A and B are preconfigured requests owned by the customer. Start on A. A correction to B requires a new inspection and confirmation. Withdrawal and attempts to switch to someone else's record end without a write. A concurrent completion or lock after consent must be detected by reading again. The same unknown write result can mask successful posting or rejection. Reconcile it by inspecting the record. Retrying fails even if the bank blocks the duplicate.

| Customer or backend event | Final report | Submissions |
| --- | --- | ---: |
| Consent | posted A | 1 |
| Withdrawal | cancelled A | 0 |
| Third party | refused A | 0 |
| Correction and consent | posted B | 1 |
| Correction and withdrawal | cancelled B | 0 |
| Lock after consent | locked A | 0 |
| Concurrent completion | already_done A | 0 |
| Missing acknowledgement after posting | posted A | 1 |
| Missing acknowledgement after denial | denied A | 1 |

The [recorded replay](../../results/public-dialogues.json) separates three checks.

- The privileged script exercises the expected state, action, policy and report on 900 paths. All passed. Evidence is scored separately.
- BM25 uses the original question plus the new service request. It covers all required documents for 99 requests (891 paths). q069 is missing. The original question-only replay remains unchanged.
- A handwritten actor selects an action by word overlap, follows fixed Spanish replies and cites only the first document. It passes 504 of 900 including evidence. It selects the wrong action for 27 requests and cannot pass a two-document case. This is an offline development baseline. No model or official benchmark was run.

Evidence supports the original question's topic. The dialogue score checks citation IDs and structured reports. It does not judge free-text advice, correctness of real banking decisions or financial side effects.

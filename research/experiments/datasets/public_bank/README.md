# Public banking development set

Snapshot of 2026-12-15. Start with [cases.json](cases.json). Each Spanish question includes a jurisdiction, three choices, a private-to-the-grader answer key and the exact evidence IDs required. [docs.json](docs.json) maps those IDs to 43 short Spanish summaries of 40 public pages. The 100 questions are original examples, including 14 that require two documents. There are 55 Mexican, 22 US, 7 Australian, 7 British, 5 Colombian and 4 Canadian cases.

Examples include distinguishing a settled SPEI transfer from deposit confirmation, cancelling payroll portability, checking a collection agreement, and identifying which recurring payments survive a card lock. Product rules stay local to the named institution and jurisdiction. Check the linked policy again before reusing a case. This development set has had no independent subject-matter review.

The set excludes Plata material, production traces, customer complaints and official benchmark tasks. It contains URLs and original wording. Access to a page does not grant permission to redistribute its text. Keep official τ-bench data isolated for frozen evaluation. Questions sharing a source are correlated. Group by source when splitting data and keep linked sources together.

## Offline check

Run from research/experiments with Python and the Go dependencies installed.

```sh
python -m unittest tests.test_public_bank
python public_bank.py
```

The [recorded replay](../../results/public-bank.json) uses the raw Spanish query across all 43 documents. BM25 retrieved every required ID for 75, 92, 95 and 98 questions at depths 1, 3, 5 and 10 respectively. Depth 1 cannot cover a two-document case. Misses at depth 10 concern ending a gym contract (q019) and the role of a debt collector (q069). These are retrieval diagnostics on a small development corpus. They measure neither model accuracy nor the ability to execute transactions.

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

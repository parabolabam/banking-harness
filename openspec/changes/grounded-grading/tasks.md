## 1. Implementation and tests

- [x] 1.1 Capture retrieved IDs and cover the corresponding scenario.
- [x] 1.2 Reject unsupported citations and cover the corresponding scenario.
- [x] 1.3 Preserve the baseline and cover the corresponding scenario.

## 2. Public banking collection

- [x] 2.1 Write failing checks for provenance, evidence, duplicate sources and candidate isolation.
- [x] 2.2 Collect public references, write scenarios, publish an offline diagnostic and document limits.
- [x] 2.3 Run retrieval and validation checks and record omissions.

## Checks on 2026-12-15

Python discovery passed 151 tests. The public tests and offline replay passed again after standalone wording edits. Sitemap regeneration matched the index. Go tests, vet, native gRPC health and unreachable endpoint checks passed. Strict OpenSpec validation passed. Docker was unavailable for make verify. The retrieval report retains q019 and q069 as misses at depth ten. No paid inference, independent domain review or official acceptance run took place.

## 3. Interactive public banking

- [ ] 3.1 Test isolation, consent, reconciliation, evidence and state failures first.
- [ ] 3.2 Add 100 requests and nine distinct paths with a reproducible offline replay.
- [ ] 3.3 Record checks, limitations and retrieval failures.

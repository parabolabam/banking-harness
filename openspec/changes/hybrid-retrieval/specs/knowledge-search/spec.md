## ADDED Requirements

### Requirement: Agentic search

Search MUST be opt-in, read-only and invoked through the existing tool loop.

#### Scenario: No knowledge source

- **WHEN** no knowledge file or retrieval settings are supplied
- **THEN** agent and health startup preserve their previous behavior

#### Scenario: Source-backed response

- **WHEN** the agent calls search_knowledge with a nonempty query
- **THEN** the result contains a bounded ordered list of matching passages with stable document identifiers and source URLs

### Requirement: Deterministic ranking

The index MUST support BM25, dense cosine and reciprocal rank fusion with stable tie breaking.

#### Scenario: Hybrid candidates

- **WHEN** both rankings contain a passage
- **THEN** its fused score sums the reciprocal contributions from both rankings before truncation

#### Scenario: Lexical search

- **WHEN** BM25 is selected without embedding credentials
- **THEN** the search works offline and unmatched terms alone yield no hits

#### Scenario: Missing embeddings

- **WHEN** the configured dense or hybrid index cannot obtain valid vectors
- **THEN** initialization or search fails explicitly without falling back to lexical results

### Requirement: Independent evaluation

The research workflow MUST compare all methods on identical independent queries without giving labels to the agent.

#### Scenario: Reproducible scoring

- **WHEN** the public document snapshot and labeled development queries are evaluated
- **THEN** report per-query ranks, top-one success, recall at three and truncated mean reciprocal rank at five

## Context

Use short, independently citable passages from public primary sources. Keep bank-specific data out of the Go package. This phase measures retrieval and cannot establish answer correctness or task reliability.

## Decisions

- Build a small immutable index at startup. Index the title and text together. Let the agent issue a query and optionally limit output. No automatic retrieval on unrelated turns.
- Hybrid is the default when a knowledge file is enabled. Fuse one-based BM25 and cosine ranks with a constant of 60. Use a fixed candidate window of 10 for the comparison, break ties by document ID and report component ranks. Keep both single-method baselines.
- Require explicit embedding configuration. Lexical-only deployments never contact an embedding endpoint. Reject invalid vectors or unavailable embeddings instead of silently changing modes.
- For evaluation, serve local vectors and a scripted Responses endpoint on loopback. Drive a fresh conversation for each query over the versioned gRPC contract. Keep judgments outside the running service. Report Hit@1, Recall@3 and MRR@5 with per-query evidence.

## Trade-offs

Index construction embeds the full corpus at startup and cosine search scans every vector. This is a reference for small snapshots. For larger deployments the adopter can register its own search tool. An external embedding service sees indexed text and search queries. Credentials and authorization for it are separate from the model endpoint.

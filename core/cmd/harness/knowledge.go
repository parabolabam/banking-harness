package main

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/url"
	"os"
	"strings"
	"time"

	"github.com/parabolabam/banking-harness/core/agent"
	"github.com/parabolabam/banking-harness/core/retrieval"
)

// Build only from an explicitly supplied, small, source-linked snapshot.
func knowledgeTools(get func(string) string) ([]agent.Tool, error) {
	path := get("HARNESS_KNOWLEDGE_FILE")
	mode := retrieval.Mode(get("HARNESS_RETRIEVAL_MODE"))
	if path == "" {
		if mode != "" {
			return nil, errors.New("retrieval mode requires HARNESS_KNOWLEDGE_FILE")
		}
		return nil, nil
	}
	if mode == "" {
		mode = retrieval.Hybrid
	}
	var encode retrieval.Encoder
	switch mode {
	case retrieval.BM25:
	case retrieval.Dense, retrieval.Hybrid:
		var err error
		encode, err = retrieval.HTTPEncoder(get("HARNESS_EMBEDDING_ENDPOINT"), get("HARNESS_EMBEDDING_MODEL"), get("HARNESS_EMBEDDING_KEY"))
		if err != nil {
			return nil, err
		}
	default:
		return nil, errors.New("invalid retrieval mode")
	}
	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	const maximum = 4 << 20
	data, err := io.ReadAll(io.LimitReader(file, maximum+1))
	var docs []retrieval.Document
	if err != nil || len(data) > maximum || json.Unmarshal(data, &docs) != nil {
		return nil, errors.New("expected a JSON passage array up to 4 MiB")
	}
	for _, d := range docs {
		source, err := url.Parse(d.URL)
		if err != nil || source.Scheme != "https" || source.Hostname() == "" || source.User != nil || strings.TrimSpace(d.Text) == "" || strings.TrimSpace(d.Title) == "" {
			return nil, errors.New("each passage requires a title, text and HTTPS source")
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	idx, err := retrieval.New(ctx, docs, encode)
	if err != nil {
		return nil, err
	}
	tool, err := idx.Tool(mode, 10)
	if err != nil {
		return nil, err
	}
	return []agent.Tool{tool}, nil
}

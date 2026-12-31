package retrieval

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"strings"

	"github.com/parabolabam/banking-harness/core/agent"
)

// Tool exposes one read-only search. The application selects the retrieval
// strategy and candidate window. The model chooses the query and result count.
func (idx *Index) Tool(mode Mode, window int) (agent.Tool, error) {
	if idx == nil || window < 1 {
		return agent.Tool{}, errors.New("search requires an index and positive window")
	}
	switch mode {
	case BM25:
	case Dense, Hybrid:
		if idx.encode == nil {
			return agent.Tool{}, errors.New("search mode requires embeddings")
		}
	default:
		return agent.Tool{}, errors.New("unsupported search mode")
	}
	maximum := min(10, window)
	fallback := min(5, window)
	parse := func(raw json.RawMessage) (string, int, error) {
		args := struct {
			Query string
			Limit int
		}{Limit: fallback}
		if err := json.Unmarshal(raw, &args); err != nil || strings.TrimSpace(args.Query) == "" || args.Limit < 1 || args.Limit > maximum {
			return "", 0, errors.New("invalid search query or limit")
		}
		return args.Query, args.Limit, nil
	}
	return agent.Tool{
		Name: "search_knowledge", Effects: agent.ReadOnly,
		Description: "Search knowledge documents by topic. Results include source URLs.",
		Parameters: json.RawMessage(fmt.Sprintf(`{
      "type":"object","required":["query","limit"],"additionalProperties":false,
      "properties":{
         "query":{"type":"string","minLength":1},
         "limit":{"type":["integer","null"],"minimum":1,"maximum":%d,"description":"Number of results. Null selects %d."}
      }
   }`, maximum, fallback)),
		Validate: func(raw json.RawMessage) error {
			_, _, err := parse(raw)
			return err
		},
		Handler: func(ctx context.Context, _ agent.Execution, raw json.RawMessage) (string, error) {
			query, limit, err := parse(raw)
			if err != nil {
				return "", err
			}
			hits, err := idx.Search(ctx, query, mode, limit, window)
			if err != nil {
				return "", err
			}
			if len(hits) == 0 {
				return "[]", nil
			}
			data, err := json.Marshal(hits)
			return string(data), err
		},
	}, nil
}

// Counterfactual search with the unmodified question. No model calls.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"github.com/parabolabam/banking-harness/core/retrieval"
	"os"
	"slices"
)

func load(path string, value any) {
	b, err := os.ReadFile(path)
	if err != nil {
		panic(err)
	}
	if err = json.Unmarshal(b, value); err != nil {
		panic(err)
	}
}
func main() {
	if len(os.Args) != 2 {
		panic("supply pilot corpus path")
	}
	var docs []retrieval.Document
	load(os.Args[1], &docs)
	var cases []struct {
		ID, Query string
		Relevant  []string
	}
	load("../research/experiments/plata_dev.json", &cases)
	ctx := context.Background()
	idx, err := retrieval.New(ctx, docs, nil)
	if err != nil {
		panic(err)
	}
	for _, c := range cases {
		hits, err := idx.Search(ctx, c.Query, retrieval.BM25, 2, 10)
		if err != nil {
			panic(err)
		}
		var ids []string
		for _, h := range hits {
			ids = append(ids, h.ID)
		}
		ok := len(c.Relevant) > 0
		for _, id := range c.Relevant {
			ok = ok && slices.Contains(ids, id)
		}
		fmt.Println(c.ID, ok, ids)
	}
}

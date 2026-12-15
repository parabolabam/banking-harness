// Counterfactual search with the unmodified question. No model calls.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"slices"
	"strconv"

	"github.com/parabolabam/banking-harness/core/retrieval"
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
	if len(os.Args) < 2 || len(os.Args) > 4 {
		panic("supply pilot corpus path and optional required search limit")
	}
	limit := 2 // Historical diagnostic without a coverage requirement.
	if len(os.Args) >= 3 {
		n, err := strconv.Atoi(os.Args[2])
		if err != nil || n < 1 || n > 10 {
			panic("expected search limit 1..10")
		}
		limit = n
	}
	var docs []retrieval.Document
	load(os.Args[1], &docs)
	var cases []struct {
		ID, Query string
		Relevant  []string
	}
	dataset := "../research/experiments/datasets/plata_dev.json"
	if len(os.Args) == 4 {
		dataset = os.Args[3]
	}
	load(dataset, &cases)
	ctx := context.Background()
	idx, err := retrieval.New(ctx, docs, nil)
	if err != nil {
		panic(err)
	}
	covered := 0
	for _, c := range cases {
		hits, err := idx.Search(ctx, c.Query, retrieval.BM25, limit, 10)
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
		if ok {
			covered++
		}
		fmt.Println(c.ID, ok, ids)
	}
	if len(os.Args) >= 3 && (covered != len(cases) || len(cases) == 0) {
		fmt.Fprintln(os.Stderr, "incomplete Plata development coverage")
		os.Exit(1)
	}
}

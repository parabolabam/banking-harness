package retrieval

import (
	"context"
	"errors"
	"math"
	"slices"
	"testing"
)

func TestBM25Spanish(t *testing.T) {
	docs := []Document{
		{ID: "z", Title: "COMISIÓN", Text: "anual"},
		{ID: "b", Title: "comisio\u0301n", Text: "anual"},
		{ID: "a", Title: "Comisión", Text: "comisión"},
		{ID: "c", Title: "año", Text: "fiscal"},
	}
	ctx := context.Background()
	idx, err := New(ctx, docs, nil)
	if err != nil {
		t.Fatal(err)
	}
	docs[0].Title = "changed"
	hits, err := idx.Search(ctx, "¿Comision?", BM25, 4, 4)
	if err != nil || len(hits) != 3 || hits[0].ID != "a" || hits[1].ID != "b" || hits[2].Title != "COMISIÓN" || hits[2].LexicalRank != 3 || hits[2].DenseRank != 0 {
		t.Fatalf("%+v %v", hits, err)
	}
	// All fields have length two. Two occurrences, k1 = 1.2 and df = 3.
	want := math.Log1p(1.5/3.5) * 2 * 2.2 / 3.2
	if math.Abs(hits[0].Score-want) > 1e-12 {
		t.Errorf("BM25 score: %g, expected %g", hits[0].Score, want)
	}
	hits, err = idx.Search(ctx, "ano", BM25, 1, 4)
	if err != nil || len(hits) != 0 {
		t.Errorf("unexpected lexical hit: %v %v", hits, err)
	}
}

func TestFusionWindow(t *testing.T) {
	docs := []Document{{ID: "a", Title: "uno", Text: "uno"}, {ID: "b", Title: "dos", Text: "uno"}, {ID: "c", Title: "tres", Text: "otro"}}
	encode := func(_ context.Context, in []string) ([][]float64, error) {
		switch {
		case slices.Equal(in, []string{"uno\nuno", "dos\nuno", "tres\notro"}):
			return [][]float64{{-1, 0}, {300, 400}, {1, 0}}, nil
		case slices.Equal(in, []string{"UNO!"}):
			return [][]float64{{2, 0}}, nil
		default:
			return nil, errors.New("unexpected encoder input")
		}
	}
	ctx := context.Background()
	idx, err := New(ctx, docs, encode)
	if err != nil {
		t.Fatal(err)
	}
	dense, err := idx.Search(ctx, "UNO!", Dense, 3, 3)
	if err != nil || len(dense) != 3 || dense[0].ID != "c" || math.Abs(dense[1].Score-.6) > 1e-12 || dense[2].Score != -1 {
		t.Fatalf("cosine: %+v %v", dense, err)
	}
	for i := 0; i < 8; i++ {
		t.Run("parallel", func(t *testing.T) {
			t.Parallel()
			window := 1 + i%2
			got, err := idx.Search(ctx, "UNO!", Hybrid, 1, window)
			if err != nil || len(got) != 1 {
				t.Fatalf("%v %v", got, err)
			}
			h := got[0]
			if window == 1 && (h.ID != "a" || h.LexicalRank != 1 || h.DenseRank != 0 || h.Score != 1.0/61) {
				t.Errorf("truncated: %+v", h)
			}
			if window == 2 && (h.ID != "b" || h.LexicalRank != 2 || h.DenseRank != 2 || h.Score != 2.0/62) {
				t.Errorf("fusion: %+v", h)
			}
		})
	}
}

func TestIndexErrors(t *testing.T) {
	ctx := context.Background()
	doc := Document{ID: "x", Text: "word"}
	for _, docs := range [][]Document{nil, {{Text: "text"}}, {doc, doc}, {{ID: "blank"}}} {
		if _, err := New(ctx, docs, nil); err == nil {
			t.Errorf("accepted %v", docs)
		}
	}
	docs := []Document{doc}
	for _, bad := range [][][]float64{nil, {{}}, {{0}}, {{math.NaN()}}, {{math.Inf(1)}}} {
		if _, err := New(ctx, docs, func(context.Context, []string) ([][]float64, error) { return bad, nil }); err == nil {
			t.Errorf("accepted vectors %v", bad)
		}
	}
	wrongSize := func(_ context.Context, in []string) ([][]float64, error) {
		if in[0] == "query" {
			return [][]float64{{1, 2}}, nil
		}
		return [][]float64{{1}}, nil
	}
	for _, encoder := range []Encoder{nil, wrongSize} {
		idx, err := New(ctx, docs, encoder)
		if err != nil {
			t.Fatal(err)
		}
		for _, mode := range []Mode{Dense, Hybrid, "unknown"} {
			if _, err := idx.Search(ctx, "query", mode, 1, 1); err == nil {
				t.Errorf("accepted mode %q", mode)
			}
		}
		if _, err := idx.Search(ctx, " ", BM25, 1, 1); err == nil {
			t.Error("accepted blank query")
		}
		if _, err := idx.Search(ctx, "word", Hybrid, 2, 1); err == nil {
			t.Error("accepted short window")
		}
		if _, err := idx.Search(ctx, "word", BM25, 0, 1); err == nil {
			t.Error("accepted zero limit")
		}
		cancelled, cancel := context.WithCancel(ctx)
		cancel()
		if _, err := idx.Search(cancelled, "word", BM25, 1, 1); !errors.Is(err, context.Canceled) {
			t.Errorf("cancellation: %v", err)
		}
	}
}

// Package retrieval ranks a small, immutable collection of documents in memory.
package retrieval

import (
	"cmp"
	"context"
	"errors"
	"math"
	"slices"
	"strings"
	"unicode"

	"golang.org/x/text/unicode/norm"
)

type Document struct {
	ID    string `json:"id"`
	Title string `json:"title"`
	Text  string `json:"text"`
	URL   string `json:"url"`
}

type Hit struct {
	Document
	Score float64 `json:"score"`
	// Ranks are one-based. Zero means absent from that candidate list.
	LexicalRank int `json:"lexical_rank"`
	DenseRank   int `json:"dense_rank"`
}

type Mode string

const (
	BM25   Mode = "bm25"
	Dense  Mode = "dense"
	Hybrid Mode = "hybrid"
)

// Encoder returns one vector per input, in order. Implementations must
// support concurrent calls when the index is shared between goroutines.
type Encoder func(context.Context, []string) ([][]float64, error)

type entry struct {
	doc    Document
	terms  map[string]int
	length int
}

type Index struct {
	entries   []entry
	frequency map[string]int // document frequency
	average   float64
	encode    Encoder
	vectors   [][]float64
}

// Normalize composed and decomposed Spanish vowels while keeping ñ distinct.
var vowels = strings.NewReplacer("á", "a", "é", "e", "í", "i", "ó", "o", "ú", "u", "ü", "u")

func tokens(text string) []string {
	folded := vowels.Replace(strings.ToLower(norm.NFC.String(text)))
	return strings.FieldsFunc(folded, func(r rune) bool { return !unicode.IsLetter(r) && !unicode.IsNumber(r) })
}

// New snapshots docs and builds lexical statistics. A nil encoder enables BM25 only.
func New(ctx context.Context, docs []Document, encode Encoder) (*Index, error) {
	if len(docs) == 0 {
		return nil, errors.New("empty collection")
	}
	idx := &Index{frequency: make(map[string]int), encode: encode}
	seen := make(map[string]bool)
	var inputs []string
	for _, doc := range docs {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		text := doc.Title + "\n" + doc.Text
		if strings.TrimSpace(doc.ID) == "" || seen[doc.ID] || strings.TrimSpace(text) == "" {
			return nil, errors.New("each document needs a unique ID and non-empty content")
		}
		seen[doc.ID] = true
		words := tokens(text)
		e := entry{doc: doc, terms: make(map[string]int), length: len(words)}
		for _, word := range words {
			if e.terms[word] == 0 {
				idx.frequency[word]++
			}
			e.terms[word]++
		}
		idx.entries = append(idx.entries, e)
		idx.average += float64(e.length)
		if encode != nil {
			inputs = append(inputs, text)
		}
	}
	idx.average /= float64(len(docs))
	if encode != nil {
		var err error
		idx.vectors, err = normalized(ctx, encode, inputs, 0)
		if err != nil {
			return nil, err
		}
	}
	return idx, nil
}

func normalized(ctx context.Context, encode Encoder, inputs []string, dim int) ([][]float64, error) {
	vectors, err := encode(ctx, inputs)
	if err != nil {
		return nil, err
	}
	if len(vectors) != len(inputs) {
		return nil, errors.New("unexpected vector count")
	}
	if dim == 0 {
		dim = len(vectors[0])
	}
	out := make([][]float64, len(vectors))
	for i, v := range vectors {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		if len(v) != dim {
			return nil, errors.New("inconsistent vector dimensions")
		}
		// Scale before squaring to avoid overflow or underflow.
		var scale, sum float64
		for _, x := range v {
			scale = math.Max(scale, math.Abs(x))
		}
		if scale == 0 || math.IsInf(scale, 0) || math.IsNaN(scale) {
			return nil, errors.New("expected finite nonzero vector")
		}
		unit := make([]float64, dim)
		for j, x := range v {
			unit[j] = x / scale
			sum += unit[j] * unit[j]
		}
		length := math.Sqrt(sum)
		for j := range unit {
			unit[j] /= length
		}
		out[i] = unit
	}
	return out, nil
}

func (idx *Index) bm25(e entry, query []string) float64 {
	const k1, b = 1.2, 0.75
	n := float64(len(idx.entries))
	var score float64
	for _, word := range query {
		tf := float64(e.terms[word])
		if tf == 0 {
			continue
		}
		df := float64(idx.frequency[word])
		idf := math.Log1p((n - df + 0.5) / (df + 0.5))
		score += idf * tf * (k1 + 1) / (tf + k1*(1-b+b*float64(e.length)/idx.average))
	}
	return score
}

func rank(hits []Hit, limit int) []Hit {
	slices.SortFunc(hits, func(a, b Hit) int {
		if c := cmp.Compare(b.Score, a.Score); c != 0 {
			return c
		}
		return cmp.Compare(a.ID, b.ID)
	})
	return hits[:min(limit, len(hits))]
}

// Search truncates each ranking to window before reciprocal rank fusion.
// limit caps the final result. Only hybrid scores use reciprocal ranks.
func (idx *Index) Search(ctx context.Context, query string, mode Mode, limit, window int) ([]Hit, error) {
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	if strings.TrimSpace(query) == "" || limit < 1 || window < limit {
		return nil, errors.New("expected non-empty query and window >= limit >= 1")
	}
	if mode != BM25 && mode != Dense && mode != Hybrid {
		return nil, errors.New("unknown retrieval mode")
	}
	var q []float64
	if mode != BM25 {
		if idx.encode == nil {
			return nil, errors.New("dense retrieval requires an encoder")
		}
		vectors, err := normalized(ctx, idx.encode, []string{query}, len(idx.vectors[0]))
		if err != nil {
			return nil, err
		}
		q = vectors[0]
	}
	words := tokens(query)
	slices.Sort(words)
	words = slices.Compact(words)
	lexical, dense := []Hit{}, []Hit{}
	for i, e := range idx.entries {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		if mode != Dense {
			if score := idx.bm25(e, words); score > 0 {
				lexical = append(lexical, Hit{Document: e.doc, Score: score})
			}
		}
		if mode != BM25 {
			var score float64
			for j, x := range q {
				score += x * idx.vectors[i][j]
			}
			dense = append(dense, Hit{Document: e.doc, Score: score})
		}
	}
	lexical, dense = rank(lexical, window), rank(dense, window)
	for i := range lexical {
		lexical[i].LexicalRank = i + 1
	}
	for i := range dense {
		dense[i].DenseRank = i + 1
	}
	if mode == BM25 {
		return lexical[:min(limit, len(lexical))], nil
	}
	if mode == Dense {
		return dense[:min(limit, len(dense))], nil
	}
	return fuse(lexical, dense, limit), nil
}

func fuse(lexical, dense []Hit, limit int) []Hit {
	const k = 60
	byID := make(map[string]Hit)
	for _, h := range lexical {
		h.Score = 1 / float64(k+h.LexicalRank)
		byID[h.ID] = h
	}
	for _, h := range dense {
		prev := byID[h.ID]
		h.LexicalRank = prev.LexicalRank
		h.Score = prev.Score + 1/float64(k+h.DenseRank)
		byID[h.ID] = h
	}
	hits := make([]Hit, 0, len(byID))
	for _, h := range byID {
		hits = append(hits, h)
	}
	return rank(hits, limit)
}

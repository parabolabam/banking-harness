package retrieval

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"
)

var errEmbeddingRequest = errors.New("embedding request failed")
var errEmbeddingData = errors.New("invalid embedding response")

// HTTPEncoder sends text to a configured full embeddings URL. Only keyless
// loopback endpoints may use plaintext HTTP.
func HTTPEncoder(endpoint, model, key string) (Encoder, error) {
	u, err := url.Parse(endpoint)
	if err != nil || u.Hostname() == "" || u.User != nil || u.RawQuery != "" || u.Fragment != "" ||
		strings.TrimSpace(model) == "" || strings.ContainsAny(key, "\r\n") {
		return nil, errors.New("invalid embedding configuration")
	}
	local := u.Hostname() == "localhost" || net.ParseIP(u.Hostname()).IsLoopback()
	if u.Scheme != "https" && !(u.Scheme == "http" && local && key == "") {
		return nil, errors.New("embedding endpoint requires HTTPS or keyless loopback HTTP")
	}
	client := http.Client{
		Timeout:       30 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	return func(ctx context.Context, input []string) ([][]float64, error) {
		const maxBytes = 8 << 20
		if len(input) == 0 {
			return nil, errEmbeddingRequest
		}
		payload, err := json.Marshal(map[string]any{"input": input, "model": model, "encoding_format": "float"})
		if err != nil || len(payload) > maxBytes {
			return nil, errEmbeddingRequest
		}
		req, err := http.NewRequestWithContext(ctx, http.MethodPost, endpoint, bytes.NewReader(payload))
		if err != nil {
			return nil, errEmbeddingRequest
		}
		req.Header.Set("Content-Type", "application/json")
		if key != "" {
			req.Header.Set("Authorization", "Bearer "+key)
		}
		res, err := client.Do(req)
		if err != nil {
			if ctx.Err() != nil {
				return nil, ctx.Err()
			}
			return nil, errEmbeddingRequest
		}
		defer res.Body.Close()
		if res.StatusCode != http.StatusOK {
			return nil, errEmbeddingRequest
		}
		data, err := io.ReadAll(io.LimitReader(res.Body, maxBytes+1))
		if err != nil || len(data) > maxBytes {
			return nil, errEmbeddingRequest
		}
		return orderedEmbeddings(data, len(input))
	}, nil
}

func orderedEmbeddings(data []byte, count int) ([][]float64, error) {
	var response struct {
		Data []struct {
			Index     *int
			Embedding []*float64 // Distinguish null components from numeric zero.
		}
	}
	if count < 1 || json.Unmarshal(data, &response) != nil || len(response.Data) != count {
		return nil, errEmbeddingData
	}
	out := make([][]float64, count)
	dimension := len(response.Data[0].Embedding)
	for _, row := range response.Data {
		if row.Index == nil || *row.Index < 0 || *row.Index >= count || out[*row.Index] != nil ||
			dimension == 0 || len(row.Embedding) != dimension {
			return nil, errEmbeddingData
		}
		vector := make([]float64, dimension)
		for j, v := range row.Embedding {
			if v == nil {
				return nil, errEmbeddingData
			}
			vector[j] = *v
		}
		out[*row.Index] = vector
	}
	return out, nil
}

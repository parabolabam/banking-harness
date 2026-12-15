package retrieval

import (
	"context"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/parabolabam/banking-harness/core/agent"
	v1 "github.com/parabolabam/banking-harness/core/api/v1"
	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
)

func TestSearchStep(t *testing.T) {
	doc := Document{ID: "a", Title: "Orchard", Text: "Harvest begins in August.", URL: "https://example.invalid/orchard"}
	idx, err := New(t.Context(), []Document{doc}, nil)
	if err != nil {
		t.Fatal(err)
	}
	tool, err := idx.Tool(BM25, 1)
	if err != nil {
		t.Fatal(err)
	}

	// The scripted model asks for a search and can answer only from its result.
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Tools []struct{ Name string }
			Input []struct {
				Type, Output string
				CallID       string `json:"call_id"`
			}
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			t.Error(err)
			return
		}
		if len(req.Tools) != 1 || req.Tools[0].Name != "search_knowledge" {
			t.Error("missing knowledge tool")
			return
		}
		switch len(req.Input) {
		case 1:
			fmt.Fprint(w, `{"output":[{"type":"function_call","name":"search_knowledge","call_id":"q1","arguments":"{\"query\":\"harvest\"}"}]}`)
		case 3:
			item := req.Input[2]
			var hits []Hit
			if item.Type != "function_call_output" || item.CallID != "q1" || json.Unmarshal([]byte(item.Output), &hits) != nil || len(hits) != 1 || hits[0].ID != doc.ID || hits[0].URL != doc.URL {
				t.Errorf("unexpected search output: %+v", item)
				return
			}
			msg, _ := json.Marshal(map[string]string{"message": hits[0].Text})
			fmt.Fprintf(w, `{"output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":%q}]}]}`, msg)
		default:
			t.Errorf("unexpected transcript: %+v", req.Input)
		}
	}))
	defer upstream.Close()
	impl, err := agent.New(agent.Config{Provider: agent.Provider{Endpoint: upstream.URL + "/v1/responses", Model: "script", Tools: []agent.Tool{tool}}})
	if err != nil {
		t.Fatal(err)
	}
	lis, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	srv := grpc.NewServer()
	v1.RegisterAgentServer(srv, impl)
	go srv.Serve(lis)
	defer srv.Stop()
	conn, err := grpc.NewClient(lis.Addr().String(), grpc.WithNoProxy(), grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	ctx, cancel := context.WithTimeout(t.Context(), 3*time.Second)
	defer cancel()
	resp, err := v1.NewAgentClient(conn).Step(ctx, &v1.StepRequest{Input: &v1.StepRequest_Message{Message: "When is harvest?"}})
	if err != nil || resp.GetAnswer() != doc.Text {
		t.Fatalf("step: %v, %v", resp, err)
	}
}

func TestSearchLimits(t *testing.T) {
	var docs []Document
	for i := range 12 {
		docs = append(docs, Document{ID: fmt.Sprint(i), Title: "Orchard", Text: "Fruit", URL: fmt.Sprintf("https://example.invalid/%d", i)})
	}
	idx, err := New(t.Context(), docs, nil)
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		window int
		args   string
		want   int
	}{
		{2, `{"query":"fruit"}`, 2},
		{12, `{"query":"fruit"}`, 5},
		{12, `{"query":"fruit","limit":10}`, 10},
		{12, `{"query":"fruit","limit":11}`, 0},
		{2, `{"query":"fruit","limit":3}`, 0},
		{2, `{"query":"fruit","limit":0}`, 0},
		{2, `{"query":" "}`, 0},
		{2, `{}`, 0},
	} {
		tool, err := idx.Tool(BM25, tc.window)
		if err != nil {
			t.Fatal(err)
		}
		raw := json.RawMessage(tc.args)
		if tc.want == 0 {
			if tool.Validate(raw) == nil {
				t.Errorf("accepted %s in window %d", raw, tc.window)
			}
			continue
		}
		out, err := tool.Handler(t.Context(), agent.Execution{}, raw)
		var hits []Hit
		if err != nil || json.Unmarshal([]byte(out), &hits) != nil || len(hits) != tc.want {
			t.Errorf("search %s: %v, wanted %d hits, got %s", raw, err, tc.want, out)
		}
	}
}

func TestSearchSetupAndMiss(t *testing.T) {
	idx, err := New(t.Context(), []Document{{ID: "a", Title: "Orchard"}}, nil)
	if err != nil {
		t.Fatal(err)
	}
	for _, mode := range []Mode{Hybrid, Dense, "unknown"} {
		if _, err := idx.Tool(mode, 1); err == nil {
			t.Errorf("unavailable mode %s registered", mode)
		}
	}
	if _, err := idx.Tool(BM25, 0); err == nil {
		t.Fatal("accepted empty window")
	}
	tool, err := idx.Tool(BM25, 1)
	if err != nil {
		t.Fatal(err)
	}
	out, err := tool.Handler(t.Context(), agent.Execution{}, json.RawMessage(`{"query":"airplane"}`))
	if err != nil || out != "[]" {
		t.Fatalf("expected empty array, got %s, %v", out, err)
	}
}

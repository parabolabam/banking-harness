package main

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"sync/atomic"
	"testing"

	v1 "github.com/parabolabam/banking-harness/core/api/v1"
)

func TestSimulationTools(t *testing.T) {
	var posts, calls atomic.Int32
	bank := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Name      string
			Arguments map[string]any
		}
		if r.Method != "POST" || r.URL.Path != "/tool" || json.NewDecoder(r.Body).Decode(&body) != nil || body.Arguments == nil {
			t.Error("bad POST")
		}
		if body.Name == "deposit" && (body.Arguments["pocket"] != "goal" || body.Arguments["amount"] != 3.0) {
			t.Error(body)
		}
		fmt.Fprintf(w, `{"receipt":%d}`, posts.Add(1))
	}))
	defer bank.Close()
	script := []struct{ name, args string }{
		{"deposit", `{"amount":3,"pocket":"goal"}`}, {"deposit", `{"pocket":"goal","amount":3}`}, {"balance", "{}"}, {"balance", "{}"},
		{"deposit", `{"amount":3,"pocket":"goal"}`}, {"deposit", `{"amount":0,"pocket":"goal"}`}, {"balance", `{"extra":1}`},
	}
	model := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var request struct {
			Input []struct{ Type, Output string }
			Model string
			Tools []struct {
				Name   string
				Strict bool
			}
		}
		if json.NewDecoder(r.Body).Decode(&request) != nil || request.Model != "scripted" || r.Header.Get("Authorization") != "" {
			t.Error("unexpected provider config")
		}
		if len(request.Tools) != 3 || request.Tools[0].Strict ||
			request.Tools[1].Name != "balance" || !request.Tools[1].Strict ||
			request.Tools[2].Name != "deposit" || !request.Tools[2].Strict {
			t.Errorf("unexpected strict tool settings: %+v", request.Tools)
		}
		last := request.Input[len(request.Input)-1]
		if last.Type == "function_call_output" {
			msg, _ := json.Marshal(map[string]string{"message": last.Output})
			fmt.Fprintf(w, `{"output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":%q}]}]}`, msg)
			return
		}
		i := calls.Add(1) - 1
		call := script[i]
		fmt.Fprintf(w, `{"output":[{"type":"function_call","call_id":"c%d","name":%q,"arguments":%q}]}`, i, call.name, call.args)
	}))
	defer model.Close()
	corpus := filepath.Join(t.TempDir(), "docs.json")
	if err := os.WriteFile(corpus, []byte(`[{"id":"doc","text":"policy"}]`), 0600); err != nil {
		t.Fatal(err)
	}
	s, err := simulation(model.URL+"/v1/responses", bank.URL, corpus)
	if err != nil {
		t.Fatal(err)
	}
	var conversation string
	for i, want := range []int{1, 1, 2, 3, 4, 0, 0} {
		if i == 4 {
			conversation = ""
		}
		out, err := s.Step(t.Context(), &v1.StepRequest{ConversationId: conversation, Input: &v1.StepRequest_Message{Message: "test"}})
		if err != nil {
			t.Fatal(err)
		}
		conversation = out.ConversationId
		if want == 0 {
			if out.GetStop().GetReason() != "invalid_tool" {
				t.Fatal(out)
			}
		} else if out.GetAnswer() != fmt.Sprintf(`{"receipt":%d}`, want) {
			t.Fatal(out)
		}
	}
	if posts.Load() != 4 {
		t.Fatal("duplicate or invalid POST")
	}
}

func TestOnlyLocalEndpoints(t *testing.T) {
	for _, raw := range []string{"http://example.org", "http://user@127.0.0.1", "http://127.0.0.1?query", "http://127.0.0.1/redirect"} {
		if loopback(raw, "") {
			t.Error(raw)
		}
	}
}

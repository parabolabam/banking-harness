package agent

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
)

func TestProviderWire(t *testing.T) {
	const reasoning = `{"type":"reasoning","encrypted_content":"opaque","summary":[]}`
	const call = `{"type":"function_call","call_id":"call1","name":"echo","arguments":"{}"}`
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "POST" || r.URL.Path != "/v1/responses" || r.Header.Get("Authorization") != "Bearer fixture" || r.Header.Get("Content-Type") != "application/json" {
			t.Error("unexpected request headers or method")
		}
		var body map[string]json.RawMessage
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
			t.Error(err)
			return
		}
		for key, want := range map[string]string{
			"store": "false", "parallel_tool_calls": "false",
			"model": `"test"`, "instructions": `"fixture"`,
			"include": `["reasoning.encrypted_content"]`, "input": "[" + reasoning + "]",
			"previous_response_id": "", "conversation": "",
		} {
			if string(body[key]) != want {
				t.Errorf("unexpected %s: %s", key, body[key])
			}
		}
		var tools []struct {
			Type, Name string
			Parameters json.RawMessage
		}
		if json.Unmarshal(body["tools"], &tools) != nil || len(tools) != 1 || tools[0].Name != "echo" || tools[0].Type != "function" || string(tools[0].Parameters) != `{"type":"object"}` {
			t.Error("unexpected tool schema")
		}
		fmt.Fprintf(w, `{"status":"completed","output":[%s,%s],"usage":{"input_tokens":12,"output_tokens":4}}`, reasoning, call)
	}))
	defer s.Close()
	p := Provider{
		Endpoint: s.URL + "/v1/responses", Model: "test",
		Instructions: "fixture", APIKey: "fixture",
		Tools: []Tool{{Name: "echo", Parameters: json.RawMessage(`{"type":"object"}`)}},
	}
	got, err := p.Generate(context.Background(), []json.RawMessage{json.RawMessage(reasoning)})
	if err != nil || got.CallID != "call1" || got.Name != "echo" || got.Arguments != "{}" ||
		got.Usage == nil || *got.Usage != (Tokens{12, 4}) ||
		len(got.Items) != 2 || string(got.Items[0]) != reasoning || string(got.Items[1]) != call {
		t.Fatalf("unexpected reply %+v %v", got, err)
	}
}

func TestProviderBadResponses(t *testing.T) {
	const answer = `{"type":"message","role":"assistant","content":[{"type":"output_text","text":"secret"}]}`
	for _, tc := range []struct {
		name  string
		code  int
		body  string
		usage bool
	}{
		{"redirect", 307, "secret", false},
		{"rate limit", 429, "secret", false},
		{"oversize", 200, strings.Repeat(" ", 4<<20) + `{"output":[` + answer + `]}`, false},
		{"incomplete", 200, `{"status":"incomplete","output":[` + answer + `],"usage":{"input_tokens":5,"output_tokens":3}}`, true},
		{"multiple", 200, `{"output":[` + answer + "," + answer + `]}`, false},
		{"malformed", 200, `{"output":[{"type":"message","role":"assistant","content":"secret"}],"usage":{"input_tokens":1,"output_tokens":2}}`, true},
		{"unknown", 200, `{"output":[{"type":"secret"}]}`, false},
		{"trailing", 200, `{"output":[` + answer + `]}{}`, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var attempts atomic.Int32
			s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				attempts.Add(1)
				w.Header().Set("Location", "/secret")
				w.WriteHeader(tc.code)
				fmt.Fprint(w, tc.body)
			}))
			defer s.Close()
			got, err := (Provider{Endpoint: s.URL + "/secret"}).Generate(context.Background(), nil)
			if err == nil || strings.Contains(err.Error(), "secret") || got.Answer != "" || got.CallID != "" ||
				len(got.Items) > 0 || attempts.Load() != 1 || (got.Usage != nil) != tc.usage {
				t.Errorf("unexpected failure result: %+v %v, attempts %d", got, err, attempts.Load())
			}
		})
	}
}

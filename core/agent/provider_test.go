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
	const closed = `{"type":"object","properties":{"id":{"type":"string"}},"required":["id"],"additionalProperties":false}`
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
		var format struct {
			Format struct {
				Type   string
				Strict bool
				Schema struct {
					AdditionalProperties *bool
					Required             []string
				}
			}
		}
		if json.Unmarshal(body["text"], &format) != nil || !format.Format.Strict || format.Format.Type != "json_schema" || format.Format.Schema.AdditionalProperties == nil || *format.Format.Schema.AdditionalProperties || strings.Join(format.Format.Schema.Required, ",") != "message" {
			t.Error("missing strict message schema")
		}
		var tools []struct {
			Type, Name string
			Strict     *bool
			Parameters json.RawMessage
		}
		if json.Unmarshal(body["tools"], &tools) != nil || len(tools) != 2 || tools[0].Strict == nil || *tools[0].Strict || tools[0].Name != "echo" || tools[0].Type != "function" || string(tools[0].Parameters) != `{"type":"object"}` {
			t.Error("unexpected tool schema")
		} else if tools[1].Strict == nil || !*tools[1].Strict || string(tools[1].Parameters) != closed {
			t.Error("missing strict tool schema")
		}
		fmt.Fprintf(w, `{"status":"completed","output":[%s,%s],"usage":{"input_tokens":12,"output_tokens":4}}`, reasoning, call)
	}))
	defer s.Close()
	p := Provider{
		Endpoint: s.URL + "/v1/responses", Model: "test",
		Instructions: "fixture", APIKey: "fixture",
		Tools: []Tool{
			{Name: "echo", Parameters: json.RawMessage(`{"type":"object"}`)},
			{Name: "lookup", Parameters: json.RawMessage(closed), Strict: true},
		},
	}
	got, err := p.Generate(context.Background(), []json.RawMessage{json.RawMessage(reasoning)})
	if err != nil || len(got.Calls) != 1 || got.Calls[0] != (FunctionCall{"call1", "echo", "{}"}) ||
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
			if err == nil || strings.Contains(err.Error(), "secret") || got.Answer != "" || len(got.Calls) != 0 ||
				len(got.Items) > 0 || attempts.Load() != 1 || (got.Usage != nil) != tc.usage {
				t.Errorf("unexpected failure result: %+v %v, attempts %d", got, err, attempts.Load())
			}
		})
	}
}

func TestProviderCallBatches(t *testing.T) {
	const reasoning = `{"type":"reasoning","encrypted_content":"opaque"}`
	const first = `{"type":"function_call","name":"echo","call_id":"z","arguments":"{}"}`
	const second = `{"type":"function_call","name":"echo","call_id":"a","arguments":"{}"}`
	const message = `{"type":"message","role":"assistant","content":[{"type":"output_text","text":"secret"}]}`
	const batch = reasoning + "," + first + "," + second
	local := Tool{Name: "echo", Parameters: json.RawMessage(`{"type":"object"}`), Parallel: true, Effects: ReadOnly,
		Handler: func(context.Context, Execution, json.RawMessage) (string, error) { return "", nil }}
	external := Tool{Name: "other", Effects: ReadOnly, Parameters: local.Parameters}
	serial := local
	serial.Parallel = false
	localOther := serial
	localOther.Name = "other"
	for _, tc := range []struct {
		name         string
		tools        []Tool
		output       string
		parallel, ok bool
	}{
		{"parallel", []Tool{local}, batch, true, true},
		{"one opted in", []Tool{localOther, local}, batch, true, true},
		{"serial", []Tool{serial}, batch, false, false},
		{"mixed registration", []Tool{local, external}, batch, false, false},
		{"external", []Tool{external}, batch, false, false},
		{"duplicate", []Tool{local}, first + "," + first, true, false},
		{"late reasoning", []Tool{local}, first + "," + reasoning + "," + second, true, false},
		{"mixed output", []Tool{local}, first + "," + message, true, false},
		{"bad second", []Tool{local}, first + `,{"type":"function_call","call_id":"a"}`, true, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				var body struct {
					Parallel *bool `json:"parallel_tool_calls"`
					Tools    []map[string]json.RawMessage
				}
				if json.NewDecoder(r.Body).Decode(&body) != nil || body.Parallel == nil || *body.Parallel != tc.parallel || len(body.Tools) != len(tc.tools) {
					t.Error("unexpected provider request")
				}
				for _, tool := range body.Tools {
					if len(tool) != 4 || string(tool["strict"]) != "false" || tool["name"] == nil || tool["type"] == nil || tool["parameters"] == nil {
						t.Error("unexpected tool metadata")
					}
				}
				fmt.Fprintf(w, `{"output":[%s],"usage":{"input_tokens":1,"output_tokens":2}}`, tc.output)
			}))
			defer s.Close()
			got, err := (Provider{Endpoint: s.URL, Tools: tc.tools}).Generate(context.Background(), nil)
			if got.Usage == nil || *got.Usage != (Tokens{1, 2}) {
				t.Fatal("usage lost")
			}
			if !tc.ok {
				if err == nil || len(got.Calls) > 0 || got.Answer != "" || len(got.Items) > 0 {
					t.Fatalf("invalid batch exposed: %+v, %v", got, err)
				}
				return
			}
			if err != nil || len(got.Items) != 3 || len(got.Calls) != 2 || got.Calls[0].CallID != "z" || got.Calls[1].CallID != "a" {
				t.Fatalf("expected calls in wire order: %+v, %v", got, err)
			}
		})
	}
}

func TestStrictAnswer(t *testing.T) {
	for _, text := range []string{"hello", "null", "{}", `{"message":" "}`, `{"message":1}`, `{"Message":"ok"}`, `{"message":"ok","extra":1}`, `{"message":"yes","message":"no"}`, `{"message":"ok"}{}`, `{"message":"Hola"}`} {
		raw, _ := json.Marshal(text)
		data := fmt.Sprintf(`{"output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":%s}]}]}`, raw)
		got, err := decodeResponse([]byte(data), true, false)
		if text == `{"message":"Hola"}` {
			if err != nil || got.Answer != "Hola" || len(got.Items) != 1 || !strings.Contains(string(got.Items[0]), string(raw)) {
				t.Errorf("lost structured message: %+v", got)
			}
		} else if err == nil || got.Answer != "" || len(got.Items) != 0 {
			t.Errorf("accepted %s", text)
		}
	}
}

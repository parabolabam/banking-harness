package agent

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
)

func TestProviderLimits(t *testing.T) {
	var count, size atomic.Int64
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body map[string]json.RawMessage
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
			t.Error(err)
		}
		size.Store(r.ContentLength)
		tokens := string(body["max_output_tokens"])
		if count.Add(1) == 1 {
			if tokens != "" {
				t.Error("zero token limit should be omitted")
			}
		} else if tokens != "128" {
			t.Errorf("unexpected max_output_tokens %q", tokens)
		}
		fmt.Fprint(w, `{"output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":"{\"message\":\"ok\"}"}]}]}`)
	}))
	defer server.Close()
	p := Provider{Endpoint: server.URL}
	input := []json.RawMessage{json.RawMessage(`{"role":"user","content":"¿Cuánto?"}`)}
	send := func() error { _, err := p.Generate(context.Background(), input); return err }
	if err := send(); err != nil {
		t.Fatal(err)
	}
	p.MaxOutputTokens = 128
	if err := send(); err != nil {
		t.Fatal(err)
	}
	p.MaxRequestBytes = int(size.Load())
	if err := send(); err != nil {
		t.Fatalf("exact limit: %v", err)
	}
	p.MaxRequestBytes--
	if err := send(); !errors.Is(err, ErrRequestLimit) {
		t.Fatalf("expected local rejection, got %v", err)
	}
	p.MaxRequestBytes = -1
	if send() == nil {
		t.Fatal("accepted negative byte limit")
	}
	p.MaxRequestBytes, p.MaxOutputTokens = 0, -1
	if send() == nil {
		t.Fatal("accepted negative token limit")
	}
	if count.Load() != 3 {
		t.Fatalf("unexpected requests: %d", count.Load())
	}
}

func TestProviderRejectsAmbiguousCalls(t *testing.T) {
	const valid = `{"type":"function_call","name":"echo","call_id":"one","arguments":"{}"}`
	for _, suffix := range []string{
		`"call_id":"one"`,
		`"call_id":"one "`,
		`"call_id":"two\nlines"`,
		`"call_id":" "`,
		`"call_id":null`,
		`"call_id":"one","call_id":"two"`,
		`"call_id":"one","CALL_ID":"two"`,
		`"call_id":"two","content":[{"type":"output_text","text":"secret"}]`,
	} {
		data := []byte(`{"usage":{"input_tokens":2,"output_tokens":3},"output":[` + valid + `,{"type":"function_call","name":"echo","arguments":"{}",` + suffix + `}]}`)
		got, err := decodeResponse(data, true, true)
		if !errors.Is(err, errOutput) || len(got.Calls) != 0 || len(got.Items) != 0 || got.Usage == nil {
			t.Errorf("did not safely reject %s", suffix)
		}
	}
}

func TestResponsePhases(t *testing.T) {
	const preamble = `{"type":"message","phase":"commentary","role":"assistant","content":[{"type":"output_text","text":"Checking"}]}`
	const call = `{"type":"function_call","name":"echo","call_id":"one","arguments":"{}"}`
	const final = `{"type":"message","phase":"final_answer","role":"assistant","content":[{"type":"output_text","text":"{\"message\":\"Done\"}"}]}`
	for _, tc := range []struct {
		output, answer string
		calls          int
	}{
		{preamble + "," + call, "", 1},
		{preamble + "," + final, "Done", 0},
	} {
		got, err := decodeResponse([]byte(`{"output":[`+tc.output+`]}`), true, false)
		if err != nil || got.Answer != tc.answer || len(got.Calls) != tc.calls || len(got.Items) != 2 || string(got.Items[0]) != preamble || string(got.Items[1]) != tc.output[len(preamble)+1:] {
			t.Errorf("incorrect replay: %+v, %v", got, err)
		}
	}
	for _, bad := range []string{preamble, final + "," + call, call + "," + preamble, preamble + "," + preamble, strings.Replace(final, "final_answer", "unknown", 1), strings.Replace(call, `"name"`, `"phase":"commentary","name"`, 1)} {
		got, err := decodeResponse([]byte(`{"output":[`+bad+`]}`), true, true)
		if !errors.Is(err, errOutput) || got.Answer != "" || len(got.Calls) != 0 || len(got.Items) != 0 {
			t.Errorf("exposed bad phase %s", bad)
		}
	}
}

func TestNestedAmbiguousFields(t *testing.T) {
	const valid = `{"usage":{"input_tokens":2,"output_tokens":3},"output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":"{\"message\":\"done\"}"}]}]}`
	for _, duplicate := range []string{`"input_tokens":7`, `"OUTPUT_TOKENS":12`, `"input_token\u017f":9`, `"input_to\u212aens":2`} {
		raw := strings.Replace(valid, `"input_tokens":2`, duplicate+`,"input_tokens":2`, 1)
		for _, ok := range []bool{true, false} {
			got, err := decodeResponse([]byte(raw), ok, false)
			if err == nil || got.Usage != nil || len(got.Items) > 0 {
				t.Errorf("trusted ambiguous usage %s", raw)
			}
		}
	}
	for _, duplicate := range []string{`"text":"first"`, `"Text":"other"`, `"t\u0065xt":"other"`, `"TYPE":"other"`} {
		raw := strings.Replace(valid, `"text":"{\"message\":\"done\"}"`, duplicate+`,"text":"{\"message\":\"done\"}"`, 1)
		got, err := decodeResponse([]byte(raw), true, false)
		if !errors.Is(err, errOutput) || got.Answer != "" || len(got.Items) > 0 || got.Usage == nil {
			t.Errorf("incorrect result for %s", raw)
		}
	}
}

func TestTrustedPrefix(t *testing.T) {
	cfg := Config{Provider: Provider{Endpoint: "https://example.org/v1/responses", Model: "model"}, InitialHistory: []json.RawMessage{json.RawMessage(`{"role":"assistant","content":"hi"}`)}}
	s, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	cfg.InitialHistory[0][0] = '!'
	if !json.Valid(s.cfg.InitialHistory[0]) {
		t.Fatal("shared caller bytes")
	}
	if _, err = New(cfg); err == nil {
		t.Fatal("accepted malformed history")
	}
}

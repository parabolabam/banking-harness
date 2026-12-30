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
	"time"
)

const (
	plainCall   = `{"type":"function_call","name":"echo","call_id":"one","arguments":"{}"}`
	plainAnswer = `{"type":"message","role":"assistant","content":[{"type":"output_text","text":"Done"}]}`
)

func TestTextBeforeCallWithoutPhase(t *testing.T) {
	const text = `{"type":"message","role":"assistant","content":[{"type":"output_text","text":"Checking"}]}`
	const blank = `{"type":"message","role":"assistant","content":[{"type":"output_text","text":""}]}`
	const empty = `{"type":"message","role":"assistant","content":[]}`
	for output, kept := range map[string]int{
		text + "," + plainCall:  2,
		blank + "," + plainCall: 1, // Some providers reject blank text on replay.
		empty + "," + plainCall: 1,
	} {
		got, err := decodeResponse([]byte(`{"output":[`+output+`]}`), true, false, false)
		if err != nil || got.Answer != "" || len(got.Calls) != 1 || len(got.Items) != kept || string(got.Items[kept-1]) != plainCall {
			t.Errorf("lost call after text: %+v, %v", got, err)
		}
	}
	for _, bad := range []string{text + "," + text, blank, plainCall + "," + text} {
		if _, err := decodeResponse([]byte(`{"output":[`+bad+`]}`), true, false, false); !errors.Is(err, errOutput) {
			t.Errorf("accepted %s", bad)
		}
	}
}

func TestPlainReasoning(t *testing.T) {
	const reasoning = `{"type":"reasoning","summary":[],"content":[{"type":"reasoning_text","text":"think"}]}`
	data := []byte(`{"output":[` + reasoning + "," + plainCall + `]}`)
	if _, err := decodeResponse(data, true, false, false); !errors.Is(err, errOutput) {
		t.Error("plain reasoning needs an explicit opt-in")
	}
	got, err := decodeResponse(data, true, false, true)
	if err != nil || len(got.Items) != 2 || string(got.Items[0]) != reasoning {
		t.Fatalf("%+v, %v", got, err)
	}
}

func TestCachedInput(t *testing.T) {
	const format = `{"output":[` + plainAnswer + `],"usage":{"input_tokens":1000000,"output_tokens":0,"input_tokens_details":%s}}`
	for details, cached := range map[string]int64{`{"cached_tokens":800000}`: 800000, `{}`: 0, `null`: 0} {
		got, err := decodeResponse([]byte(fmt.Sprintf(format, details)), true, false, false)
		if err != nil || got.Usage == nil || got.CachedInput != cached {
			t.Errorf("%s: %+v, %v", details, got, err)
		}
	}
	for _, details := range []string{`{"cached_tokens":1000001}`, `{"cached_tokens":-1}`, `{"cached_tokens":1,"cached_tokens":2}`} {
		if got, _ := decodeResponse([]byte(fmt.Sprintf(format, details)), true, false, false); got.Usage != nil {
			t.Errorf("trusted %s", details)
		}
	}
	rate := 0.5
	run := &turn{tokens: Tokens{1000000, 1000000}, cached: 800000}
	for _, tc := range []struct {
		cached *float64
		want   float64
	}{{&rate, 0.2*2 + 0.8*0.5 + 3}, {nil, 5}} {
		got := run.usage(&Prices{Input: 2, Output: 3, CachedInput: tc.cached}).CostUsd
		if got == nil || *got-tc.want > 1e-9 || tc.want-*got > 1e-9 {
			t.Errorf("cost %v, want %v", got, tc.want)
		}
	}
}

func TestProviderRetries(t *testing.T) {
	const body = `{"output":[` + plainAnswer + `],"usage":{"input_tokens":1,"output_tokens":2}}`
	for _, tc := range []struct {
		name           string
		codes          []int
		retries        int
		ok, uncertain  bool
		wantedRequests int32
	}{
		{"off by default", []int{429}, 0, false, false, 1},
		{"rate limit", []int{429, 429, 200}, 2, true, false, 3},
		{"server error may be billed", []int{500, 200}, 2, true, true, 2},
		{"exhausted", []int{503, 503, 503}, 2, false, false, 3},
		{"bad request", []int{400}, 2, false, false, 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var requests atomic.Int32
			var bodies atomic.Value
			s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				var payload json.RawMessage
				if json.NewDecoder(r.Body).Decode(&payload) != nil {
					t.Error("missing body on retry")
				}
				if old := bodies.Swap(string(payload)); old != nil && old != string(payload) {
					t.Error("retry changed the request")
				}
				code := tc.codes[requests.Add(1)-1]
				w.Header().Set("Retry-After", "0")
				w.WriteHeader(code)
				if code == 200 {
					fmt.Fprint(w, body)
				}
			}))
			defer s.Close()
			got, err := (Provider{Endpoint: s.URL, MaxRetries: tc.retries, retryDelay: time.Millisecond}).Generate(t.Context(), nil)
			if (err == nil) != tc.ok || got.UncertainCharge != tc.uncertain || requests.Load() != tc.wantedRequests {
				t.Fatalf("%+v, %v, requests %d", got, err, requests.Load())
			}
		})
	}
}

func TestRetryStopsAtDeadline(t *testing.T) {
	var requests atomic.Int32
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests.Add(1)
		w.Header().Set("Retry-After", "3600")
		w.WriteHeader(429)
	}))
	defer s.Close()
	ctx, cancel := context.WithTimeout(t.Context(), 50*time.Millisecond)
	defer cancel()
	if _, err := (Provider{Endpoint: s.URL, MaxRetries: 3, retryDelay: time.Millisecond}).Generate(ctx, nil); err == nil || requests.Load() != 1 {
		t.Fatal(err, requests.Load())
	}
}

func TestMalformedOutputIsAskedAgain(t *testing.T) {
	const usage = `"usage":{"input_tokens":10,"output_tokens":3,"input_tokens_details":{"cached_tokens":4}}`
	good := `{"output":[` + plainAnswer + `],` + usage + `}`
	for name, bad := range map[string]string{
		"truncated": `{"status":"incomplete","output":[` + plainCall + `],` + usage + `}`,
		"empty":     `{"output":[],` + usage + `}`,
		"unmetered": `{"output":[]}`,
	} {
		for _, asks := range []int{0, 1} {
			t.Run(fmt.Sprint(name, asks), func(t *testing.T) {
				var requests atomic.Int32
				s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
					if requests.Add(1) == 1 {
						fmt.Fprint(w, bad)
						return
					}
					fmt.Fprint(w, good)
				}))
				defer s.Close()
				p := Provider{Endpoint: s.URL, MaxRetries: 3, MaxOutputRetries: asks, retryDelay: time.Millisecond}
				got, err := p.Generate(t.Context(), nil)
				if asks == 0 {
					if !errors.Is(err, errOutput) || requests.Load() != 1 {
						t.Fatal(err, requests.Load())
					}
					return
				}
				want, cached := Tokens{20, 6}, int64(8)
				if name == "unmetered" {
					want, cached = Tokens{10, 3}, 4
				}
				if err != nil || got.Answer != "Done" || *got.Usage != want || got.CachedInput != cached || got.UncertainCharge != (name == "unmetered") {
					t.Fatalf("%+v, %v", got, err)
				}
			})
		}
	}
}

func TestOutputRetriesAreBounded(t *testing.T) {
	var requests atomic.Int32
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests.Add(1)
		fmt.Fprint(w, `{"output":[{"type":"unknown"}]}`)
	}))
	defer s.Close()
	p := Provider{Endpoint: s.URL, MaxRetries: 5, MaxOutputRetries: 1, retryDelay: time.Millisecond}
	if _, err := p.Generate(t.Context(), nil); !errors.Is(err, errOutput) || requests.Load() != 2 {
		t.Fatal(err, requests.Load())
	}
}

func TestExtraCallsAreDropped(t *testing.T) {
	second := strings.Replace(plainCall, `"one"`, `"two"`, 1)
	data := []byte(`{"output":[` + plainCall + "," + second + `]}`)
	got, err := decodeResponse(data, true, false, true)
	if err != nil || len(got.Calls) != 1 || got.Calls[0].CallID != "one" || len(got.Items) != 1 {
		t.Fatalf("%+v, %v", got, err)
	}
	if got, err := decodeResponse(data, true, true, true); err != nil || len(got.Calls) != 2 {
		t.Fatalf("parallel batch lost a call: %+v, %v", got, err)
	}
}

func TestReasoningEffort(t *testing.T) {
	for effort, want := range map[string]string{"": "", "high": `{"effort":"high"}`} {
		s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			var body map[string]json.RawMessage
			if json.NewDecoder(r.Body).Decode(&body) != nil || string(body["reasoning"]) != want {
				t.Errorf("reasoning %s, want %s", body["reasoning"], want)
			}
			fmt.Fprint(w, `{"output":[`+plainAnswer+`]}`)
		}))
		if _, err := (Provider{Endpoint: s.URL, ReasoningEffort: effort}).Generate(t.Context(), nil); err != nil {
			t.Error(err)
		}
		s.Close()
	}
}

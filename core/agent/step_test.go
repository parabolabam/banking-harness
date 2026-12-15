package agent_test

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/parabolabam/banking-harness/core/agent"
	v1 "github.com/parabolabam/banking-harness/core/api/v1"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/status"
)

const (
	answer  = `{"type":"message","role":"assistant","content":[{"type":"output_text","text":"{\"message\":\"done\"}"}]}`
	pending = `{"type":"reasoning","summary":[],"encrypted_content":"opaque"},{"type":"function_call","name":"echo","call_id":"call-1","arguments":"{\"text\":\"hello\"}"}`
)

func message(id, text string) *v1.StepRequest {
	return &v1.StepRequest{ConversationId: id, Input: &v1.StepRequest_Message{Message: text}}
}

func result(r *v1.StepResponse) *v1.StepRequest {
	return &v1.StepRequest{
		ConversationId: r.ConversationId, ExecutionId: r.ExecutionId,
		Input: &v1.StepRequest_Result{Result: &v1.ToolResult{
			CallId: r.GetCall().GetCallId(), Output: "hello",
		}},
	}
}

func TestConversation(t *testing.T) {
	f := start(t, agent.Config{}, pending, answer, answer, answer)
	first := f.step(message("", "echo please"))
	if first.ConversationId == "" || first.ExecutionId == "" || first.GetCall().GetCallId() != "call-1" || first.GetCall().GetName() != "echo" {
		t.Fatal(first)
	}
	bad := result(first)
	bad.GetResult().CallId = "different"
	f.reject(bad, codes.FailedPrecondition)
	bad = result(first)
	bad.ExecutionId = "another"
	f.reject(bad, codes.FailedPrecondition)
	f.reject(message(first.ConversationId, "conflict"), codes.FailedPrecondition)

	// Execute the synthetic tool on the caller side.
	var args struct{ Text string }
	if err := json.Unmarshal([]byte(first.GetCall().Arguments), &args); err != nil {
		t.Fatal(err)
	}
	continuation := result(first)
	continuation.GetResult().Output = args.Text
	done := f.step(continuation)
	replay := f.lastInput()
	if len(replay) != 4 || replay[1]["encrypted_content"] != "opaque" ||
		replay[2]["call_id"] != "call-1" || replay[3]["type"] != "function_call_output" ||
		replay[3]["call_id"] != "call-1" || replay[3]["output"] != "hello" {
		t.Fatalf("bad continuation %v", replay)
	}
	if done.GetAnswer() != "done" || done.ExecutionId != first.ExecutionId || done.ConversationId != first.ConversationId {
		t.Fatal(done)
	}
	if u := done.Usage; u == nil || u.InputTokens != 20 || u.OutputTokens != 6 || u.CostUsd != nil || u.Incomplete {
		t.Fatalf("usage %v", u)
	}
	f.reject(result(first), codes.FailedPrecondition)

	other := f.step(message("", "private"))
	if other.ConversationId == first.ConversationId {
		t.Fatal("shared conversation")
	}
	if in := f.lastInput(); len(in) != 1 || !strings.Contains(fmt.Sprint(in), "private") {
		t.Fatal(in)
	}
	follow := f.step(message(first.ConversationId, "again"))
	if follow.ExecutionId == first.ExecutionId || follow.GetUsage().GetInputTokens() != 10 {
		t.Fatal(follow)
	}
	in := f.lastInput()
	if len(in) != 6 || in[4]["role"] != "assistant" ||
		!strings.Contains(fmt.Sprint(in[5]), "again") || strings.Contains(fmt.Sprint(in), "private") {
		t.Fatalf("bad replay %v", in)
	}
}

type items []map[string]any
type fixture struct {
	t *testing.T
	v1.AgentClient
	calls              atomic.Int32
	inputs             chan items
	now                atomic.Int64
	blocked, cancelled chan struct{}
}

func start(t *testing.T, cfg agent.Config, script ...string) *fixture {
	f := &fixture{t: t, inputs: make(chan items, len(script)), blocked: make(chan struct{}), cancelled: make(chan struct{})}
	f.now.Store(time.Now().UnixNano())
	cfg.Now = func() time.Time { return time.Unix(0, f.now.Load()) }
	provider := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		i := int(f.calls.Add(1)) - 1
		if i >= len(script) {
			t.Error("unexpected inference")
			http.Error(w, "extra", 500)
			return
		}
		var body struct {
			Input    items
			Store    *bool
			Model    string
			Previous json.RawMessage `json:"previous_response_id"`
		}
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
			t.Error(err)
			return
		}
		if body.Store == nil || *body.Store || body.Model != "synthetic" || body.Previous != nil {
			t.Errorf("unexpected request %+v", body)
		}
		f.inputs <- body.Input
		switch script[i] {
		case "block":
			close(f.blocked)
			select {
			case <-r.Context().Done():
				close(f.cancelled)
			case <-time.After(5 * time.Second):
				t.Error("upstream not cancelled")
			}
		case "failure":
			http.Error(w, "sensitive upstream error", 500)
		default:
			w.Header().Set("Content-Type", "application/json")
			fmt.Fprintf(w, `{"status":"completed","output":[%s],"usage":{"input_tokens":10,"output_tokens":3}}`, script[i])
		}
	}))
	t.Cleanup(provider.Close)
	cfg.Provider.Endpoint = provider.URL + "/v1/responses"
	cfg.Provider.Model = "synthetic"
	if cfg.Provider.Tools == nil {
		cfg.Provider.Tools = []agent.Tool{{
			Effects: agent.ReadOnly,
			Name:    "echo", Description: "Echo the text",
			Parameters: json.RawMessage(`{"type":"object","properties":{"text":{"type":"string"}},"required":["text"],"additionalProperties":false}`),
			Validate: func(raw json.RawMessage) error {
				var args map[string]string
				if json.Unmarshal(raw, &args) != nil || len(args) != 1 || args["text"] == "" {
					return errors.New("invalid echo")
				}
				return nil
			},
		}}
	}
	impl, err := agent.New(cfg)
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
	t.Cleanup(srv.Stop)
	conn, err := grpc.NewClient(lis.Addr().String(), grpc.WithNoProxy(), grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { conn.Close() })
	f.AgentClient = v1.NewAgentClient(conn)
	return f
}

func (f *fixture) step(req *v1.StepRequest) *v1.StepResponse {
	f.t.Helper()
	ctx, cancel := context.WithTimeout(f.t.Context(), 3*time.Second)
	defer cancel()
	resp, err := f.Step(ctx, req)
	if err != nil {
		f.t.Fatal(err)
	}
	return resp
}

func (f *fixture) reject(req *v1.StepRequest, want codes.Code) {
	f.t.Helper()
	before := f.calls.Load()
	ctx, cancel := context.WithTimeout(f.t.Context(), 2*time.Second)
	defer cancel()
	_, err := f.Step(ctx, req)
	if status.Code(err) != want || f.calls.Load() != before {
		f.t.Fatalf("wanted %v without inference, got %v, calls %d -> %d", want, err, before, f.calls.Load())
	}
}

func (f *fixture) lastInput() items {
	f.t.Helper()
	var input items
	for len(f.inputs) > 0 {
		input = <-f.inputs
	}
	if input == nil {
		f.t.Fatal("missing inference")
	}
	return input
}

func TestLimits(t *testing.T) {
	for _, tc := range []struct {
		name   string
		cfg    agent.Config
		reason string
		calls  int
	}{
		{"last iteration", agent.Config{MaxIterations: 1}, "iteration_limit", 1},
		{"tool count", agent.Config{MaxToolCalls: 1}, "tool_limit", 2},
		{"between steps", agent.Config{Timeout: time.Minute}, "deadline", 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			f := start(t, tc.cfg, pending, strings.Replace(pending, "call-1", "call-2", 1))
			r := f.step(message("", "start"))
			if tc.cfg.MaxIterations != 1 {
				if r.GetCall() == nil {
					t.Fatal(r)
				}
				if tc.cfg.Timeout > 0 {
					f.now.Add(int64(2 * time.Minute))
				}
				r = f.step(result(r))
			}
			if r.GetStop().GetReason() != tc.reason || int(f.calls.Load()) != tc.calls {
				t.Fatalf("result %v, calls %d", r, f.calls.Load())
			}
		})
	}
}

func TestInvalidTool(t *testing.T) {
	for _, out := range []string{strings.Replace(pending, "echo", "unknown", 1), strings.Replace(pending, "text", "unexpected", 1)} {
		f := start(t, agent.Config{}, out)
		if r := f.step(message("", "start")); r.GetStop().GetReason() != "invalid_tool" || r.GetCall() != nil {
			t.Fatal(r)
		}
	}
}

func TestRollback(t *testing.T) {
	f := start(t, agent.Config{Prices: &agent.Prices{Input: 1, Output: 2}}, answer, pending, "failure", answer)
	initial := f.step(message("", "committed"))
	if initial.GetUsage().GetCostUsd() != 16e-6 {
		t.Fatal(initial)
	}
	id := initial.ConversationId
	req := result(f.step(message(id, "discard")))
	if r := f.step(req); r.GetStop().GetReason() != "provider_error" || strings.Contains(r.String(), "sensitive") || !r.GetUsage().GetIncomplete() || r.GetUsage().CostUsd != nil {
		t.Fatal(r)
	}
	f.reject(req, codes.FailedPrecondition)
	f.step(message(id, "new"))
	if in := f.lastInput(); len(in) != 3 || !strings.Contains(fmt.Sprint(in), "committed") || strings.Contains(fmt.Sprint(in), "discard") {
		t.Fatal(in)
	}
}

func TestCapacity(t *testing.T) {
	f := start(t, agent.Config{MaxSessions: 1, IdleTimeout: time.Minute}, answer, answer, answer)
	f.reject(message("", ""), codes.InvalidArgument)
	id := f.step(message("", "first")).ConversationId
	f.reject(message("", "another"), codes.ResourceExhausted)
	f.step(message(id, "still active"))
	f.now.Add(int64(2 * time.Minute))
	f.step(message("", "another"))
	f.reject(message(id, "expired"), codes.NotFound)
}

func TestBusyAndCancellation(t *testing.T) {
	f := start(t, agent.Config{}, answer, "block", answer)
	id := f.step(message("", "first")).ConversationId
	ctx, cancel := context.WithTimeout(t.Context(), 4*time.Second)
	defer cancel()
	done := make(chan error, 1)
	go func() { _, err := f.Step(ctx, message(id, "cancel me")); done <- err }()
	select {
	case <-f.blocked:
	case <-ctx.Done():
		t.Fatal("never reached provider")
	}
	f.reject(message(id, "conflict"), codes.Aborted)
	cancel()
	if err := <-done; status.Code(err) != codes.Canceled {
		t.Fatal(err)
	}
	select {
	case <-f.cancelled:
	case <-time.After(2 * time.Second):
		t.Fatal("provider was not cancelled")
	}
	// Cancellation may reach the provider before the session lock is released.
	retry, stop := context.WithTimeout(t.Context(), 2*time.Second)
	defer stop()
	for {
		_, err := f.Step(retry, message(id, "resumed"))
		if status.Code(err) == codes.Aborted {
			continue
		}
		if err != nil {
			t.Fatal(err)
		}
		break
	}
	if in := f.lastInput(); len(in) != 3 || strings.Contains(fmt.Sprint(in), "cancel me") {
		t.Fatal(in)
	}
}

func TestRepeatedCallID(t *testing.T) {
	f := start(t, agent.Config{}, pending, pending)
	req := result(f.step(message("", "start")))
	if got := f.step(req); got.GetStop().GetReason() != "invalid_tool" || got.GetCall() != nil {
		t.Fatal(got)
	}
	f.reject(req, codes.FailedPrecondition)
}

func TestInFlightDeadline(t *testing.T) {
	f := start(t, agent.Config{Timeout: 500 * time.Millisecond}, "block")
	got := f.step(message("", "start"))
	if got.GetStop().GetReason() != "deadline" || !got.GetUsage().GetIncomplete() {
		t.Fatal(got)
	}
	select {
	case <-f.cancelled:
	case <-time.After(2 * time.Second):
		t.Fatal("upstream request outlived deadline")
	}
}

func TestPendingCallSurvivesIdleTimeout(t *testing.T) {
	f := start(t, agent.Config{MaxSessions: 1, IdleTimeout: time.Second, Timeout: time.Minute}, pending, answer)
	call := f.step(message("", "start"))
	f.now.Add(int64(2 * time.Second))
	f.reject(message("", "other"), codes.ResourceExhausted)
	if got := f.step(result(call)); got.GetAnswer() != "done" {
		t.Fatal(got)
	}
}

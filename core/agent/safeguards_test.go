package agent_test

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"sync/atomic"
	"testing"

	"github.com/parabolabam/banking-harness/core/agent"
)

func TestAuthorizeBeforeBatch(t *testing.T) {
	var executed atomic.Int32
	tool := echoTool()
	tool.Parallel = true
	tool.Authorize = func(_ context.Context, e agent.Execution, args json.RawMessage) error {
		if e.ExecutionID() == "" {
			t.Error("missing snapshot")
		}
		if string(args) == `{"text":"1"}` {
			return errors.New("sensitive")
		}
		return nil
	}
	tool.Handler = func(context.Context, agent.Execution, json.RawMessage) (string, error) {
		executed.Add(1)
		return "ok", nil
	}
	f := start(t, agent.Config{Provider: agent.Provider{Tools: []agent.Tool{tool}}, MaxToolCorrections: 1}, batch("echo", "echo"))
	out := f.step(message("", "read"))
	if out.GetStop().GetReason() != "authorization_denied" || executed.Load() != 0 || strings.Contains(out.String(), "sensitive") {
		t.Fatal(out)
	}
}

func TestExternalAuthorization(t *testing.T) {
	tool := echoTool()
	tool.Handler = nil
	tool.Authorize = func(_ context.Context, _ agent.Execution, args json.RawMessage) error {
		if string(args) != `{"text":"hello"}` {
			t.Error("authorization must see normalized args")
		}
		args[0] = '!'
		return errors.New("sensitive")
	}
	f := start(t, agent.Config{Provider: agent.Provider{Tools: []agent.Tool{tool}}, MaxToolCorrections: 1}, strings.Replace(pending, `{\"text`, `{   \"text`, 1))
	out := f.step(message("", "read"))
	if out.GetStop().GetReason() != "authorization_denied" || out.GetCall() != nil || strings.Contains(out.String(), "sensitive") {
		t.Fatal(out)
	}
}

func TestReadCorrection(t *testing.T) {
	bad := strings.Replace(pending, "text", "wrong", 1)
	next := strings.Replace(pending, "call-1", "call-2", 1)
	cfg := agent.Config{Provider: agent.Provider{Tools: []agent.Tool{echoTool()}}, MaxToolCorrections: 1}
	f := start(t, cfg, bad, next, answer)
	if out := f.step(message("", "fix")); out.GetAnswer() != "done" || out.Usage.InputTokens != 30 {
		t.Fatal(out)
	}
	input := f.lastInput()
	if len(input) != 7 || input[3]["call_id"] != "call-1" || input[3]["output"] != `{"error":"invalid_arguments"}` || input[6]["output"] != "local:hello" {
		t.Fatal(input)
	}
	for _, tc := range []struct {
		limit        int
		next, reason string
	}{
		{1, next, "tool_limit"},
		{2, bad, "invalid_tool"},
		{2, strings.Replace(bad, "call-1", "call-2", 1), "invalid_tool"},
	} {
		cfg.MaxToolCalls = tc.limit
		f := start(t, cfg, bad, tc.next)
		if out := f.step(message("", "fix")); out.GetStop().GetReason() != tc.reason {
			t.Fatal(out)
		}
	}
}

func TestMutationUncertainty(t *testing.T) {
	tool := echoTool()
	tool.Effects = agent.Mutating
	var invoked atomic.Int32
	tool.Idempotency = func(_ context.Context, _ agent.Execution, _ json.RawMessage, apply func() (string, error)) (string, error) {
		return apply()
	}
	tool.Handler = func(context.Context, agent.Execution, json.RawMessage) (string, error) {
		invoked.Add(1)
		return "", fmt.Errorf("sensitive: %w", agent.ErrOutcomeUnknown)
	}
	cfg := agent.Config{Provider: agent.Provider{Tools: []agent.Tool{tool}}, MaxToolCorrections: 1}
	f := start(t, cfg, strings.Replace(pending, "text", "wrong", 1), pending)
	if out := f.step(message("", "bad")); out.GetStop().GetReason() != "invalid_tool" {
		t.Fatal(out)
	}
	out := f.step(message("", "write"))
	if out.GetStop().GetReason() != "outcome_unknown" || strings.Contains(out.String(), "sensitive") || invoked.Load() != 1 || f.calls.Load() != 2 {
		t.Fatal(out)
	}
}

func TestSafeguardLimits(t *testing.T) {
	p := agent.Provider{Model: "test", Endpoint: "https://example.org/v1/responses"}
	for _, cfg := range []agent.Config{
		{Provider: p, MaxToolCorrections: -1},
		{Provider: agent.Provider{Model: p.Model, Endpoint: p.Endpoint, MaxOutputTokens: -1}},
		{Provider: agent.Provider{Model: p.Model, Endpoint: p.Endpoint, MaxRequestBytes: -1}},
	} {
		if _, err := agent.New(cfg); err == nil {
			t.Error("accepted negative limit")
		}
	}
	f := start(t, agent.Config{Prices: &agent.Prices{Input: 1}, Provider: agent.Provider{MaxRequestBytes: 1}})
	if out := f.step(message("", "large")); out.GetStop().GetReason() != "request_limit" || out.Usage.Incomplete || out.Usage.CostUsd == nil || f.calls.Load() != 0 {
		t.Fatal(out)
	}
}

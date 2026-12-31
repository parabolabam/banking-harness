package agent_test

import (
	"context"
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/parabolabam/banking-harness/core/agent"
	"google.golang.org/grpc/codes"
)

func externalWrite() agent.Tool {
	tool := echoTool()
	tool.Name, tool.Handler, tool.Effects, tool.OwnerDeduplicates = "deposit", nil, agent.Mutating, true
	return tool
}

func named(script, tool, id string) string {
	return strings.NewReplacer("echo", tool, "call-1", id).Replace(script)
}

func TestExternalMutation(t *testing.T) {
	cfg := agent.Config{Provider: agent.Provider{Tools: []agent.Tool{externalWrite()}}}
	write := named(pending, "deposit", "call-1")
	f := start(t, cfg, write, answer)
	call := f.step(message("", "deposit"))
	if call.GetCall().GetName() != "deposit" || call.GetCall().GetArguments() != `{"text":"hello"}` {
		t.Fatal(call)
	}
	if done := f.step(result(call)); done.GetAnswer() != "done" {
		t.Fatal(done)
	}
	// A late duplicate result cannot revive the finished turn.
	f.reject(result(call), codes.FailedPrecondition)

	// The model cannot issue the same write twice under one call ID.
	f = start(t, cfg, write, write)
	if got := f.step(result(f.step(message("", "deposit")))); got.GetStop().GetReason() != "invalid_tool" || got.GetCall() != nil {
		t.Fatal(got)
	}
}

func TestExternalMutationDeadline(t *testing.T) {
	cfg := agent.Config{Timeout: time.Minute, Provider: agent.Provider{Tools: []agent.Tool{externalWrite()}}}
	f := start(t, cfg, named(pending, "deposit", "call-1"))
	call := f.step(message("", "deposit"))
	f.now.Add(int64(2 * time.Minute))
	// The bank may have committed. Stop without asking for the write again.
	if got := f.step(result(call)); got.GetStop().GetReason() != "deadline" || f.calls.Load() != 1 {
		t.Fatal(got)
	}
}

func TestMutationRegistration(t *testing.T) {
	base := agent.Provider{Model: "test", Endpoint: "https://example.org/v1/responses"}
	apply := func(_ context.Context, _ agent.Execution, _ json.RawMessage, run func() (string, error)) (string, error) {
		return run()
	}
	for name, change := range map[string]func(*agent.Tool){
		"no guarantee":          func(tool *agent.Tool) { tool.OwnerDeduplicates = false },
		"parallel":              func(tool *agent.Tool) { tool.Parallel = true },
		"external idempotency":  func(tool *agent.Tool) { tool.Idempotency = apply },
		"read with a guarantee": func(tool *agent.Tool) { tool.Effects = agent.ReadOnly },
		"local with a guarantee": func(tool *agent.Tool) {
			tool.Handler, tool.Idempotency = echoTool().Handler, apply
		},
	} {
		tool := externalWrite()
		change(&tool)
		base.Tools = []agent.Tool{tool}
		if _, err := agent.New(agent.Config{Provider: base}); err == nil {
			t.Errorf("accepted %s", name)
		}
	}
}

func TestCorrectionBeforeExternalMutation(t *testing.T) {
	good := named(pending, "deposit", "call-2")
	for name, tc := range map[string]struct{ bad, feedback string }{
		"arguments": {strings.Replace(named(pending, "deposit", "call-1"), "text", "wrong", 1), `{"error":"invalid_arguments"}`},
		"unknown":   {named(pending, "missing", "call-1"), `{"error":"unknown_tool"}`},
	} {
		t.Run(name, func(t *testing.T) {
			cfg := agent.Config{MaxToolCorrections: 1, Provider: agent.Provider{Tools: []agent.Tool{externalWrite()}}}
			f := start(t, cfg, tc.bad, good)
			got := f.step(message("", "deposit"))
			if got.GetCall().GetCallId() != "call-2" {
				t.Fatal(got)
			}
			if in := f.lastInput(); in[3]["call_id"] != "call-1" || in[3]["output"] != tc.feedback {
				t.Fatal(in)
			}
			f = start(t, cfg, tc.bad, strings.Replace(tc.bad, "call-1", "call-2", 1))
			if got := f.step(message("", "deposit")); got.GetStop().GetReason() != "invalid_tool" {
				t.Fatal(got)
			}
		})
	}
}

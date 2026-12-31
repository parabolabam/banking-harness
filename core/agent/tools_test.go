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

func echoTool() agent.Tool {
	return agent.Tool{
		Name: "echo", Description: "Return the text", Effects: agent.ReadOnly,
		Parameters: json.RawMessage(`{"type":"object","properties":{"text":{"type":"string"}},"required":["text"],"additionalProperties":false}`),
		Handler: func(ctx context.Context, e agent.Execution, args json.RawMessage) (string, error) {
			var input struct{ Text string }
			if err := json.Unmarshal(args, &input); err != nil {
				return "", err
			}
			return "local:" + input.Text, nil
		},
	}
}

func TestLocalRoundTrip(t *testing.T) {
	cfg := agent.Config{Provider: agent.Provider{Tools: []agent.Tool{echoTool()}}}
	f := start(t, cfg, pending, answer)
	reply := f.step(message("", "echo"))
	if reply.GetAnswer() != "done" || reply.GetUsage().GetInputTokens() != 20 {
		t.Fatal(reply)
	}
	in := f.lastInput()
	if len(in) != 4 || in[3]["type"] != "function_call_output" || in[3]["call_id"] != "call-1" || in[3]["output"] != "local:hello" {
		t.Fatal(in)
	}
}

func TestMixedToolsPreservePrivateContext(t *testing.T) {
	remote := echoTool()
	remote.Name, remote.Handler = "external", nil
	local := echoTool()
	snapshots := make(chan agent.Execution, 3)
	local.Handler = func(ctx context.Context, e agent.Execution, args json.RawMessage) (string, error) {
		snapshot := e.Data()
		if len(snapshot) > 0 {
			snapshot[0] = '!'
		}
		snapshots <- e
		return "handled", nil
	}
	cfg := agent.Config{Provider: agent.Provider{Tools: []agent.Tool{local, remote}}}
	var resolutions atomic.Int32
	cfg.ResolveContext = func(ctx context.Context, cid, eid string) (json.RawMessage, error) {
		resolutions.Add(1)
		return json.Marshal([]string{"private-marker", cid, eid})
	}
	external := strings.NewReplacer("echo", "external", "call-1", "call-2").Replace(pending)
	second := strings.Replace(pending, "call-1", "call-3", 1)
	f := start(t, cfg, pending, external, second, answer, pending, answer)
	paused := f.step(message("", "start"))
	if paused.GetCall().GetName() != "external" {
		t.Fatal(paused)
	}
	done := f.step(result(paused))
	if done.GetAnswer() != "done" || done.GetUsage().GetInputTokens() != 40 || done.ExecutionId != paused.ExecutionId {
		t.Fatal(done)
	}
	next := f.step(message(done.ConversationId, "next"))
	if next.ExecutionId == done.ExecutionId || next.GetAnswer() != "done" || resolutions.Load() != 2 || len(snapshots) != 3 {
		t.Fatal(next)
	}
	for _, id := range []string{done.ExecutionId, done.ExecutionId, next.ExecutionId} {
		e := <-snapshots
		want, _ := json.Marshal([]string{"private-marker", done.ConversationId, id})
		if e.ConversationID() != done.ConversationId || e.ExecutionID() != id || string(e.Data()) != string(want) {
			t.Fatalf("wrong snapshot for execution %s", id)
		}
	}
	for len(f.inputs) > 0 {
		if in := <-f.inputs; strings.Contains(fmt.Sprint(in), "private-marker") {
			t.Fatal("private context reached model")
		}
	}
}

func TestLocalDispatchGuards(t *testing.T) {
	for _, tc := range []struct {
		name, reason string
		cfg          agent.Config
		script       []string
		dispatches   int32
	}{
		{"invalid schema input", "invalid_tool", agent.Config{}, []string{strings.Replace(pending, "text", "extra", 1)}, 0},
		{"business rejection", "invalid_tool", agent.Config{}, []string{pending}, 0},
		{"no follow-up inference", "iteration_limit", agent.Config{MaxIterations: 1}, []string{pending}, 0},
		{"call budget", "tool_limit", agent.Config{MaxToolCalls: 1}, []string{pending, strings.Replace(pending, "call-1", "call-2", 1)}, 1},
		{"duplicate call", "invalid_tool", agent.Config{}, []string{pending, pending}, 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var calls atomic.Int32
			tool := echoTool()
			if tc.name == "business rejection" {
				tool.Validate = func(json.RawMessage) error { return errors.New("sensitive diagnostic") }
			}
			tool.Handler = func(context.Context, agent.Execution, json.RawMessage) (string, error) {
				calls.Add(1)
				return "handled", nil
			}
			tc.cfg.Provider.Tools = []agent.Tool{tool}
			f := start(t, tc.cfg, tc.script...)
			got := f.step(message("", "start"))
			if got.GetStop().GetReason() != tc.reason || calls.Load() != tc.dispatches || strings.Contains(got.String(), "sensitive") {
				t.Fatalf("got %v, dispatches %d", got, calls.Load())
			}
		})
	}
}

func TestToolAndResolverRollback(t *testing.T) {
	for _, reason := range []string{"context_error", "tool_error"} {
		t.Run(reason, func(t *testing.T) {
			secret := errors.New("sensitive diagnostic")
			tool := echoTool()
			tool.Handler = func(context.Context, agent.Execution, json.RawMessage) (string, error) {
				return "sensitive output", secret
			}
			cfg := agent.Config{Provider: agent.Provider{Tools: []agent.Tool{tool}}}
			script := []string{answer, pending, answer}
			if reason == "context_error" {
				var turns atomic.Int32
				cfg.ResolveContext = func(context.Context, string, string) (json.RawMessage, error) {
					if turns.Add(1) == 2 {
						return nil, secret
					}
					return json.RawMessage("{}"), nil
				}
				script = []string{answer, answer}
			}
			f := start(t, cfg, script...)
			id := f.step(message("", "committed")).ConversationId
			got := f.step(message(id, "discard"))
			if got.GetStop().GetReason() != reason || strings.Contains(got.String(), "sensitive") {
				t.Fatal(got)
			}
			if got := f.step(message(id, "retry")); got.GetAnswer() != "done" {
				t.Fatal(got)
			}
			if in := f.lastInput(); len(in) != 3 || strings.Contains(fmt.Sprint(in), "discard") {
				t.Fatal(in)
			}
		})
	}
}

func TestMandatoryEffects(t *testing.T) {
	cfg := agent.Config{Provider: agent.Provider{Endpoint: "https://example.org/v1/responses", Model: "synthetic"}}
	tool := echoTool()
	noEffects := agent.Tool{Name: tool.Name, Parameters: tool.Parameters, Handler: tool.Handler}
	tool.Effects = agent.Mutating
	external := tool
	external.Handler = nil
	external.Idempotency = func(context.Context, agent.Execution, json.RawMessage, func() (string, error)) (string, error) {
		return "cached", nil
	}
	for name, invalid := range map[string]agent.Tool{"no effects": noEffects, "missing wrapper": tool, "external mutation": external} {
		cfg.Provider.Tools = []agent.Tool{invalid}
		if _, err := agent.New(cfg); err == nil {
			t.Errorf("%s accepted", name)
		}
	}
}

func TestMutationUsesAdopterIdempotency(t *testing.T) {
	var mutations, wrappers atomic.Int32
	tool := echoTool()
	tool.Effects = agent.Mutating
	tool.Handler = func(context.Context, agent.Execution, json.RawMessage) (string, error) {
		mutations.Add(1)
		return "applied", nil
	}
	// The scripted calls represent one logical operation with different call IDs.
	tool.Idempotency = func(_ context.Context, _ agent.Execution, _ json.RawMessage, apply func() (string, error)) (string, error) {
		if wrappers.Add(1) == 1 {
			return apply()
		}
		return "already done", nil
	}
	cfg := agent.Config{Provider: agent.Provider{Tools: []agent.Tool{tool}}}
	f := start(t, cfg, pending, strings.Replace(pending, "call-1", "call-2", 1), answer)
	if got := f.step(message("", "submit")); got.GetAnswer() != "done" || mutations.Load() != 1 || wrappers.Load() != 2 {
		t.Fatalf("response %v, mutations %d, wrappers %d", got, mutations.Load(), wrappers.Load())
	}
	if in := f.lastInput(); len(in) != 7 || in[3]["output"] != "applied" || in[6]["output"] != "already done" {
		t.Fatal(in)
	}
}

func TestPrivateSchemaAndRegistration(t *testing.T) {
	cfg := agent.Config{Provider: agent.Provider{Endpoint: "https://example.invalid/v1/responses", Model: "test"}}
	for _, schema := range []string{`{"type":"object","properties":{"text":{"type":"bogus"}}}`, `{"type":"object","$ref":"https://untrusted.invalid/schema.json"}`} {
		tool := echoTool()
		tool.Parameters = json.RawMessage(schema)
		cfg.Provider.Tools = []agent.Tool{tool}
		if _, err := agent.New(cfg); err == nil {
			t.Fatal("invalid or external schema accepted")
		}
	}
	cfg.Provider.Tools = []agent.Tool{echoTool(), echoTool()}
	if _, err := agent.New(cfg); err == nil {
		t.Fatal("duplicate tool names accepted")
	}
}

func TestNestedOptionalFilters(t *testing.T) {
	tool := echoTool()
	tool.Parameters = json.RawMessage(`{"type":"object","required":["text","filters"],"properties":{"text":{"type":"string"},"filters":{"type":["object","null"],"required":["product"],"properties":{"product":{"type":"string","enum":["loan","card"]}},"additionalProperties":false}},"additionalProperties":false}`)
	cfg := agent.Config{Provider: agent.Provider{Tools: []agent.Tool{tool}}}
	valid := strings.Replace(pending, `hello\"`, `hello\",\"filters\":{\"product\":\"loan\"}`, 1)
	if valid == pending {
		t.Fatal("invalid fixture")
	}
	invalid := strings.Replace(valid, "loan", "unexpected", 1)
	omitted := strings.Replace(pending, `hello\"`, `hello\",\"filters\":null`, 1)
	f := start(t, cfg, omitted, answer, valid, answer, invalid)
	for range 2 {
		if got := f.step(message("", "ok")); got.GetAnswer() != "done" {
			t.Fatal(got)
		}
	}
	if got := f.step(message("", "bad")); got.GetStop().GetReason() != "invalid_tool" {
		t.Fatal(got)
	}
}

func TestDispatchOnlyValidatedJSON(t *testing.T) {
	tool := echoTool()
	tool.Handler = nil
	tool.Parameters = json.RawMessage(`{"type":"object","required":["filters"],"properties":{"filters":{"type":"object","additionalProperties":false}},"additionalProperties":false}`)
	args := `{"filters":{"unvalidated":true},"filters":{}}`
	call, _ := json.Marshal(map[string]string{"type": "function_call", "name": "echo", "call_id": "c", "arguments": args})
	f := start(t, agent.Config{Provider: agent.Provider{Tools: []agent.Tool{tool}}}, string(call))
	r := f.step(message("", "search"))
	if r.GetCall().GetArguments() != `{"filters":{}}` {
		t.Fatalf("expected only the validated object, got %s", r)
	}
}

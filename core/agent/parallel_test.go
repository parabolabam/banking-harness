package agent_test

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/parabolabam/banking-harness/core/agent"
)

func batch(names ...string) string {
	var calls []string
	for i, name := range names {
		calls = append(calls, fmt.Sprintf(`{"type":"function_call","name":%q,"call_id":"id%d","arguments":"{\"text\":\"%d\"}"}`, name, i, i))
	}
	return strings.Join(calls, ",")
}

func TestParallelSegments(t *testing.T) {
	read := echoTool()
	read.Parallel = true
	ready := make(chan struct{})
	var completed atomic.Int32
	read.Handler = func(ctx context.Context, _ agent.Execution, raw json.RawMessage) (string, error) {
		var args struct{ Text string }
		if err := json.Unmarshal(raw, &args); err != nil {
			return "", err
		}
		switch args.Text {
		case "0":
			select {
			case <-ready:
			case <-ctx.Done():
				return "", ctx.Err()
			}
		case "1":
			close(ready)
		case "3":
			if completed.Load() != 3 {
				return "", errors.New("ran before barrier")
			}
		}
		completed.Add(1)
		return args.Text, nil
	}
	serial := echoTool()
	serial.Name = "barrier"
	serial.Handler = func(context.Context, agent.Execution, json.RawMessage) (string, error) {
		if completed.Add(1) != 3 {
			return "", errors.New("overlapped reads")
		}
		return "2", nil
	}
	cfg := agent.Config{Provider: agent.Provider{Tools: []agent.Tool{read, serial}}}
	f := start(t, cfg, batch("echo", "echo", "barrier", "echo"), answer)
	if r := f.step(message("", "parallel")); r.GetAnswer() != "done" {
		t.Fatal(r)
	}
	input := f.lastInput()
	if len(input) != 9 {
		t.Fatal(input)
	}
	for i, r := range input[5:] {
		if r["output"] != fmt.Sprint(i) || r["call_id"] != fmt.Sprintf("id%d", i) {
			t.Fatal(input)
		}
	}
}

func TestBatchGuardBeforeDispatch(t *testing.T) {
	var count atomic.Int32
	tool := echoTool()
	tool.Parallel = true
	tool.Handler = func(context.Context, agent.Execution, json.RawMessage) (string, error) {
		count.Add(1)
		return "ok", nil
	}
	for _, tc := range []struct {
		calls, reason string
		limit         int
	}{
		{batch("echo", "unknown"), "invalid_tool", 2},
		{batch("echo", "echo"), "tool_limit", 1},
	} {
		f := start(t, agent.Config{Provider: agent.Provider{Tools: []agent.Tool{tool}}, MaxToolCalls: tc.limit}, tc.calls)
		if r := f.step(message("", "guard")); r.GetStop().GetReason() != tc.reason || count.Load() != 0 {
			t.Fatal(r)
		}
	}
}

func TestLocalDeadline(t *testing.T) {
	tool := echoTool()
	tool.Handler = func(ctx context.Context, _ agent.Execution, _ json.RawMessage) (string, error) {
		<-ctx.Done()
		return "", ctx.Err()
	}
	f := start(t, agent.Config{Provider: agent.Provider{Tools: []agent.Tool{tool}}, Timeout: 300 * time.Millisecond}, pending)
	if r := f.step(message("", "cancel")); r.GetStop().GetReason() != "deadline" || f.calls.Load() != 1 {
		t.Fatal(r)
	}
}

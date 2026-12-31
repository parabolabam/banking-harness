package main

import (
	"encoding/json"
	"fmt"
	"math"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	v1 "github.com/parabolabam/banking-harness/core/api/v1"
)

const fixture = `{
 "instructions":"fixed policy",
 "tools":[{"name":"lookup","description":"Get value","parameters":{"type":"object","additionalProperties":false}}],
 "effects":{"lookup":"write"},
 "harness":{"timeout_seconds":60,"max_iterations":5,"max_tool_calls":5,"max_tool_corrections":1,"max_retries":0,
  "max_output_retries":1,"max_output_tokens":100,"tolerant":true,"reasoning_effort":"low",
  "prices":{"input":1,"cached_input":0.5,"output":2}},
 "history":[{"role":"assistant","content":"welcome"}]
}`

func writeConfig(t *testing.T, data string) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), "trial.json")
	if err := os.WriteFile(path, []byte(data), 0600); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestToolBoundary(t *testing.T) {
	for _, raw := range []string{
		strings.Replace(fixture, `{"lookup":"write"}`, `{}`, 1),
		strings.Replace(fixture, `{"lookup":"write"}`, `{"lookup":"write","extra":"read"}`, 1),
		strings.Replace(fixture, `{"lookup":"write"}`, `{"lookup":"generic"}`, 1),
		strings.Replace(fixture, `"name":"lookup"`, `"name":"deposit"`, 1),
		strings.Replace(fixture, `"name":"lookup"`, `"name":"lookup","effects":"read"`, 1),
	} {
		if _, err := trial(writeConfig(t, raw), "https://example.invalid/v1/responses", "synthetic", ""); err == nil {
			t.Fatal("accepted unreviewed tool")
		}
	}
}

func TestExplicitSettings(t *testing.T) {
	for old, replacement := range map[string]string{
		`"timeout_seconds":60,`:   ``,
		`"max_iterations":5`:      `"max_iterations":0`,
		`"max_tool_calls":5`:      `"max_tool_calls":-1`,
		`"max_output_tokens":100`: `"max_output_tokens":0`,
		`"max_retries":0`:         `"max_retries":-1`,
		`"cached_input":0.5`:      `"cached_input":3`,
		`"tolerant":true`:         `"lenient":true`,
	} {
		if !strings.Contains(fixture, old) {
			t.Fatal(old)
		}
		raw := strings.Replace(fixture, old, replacement, 1)
		if _, err := trial(writeConfig(t, raw), "https://example.invalid/v1/responses", "synthetic", ""); err == nil {
			t.Errorf("accepted %s", replacement)
		}
	}
}

func TestTrial(t *testing.T) {
	endpoint := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var request struct {
			Model, Instructions string
			MaxOutputTokens     int `json:"max_output_tokens"`
			Reasoning           struct{ Effort string }
			Tools               []struct{ Name string }
			Input               []struct{ Role, Content, Output string }
		}
		if err := json.NewDecoder(r.Body).Decode(&request); err != nil {
			t.Error(err)
			return
		}
		if request.Model != "synthetic" || request.MaxOutputTokens != 100 || request.Reasoning.Effort != "low" || request.Instructions != "fixed policy" || len(request.Tools) != 1 || request.Tools[0].Name != "lookup" || len(request.Input) < 2 || request.Input[0].Content != "welcome" || request.Input[1].Content != "question" {
			t.Error("missing trial inputs")
			return
		}
		if len(request.Input) == 2 {
			fmt.Fprint(w, `{"output":[{"type":"function_call","call_id":"k","name":"lookup","arguments":"{}"}],"usage":{"input_tokens":1000,"output_tokens":100,"input_tokens_details":{"cached_tokens":400}}}`)
			return
		}
		if len(request.Input) != 4 || request.Input[3].Output != "value" {
			t.Error("bad tool replay")
			return
		}
		fmt.Fprint(w, `{"output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":"answer"}]}]}`)
	}))
	defer endpoint.Close()
	svc, err := trial(writeConfig(t, fixture), endpoint.URL+"/v1/responses", "synthetic", "")
	if err != nil {
		t.Fatal(err)
	}
	first, err := svc.Step(t.Context(), &v1.StepRequest{Input: &v1.StepRequest_Message{Message: "question"}})
	if err != nil || first.GetCall().GetCallId() != "k" {
		t.Fatal(first, err)
	}
	// 600 fresh, 400 cached and 100 output tokens.
	if cost := first.GetUsage().GetCostUsd(); math.Abs(cost-0.001) > 1e-12 {
		t.Fatal("cost", cost)
	}
	last, err := svc.Step(t.Context(), &v1.StepRequest{ConversationId: first.ConversationId, ExecutionId: first.ExecutionId, Input: &v1.StepRequest_Result{Result: &v1.ToolResult{CallId: "k", Output: "value"}}})
	if err != nil || last.GetAnswer() != "answer" {
		t.Fatal(last, err)
	}
}

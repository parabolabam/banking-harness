package agent

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"strings"
)

type Provider struct {
	Endpoint, APIKey, Model, Instructions string
	Tools                                 []Tool
}

// Only the name, description and parameter schema reach the model.
type Tool struct {
	Name        string                      `json:"name"`
	Description string                      `json:"description,omitempty"`
	Parameters  json.RawMessage             `json:"parameters"`
	Validate    func(json.RawMessage) error `json:"-"`
	Effects     Effect                      `json:"-"`
	Handler     Handler                     `json:"-"`
	Idempotency Idempotency                 `json:"-"`
	Parallel    bool                        `json:"-"`
}

type Tokens struct{ Input, Output int64 }

type FunctionCall struct{ CallID, Name, Arguments string }

type Reply struct {
	Items  []json.RawMessage
	Answer string
	Calls  []FunctionCall
	Usage  *Tokens
}

var (
	errRequest = errors.New("responses request failed")
	errOutput  = errors.New("invalid or unsupported responses output")
)

// Generate makes one request within the caller's execution deadline. Never
// propagate provider bodies, URLs or HTTP error details to callers.
func (p Provider) Generate(ctx context.Context, input []json.RawMessage) (Reply, error) {
	type function struct {
		Type   string `json:"type"`
		Strict bool   `json:"strict"` // Keep optional fields optional. Validate in the harness.
		Tool
	}
	tools := make([]function, 0, len(p.Tools))
	// An external continuation can represent just one pending call.
	allLocal, anyParallel := true, false
	for _, t := range p.Tools {
		allLocal = allLocal && t.Handler != nil
		anyParallel = anyParallel || t.Parallel
		tools = append(tools, function{Type: "function", Strict: false, Tool: t})
	}
	parallel := allLocal && anyParallel
	payload, err := json.Marshal(map[string]any{
		"model": p.Model, "instructions": p.Instructions, "input": input,
		"store": false, "parallel_tool_calls": parallel, "tools": tools,
		"include": []string{"reasoning.encrypted_content"},
	})
	if err != nil {
		return Reply{}, errRequest
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, p.Endpoint, bytes.NewReader(payload))
	if err != nil {
		return Reply{}, errRequest
	}
	req.Header.Set("Content-Type", "application/json")
	if p.APIKey != "" {
		req.Header.Set("Authorization", "Bearer "+p.APIKey)
	}
	client := http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	res, err := client.Do(req)
	if err != nil {
		if ctx.Err() != nil {
			return Reply{}, ctx.Err()
		}
		return Reply{}, errRequest
	}
	defer res.Body.Close()
	const maxBody = 4 << 20
	data, err := io.ReadAll(io.LimitReader(res.Body, maxBody+1))
	if err != nil || len(data) > maxBody {
		return Reply{}, errRequest
	}
	return decodeResponse(data, res.StatusCode == http.StatusOK, parallel)
}

func decodeResponse(data []byte, success, parallel bool) (Reply, error) {
	var envelope struct {
		Status string
		Output []json.RawMessage
		Error  json.RawMessage
		Usage  *struct {
			Input  *int64 `json:"input_tokens"`
			Output *int64 `json:"output_tokens"`
		}
	}
	err := json.Unmarshal(data, &envelope)
	var result Reply
	if u := envelope.Usage; u != nil && u.Input != nil && u.Output != nil && *u.Input >= 0 && *u.Output >= 0 {
		result.Usage = &Tokens{*u.Input, *u.Output}
	}
	if !success {
		return result, errRequest
	}
	if err != nil || len(envelope.Output) == 0 || (envelope.Status != "" && envelope.Status != "completed") || (envelope.Error != nil && string(envelope.Error) != "null") {
		return result, errOutput
	}

	// A malformed suffix invalidates the whole batch. Do not expose any
	// calls or replay items until every item has been checked.
	var calls []FunctionCall
	seen := make(map[string]bool)
	for i, raw := range envelope.Output {
		var item struct {
			Type, Status, Role, Name, Arguments string
			CallID                              string `json:"call_id"`
			Encrypted                           string `json:"encrypted_content"`
			Content                             []struct{ Type, Text string }
		}
		if json.Unmarshal(raw, &item) != nil || (item.Status != "" && item.Status != "completed") {
			return result, errOutput
		}
		switch item.Type {
		case "reasoning":
			if len(calls) > 0 || i == len(envelope.Output)-1 || strings.TrimSpace(item.Encrypted) == "" {
				return result, errOutput
			}
		case "function_call":
			if strings.TrimSpace(item.CallID) == "" || strings.TrimSpace(item.Name) == "" || strings.TrimSpace(item.Arguments) == "" {
				return result, errOutput
			}
			if seen[item.CallID] || (!parallel && len(calls) > 0) {
				return result, errOutput
			}
			seen[item.CallID] = true
			calls = append(calls, FunctionCall{item.CallID, item.Name, item.Arguments})
		case "message":
			if len(calls) > 0 || i != len(envelope.Output)-1 || item.Role != "assistant" {
				return result, errOutput
			}
			var answer strings.Builder
			for _, part := range item.Content {
				if part.Type != "output_text" || part.Text == "" {
					return result, errOutput
				}
				answer.WriteString(part.Text)
			}
			if strings.TrimSpace(answer.String()) == "" {
				return result, errOutput
			}
			result.Answer = answer.String()
		default:
			return result, errOutput
		}
	}
	result.Calls = calls
	result.Items = envelope.Output
	return result, nil
}

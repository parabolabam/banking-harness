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

// Validate stays local. Only the schema and description cross the HTTP boundary.
type Tool struct {
	Name        string                      `json:"name"`
	Description string                      `json:"description,omitempty"`
	Parameters  json.RawMessage             `json:"parameters"`
	Validate    func(json.RawMessage) error `json:"-"`
}

type Tokens struct{ Input, Output int64 }

type Reply struct {
	Items                           []json.RawMessage
	Answer, CallID, Name, Arguments string
	Usage                           *Tokens
}

var (
	errRequest = errors.New("responses request failed")
	errOutput  = errors.New("invalid or unsupported responses output")
)

// Generate makes one request within the caller's execution deadline. Never
// propagate provider bodies, URLs or HTTP error details to callers.
func (p Provider) Generate(ctx context.Context, input []json.RawMessage) (Reply, error) {
	type function struct {
		Type string `json:"type"`
		Tool
	}
	tools := make([]function, 0, len(p.Tools))
	for _, t := range p.Tools {
		tools = append(tools, function{"function", t})
	}
	payload, err := json.Marshal(map[string]any{
		"model": p.Model, "instructions": p.Instructions, "input": input,
		"store": false, "parallel_tool_calls": false, "tools": tools,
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
	return decodeResponse(data, res.StatusCode == http.StatusOK)
}

func decodeResponse(data []byte, success bool) (Reply, error) {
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

	// Preserve raw replayable items, including opaque reasoning. Only one
	// actionable output can be represented by a serial Step response.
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
		if i < len(envelope.Output)-1 {
			if item.Type != "reasoning" || item.Encrypted == "" {
				return result, errOutput
			}
			continue
		}
		switch item.Type {
		case "function_call":
			if strings.TrimSpace(item.CallID) == "" || strings.TrimSpace(item.Name) == "" || item.Arguments == "" {
				return result, errOutput
			}
			result.CallID, result.Name, result.Arguments = item.CallID, item.Name, item.Arguments
		case "message":
			if item.Role != "assistant" {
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
	result.Items = envelope.Output
	return result, nil
}

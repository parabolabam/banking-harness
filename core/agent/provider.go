package agent

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"strings"
	"unicode"
	"unicode/utf8"
)

// Final messages have one public field. Native calls retain their tool schemas.
const messageFormat = `{"format":{"type":"json_schema","name":"assistant_message","strict":true,
 "schema":{"type":"object","properties":{"message":{"type":"string"}},
 "required":["message"],"additionalProperties":false}}}`

type Provider struct {
	// Zero leaves the corresponding limit unset. Request size covers the
	// serialized JSON body, including replay history, instructions and tools.
	MaxOutputTokens                       int
	MaxRequestBytes                       int
	Endpoint, APIKey, Model, Instructions string
	Tools                                 []Tool
}

// Tool exposes only its function declaration to the model.
// Set Strict only for closed schemas with every property required.
// The harness still validates arguments locally.
type Tool struct {
	Name        string                                                  `json:"name"`
	Description string                                                  `json:"description,omitempty"`
	Parameters  json.RawMessage                                         `json:"parameters"`
	Strict      bool                                                    `json:"strict"`
	Validate    func(json.RawMessage) error                             `json:"-"`
	Authorize   func(context.Context, Execution, json.RawMessage) error `json:"-"`
	Effects     Effect                                                  `json:"-"`
	Handler     Handler                                                 `json:"-"`
	Idempotency Idempotency                                             `json:"-"`
	Parallel    bool                                                    `json:"-"`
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
	// ErrRequestLimit indicates the request was rejected before any network I/O.
	ErrRequestLimit = errors.New("responses request exceeds configured byte limit")
	errRequest      = errors.New("responses request failed")
	errOutput       = errors.New("invalid or unsupported responses output")
)

// Generate makes one request within the caller's execution deadline. Never
// propagate provider bodies, URLs or HTTP error details to callers.
func (p Provider) Generate(ctx context.Context, input []json.RawMessage) (Reply, error) {
	if p.MaxOutputTokens < 0 || p.MaxRequestBytes < 0 {
		return Reply{}, errRequest
	}
	type function struct {
		Type string `json:"type"`
		Tool
	}
	tools := make([]function, 0, len(p.Tools))
	// An external continuation can represent just one pending call.
	allLocal, anyParallel := true, false
	for _, t := range p.Tools {
		allLocal = allLocal && t.Handler != nil
		anyParallel = anyParallel || t.Parallel
		tools = append(tools, function{Type: "function", Tool: t})
	}
	parallel := allLocal && anyParallel
	body := map[string]any{
		"model": p.Model, "instructions": p.Instructions, "input": input,
		"text": json.RawMessage(messageFormat), "store": false, "parallel_tool_calls": parallel, "tools": tools,
		"include": []string{"reasoning.encrypted_content"},
	}
	if p.MaxOutputTokens > 0 {
		body["max_output_tokens"] = p.MaxOutputTokens
	}
	payload, err := json.Marshal(body)
	if err != nil {
		return Reply{}, errRequest
	}
	if p.MaxRequestBytes > 0 && len(payload) > p.MaxRequestBytes {
		return Reply{}, ErrRequestLimit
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

// Go's struct decoder silently accepts duplicate keys, including case
// variants. Reject ambiguous envelopes and items before dispatch or replay.
// Nested argument validation belongs to the tool registry.
func uniqueFields(raw []byte) bool {
	d := json.NewDecoder(bytes.NewReader(raw))
	tok, err := d.Token()
	if err != nil || tok != json.Delim('{') {
		return false
	}
	seen := make(map[string]bool)
	var value json.RawMessage
	for d.More() {
		field, err := d.Token()
		key, ok := field.(string)
		// Match encoding/json field aliases, including Unicode simple folds.
		key = strings.Map(func(r rune) rune {
			for {
				next := unicode.SimpleFold(r)
				if next <= r {
					return next
				}
				r = next
			}
		}, key)
		if err != nil || !ok || seen[key] || d.Decode(&value) != nil {
			return false
		}
		seen[key] = true
	}
	return true
}

func invalidIDRune(r rune) bool {
	return unicode.IsSpace(r) || unicode.IsControl(r) || r == utf8.RuneError
}

func decodeResponse(data []byte, success, parallel bool) (Reply, error) {
	var envelope struct {
		Status string
		Output []json.RawMessage
		Error  json.RawMessage
		Usage  json.RawMessage
	}
	err := json.Unmarshal(data, &envelope)
	var result Reply
	invalid := errOutput
	if !success {
		invalid = errRequest
	}
	if !utf8.Valid(data) || !uniqueFields(data) {
		return result, invalid
	}
	if raw := envelope.Usage; raw != nil && string(raw) != "null" {
		var u struct {
			Input  *int64 `json:"input_tokens"`
			Output *int64 `json:"output_tokens"`
		}
		if !uniqueFields(raw) || json.Unmarshal(raw, &u) != nil {
			return result, invalid
		}
		if u.Input != nil && u.Output != nil && *u.Input >= 0 && *u.Output >= 0 {
			result.Usage = &Tokens{*u.Input, *u.Output}
		}
	}
	if !success {
		return result, errRequest
	}
	if err != nil || len(envelope.Output) == 0 ||
		(envelope.Status != "" && envelope.Status != "completed") ||
		(envelope.Error != nil && string(envelope.Error) != "null") {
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
			Content                             []json.RawMessage
			Phase                               *string
		}
		if json.Unmarshal(raw, &item) != nil || !uniqueFields(raw) || (item.Status != "" && item.Status != "completed") {
			return result, errOutput
		}
		if item.Phase != nil && (item.Type != "message" || (*item.Phase != "commentary" && *item.Phase != "final_answer")) {
			return result, errOutput
		}
		switch item.Type {
		case "reasoning":
			if len(calls) > 0 || i == len(envelope.Output)-1 || strings.TrimSpace(item.Encrypted) == "" || item.CallID != "" {
				return result, errOutput
			}
		case "function_call":
			if item.CallID == "" || strings.IndexFunc(item.CallID, invalidIDRune) >= 0 ||
				item.Content != nil || item.Role != "" ||
				strings.TrimSpace(item.Name) == "" || strings.TrimSpace(item.Arguments) == "" {
				return result, errOutput
			}
			if seen[item.CallID] || (!parallel && len(calls) > 0) {
				return result, errOutput
			}
			seen[item.CallID] = true
			calls = append(calls, FunctionCall{item.CallID, item.Name, item.Arguments})
		case "message":
			// Intermediate messages are replayed intact and never returned as answers.
			commentary := item.Phase != nil && *item.Phase == "commentary"
			last := i == len(envelope.Output)-1
			if len(calls) > 0 || commentary == last || item.Role != "assistant" ||
				item.CallID != "" || item.Arguments != "" {
				return result, errOutput
			}
			var answer strings.Builder
			for _, content := range item.Content {
				var part struct{ Type, Text string }
				if !uniqueFields(content) || json.Unmarshal(content, &part) != nil || part.Type != "output_text" || part.Text == "" {
					return result, errOutput
				}
				answer.WriteString(part.Text)
			}
			if strings.TrimSpace(answer.String()) == "" {
				return result, errOutput
			}
			if !commentary {
				raw := []byte(answer.String())
				var fields map[string]string
				if !uniqueFields(raw) || json.Unmarshal(raw, &fields) != nil ||
					len(fields) != 1 || strings.TrimSpace(fields["message"]) == "" {
					return result, errOutput
				}
				result.Answer = fields["message"]
			}
		default:
			return result, errOutput
		}
	}
	result.Calls = calls
	result.Items = envelope.Output
	return result, nil
}

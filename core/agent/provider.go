package agent

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"math"
	"math/rand/v2"
	"net/http"
	"strconv"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"
)

type Provider struct {
	// Zero leaves the corresponding limit unset. Request size covers the
	// serialized JSON body, including replay history, instructions and tools.
	MaxOutputTokens int
	MaxRequestBytes int
	// MaxRetries repeats an identical request after a rate limit, a server
	// error or a transport failure. Zero disables retries.
	MaxRetries int
	// MaxOutputRetries asks again after a malformed, empty or truncated reply.
	// Nothing from such a reply was dispatched. Its usage still counts.
	MaxOutputRetries int
	// Tolerant accepts reply shapes common among open-weight providers. It
	// replays reasoning without encrypted content. It keeps the first call of a
	// batch that the registry cannot run and drops the rest from the transcript.
	Tolerant bool
	// ReasoningEffort is passed to the provider unchanged. Empty omits it.
	ReasoningEffort                       string
	Endpoint, APIKey, Model, Instructions string
	Tools                                 []Tool

	retryDelay time.Duration // First backoff step. Zero selects the default.
}

// Only the name, description and parameter schema reach the model.
type Tool struct {
	Name        string                                                  `json:"name"`
	Description string                                                  `json:"description,omitempty"`
	Parameters  json.RawMessage                                         `json:"parameters"`
	Validate    func(json.RawMessage) error                             `json:"-"`
	Authorize   func(context.Context, Execution, json.RawMessage) error `json:"-"`
	Effects     Effect                                                  `json:"-"`
	Handler     Handler                                                 `json:"-"`
	Idempotency Idempotency                                             `json:"-"`
	// OwnerDeduplicates registers an external mutation. The caller that runs
	// the tool promises to apply each execution and call ID at most once.
	OwnerDeduplicates bool `json:"-"`
	Parallel          bool `json:"-"`
}

type Tokens struct{ Input, Output int64 }

type FunctionCall struct{ CallID, Name, Arguments string }

type Reply struct {
	Items  []json.RawMessage
	Answer string
	Calls  []FunctionCall
	Usage  *Tokens
	// CachedInput is the part of Usage.Input served from the provider cache.
	CachedInput int64
	// UncertainCharge reports a failed attempt that the provider may have billed.
	UncertainCharge bool
}

var (
	// ErrRequestLimit indicates the request was rejected before any network I/O.
	ErrRequestLimit = errors.New("responses request exceeds configured byte limit")
	errRequest      = errors.New("responses request failed")
	errOutput       = errors.New("invalid or unsupported responses output")
)

// Generate obtains one reply within the caller's execution deadline. Never
// propagate provider bodies, URLs or HTTP error details to callers.
func (p Provider) Generate(ctx context.Context, input []json.RawMessage) (Reply, error) {
	if p.MaxOutputTokens < 0 || p.MaxRequestBytes < 0 || p.MaxRetries < 0 || p.MaxOutputRetries < 0 {
		return Reply{}, errRequest
	}
	type function struct {
		Type   string `json:"type"`
		Strict bool   `json:"strict"` // Registration checks the schema. The harness validates again.
		Tool
	}
	tools := make([]function, 0, len(p.Tools))
	// An external continuation can represent just one pending call.
	allLocal, anyParallel := true, false
	for _, t := range p.Tools {
		allLocal = allLocal && t.Handler != nil
		anyParallel = anyParallel || t.Parallel
		tools = append(tools, function{Type: "function", Strict: true, Tool: t})
	}
	parallel := allLocal && anyParallel
	body := map[string]any{
		"model": p.Model, "instructions": p.Instructions, "input": input,
		"store": false, "parallel_tool_calls": parallel, "tools": tools,
		"include": []string{"reasoning.encrypted_content"},
	}
	if p.MaxOutputTokens > 0 {
		body["max_output_tokens"] = p.MaxOutputTokens
	}
	if p.ReasoningEffort != "" {
		body["reasoning"] = map[string]string{"effort": p.ReasoningEffort}
	}
	payload, err := json.Marshal(body)
	if err != nil {
		return Reply{}, errRequest
	}
	if p.MaxRequestBytes > 0 && len(payload) > p.MaxRequestBytes {
		return Reply{}, ErrRequestLimit
	}
	var spent Reply // Usage of discarded attempts.
	for retries, asks := 0, 0; ; {
		reply, wait, err := p.send(ctx, payload, parallel)
		spent.addUsage(reply)
		again := false
		if errors.Is(err, errOutput) {
			again = asks < p.MaxOutputRetries
			asks++
		} else if wait >= 0 {
			again = retries < p.MaxRetries
			retries++
		}
		if !again || !pause(ctx, max(wait, p.backoff(retries+asks-1))) {
			reply.Usage, reply.CachedInput, reply.UncertainCharge = spent.Usage, spent.CachedInput, spent.UncertainCharge
			return reply, err
		}
	}
}

// addUsage accumulates the reported tokens of one attempt. A reply without
// usage leaves the charge uncertain unless the provider rejected the request.
func (r *Reply) addUsage(attempt Reply) {
	r.UncertainCharge = r.UncertainCharge || attempt.UncertainCharge
	if attempt.Usage == nil {
		return
	}
	if r.Usage == nil {
		r.Usage = new(Tokens)
	}
	if r.Usage.Input > math.MaxInt64-attempt.Usage.Input || r.Usage.Output > math.MaxInt64-attempt.Usage.Output {
		r.UncertainCharge = true
		return
	}
	r.Usage.Input += attempt.Usage.Input
	r.Usage.Output += attempt.Usage.Output
	r.CachedInput += attempt.CachedInput
}

// backoff doubles from one second up to 30 seconds with jitter.
func (p Provider) backoff(attempt int) time.Duration {
	step := p.retryDelay
	if step == 0 {
		step = time.Second
	}
	step = min(step<<min(attempt, 5), 30*time.Second)
	return step/2 + rand.N(step/2+1)
}

// pause reports false if the deadline would pass before the wait ends.
func pause(ctx context.Context, wait time.Duration) bool {
	if deadline, ok := ctx.Deadline(); ok && time.Until(deadline) <= wait {
		return false
	}
	timer := time.NewTimer(wait)
	defer timer.Stop()
	select {
	case <-ctx.Done():
		return false
	case <-timer.C:
		return true
	}
}

// send makes one attempt. A negative wait marks a final outcome. Otherwise the
// request can be repeated after at least that delay.
func (p Provider) send(ctx context.Context, payload []byte, parallel bool) (Reply, time.Duration, error) {
	const final = time.Duration(-1)
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, p.Endpoint, bytes.NewReader(payload))
	if err != nil {
		return Reply{}, final, errRequest
	}
	req.Header.Set("Content-Type", "application/json")
	if p.APIKey != "" {
		req.Header.Set("Authorization", "Bearer "+p.APIKey)
	}
	client := http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	res, err := client.Do(req)
	if err != nil {
		if ctx.Err() != nil {
			return Reply{}, final, ctx.Err()
		}
		return Reply{UncertainCharge: true}, 0, errRequest
	}
	defer res.Body.Close()
	const maxBody = 4 << 20
	data, err := io.ReadAll(io.LimitReader(res.Body, maxBody+1))
	if len(data) > maxBody {
		return Reply{}, final, errRequest
	}
	if err != nil {
		if ctx.Err() != nil {
			return Reply{}, final, errRequest
		}
		return Reply{UncertainCharge: true}, 0, errRequest
	}
	reply, err := decodeResponse(data, res.StatusCode == http.StatusOK, parallel, p.Tolerant)
	if res.StatusCode != http.StatusTooManyRequests && res.StatusCode < 500 {
		reply.UncertainCharge = res.StatusCode == http.StatusOK && reply.Usage == nil
		return reply, final, err
	}
	// The provider rejects 429 and 503 before inference. Others may be billed.
	reply.UncertainCharge = reply.Usage == nil && res.StatusCode != http.StatusTooManyRequests && res.StatusCode != http.StatusServiceUnavailable
	seconds, _ := strconv.Atoi(res.Header.Get("Retry-After"))
	return reply, time.Duration(max(seconds, 0)) * time.Second, err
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

func decodeResponse(data []byte, success, parallel, tolerant bool) (Reply, error) {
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
			Input   *int64          `json:"input_tokens"`
			Output  *int64          `json:"output_tokens"`
			Details json.RawMessage `json:"input_tokens_details"`
		}
		if !uniqueFields(raw) || json.Unmarshal(raw, &u) != nil {
			return result, invalid
		}
		var details struct {
			Cached int64 `json:"cached_tokens"`
		}
		if u.Details != nil && string(u.Details) != "null" &&
			(!uniqueFields(u.Details) || json.Unmarshal(u.Details, &details) != nil) {
			return result, invalid
		}
		if u.Input != nil && u.Output != nil && *u.Input >= 0 && *u.Output >= 0 &&
			details.Cached >= 0 && details.Cached <= *u.Input {
			result.Usage = &Tokens{*u.Input, *u.Output}
			result.CachedInput = details.Cached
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
	last := len(envelope.Output) - 1
	var tail struct{ Type string }
	endsWithCall := json.Unmarshal(envelope.Output[last], &tail) == nil && tail.Type == "function_call"
	items := make([]json.RawMessage, 0, len(envelope.Output))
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
			if len(calls) > 0 || i == last || (strings.TrimSpace(item.Encrypted) == "" && !tolerant) || item.CallID != "" {
				return result, errOutput
			}
		case "function_call":
			if item.CallID == "" || strings.IndexFunc(item.CallID, invalidIDRune) >= 0 ||
				item.Content != nil || item.Role != "" ||
				strings.TrimSpace(item.Name) == "" || strings.TrimSpace(item.Arguments) == "" {
				return result, errOutput
			}
			if !parallel && len(calls) > 0 && tolerant {
				continue
			}
			if seen[item.CallID] || (!parallel && len(calls) > 0) {
				return result, errOutput
			}
			seen[item.CallID] = true
			calls = append(calls, FunctionCall{item.CallID, item.Name, item.Arguments})
		case "message":
			// Intermediate messages are replayed intact and never returned as answers.
			// Many providers omit the phase. Text before a call is commentary.
			unmarked := item.Phase == nil && i < last && endsWithCall
			commentary := unmarked || item.Phase != nil && *item.Phase == "commentary"
			if len(calls) > 0 || commentary == (i == last) || item.Role != "assistant" ||
				item.CallID != "" || item.Arguments != "" {
				return result, errOutput
			}
			var answer strings.Builder
			for _, content := range item.Content {
				var part struct{ Type, Text string }
				if !uniqueFields(content) || json.Unmarshal(content, &part) != nil || part.Type != "output_text" || (part.Text == "" && !unmarked) {
					return result, errOutput
				}
				answer.WriteString(part.Text)
			}
			if strings.TrimSpace(answer.String()) == "" {
				if unmarked {
					continue // Blank text carries nothing and can fail on replay.
				}
				return result, errOutput
			}
			if !commentary {
				result.Answer = answer.String()
			}
		default:
			return result, errOutput
		}
		items = append(items, raw)
	}
	result.Calls = calls
	result.Items = items
	return result, nil
}

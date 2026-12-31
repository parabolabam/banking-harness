package agent

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"sync"

	"github.com/santhosh-tekuri/jsonschema/v6"
)

// ErrOutcomeUnknown signals that a mutation may have committed. The caller
// must reconcile with the bank before deciding how to proceed.
var ErrOutcomeUnknown = errors.New("mutation outcome unknown")

type Effect uint8

const (
	ReadOnly Effect = iota + 1
	Mutating
)

// Execution is a snapshot of trusted inputs for a single user turn.
type Execution struct{ conversation, execution, data string }

func NewExecution(conversationID, executionID string, data json.RawMessage) (Execution, error) {
	if conversationID == "" || executionID == "" || (data != nil && !json.Valid(data)) {
		return Execution{}, errors.New("invalid execution snapshot")
	}
	return Execution{conversationID, executionID, string(data)}, nil
}
func (e Execution) ConversationID() string { return e.conversation }
func (e Execution) ExecutionID() string    { return e.execution }
func (e Execution) Data() json.RawMessage {
	if e.data == "" {
		return nil
	}
	return json.RawMessage(e.data)
}

type Resolver func(ctx context.Context, conversationID, executionID string) (json.RawMessage, error)
type Handler func(context.Context, Execution, json.RawMessage) (string, error)

// Idempotency must synchronously deduplicate the business operation. It can
// return a stored result or call apply once. The adopter owns durable state.
type Idempotency func(ctx context.Context, e Execution, args json.RawMessage, apply func() (string, error)) (string, error)

type registered struct {
	Tool
	schema *jsonschema.Schema
}
type offlineOnly struct{}

func (offlineOnly) Load(string) (any, error) {
	return nil, errors.New("external schema references are disabled")
}

func register(tools []Tool) (map[string]registered, error) {
	registry := make(map[string]registered, len(tools))
	for _, t := range tools {
		if _, exists := registry[t.Name]; exists || strings.TrimSpace(t.Name) == "" {
			return nil, errors.New("tool names must be nonempty and unique")
		}
		switch t.Effects {
		case ReadOnly:
			if t.Idempotency != nil || t.OwnerDeduplicates || t.Parallel && t.Handler == nil {
				return nil, fmt.Errorf("%s: unexpected idempotency or external parallelism", t.Name)
			}
		case Mutating:
			local := t.Handler != nil && t.Idempotency != nil && !t.OwnerDeduplicates
			external := t.Handler == nil && t.Idempotency == nil && t.OwnerDeduplicates
			if t.Parallel || !local && !external {
				return nil, fmt.Errorf("%s: mutations require serial execution with a local idempotency wrapper or an external deduplication guarantee", t.Name)
			}
		default:
			return nil, fmt.Errorf("%s: declare tool effects", t.Name)
		}
		doc, err := jsonschema.UnmarshalJSON(bytes.NewReader(t.Parameters))
		obj, ok := doc.(map[string]any)
		if err != nil || !ok || obj["type"] != "object" || !json.Valid(t.Parameters) {
			return nil, fmt.Errorf("%s: expected an object schema", t.Name)
		}
		if err := checkStrict(obj, t.Name); err != nil {
			return nil, err
		}
		compiler := jsonschema.NewCompiler()
		compiler.UseLoader(offlineOnly{})
		const uri = "https://schemas.invalid/tool.json"
		if err := compiler.AddResource(uri, doc); err != nil {
			return nil, fmt.Errorf("%s: %w", t.Name, err)
		}
		schema, err := compiler.Compile(uri)
		if err != nil {
			return nil, fmt.Errorf("%s: %w", t.Name, err)
		}
		registry[t.Name] = registered{t, schema}
	}
	return registry, nil
}

// Only a single call that never left the harness is eligible for feedback:
// an unknown name, or a schema error on a read or an external mutation.
// Business rules, authorization and ambiguous batches fail closed.
func (s *Server) prepareCalls(ctx context.Context, t *turn, calls []FunctionCall) string {
	for i, call := range calls {
		tool, ok := s.tools[call.Name]
		if t.calls[call.CallID] {
			return "invalid_tool"
		}
		correctable := len(calls) == 1 && t.corrections < s.cfg.MaxToolCorrections
		if !ok {
			if correctable {
				return "unknown_tool"
			}
			return "invalid_tool"
		}
		args, err := jsonschema.UnmarshalJSON(strings.NewReader(call.Arguments))
		if err != nil || !json.Valid([]byte(call.Arguments)) || tool.schema.Validate(args) != nil {
			if correctable && (tool.Effects == ReadOnly || tool.OwnerDeduplicates) {
				return "invalid_arguments"
			}
			return "invalid_tool"
		}
		// Downstream parsers can merge duplicate object keys differently.
		// Forward exactly the JSON value that passed schema validation.
		normalized, err := json.Marshal(args)
		if err != nil {
			return "invalid_tool"
		}
		calls[i].Arguments = string(normalized)
		if tool.Validate != nil && tool.Validate(normalized) != nil {
			return "invalid_tool"
		}
	}
	// Complete authorization for every call before even the first handler runs.
	for _, call := range calls {
		check := s.tools[call.Name].Authorize
		if check != nil && check(callbackContext(ctx), t.snapshot, json.RawMessage(call.Arguments)) != nil {
			return "authorization_denied"
		}
	}
	return ""
}

func (tool registered) run(ctx context.Context, e Execution, args string) (string, error) {
	apply := func() (string, error) {
		if err := ctx.Err(); err != nil {
			return "", err
		}
		return tool.Handler(ctx, e, json.RawMessage(args))
	}
	if tool.Effects == Mutating {
		return tool.Idempotency(ctx, e, json.RawMessage(args), sync.OnceValues(apply))
	}
	return apply()
}

// Serial handlers are barriers. Only adjacent opted-in reads may overlap.
// Each invocation owns its output slot, preserving the model's call order.
func (s *Server) dispatch(ctx context.Context, t *turn, calls []FunctionCall) string {
	for len(calls) > 0 {
		n := 1
		if s.tools[calls[0].Name].Parallel {
			for n < len(calls) && s.tools[calls[n].Name].Parallel {
				n++
			}
		}
		if ctx.Err() != nil || !s.cfg.Now().Before(t.deadline) {
			return "deadline"
		}
		outputs := make([]json.RawMessage, n)
		failures := make([]string, n)
		group, cancel := context.WithCancel(ctx)
		var wg sync.WaitGroup
		for i, call := range calls[:n] {
			execute := func() {
				callCtx, span := s.toolSpan(group, call.Name)
				tool := s.tools[call.Name]
				value, err := tool.run(callbackContext(callCtx), t.snapshot, call.Arguments)
				if err != nil {
					failures[i] = "tool_error"
					if tool.Effects == Mutating && errors.Is(err, ErrOutcomeUnknown) {
						failures[i] = "outcome_unknown"
					}
					endSpan(span, failures[i])
					cancel()
					return
				}
				endSpan(span, "")
				outputs[i] = toolResult(call.CallID, value)
			}
			if n == 1 {
				execute()
			} else {
				wg.Go(execute)
			}
		}
		wg.Wait()
		cancel()
		for _, reason := range failures {
			if reason != "" {
				return reason
			}
		}
		t.items = append(t.items, outputs...)
		calls = calls[n:]
	}
	return ""
}

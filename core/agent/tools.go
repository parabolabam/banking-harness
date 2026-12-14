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
			if t.Idempotency != nil || t.Parallel && t.Handler == nil {
				return nil, fmt.Errorf("%s: unexpected idempotency or external parallelism", t.Name)
			}
		case Mutating:
			if t.Handler == nil || t.Idempotency == nil || t.Parallel {
				return nil, fmt.Errorf("%s: mutations require a serial local handler and idempotency", t.Name)
			}
		default:
			return nil, fmt.Errorf("%s: declare tool effects", t.Name)
		}
		doc, err := jsonschema.UnmarshalJSON(bytes.NewReader(t.Parameters))
		obj, ok := doc.(map[string]any)
		if err != nil || !ok || obj["type"] != "object" || !json.Valid(t.Parameters) {
			return nil, fmt.Errorf("%s: expected an object schema", t.Name)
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

// Validate the entire batch before allowing any operation to run.
func (s *Server) prepareCalls(t *turn, calls []FunctionCall) bool {
	for i, call := range calls {
		tool, ok := s.tools[call.Name]
		if !ok || t.calls[call.CallID] || !json.Valid([]byte(call.Arguments)) {
			return false
		}
		args, err := jsonschema.UnmarshalJSON(strings.NewReader(call.Arguments))
		if err != nil || tool.schema.Validate(args) != nil {
			return false
		}
		// Downstream parsers can merge duplicate object keys differently.
		// Forward exactly the JSON value that passed schema validation.
		normalized, err := json.Marshal(args)
		if err != nil {
			return false
		}
		calls[i].Arguments = string(normalized)
		if tool.Validate != nil && tool.Validate(normalized) != nil {
			return false
		}
	}
	return true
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
func (s *Server) dispatch(ctx context.Context, t *turn, calls []FunctionCall) error {
	for len(calls) > 0 {
		n := 1
		if s.tools[calls[0].Name].Parallel {
			for n < len(calls) && s.tools[calls[n].Name].Parallel {
				n++
			}
		}
		if ctx.Err() != nil || !s.cfg.Now().Before(t.deadline) {
			return context.DeadlineExceeded
		}
		outputs := make([]json.RawMessage, n)
		failures := make([]error, n)
		group, cancel := context.WithCancel(ctx)
		var wg sync.WaitGroup
		for i, call := range calls[:n] {
			execute := func() {
				callCtx, span := s.toolSpan(group, call.Name)
				value, err := s.tools[call.Name].run(callbackContext(callCtx), t.snapshot, call.Arguments)
				if err != nil {
					endSpan(span, "tool_error")
					failures[i] = err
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
		if err := errors.Join(failures...); err != nil {
			return err
		}
		t.items = append(t.items, outputs...)
		calls = calls[n:]
	}
	return nil
}

package agent

import (
	"context"
	"encoding/json"
	"errors"
	"math"
	"slices"

	v1 "github.com/parabolabam/banking-harness/core/api/v1"
	"google.golang.org/grpc/status"
)

func toolResult(id, output string) json.RawMessage {
	item, _ := json.Marshal(map[string]string{"type": "function_call_output", "call_id": id, "output": output})
	return item
}

func (s *Server) Step(ctx context.Context, req *v1.StepRequest) (out *v1.StepResponse, err error) {
	if ctx.Err() != nil {
		return nil, status.FromContextError(ctx.Err()).Err()
	}
	c, err := s.acquire(req)
	if err != nil {
		return nil, err
	}
	defer func() { s.release(c, err != nil) }()
	t := c.turn
	out = &v1.StepResponse{ConversationId: c.id, ExecutionId: t.id}
	callCtx, cancel := context.WithTimeout(ctx, t.deadline.Sub(s.cfg.Now()))
	defer cancel()

	if s.cfg.Now().Before(t.deadline) {
		callCtx = t.spans.resume(callCtx, s.cfg.Tracer, c.id)
	}
	reason := s.advance(callCtx, c, req, out)
	if ctx.Err() != nil {
		t.spans.finish("cancelled")
		return nil, status.FromContextError(ctx.Err()).Err()
	}
	out.Usage = t.usage(s.cfg.Prices)
	if reason != "outcome_unknown" && (callCtx.Err() != nil || !s.cfg.Now().Before(t.deadline)) {
		reason = "deadline"
	}
	if reason != "" {
		out.Outcome = &v1.StepResponse_Stop{Stop: &v1.Stop{Reason: reason}}
	} else if out.GetCall() != nil {
		return out, nil // keep staged history and snapshot for the continuation
	} else {
		c.history = append(c.history, t.items...)
	}
	t.spans.finish(reason)
	c.turn = nil
	return out, nil
}

// advance returns a sanitized stop reason on failure. Only Step commits a turn.
func (s *Server) advance(ctx context.Context, c *session, req *v1.StepRequest, out *v1.StepResponse) string {
	t := c.turn
	if result := req.GetResult(); result != nil {
		t.items = append(t.items, toolResult(result.CallId, result.Output))
	} else {
		var data json.RawMessage
		var err error
		if s.cfg.ResolveContext != nil {
			data, err = s.cfg.ResolveContext(callbackContext(ctx), c.id, t.id)
			if err != nil {
				return "context_error"
			}
		}
		t.snapshot, err = NewExecution(c.id, t.id, data)
		if err != nil {
			return "context_error"
		}
		item, _ := json.Marshal(map[string]string{"role": "user", "content": req.GetMessage()})
		t.items = append(t.items, item)
	}
	for t.iterations < s.cfg.MaxIterations {
		if ctx.Err() != nil || !s.cfg.Now().Before(t.deadline) {
			return "deadline"
		}
		t.iterations++
		reply, err := s.generate(ctx, slices.Concat(c.history, t.items))
		if errors.Is(err, ErrRequestLimit) {
			return "request_limit"
		}
		t.record(reply)
		if err != nil {
			return "provider_error"
		}
		t.items = append(t.items, reply.Items...)
		if len(reply.Calls) == 0 {
			out.Outcome = &v1.StepResponse_Answer{Answer: reply.Answer}
			return ""
		}
		// Reserve a follow-up inference and the full batch before any dispatch.
		if t.iterations >= s.cfg.MaxIterations {
			return "iteration_limit"
		}
		if len(reply.Calls) > s.cfg.MaxToolCalls-len(t.calls) {
			return "tool_limit"
		}
		reason := s.prepareCalls(ctx, t, reply.Calls)
		if reason == "invalid_arguments" || reason == "unknown_tool" {
			id := reply.Calls[0].CallID
			t.calls[id] = true
			t.corrections++
			t.items = append(t.items, toolResult(id, `{"error":"`+reason+`"}`))
			continue
		}
		if reason != "" {
			return reason
		}
		for _, call := range reply.Calls {
			t.calls[call.CallID] = true
		}
		first := reply.Calls[0]
		if s.tools[first.Name].Handler == nil {
			// A registry with external tools accepts one call at a time.
			_, t.spans.external = s.toolSpan(ctx, first.Name)
			t.pending = first.CallID
			out.Outcome = &v1.StepResponse_Call{Call: &v1.ToolCall{CallId: first.CallID, Name: first.Name, Arguments: first.Arguments}}
			return ""
		}
		if reason := s.dispatch(ctx, t, reply.Calls); reason != "" {
			return reason
		}
	}
	return "iteration_limit"
}

func (t *turn) record(reply Reply) {
	if reply.UncertainCharge {
		t.incomplete = true
	}
	u := reply.Usage
	if u == nil || u.Input < 0 || u.Output < 0 || t.tokens.Input > math.MaxInt64-u.Input || t.tokens.Output > math.MaxInt64-u.Output {
		t.incomplete = true
		return
	}
	t.tokens.Input += u.Input
	t.tokens.Output += u.Output
	t.cached += reply.CachedInput
}

func (t *turn) usage(prices *Prices) *v1.Usage {
	u := &v1.Usage{InputTokens: t.tokens.Input, OutputTokens: t.tokens.Output, Incomplete: t.incomplete}
	if !t.incomplete {
		u.CostUsd = t.tokens.cost(t.cached, prices)
	}
	return u
}

func (t Tokens) cost(cached int64, prices *Prices) *float64 {
	if prices == nil {
		return nil
	}
	rate := prices.Input
	if prices.CachedInput != nil {
		rate = *prices.CachedInput
	}
	usd := (float64(t.Input-cached)*prices.Input + float64(cached)*rate + float64(t.Output)*prices.Output) / 1e6
	if math.IsInf(usd, 0) {
		return nil
	}
	return &usd
}

package agent

import (
	"context"
	"encoding/json"
	"math"
	"strings"

	v1 "github.com/parabolabam/banking-harness/core/api/v1"
	"google.golang.org/grpc/status"
)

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
	out = &v1.StepResponse{ConversationId: c.id, ExecutionId: t.id, Usage: t.usage(s.cfg.Prices)}
	stop := func(reason string) (*v1.StepResponse, error) {
		c.turn = nil
		out.Outcome = &v1.StepResponse_Stop{Stop: &v1.Stop{Reason: reason}}
		return out, nil
	}
	remaining := t.deadline.Sub(s.cfg.Now())
	if remaining <= 0 {
		return stop("deadline")
	}
	if t.iterations >= s.cfg.MaxIterations {
		return stop("iteration_limit")
	}
	input := map[string]string{"role": "user", "content": req.GetMessage()}
	if result := req.GetResult(); result != nil {
		input = map[string]string{"type": "function_call_output", "call_id": result.CallId, "output": result.Output}
	}
	item, _ := json.Marshal(input) // string-only map
	t.items = append(t.items, item)
	// Keep tentative items separate so failures cannot change committed history.
	items := append(c.history[:len(c.history):len(c.history)], t.items...)
	callCtx, cancel := context.WithTimeout(ctx, remaining)
	defer cancel()
	t.iterations++
	reply, providerErr := s.cfg.Provider.Generate(callCtx, items)
	t.record(reply.Usage)
	out.Usage = t.usage(s.cfg.Prices)
	if ctx.Err() != nil {
		return nil, status.FromContextError(ctx.Err()).Err()
	}
	if callCtx.Err() != nil || !s.cfg.Now().Before(t.deadline) {
		return stop("deadline")
	}
	if providerErr != nil {
		return stop("provider_error")
	}

	if reply.CallID == "" {
		c.history = append(items, reply.Items...)
		c.turn = nil
		out.Outcome = &v1.StepResponse_Answer{Answer: reply.Answer}
		return out, nil
	}
	// Never issue a tool call if we cannot consume its result.
	if t.iterations >= s.cfg.MaxIterations {
		return stop("iteration_limit")
	}
	if len(t.calls) >= s.cfg.MaxToolCalls {
		return stop("tool_limit")
	}
	if t.calls[reply.CallID] || !s.validCall(reply) {
		return stop("invalid_tool")
	}
	if ctx.Err() != nil {
		return nil, status.FromContextError(ctx.Err()).Err()
	}
	if callCtx.Err() != nil || !s.cfg.Now().Before(t.deadline) {
		return stop("deadline")
	}
	t.items = append(t.items, reply.Items...)
	t.pending = reply.CallID
	t.calls[reply.CallID] = true
	out.Outcome = &v1.StepResponse_Call{Call: &v1.ToolCall{CallId: reply.CallID, Name: reply.Name, Arguments: reply.Arguments}}
	return out, nil
}

func (s *Server) validCall(r Reply) bool {
	args := json.RawMessage(r.Arguments)
	if !strings.HasPrefix(strings.TrimSpace(r.Arguments), "{") || !json.Valid(args) {
		return false
	}
	for _, tool := range s.cfg.Provider.Tools {
		if tool.Name == r.Name {
			return tool.Validate(args) == nil
		}
	}
	return false
}

func (t *turn) record(u *Tokens) {
	if u == nil || u.Input < 0 || u.Output < 0 || t.tokens.Input > math.MaxInt64-u.Input || t.tokens.Output > math.MaxInt64-u.Output {
		t.incomplete = true
		return
	}
	t.tokens.Input += u.Input
	t.tokens.Output += u.Output
}

func (t *turn) usage(prices *Prices) *v1.Usage {
	u := &v1.Usage{InputTokens: t.tokens.Input, OutputTokens: t.tokens.Output, Incomplete: t.incomplete}
	if prices != nil && !t.incomplete {
		usd := (float64(t.tokens.Input)*prices.Input + float64(t.tokens.Output)*prices.Output) / 1e6
		if !math.IsInf(usd, 0) {
			u.CostUsd = &usd
		}
	}
	return u
}

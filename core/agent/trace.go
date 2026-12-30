package agent

import (
	"context"
	"encoding/json"
	"fmt"

	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/trace"
)

// Store spans only, never the RPC context. Each continuation has its own
// cancellation and credentials while sharing the original execution trace.
type executionTrace struct {
	root, external trace.Span
}

func (x *executionTrace) resume(ctx context.Context, tracer trace.Tracer, id string) context.Context {
	if tracer == nil {
		return ctx
	}
	if x.root == nil {
		ctx, x.root = tracer.Start(ctx, "execution", trace.WithNewRoot(), trace.WithAttributes(attribute.String("session.id", id)))
		return ctx
	}
	endSpan(x.external, "")
	x.external = nil
	return trace.ContextWithSpan(ctx, x.root)
}

func endSpan(span trace.Span, reason string) {
	if span == nil {
		return
	}
	if reason != "" {
		span.SetStatus(codes.Error, reason)
	}
	span.End()
}

func (x *executionTrace) finish(reason string) {
	endSpan(x.external, reason)
	endSpan(x.root, reason)
	*x = executionTrace{}
}

func (s *Server) toolSpan(ctx context.Context, name string) (context.Context, trace.Span) {
	if s.cfg.Tracer == nil {
		return ctx, nil
	}
	return s.cfg.Tracer.Start(ctx, name, trace.WithAttributes(attribute.String("langfuse.observation.type", "tool")))
}

func (s *Server) generate(ctx context.Context, input []json.RawMessage) (Reply, error) {
	if s.cfg.Tracer == nil {
		return s.cfg.Provider.Generate(ctx, input)
	}
	ctx, span := s.cfg.Tracer.Start(ctx, "generation", trace.WithAttributes(
		attribute.String("langfuse.observation.type", "generation"),
		attribute.String("langfuse.observation.model.name", s.cfg.Provider.Model),
	))
	defer span.End()
	reply, err := s.cfg.Provider.Generate(ctx, input)
	if err != nil {
		span.SetStatus(codes.Error, "provider_error")
	}
	if u := reply.Usage; u != nil {
		span.SetAttributes(attribute.String("langfuse.observation.usage_details", fmt.Sprintf(`{"input":%d,"output":%d}`, u.Input, u.Output)))
		if cost := u.cost(reply.CachedInput, s.cfg.Prices); cost != nil {
			data, _ := json.Marshal(map[string]float64{"total": *cost})
			span.SetAttributes(attribute.String("langfuse.observation.cost_details", string(data)))
		}
	}
	return reply, err
}

// Give bank callbacks correlation IDs without a mutable harness span.
func callbackContext(ctx context.Context) context.Context {
	return trace.ContextWithSpanContext(ctx, trace.SpanContextFromContext(ctx))
}

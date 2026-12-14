package agent_test

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/parabolabam/banking-harness/core/agent"
	"go.opentelemetry.io/otel/codes"
	sdk "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/sdk/trace/tracetest"
	"go.opentelemetry.io/otel/trace"
)

func traced(t *testing.T) (agent.Config, *tracetest.SpanRecorder) {
	t.Helper()
	recorder := tracetest.NewSpanRecorder()
	tp := sdk.NewTracerProvider(sdk.WithSampler(sdk.AlwaysSample()), sdk.WithSpanProcessor(recorder))
	t.Cleanup(func() { tp.Shutdown(context.Background()) })
	return agent.Config{Tracer: tp.Tracer("test"), Prices: &agent.Prices{Input: 1, Output: 2}}, recorder
}

func TestTraceContinuation(t *testing.T) {
	cfg, rec := traced(t)
	f := start(t, cfg, pending, answer)
	r := f.step(message("", "sensitive"))
	if len(rec.Ended()) != 1 {
		t.Fatal("only generation should have ended")
	}
	f.step(result(r))
	spans := rec.Ended()
	if len(spans) != 4 {
		t.Fatal(len(spans))
	}
	root := spans[3]
	for i, span := range spans {
		attrs := map[string]string{}
		for _, a := range span.Attributes() {
			attrs[string(a.Key)] = a.Value.AsString()
		}
		const prefix = "langfuse.observation."
		if i < 3 && span.Parent().SpanID() != root.SpanContext().SpanID() {
			t.Fatal("lost root")
		}
		if i == 0 || i == 2 {
			if attrs[prefix+"type"] != "generation" || attrs[prefix+"model.name"] != "synthetic" || attrs[prefix+"usage_details"] != `{"input":10,"output":3}` || attrs[prefix+"cost_details"] != `{"total":0.000016}` {
				t.Fatal(attrs)
			}
		} else if attrs[prefix+"cost_details"] != "" || attrs[prefix+"usage_details"] != "" {
			t.Fatal("duplicate usage")
		}
		if i == 1 && attrs[prefix+"type"] != "tool" {
			t.Fatal(attrs)
		}
		if i == 3 && attrs["session.id"] != r.ConversationId {
			t.Fatal(attrs)
		}
		raw := fmt.Sprint(attrs, span.Name(), span.Events(), span.Status())
		for _, secret := range []string{"sensitive", "call-1", "hello", "opaque", r.ExecutionId} {
			if strings.Contains(raw, secret) {
				t.Fatal("payload in span")
			}
		}
	}
}

func TestTraceExpiry(t *testing.T) {
	cfg, rec := traced(t)
	f := start(t, cfg, pending, answer)
	f.step(message("", "pending"))
	f.now.Add(int64(2 * time.Minute))
	f.step(message("", "next"))
	spans := rec.Ended()
	if len(spans) != 5 || spans[1].Status().Code != codes.Error || spans[2].Status().Code != codes.Error {
		t.Fatal("pending tool and root should expire")
	}
}

func TestTraceToolFailure(t *testing.T) {
	cfg, rec := traced(t)
	tool := echoTool()
	tool.Handler = func(ctx context.Context, _ agent.Execution, _ json.RawMessage) (string, error) {
		trace.SpanFromContext(ctx).RecordError(errors.New("secret"))
		return "", errors.New("secret")
	}
	cfg.Provider.Tools = []agent.Tool{tool}
	f := start(t, cfg, pending)
	f.step(message("", "request"))
	spans := rec.Ended()
	if len(spans) != 3 {
		t.Fatal(len(spans))
	}
	for _, span := range spans[1:] {
		if span.Status().Code != codes.Error || strings.Contains(fmt.Sprint(span.Status(), span.Attributes(), span.Events()), "secret") {
			t.Fatal(span.Status())
		}
	}
}

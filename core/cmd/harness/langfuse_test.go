package main

import (
	"bytes"
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	collector "go.opentelemetry.io/proto/otlp/collector/trace/v1"
	"google.golang.org/protobuf/proto"
)

func tracingEnv(url string) env {
	return env{"HARNESS_MODEL": "fixture", "LANGFUSE_BASE_URL": url, "LANGFUSE_PUBLIC_KEY": "project", "LANGFUSE_SECRET_KEY": "private"}
}

func TestLangfuseConfig(t *testing.T) {
	if tp, err := langfuse(env{}.get); err != nil || tp != nil {
		t.Fatal("expected disabled")
	}
	for _, url := range []string{"", "http://remote.example", "https://user@example.org", "http://localhost:3000/?key=x", "http://langfuse-web:8888"} {
		if _, err := langfuse(tracingEnv(url).get); err == nil {
			t.Errorf("accepted %q", url)
		}
	}
	for _, k := range []string{"LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "HARNESS_MODEL"} {
		e := tracingEnv("http://localhost:3000")
		delete(e, k)
		if _, err := langfuse(e.get); err == nil {
			t.Errorf("missing %s", k)
		}
	}
}

func TestLangfuseWire(t *testing.T) {
	t.Setenv("OTEL_RESOURCE_ATTRIBUTES", "private=do-not-export")
	t.Setenv("OTEL_EXPORTER_OTLP_HEADERS", "unrelated=do-not-export")
	received := make(chan bool, 1)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		key, secret, ok := r.BasicAuth()
		if !ok || key != "project" || secret != "private" || r.URL.Path != "/api/public/otel/v1/traces" || r.Header.Get("Content-Type") != "application/x-protobuf" || r.Header.Get("unrelated") != "" {
			t.Error("unexpected OTLP request")
		}
		b, _ := io.ReadAll(r.Body)
		var batch collector.ExportTraceServiceRequest
		if proto.Unmarshal(b, &batch) != nil || len(batch.ResourceSpans) != 1 || bytes.Contains(b, []byte("do-not-export")) || !bytes.Contains(b, []byte("execution")) {
			t.Error("invalid span batch")
		}
		received <- true
	}))
	defer server.Close()
	tp, err := langfuse(tracingEnv(server.URL).get)
	if err != nil {
		t.Fatal(err)
	}
	_, span := tp.Tracer("test").Start(context.Background(), "execution")
	span.End()
	stopTracing(tp)
	select {
	case <-received:
	default:
		t.Fatal("shutdown lost queued span")
	}
}

func TestSlowExporterDoesNotBlock(t *testing.T) {
	entered, release := make(chan struct{}, 1), make(chan struct{})
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		select {
		case entered <- struct{}{}:
		default:
		}
		<-release
		http.Error(w, "sensitive", 503)
	}))
	defer server.Close()
	tp, err := langfuse(tracingEnv(server.URL).get)
	if err != nil {
		t.Fatal(err)
	}
	defer stopTracing(tp)
	defer close(release)
	record := func() { _, s := tp.Tracer("test").Start(context.Background(), "execution"); s.End() }
	record()
	select {
	case <-entered:
	case <-time.After(3 * time.Second):
		t.Fatal("no delivery")
	}
	done := make(chan struct{})
	go func() {
		for i := 0; i < 2048; i++ {
			record()
		}
		close(done)
	}()
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("exporter stalled caller")
	}
}

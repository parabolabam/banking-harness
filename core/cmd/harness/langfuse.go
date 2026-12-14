package main

import (
	"bytes"
	"context"
	"errors"
	"log"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"

	"go.opentelemetry.io/otel/exporters/otlp/otlptrace"
	"go.opentelemetry.io/otel/sdk/resource"
	sdk "go.opentelemetry.io/otel/sdk/trace"
	collector "go.opentelemetry.io/proto/otlp/collector/trace/v1"
	common "go.opentelemetry.io/proto/otlp/common/v1"
	resourcepb "go.opentelemetry.io/proto/otlp/resource/v1"
	tracepb "go.opentelemetry.io/proto/otlp/trace/v1"
	"google.golang.org/protobuf/proto"
)

func langfuse(get func(string) string) (*sdk.TracerProvider, error) {
	base, key, secret := get("LANGFUSE_BASE_URL"), get("LANGFUSE_PUBLIC_KEY"), get("LANGFUSE_SECRET_KEY")
	if base == "" && key == "" && secret == "" {
		return nil, nil
	}
	if get("HARNESS_MODEL") == "" || strings.TrimSpace(key) == "" || strings.TrimSpace(secret) == "" || strings.Contains(key, ":") {
		return nil, errors.New("tracing requires HARNESS_MODEL and both Langfuse project keys")
	}
	u, err := url.Parse(base)
	if err != nil || u.Hostname() == "" || u.User != nil || u.RawQuery != "" || u.ForceQuery || u.Fragment != "" || (u.Path != "" && u.Path != "/") {
		return nil, errors.New("LANGFUSE_BASE_URL must be an origin")
	}
	local := u.Hostname() == "localhost" || net.ParseIP(u.Hostname()).IsLoopback() || u.Host == "langfuse-web:3000"
	if u.Scheme != "https" && !(local && u.Scheme == "http") {
		return nil, errors.New("Langfuse requires HTTPS outside local development")
	}
	u.Path = "/api/public/otel/v1/traces"
	client := &traceClient{endpoint: u.String(), key: key, secret: secret, http: http.Client{
		Timeout: 2 * time.Second, Transport: &http.Transport{},
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}}
	exporter, err := otlptrace.New(context.Background(), client)
	if err != nil {
		return nil, err
	}
	return sdk.NewTracerProvider(
		sdk.WithSampler(sdk.AlwaysSample()),
		sdk.WithResource(resource.Empty()),
		sdk.WithBatcher(exporter, sdk.WithMaxQueueSize(512), sdk.WithMaxExportBatchSize(64), sdk.WithBatchTimeout(500*time.Millisecond), sdk.WithExportTimeout(2*time.Second)),
	), nil
}

func stopTracing(tp *sdk.TracerProvider) {
	if tp == nil {
		return
	}
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	if tp.Shutdown(ctx) != nil {
		log.Print("trace shutdown incomplete")
	}
}

// Isolate project credentials from ambient OTEL endpoint, resource and header
// settings. Never follow redirects or log server responses.
type traceClient struct {
	endpoint, key, secret string
	http                  http.Client
}

func (*traceClient) Start(context.Context) error  { return nil }
func (c *traceClient) Stop(context.Context) error { c.http.CloseIdleConnections(); return nil }

var errDelivery = errors.New("trace delivery failed")

func (c *traceClient) UploadTraces(ctx context.Context, spans []*tracepb.ResourceSpans) error {
	// WithResource merges OTEL_RESOURCE_ATTRIBUTES even with an empty resource.
	// Replace it at the wire boundary so inherited host metadata cannot leak.
	for _, batch := range spans {
		batch.Resource = &resourcepb.Resource{Attributes: []*common.KeyValue{{
			Key: "service.name", Value: &common.AnyValue{Value: &common.AnyValue_StringValue{StringValue: "banking-harness"}},
		}}}
	}
	b, err := proto.Marshal(&collector.ExportTraceServiceRequest{ResourceSpans: spans})
	if err != nil {
		return errDelivery
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, c.endpoint, bytes.NewReader(b))
	if err != nil {
		return errDelivery
	}
	req.SetBasicAuth(c.key, c.secret)
	req.Header.Set("Content-Type", "application/x-protobuf")
	res, err := c.http.Do(req)
	if err != nil {
		return errDelivery
	}
	defer res.Body.Close()
	if res.StatusCode < 200 || res.StatusCode >= 300 {
		return errDelivery
	}
	return nil
}

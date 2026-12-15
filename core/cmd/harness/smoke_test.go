package main

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"testing"
	"time"

	v1 "github.com/parabolabam/banking-harness/core/api/v1"
	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
)

// Only the isolated Compose test opts in. A unique conversation ID prevents
// previous ingestions from satisfying this test.
func TestLangfuseCompose(t *testing.T) {
	if os.Getenv("VERIFY_LANGFUSE") != "1" {
		t.Skip("requires local Compose stack")
	}
	e := tracingEnv("http://127.0.0.1:3000")
	for _, k := range []string{"LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"} {
		e[k] = os.Getenv(k)
	}
	model := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprint(w, `{"output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":"{\"message\":\"synthetic response\"}"}]}],"usage":{"input_tokens":10,"output_tokens":3}}`)
	}))
	defer model.Close()
	e["HARNESS_ENDPOINT"] = model.URL + "/v1/responses"
	e["HARNESS_INPUT_USD_PER_MILLION"] = "1"
	e["HARNESS_OUTPUT_USD_PER_MILLION"] = "2"
	tp, err := langfuse(e.get)
	if err != nil {
		t.Fatal(err)
	}
	defer stopTracing(tp)
	srv := grpc.NewServer()
	defer srv.Stop()
	if err := registerAgent(srv, e.get, tp); err != nil {
		t.Fatal(err)
	}
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	go srv.Serve(l)
	conn, err := grpc.NewClient(l.Addr().String(), grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	reply, err := v1.NewAgentClient(conn).Step(ctx, &v1.StepRequest{Input: &v1.StepRequest_Message{Message: "synthetic prompt"}})
	if err != nil || reply.GetAnswer() != "synthetic response" || reply.GetUsage().GetCostUsd() != 0.000016 {
		t.Fatal("synthetic execution failed", err)
	}
	if err := tp.ForceFlush(ctx); err != nil {
		t.Fatal(err)
	}
	client := http.Client{Timeout: 4 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	for ctx.Err() == nil {
		req, err := http.NewRequestWithContext(ctx, "GET", e["LANGFUSE_BASE_URL"]+"/api/public/traces?sessionId="+reply.ConversationId, nil)
		if err != nil {
			t.Fatal(err)
		}
		req.SetBasicAuth(e["LANGFUSE_PUBLIC_KEY"], e["LANGFUSE_SECRET_KEY"])
		res, err := client.Do(req)
		if err == nil {
			var traces struct {
				Data []struct {
					SessionID    string
					Observations []json.RawMessage
				}
			}
			decode := json.NewDecoder(io.LimitReader(res.Body, 1<<20)).Decode(&traces)
			res.Body.Close()
			if res.StatusCode == 401 {
				t.Fatal("project authentication failed")
			}
			if decode == nil && len(traces.Data) == 1 && traces.Data[0].SessionID == reply.ConversationId && len(traces.Data[0].Observations) >= 2 {
				return
			}
		}
		time.Sleep(2 * time.Second)
	}
	t.Fatal("Langfuse did not return the synthetic session with both observations")
}

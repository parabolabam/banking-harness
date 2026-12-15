// A local, credential-free adapter for a single scripted experiment worker.
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/signal"
	"sync"
	"syscall"
	"time"

	"github.com/parabolabam/banking-harness/core/agent"
	v1 "github.com/parabolabam/banking-harness/core/api/v1"
	"github.com/parabolabam/banking-harness/core/retrieval"
	"google.golang.org/grpc"
)

func loopback(raw, path string) bool {
	u, err := url.Parse(raw)
	return err == nil && u.Scheme == "http" && net.ParseIP(u.Hostname()).IsLoopback() &&
		u.User == nil && u.EscapedPath() == path && u.RawQuery == "" && !u.ForceQuery && u.Fragment == ""
}

func bankTool(origin, name string) agent.Handler {
	client := http.Client{Timeout: 3 * time.Second, Transport: &http.Transport{},
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	return func(ctx context.Context, _ agent.Execution, args json.RawMessage) (string, error) {
		payload, err := json.Marshal(map[string]any{"name": name, "arguments": args})
		if err != nil {
			return "", err
		}
		req, err := http.NewRequestWithContext(ctx, http.MethodPost, origin+"/tool", bytes.NewReader(payload))
		if err != nil {
			return "", err
		}
		req.Header.Set("Content-Type", "application/json")
		res, err := client.Do(req)
		if err != nil {
			return "", err
		}
		defer res.Body.Close()
		const limit = 1 << 20
		body, err := io.ReadAll(io.LimitReader(res.Body, limit+1))
		if err != nil || len(body) > limit || res.StatusCode != http.StatusOK || !json.Valid(body) {
			return "", errors.New("invalid simulator response")
		}
		return string(body), nil
	}
}

// Simulation policy only: one intent per tool and conversation. The harness
// normalizes arguments before dispatch. Cache ambiguous failures too.
func deposits() agent.Idempotency {
	type key struct{ conversation, args string }
	var receipts sync.Map
	return func(_ context.Context, e agent.Execution, args json.RawMessage, apply func() (string, error)) (string, error) {
		once, _ := receipts.LoadOrStore(key{e.ConversationID(), string(args)}, sync.OnceValues(apply))
		return once.(func() (string, error))()
	}
}

func simulation(endpoint, bank, corpus string) (*agent.Server, error) {
	if !loopback(endpoint, "/v1/responses") || !loopback(bank, "") {
		return nil, errors.New("scripted model and simulator require HTTP loopback IP addresses")
	}
	if raw := os.Getenv("SIM_TOOLS"); raw != "" {
		var specs []struct {
			agent.Tool
			Mutating bool
		}
		if err := json.Unmarshal([]byte(raw), &specs); err != nil || len(specs) == 0 {
			return nil, errors.New("invalid local tool catalog")
		}
		tools := make([]agent.Tool, 0, len(specs))
		for _, spec := range specs {
			t := spec.Tool
			t.Handler, t.Effects = bankTool(bank, t.Name), agent.ReadOnly
			if spec.Mutating {
				t.Effects, t.Idempotency = agent.Mutating, deposits()
			}
			tools = append(tools, t)
		}
		return agent.New(agent.Config{Provider: agent.Provider{Endpoint: endpoint,
			Model: os.Getenv("SIM_MODEL"), Instructions: os.Getenv("SIM_PROMPT"), Tools: tools},
			MaxSessions: 1, Timeout: 180 * time.Second, MaxIterations: 7, MaxToolCalls: 6})
	}
	data, err := os.ReadFile(corpus)
	if err != nil {
		return nil, err
	}
	var docs []retrieval.Document
	if err = json.Unmarshal(data, &docs); err != nil {
		return nil, err
	}
	idx, err := retrieval.New(context.Background(), docs, nil)
	if err != nil {
		return nil, err
	}
	search, err := idx.Tool(retrieval.BM25, 10)
	if err != nil {
		return nil, err
	}
	tools := []agent.Tool{
		search,
		{Name: "balance", Strict: true, Effects: agent.ReadOnly, Handler: bankTool(bank, "balance"),
			Parameters: json.RawMessage(`{"type":"object","properties":{},"additionalProperties":false}`)},
		{Name: "deposit", Strict: true, Effects: agent.Mutating, Handler: bankTool(bank, "deposit"), Idempotency: deposits(),
			Parameters: json.RawMessage(`{"type":"object","properties":{"amount":{"type":"integer","minimum":1},"pocket":{"type":"string"}},"required":["amount","pocket"],"additionalProperties":false}`)},
	}
	cfg := agent.Config{Provider: agent.Provider{Endpoint: endpoint, Model: "scripted", Tools: tools}, MaxSessions: 10000, Timeout: 10 * time.Second}
	if model := os.Getenv("SIM_MODEL"); model != "" {
		cfg.Provider.Model = model
		cfg.Provider.Instructions = os.Getenv("SIM_PROMPT")
		cfg.Provider.Tools = tools[1:] // Only balance and deposit for the savings sandbox.
		cfg.Timeout = 180 * time.Second
		cfg.MaxIterations = 7
		cfg.MaxToolCalls = 6
	}
	return agent.New(cfg)
}

func main() {
	impl, err := simulation(os.Getenv("HARNESS_ENDPOINT"), os.Getenv("SIM_BANK_URL"), os.Getenv("HARNESS_KNOWLEDGE_FILE"))
	if err != nil {
		log.Fatal(err)
	}
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		log.Fatal(err)
	}
	srv := grpc.NewServer()
	v1.RegisterAgentServer(srv, impl)
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	go func() { <-ctx.Done(); srv.Stop() }()
	log.Printf("gRPC listening on %s", listener.Addr())
	if err := srv.Serve(listener); err != nil && ctx.Err() == nil {
		log.Fatal(err)
	}
}

// Trial process for a single serial evaluation. The environment owns all
// approved reads. Never expose mutations as external read-only tools.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"os/signal"
	"strings"
	"syscall"

	"github.com/parabolabam/banking-harness/core/agent"
	v1 "github.com/parabolabam/banking-harness/core/api/v1"
	"google.golang.org/grpc"
)

func trial(path, endpoint, model, key string) (*agent.Server, error) {
	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	var cfg struct {
		Instructions string            `json:"instructions"`
		History      []json.RawMessage `json:"history"`
		Tools        []agent.Tool      `json:"tools"`
		ReadOnly     []string          `json:"read_only_tools"`
	}
	decoder := json.NewDecoder(file)
	decoder.DisallowUnknownFields()
	if decoder.Decode(&cfg) != nil || decoder.Decode(new(any)) != io.EOF || cfg.ReadOnly == nil || cfg.Tools == nil || strings.TrimSpace(cfg.Instructions) == "" {
		return nil, errors.New("invalid trial configuration")
	}
	// The approved plan supplies names independently from the tool schemas.
	// Fail on drift in either direction, even if the model never calls a tool.
	reviewed := make(map[string]bool)
	for _, name := range cfg.ReadOnly {
		if reviewed[name] || strings.TrimSpace(name) == "" {
			return nil, errors.New("invalid read-only allowlist")
		}
		reviewed[name] = true
	}
	for i, tool := range cfg.Tools {
		if !reviewed[tool.Name] {
			return nil, errors.New("unapproved tool")
		}
		cfg.Tools[i].Effects = agent.ReadOnly
		delete(reviewed, tool.Name)
	}
	if len(reviewed) != 0 {
		return nil, errors.New("missing approved tool")
	}
	return agent.New(agent.Config{
		MaxSessions: 1, InitialHistory: cfg.History,
		Provider: agent.Provider{Endpoint: endpoint, APIKey: key, Model: model, Instructions: cfg.Instructions, Tools: cfg.Tools},
	})
}

func serve() error {
	impl, err := trial(os.Getenv("TRIAL_CONFIG"), os.Getenv("HARNESS_ENDPOINT"), os.Getenv("HARNESS_MODEL"), os.Getenv("HARNESS_API_KEY"))
	if err != nil {
		return err
	}
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return err
	}
	srv := grpc.NewServer()
	v1.RegisterAgentServer(srv, impl)
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	go func() { <-ctx.Done(); srv.Stop() }()
	fmt.Fprintln(os.Stderr, "gRPC listening on", listener.Addr())
	if err := srv.Serve(listener); err != nil && ctx.Err() == nil {
		return err
	}
	return nil
}

func main() {
	if serve() != nil {
		// Avoid including tool descriptions, policies or endpoint details in logs.
		fmt.Fprintln(os.Stderr, "trial unavailable")
		os.Exit(1)
	}
}

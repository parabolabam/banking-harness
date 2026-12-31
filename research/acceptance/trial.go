// Trial process for a single serial evaluation. The environment owns every
// tool. The adapter hands each yielded call to it at most once.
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
	"time"

	"github.com/parabolabam/banking-harness/core/agent"
	v1 "github.com/parabolabam/banking-harness/core/api/v1"
	"google.golang.org/grpc"
)

// settings are part of the frozen plan. Every limit is explicit.
type settings struct {
	TimeoutSeconds     int     `json:"timeout_seconds"`
	MaxIterations      int     `json:"max_iterations"`
	MaxToolCalls       int     `json:"max_tool_calls"`
	MaxToolCorrections int     `json:"max_tool_corrections"`
	MaxRetries         int     `json:"max_retries"`
	MaxOutputRetries   int     `json:"max_output_retries"`
	MaxOutputTokens    int     `json:"max_output_tokens"`
	Tolerant           bool    `json:"tolerant"`
	ReasoningEffort    string  `json:"reasoning_effort"`
	Prices             *prices `json:"prices"`
}

type prices struct {
	Input       float64 `json:"input"`
	CachedInput float64 `json:"cached_input"`
	Output      float64 `json:"output"`
}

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
		Effects      map[string]string `json:"effects"`
		Harness      *settings         `json:"harness"`
	}
	decoder := json.NewDecoder(file)
	decoder.DisallowUnknownFields()
	if decoder.Decode(&cfg) != nil || decoder.Decode(new(any)) != io.EOF || cfg.Harness == nil || cfg.Harness.Prices == nil || cfg.Tools == nil || strings.TrimSpace(cfg.Instructions) == "" {
		return nil, errors.New("invalid trial configuration")
	}
	h := cfg.Harness
	if h.TimeoutSeconds < 1 || h.MaxIterations < 1 || h.MaxToolCalls < 1 || h.MaxOutputTokens < 1 {
		return nil, errors.New("trial limits must be explicit")
	}
	// The approved plan supplies effects independently from the tool schemas.
	// Fail on drift in either direction, even if the model never calls a tool.
	for i := range cfg.Tools {
		tool := &cfg.Tools[i]
		switch cfg.Effects[tool.Name] {
		case "read":
			tool.Effects = agent.ReadOnly
		case "write":
			tool.Effects, tool.OwnerDeduplicates = agent.Mutating, true
		default:
			return nil, errors.New("unapproved tool")
		}
		delete(cfg.Effects, tool.Name)
	}
	if len(cfg.Effects) != 0 {
		return nil, errors.New("missing approved tool")
	}
	return agent.New(agent.Config{
		MaxSessions: 1, InitialHistory: cfg.History,
		Timeout:            time.Duration(h.TimeoutSeconds) * time.Second,
		MaxIterations:      h.MaxIterations,
		MaxToolCalls:       h.MaxToolCalls,
		MaxToolCorrections: h.MaxToolCorrections,
		Prices:             &agent.Prices{Input: h.Prices.Input, Output: h.Prices.Output, CachedInput: &h.Prices.CachedInput},
		Provider: agent.Provider{
			Endpoint: endpoint, APIKey: key, Model: model, Instructions: cfg.Instructions, Tools: cfg.Tools,
			MaxRetries: h.MaxRetries, MaxOutputRetries: h.MaxOutputRetries, MaxOutputTokens: h.MaxOutputTokens,
			Tolerant: h.Tolerant, ReasoningEffort: h.ReasoningEffort,
		},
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

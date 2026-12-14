package main

import (
	"errors"
	"fmt"
	"strconv"
	"time"

	"github.com/parabolabam/banking-harness/core/agent"
	v1 "github.com/parabolabam/banking-harness/core/api/v1"
	sdk "go.opentelemetry.io/otel/sdk/trace"
	"google.golang.org/grpc"
)

// An unconfigured container retains the original health-only bootstrap.
func registerAgent(s *grpc.Server, get func(string) string, tp *sdk.TracerProvider) error {
	if get("HARNESS_MODEL") == "" {
		if get("HARNESS_KNOWLEDGE_FILE") != "" || get("HARNESS_RETRIEVAL_MODE") != "" {
			return errors.New("knowledge retrieval requires HARNESS_MODEL")
		}
		return nil
	}
	cfg, err := loadConfig(get)
	if err != nil {
		return err
	}
	cfg.Provider.Tools, err = knowledgeTools(get)
	if err != nil {
		return err
	}
	if tp != nil {
		cfg.Tracer = tp.Tracer("banking-harness/agent")
	}
	service, err := agent.New(cfg)
	if err != nil {
		return err
	}
	v1.RegisterAgentServer(s, service)
	return nil
}

func loadConfig(get func(string) string) (agent.Config, error) {
	cfg := agent.Config{Provider: agent.Provider{
		Model:        get("HARNESS_MODEL"),
		Endpoint:     get("HARNESS_ENDPOINT"),
		APIKey:       get("HARNESS_API_KEY"),
		Instructions: get("HARNESS_INSTRUCTIONS"),
	}}
	if cfg.Provider.Endpoint == "" {
		return cfg, errors.New("HARNESS_MODEL requires HARNESS_ENDPOINT")
	}

	// Omitted limits inherit runtime defaults. Explicit zeros must never disable limits.
	for key, dst := range map[string]*int{
		"HARNESS_MAX_TOOL_CORRECTIONS": &cfg.MaxToolCorrections,
		"HARNESS_MAX_OUTPUT_TOKENS":    &cfg.Provider.MaxOutputTokens,
		"HARNESS_MAX_REQUEST_BYTES":    &cfg.Provider.MaxRequestBytes,
		"HARNESS_MAX_SESSIONS":         &cfg.MaxSessions,
		"HARNESS_MAX_ITERATIONS":       &cfg.MaxIterations,
		"HARNESS_MAX_TOOL_CALLS":       &cfg.MaxToolCalls,
	} {
		if value := get(key); value != "" {
			n, err := strconv.Atoi(value)
			if err != nil || n <= 0 {
				return cfg, fmt.Errorf("%s must be a positive integer", key)
			}
			*dst = n
		}
	}
	for key, dst := range map[string]*time.Duration{
		"HARNESS_IDLE_TIMEOUT": &cfg.IdleTimeout,
		"HARNESS_TIMEOUT":      &cfg.Timeout,
	} {
		if value := get(key); value != "" {
			d, err := time.ParseDuration(value)
			if err != nil || d <= 0 {
				return cfg, fmt.Errorf("%s must be a positive duration", key)
			}
			*dst = d
		}
	}
	in, out := get("HARNESS_INPUT_USD_PER_MILLION"), get("HARNESS_OUTPUT_USD_PER_MILLION")
	if in != "" || out != "" {
		input, errIn := strconv.ParseFloat(in, 64)
		output, errOut := strconv.ParseFloat(out, 64)
		if errIn != nil || errOut != nil {
			return cfg, errors.New("set both HARNESS_INPUT_USD_PER_MILLION and HARNESS_OUTPUT_USD_PER_MILLION to numeric rates")
		}
		cfg.Prices = &agent.Prices{Input: input, Output: output}
	}
	return cfg, nil
}

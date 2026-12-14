package main

import (
	"strings"
	"testing"
	"time"

	"google.golang.org/grpc"
)

type env map[string]string

func (e env) get(key string) string { return e[key] }

func TestOptionalAgent(t *testing.T) {
	for _, enabled := range []bool{false, true} {
		vars := env{}
		if enabled {
			vars["HARNESS_MODEL"] = "offline"
			vars["HARNESS_ENDPOINT"] = "http://127.0.0.1:8080/v1/responses"
		}
		s := grpc.NewServer()
		if err := registerAgent(s, vars.get, nil); err != nil {
			t.Fatal(err)
		}
		if _, registered := s.GetServiceInfo()["harness.v1.Agent"]; registered != enabled {
			t.Errorf("agent registration = %v, want %v", registered, enabled)
		}
		s.Stop()
	}
}

func TestConfig(t *testing.T) {
	vars := env{
		"HARNESS_ENDPOINT":               "https://example.invalid/v1/responses",
		"HARNESS_MODEL":                  "test",
		"HARNESS_API_KEY":                "synthetic",
		"HARNESS_INSTRUCTIONS":           "respond briefly",
		"HARNESS_MAX_SESSIONS":           "20",
		"HARNESS_MAX_ITERATIONS":         "3",
		"HARNESS_MAX_TOOL_CALLS":         "2",
		"HARNESS_IDLE_TIMEOUT":           "2m",
		"HARNESS_TIMEOUT":                "5s",
		"HARNESS_INPUT_USD_PER_MILLION":  "0",
		"HARNESS_OUTPUT_USD_PER_MILLION": "2.5",
	}
	cfg, err := loadConfig(vars.get)
	if err != nil {
		t.Fatal(err)
	}
	p := cfg.Provider
	if p.Endpoint != vars["HARNESS_ENDPOINT"] || p.Model != "test" ||
		p.APIKey != "synthetic" || p.Instructions != "respond briefly" || len(p.Tools) != 0 {
		t.Error("unexpected provider configuration")
	}
	if cfg.MaxSessions != 20 || cfg.MaxIterations != 3 || cfg.MaxToolCalls != 2 ||
		cfg.IdleTimeout != 2*time.Minute || cfg.Timeout != 5*time.Second {
		t.Error("incorrect limits")
	}
	if cfg.Prices == nil || cfg.Prices.Input != 0 || cfg.Prices.Output != 2.5 {
		t.Error("incorrect prices")
	}
}

func TestRejectInvalidConfiguration(t *testing.T) {
	for name, value := range map[string]string{
		"HARNESS_MAX_ITERATIONS":         "0",
		"HARNESS_MAX_TOOL_CALLS":         "-1",
		"HARNESS_MAX_SESSIONS":           "invalid",
		"HARNESS_TIMEOUT":                "0s",
		"HARNESS_IDLE_TIMEOUT":           "15",
		"HARNESS_ENDPOINT":               "",
		"HARNESS_INPUT_USD_PER_MILLION":  "1",
		"HARNESS_OUTPUT_USD_PER_MILLION": "NaN",
	} {
		vars := env{
			"HARNESS_MODEL":    "test",
			"HARNESS_ENDPOINT": "https://example.invalid/v1/responses",
			"HARNESS_API_KEY":  "sentinel",
		}
		vars[name] = value
		if name == "HARNESS_OUTPUT_USD_PER_MILLION" {
			vars["HARNESS_INPUT_USD_PER_MILLION"] = "0"
		}
		s := grpc.NewServer()
		err := registerAgent(s, vars.get, nil)
		s.Stop()
		if err == nil || strings.Contains(err.Error(), "sentinel") {
			t.Errorf("expected sanitized error for %s", name)
		}
	}
}

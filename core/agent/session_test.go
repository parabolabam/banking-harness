package agent

import (
	"encoding/json"
	"testing"
	"time"
)

func TestRejectUnsafeSetup(t *testing.T) {
	good := Provider{Endpoint: "https://example.org/v1/responses", Model: "demo"}
	for _, c := range []Config{
		{}, {Provider: Provider{Endpoint: "http://example.org/v1/responses", Model: "demo"}},
		{Provider: Provider{Endpoint: "http://localhost/v1/responses", Model: "demo", APIKey: "secret"}},
		{Provider: good, Timeout: -time.Second}, {Provider: good, Prices: &Prices{Input: -1}},
		{Provider: Provider{Endpoint: good.Endpoint, Model: "demo", Tools: []Tool{{Name: "echo", Parameters: json.RawMessage(`{"type":"object","additionalProperties":false}`)}}}},
	} {
		if _, err := New(c); err == nil {
			t.Error("invalid configuration accepted")
		}
	}
}

package agent

import (
	"encoding/json"
	"testing"
)

func TestRegistrationRequiresStrictSchemas(t *testing.T) {
	const closed = `,"additionalProperties":false`
	for _, tc := range []struct {
		name, schema string
		ok           bool
	}{
		{"empty", `{"type":"object"` + closed + `}`, true},
		{"nullable", `{"type":"object","properties":{"a":{"type":["string","null"]}},"required":["a"]` + closed + `}`, true},
		{"property named default", `{"type":"object","properties":{"default":{"type":"string"}},"required":["default"]` + closed + `}`, true},
		{"open", `{"type":"object"}`, false},
		{"optional", `{"type":"object","properties":{"a":{"type":"string"}}` + closed + `}`, false},
		{"default", `{"type":"object","properties":{"a":{"type":"string","default":"x"}},"required":["a"]` + closed + `}`, false},
		{"open nested", `{"type":"object","properties":{"a":{"type":["object","null"]}},"required":["a"]` + closed + `}`, false},
		{"open item", `{"type":"object","properties":{"a":{"type":"array","items":{"type":"object"}}},"required":["a"]` + closed + `}`, false},
		{"open option", `{"type":"object","properties":{"a":{"anyOf":[{"type":"object"},{"type":"null"}]}},"required":["a"]` + closed + `}`, false},
		{"open definition", `{"type":"object","$defs":{"b":{"type":"object"}}` + closed + `}`, false},
		{"one of", `{"type":"object","properties":{"a":{"oneOf":[{"type":"string"}]}},"required":["a"]` + closed + `}`, false},
	} {
		_, err := register([]Tool{{Name: "x", Effects: ReadOnly, Parameters: json.RawMessage(tc.schema)}})
		if (err == nil) != tc.ok {
			t.Errorf("%s: %v", tc.name, err)
		}
	}
}

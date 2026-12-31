package agent

import (
	"fmt"
	"slices"
)

// Providers reject these keywords in strict mode or ignore them silently.
var looseKeywords = []string{
	"allOf", "oneOf", "not", "if", "then", "else", "default", "patternProperties",
	"dependentRequired", "dependentSchemas", "dependencies", "unevaluatedProperties",
}

// checkStrict reports why a provider could not enforce the schema in strict
// mode: every object must be closed and must require all of its properties.
// Express an optional property as nullable.
func checkStrict(node any, path string) error {
	schema, ok := node.(map[string]any)
	if !ok {
		return fmt.Errorf("%s: strict mode needs a schema object", path)
	}
	for _, key := range looseKeywords {
		if _, found := schema[key]; found {
			return fmt.Errorf("%s: strict mode does not support %q", path, key)
		}
	}
	properties, _ := schema["properties"].(map[string]any)
	kinds, _ := schema["type"].([]any)
	if schema["type"] == "object" || slices.Contains(kinds, any("object")) || properties != nil {
		if schema["additionalProperties"] != false {
			return fmt.Errorf("%s: strict mode needs additionalProperties false", path)
		}
		required, _ := schema["required"].([]any)
		for name, child := range properties {
			if !slices.Contains(required, any(name)) {
				return fmt.Errorf("%s: strict mode needs %q in required, make it nullable instead", path, name)
			}
			if err := checkStrict(child, path+"."+name); err != nil {
				return err
			}
		}
	}
	if items, found := schema["items"]; found {
		if err := checkStrict(items, path+"[]"); err != nil {
			return err
		}
	}
	for _, key := range []string{"$defs", "definitions"} {
		defs, _ := schema[key].(map[string]any)
		for name, child := range defs {
			if err := checkStrict(child, path+"."+key+"."+name); err != nil {
				return err
			}
		}
	}
	options, _ := schema["anyOf"].([]any)
	for _, child := range options {
		if err := checkStrict(child, path+".anyOf"); err != nil {
			return err
		}
	}
	return nil
}

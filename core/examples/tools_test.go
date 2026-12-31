// These fictional banks use different knowledge stores. No API keys or network required.
package examples_test

import (
	"context"
	"encoding/json"
	"strings"
	"testing"

	"github.com/parabolabam/banking-harness/core/agent"
)

func TestBankTools(t *testing.T) {
	// Only the application supplies the customer's language.
	resolve := func(context.Context, string, string) (json.RawMessage, error) {
		return json.RawMessage(`{"language":"es"}`), nil
	}
	tools := []agent.Tool{search, lookup}
	_, err := agent.New(agent.Config{
		Provider:       agent.Provider{Model: "example", Endpoint: "https://example.invalid/v1/responses", Tools: tools},
		ResolveContext: resolve,
	})
	if err != nil {
		t.Fatal(err)
	}

	// Exercise handlers independently of the model and transport.
	ctx := context.Background()
	data, err := resolve(ctx, "conversation", "execution")
	if err != nil {
		t.Fatal(err)
	}
	execution, err := agent.NewExecution("conversation", "execution", data)
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		tool       agent.Tool
		args, want string
	}{
		{search, `{"query":"fees","filters":null}`, "Card fees; Loan fees"},
		{search, `{"query":"fees","filters":{"product":"loan"}}`, "Loan fees"},
		{lookup, `{"article":7}`, "Plazos"},
	} {
		got, err := tc.tool.Handler(ctx, execution, json.RawMessage(tc.args))
		if err != nil || got != tc.want {
			t.Errorf("%s(%s) = %q, %v, want %q", tc.tool.Name, tc.args, got, err, tc.want)
		}
	}
}

// Bank A searches titles, optionally restricting the product.
var search = agent.Tool{
	Name:        "search_titles",
	Description: "Search policy titles by text and optional product.",
	Effects:     agent.ReadOnly,
	Parameters: json.RawMessage(`{
        "type":"object", "required":["query","filters"], "additionalProperties":false,
        "properties":{
            "query":{"type":"string","minLength":1},
            "filters":{"type":["object","null"],"additionalProperties":false,"required":["product"],
                "properties":{"product":{"type":["string","null"],"enum":["card","loan",null]}}}
        }
    }`),
	Handler: func(_ context.Context, _ agent.Execution, raw json.RawMessage) (string, error) {
		var args struct {
			Query   string
			Filters struct{ Product string }
		}
		if err := json.Unmarshal(raw, &args); err != nil {
			return "", err
		}
		var titles []string
		for _, doc := range []struct{ product, title string }{{"card", "Card fees"}, {"loan", "Loan fees"}} {
			if p := args.Filters.Product; p != "" && doc.product != p {
				continue
			}
			if strings.Contains(strings.ToLower(doc.title), strings.ToLower(args.Query)) {
				titles = append(titles, doc.title)
			}
		}
		return strings.Join(titles, "; "), nil
	},
}

// Bank B looks up a numbered article in the language from trusted context.
var lookup = agent.Tool{
	Name:        "get_article",
	Description: "Read a numbered policy article.",
	Effects:     agent.ReadOnly,
	Parameters: json.RawMessage(`{
        "type":"object","required":["article"],"additionalProperties":false,
        "properties":{"article":{"type":"integer","minimum":1}}
    }`),
	Handler: func(_ context.Context, execution agent.Execution, raw json.RawMessage) (string, error) {
		var args struct{ Article int }
		var customer struct{ Language string }
		if err := json.Unmarshal(raw, &args); err != nil {
			return "", err
		}
		if err := json.Unmarshal(execution.Data(), &customer); err != nil {
			return "", err
		}
		articles := map[int]map[string]string{7: {"en": "Deadlines", "es": "Plazos"}}
		if title, ok := articles[args.Article][customer.Language]; ok {
			return title, nil
		}
		return "Article unavailable", nil
	},
}

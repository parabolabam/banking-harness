package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestKnowledgeConfig(t *testing.T) {
	file := filepath.Join(t.TempDir(), "articles.json")
	if err := os.WriteFile(file, []byte(`[{"id":"one","title":"Demo","text":"Example","url":"https://example.org/help"}]`), 0600); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name, mode, path string
		ok               bool
	}{
		{"disabled", "", "", true}, {"offline", "bm25", file, true}, {"missing file", "bm25", "", false}, {"missing encoder", "", file, false}, {"unknown", "approx", file, false}, {"missing source", "bm25", file + "-missing", false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			e := env{"HARNESS_KNOWLEDGE_FILE": tc.path, "HARNESS_RETRIEVAL_MODE": tc.mode}
			tools, err := knowledgeTools(e.get)
			if (err == nil) != tc.ok {
				t.Fatalf("got %v", err)
			}
			if tc.ok && tc.path != "" && (len(tools) != 1 || tools[0].Name != "search_knowledge") {
				t.Fatal("missing tool")
			}
			if tc.path == "" && len(tools) > 0 {
				t.Fatal("unexpected tool")
			}
		})
	}
}

func TestKnowledgeRequiresModel(t *testing.T) {
	for _, key := range []string{"HARNESS_KNOWLEDGE_FILE", "HARNESS_RETRIEVAL_MODE"} {
		if err := registerAgent(nil, env{key: "configured"}.get, nil); err == nil {
			t.Errorf("accepted %s without model", key)
		}
	}
}

func TestKnowledgeRequiresSource(t *testing.T) {
	file := filepath.Join(t.TempDir(), "invalid.json")
	if err := os.WriteFile(file, []byte(`[{"id":"a","title":"Title","text":"Body"}]`), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := knowledgeTools(env{"HARNESS_KNOWLEDGE_FILE": file, "HARNESS_RETRIEVAL_MODE": "bm25"}.get); err == nil {
		t.Fatal("accepted missing source")
	}
}

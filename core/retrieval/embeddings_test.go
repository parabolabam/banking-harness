package retrieval

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strings"
	"testing"
)

func TestHTTPEncoder(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Model string
			Input []string
		}
		if r.Method != "POST" || r.URL.Path != "/v1/embeddings" || r.Header.Get("Content-Type") != "application/json" || r.Header.Get("Authorization") != "" || json.NewDecoder(r.Body).Decode(&body) != nil || body.Model != "test" || !reflect.DeepEqual(body.Input, []string{"first", "second"}) {
			t.Error("unexpected embeddings request")
		}
		io.WriteString(w, `{"data":[{"index":1,"embedding":[3,4]},{"index":0,"embedding":[1,2]}]}`)
	}))
	defer server.Close()
	encode, err := HTTPEncoder(server.URL+"/v1/embeddings", "test", "")
	if err != nil {
		t.Fatal(err)
	}
	got, err := encode(t.Context(), []string{"first", "second"})
	if err != nil || !reflect.DeepEqual(got, [][]float64{{1, 2}, {3, 4}}) {
		t.Fatalf("unexpected data %v %v", got, err)
	}
	ctx, cancel := context.WithCancel(t.Context())
	cancel()
	if _, err := encode(ctx, []string{"first"}); !errors.Is(err, context.Canceled) {
		t.Fatal("expected cancellation")
	}
}

func TestHTTPEncoderConfiguration(t *testing.T) {
	for _, tc := range [][3]string{
		{"", "m", ""}, {"https://example.org", " ", "key"}, {"http://example.org", "m", ""}, {"http://localhost:8000", "m", "secret"}, {"https://secret@example.org", "m", ""}, {"https://example.org?key=secret", "m", ""}, {"https://example.org", "m", "secret\r\nX: bad"},
	} {
		if _, err := HTTPEncoder(tc[0], tc[1], tc[2]); err == nil || strings.Contains(err.Error(), "secret") {
			t.Error("expected sanitized configuration error")
		}
	}
	if _, err := HTTPEncoder("https://example.org/v1/embeddings", "m", "secret"); err != nil {
		t.Fatal(err)
	}
}

func TestHTTPEncoderFailures(t *testing.T) {
	for _, body := range []string{
		`[{"index":0,"embedding":[1]}]`,
		`[{"index":0,"embedding":[1]},{"index":0,"embedding":[2]}]`,
		`[{"index":0,"embedding":[1]},{"index":2,"embedding":[2]}]`,
		`[{"index":0,"embedding":[1]},{"embedding":[2]}]`,
		`[{"index":0,"embedding":[1]},{"index":1,"embedding":[2,3]}]`,
		`[{"index":0,"embedding":[1]},{"index":1,"embedding":[]}]`,
		`[{"index":0,"embedding":[null,1]},{"index":1,"embedding":[2,3]}]`,
		`"secret"`, "redirect", "failure",
	} {
		t.Run(body, func(t *testing.T) {
			s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.URL.Path != "/" {
					t.Error("followed redirect")
					return
				}
				switch body {
				case "redirect":
					http.Redirect(w, r, "/secret", http.StatusTemporaryRedirect)
				case "failure":
					http.Error(w, "secret", http.StatusBadGateway)
				default:
					io.WriteString(w, `{"data":`+body+"}")
				}
			}))
			defer s.Close()
			enc, err := HTTPEncoder(s.URL, "m", "")
			if err != nil {
				t.Fatal(err)
			}
			if out, err := enc(t.Context(), []string{"a", "b"}); out != nil || err == nil || strings.Contains(err.Error(), "secret") {
				t.Error("expected sanitized error without partial result")
			}
		})
	}
}

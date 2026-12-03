package integration

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/acme/obligations-api/internal/mockdownstream"
	"github.com/acme/obligations-api/internal/obligations"
)

func newServer(t *testing.T) *httptest.Server {
	t.Helper()
	downstream := httptest.NewServer(mockdownstream.Handler(io.Discard))
	t.Cleanup(downstream.Close)
	h := &obligations.Handler{Client: &obligations.Client{BaseURL: downstream.URL, HTTP: http.DefaultClient}}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /organizations/{orgId}/businessData/obligations", h.List)
	srv := httptest.NewServer(mux)
	t.Cleanup(srv.Close)
	return srv
}

func list(t *testing.T, srv *httptest.Server, query string) []obligations.Obligation {
	t.Helper()
	resp, err := http.Get(srv.URL + "/organizations/org-1/businessData/obligations" + query)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("status %d", resp.StatusCode)
	}
	var body struct {
		Value []obligations.Obligation `json:"value"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&body); err != nil {
		t.Fatal(err)
	}
	return body.Value
}

func TestListObligations(t *testing.T) {
	if got := list(t, newServer(t), ""); len(got) != 4 {
		t.Fatalf("got %d obligations, want 4", len(got))
	}
}

func TestListObligationsByStatus(t *testing.T) {
	got := list(t, newServer(t), "?status=active")
	if len(got) != 2 || got[0].ID != "ob-1" || got[1].ID != "ob-3" {
		t.Fatalf("got %+v, want ob-1 and ob-3", got)
	}
}

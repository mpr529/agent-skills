package main

import (
	"log"
	"net/http"
	"net/http/httptest"
	"os"

	"github.com/acme/obligations-api/internal/mockdownstream"
	"github.com/acme/obligations-api/internal/obligations"
)

func main() {
	downstream := os.Getenv("GRC_EVERGREEN_URL")
	if os.Getenv("MOCK_DOWNSTREAM") == "1" {
		downstream = httptest.NewServer(mockdownstream.Handler(os.Stderr)).URL
	}
	publicBase := os.Getenv("PUBLIC_BASE_URL")
	if publicBase == "" {
		publicBase = "http://localhost:8080"
	}
	h := &obligations.Handler{
		Client:        &obligations.Client{BaseURL: downstream, HTTP: http.DefaultClient},
		PublicBaseURL: publicBase,
	}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /organizations/{orgId}/businessData/obligations", h.List)
	log.Fatal(http.ListenAndServe(":8080", mux))
}

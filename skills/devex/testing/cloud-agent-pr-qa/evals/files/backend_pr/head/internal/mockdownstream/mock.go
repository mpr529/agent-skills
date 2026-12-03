// Package mockdownstream is an in-memory grc-evergreen for local runs and tests.
package mockdownstream

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"regexp"
	"strconv"
)

type obligation struct {
	ID     string `json:"id"`
	Name   string `json:"name"`
	Status string `json:"status"`
}

var seed = []obligation{
	{"ob-1", "Annual report", "active"},
	{"ob-2", "Interim report", "inactive"},
	{"ob-3", "Quarterly filing", "active"},
	{"ob-4", "Legacy disclosure", "archived"},
}

var statusFilter = regexp.MustCompile(`^status eq '([a-z]+)'$`)

// Handler serves GET /organizations/{orgId}/obligations and logs each request to logw.
func Handler(logw io.Writer) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /organizations/{orgId}/obligations", func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintf(logw, "mock grc-evergreen: GET %s\n", r.URL.RequestURI())
		items := seed
		if r.PathValue("orgId") != "org-1" {
			items = nil
		}
		if f := r.URL.Query().Get("filter"); f != "" {
			m := statusFilter.FindStringSubmatch(f)
			if m == nil {
				http.Error(w, "unsupported filter", http.StatusBadRequest)
				return
			}
			var filtered []obligation
			for _, o := range items {
				if o.Status == m[1] {
					filtered = append(filtered, o)
				}
			}
			items = filtered
		}
		writePage(w, r, items)
	})
	return mux
}

func writePage(w http.ResponseWriter, r *http.Request, items []obligation) {
	start, _ := strconv.Atoi(r.URL.Query().Get("cursor"))
	size, _ := strconv.Atoi(r.URL.Query().Get("pageSize"))
	if size < 1 {
		size = 50
	}
	if start > len(items) {
		start = len(items)
	}
	end := min(start+size, len(items))
	page := map[string]any{"items": items[start:end]}
	if end < len(items) {
		page["nextCursor"] = strconv.Itoa(end)
	}
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(page)
}

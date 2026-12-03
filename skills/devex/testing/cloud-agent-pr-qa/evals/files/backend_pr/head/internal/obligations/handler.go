package obligations

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/url"
	"slices"
	"strconv"
)

var validStatuses = []string{"active", "inactive", "archived"}

type Handler struct {
	Client        *Client
	PublicBaseURL string
}

type listResponse struct {
	NextLink string       `json:"@nextLink,omitempty"`
	Value    []Obligation `json:"value"`
}

func (h *Handler) List(w http.ResponseWriter, r *http.Request) {
	orgID := r.PathValue("orgId")
	q := r.URL.Query()
	pageSize := 0
	if s := q.Get("$maxpagesize"); s != "" {
		n, err := strconv.Atoi(s)
		if err != nil || n < 1 || n > 100 {
			writeError(w, http.StatusBadRequest, "invalidPageSize", "$maxpagesize must be between 1 and 100")
			return
		}
		pageSize = n
	}
	status := q.Get("status")
	if status != "" && !slices.Contains(validStatuses, status) {
		writeError(w, http.StatusBadRequest, "invalidStatus", "status must be one of active, inactive, archived")
		return
	}
	page, err := h.Client.List(r.Context(), orgID, ListOptions{PageSize: pageSize, Cursor: q.Get("$next"), Status: status})
	if err != nil {
		writeError(w, http.StatusBadGateway, "downstreamError", "couldn't load obligations")
		return
	}
	resp := listResponse{Value: page.Items}
	if page.NextCursor != "" {
		next := url.Values{"$next": {page.NextCursor}}
		if pageSize > 0 {
			next.Set("$maxpagesize", strconv.Itoa(pageSize))
		}
		if status != "" {
			next.Set("status", status)
		}
		resp.NextLink = fmt.Sprintf("%s/organizations/%s/businessData/obligations?%s", h.PublicBaseURL, orgID, next.Encode())
	}
	writeJSON(w, http.StatusOK, resp)
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func writeError(w http.ResponseWriter, status int, code, message string) {
	writeJSON(w, status, map[string]string{"code": code, "message": message})
}

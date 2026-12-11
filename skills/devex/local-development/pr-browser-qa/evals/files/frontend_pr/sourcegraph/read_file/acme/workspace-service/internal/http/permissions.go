package http

import (
	"errors"
	"net/http"

	"github.com/acme/workspace-service/internal/store"
	"github.com/go-chi/chi/v5"
)

// Mounted in routes.go as r.Get("/api/v1/workspaces/{id}/permissions", h.GetPermissions).

type permissionsResponse struct {
	Permissions []string `json:"permissions"`
}

// GetPermissions lists what the current user may do in a workspace.
func (h *Handler) GetPermissions(w http.ResponseWriter, r *http.Request) {
	ctx := r.Context()
	ws, err := h.Workspaces.Get(ctx, chi.URLParam(r, "id"))
	if errors.Is(err, store.ErrNotFound) {
		writeError(w, http.StatusNotFound, "workspace_not_found", "This workspace no longer exists.", nil)
		return
	} else if err != nil {
		writeInternal(w, r, err)
		return
	}
	perms := h.Authz.List(ctx, userFrom(ctx), ws.ID)
	if len(perms) == 0 {
		writeError(w, http.StatusForbidden, "forbidden", "", nil)
		return
	}
	writeJSON(w, http.StatusOK, permissionsResponse{Permissions: perms})
}

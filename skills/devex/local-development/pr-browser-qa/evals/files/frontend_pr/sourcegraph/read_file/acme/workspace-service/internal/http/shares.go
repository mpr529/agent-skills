package http

import (
	"encoding/json"
	"errors"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/acme/workspace-service/internal/store"
	"github.com/go-chi/chi/v5"
)

// Mounted in routes.go as r.Post("/api/v1/workspaces/{id}/shares", h.CreateShare).
// The gateway authenticates the session and puts the user on the context; there is no
// auth middleware on this route.
// Invite rate limiting is per user and is checked first, in the handler.

var emailRE = regexp.MustCompile(`^[^@\s]+@[^@\s]+\.[^@\s]+$`)

type createShareRequest struct {
	Email string `json:"email"`
	Role  string `json:"role"`
}

type shareJSON struct {
	ID        string    `json:"id"`
	Email     string    `json:"email"`
	Role      string    `json:"role"`
	Status    string    `json:"status"`
	CreatedAt time.Time `json:"created_at"`
}

type shareResponse struct {
	Share shareJSON `json:"share"`
}

// CreateShare invites someone to a workspace by email.
func (h *Handler) CreateShare(w http.ResponseWriter, r *http.Request) {
	ctx := r.Context()
	user := userFrom(ctx)
	wsID := chi.URLParam(r, "id")

	if ok, retryAfter := h.InviteLimiter.Allow(user.ID); !ok {
		w.Header().Set("Retry-After", strconv.Itoa(int(retryAfter.Seconds())))
		writeError(w, http.StatusTooManyRequests, "rate_limited", "Too many invites. Try again later.", nil)
		return
	}

	var req createShareRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeError(w, http.StatusBadRequest, "invalid_body", "Request body must be JSON.", nil)
		return
	}
	email := strings.ToLower(strings.TrimSpace(req.Email))
	if !emailRE.MatchString(email) {
		writeError(w, http.StatusBadRequest, "invalid_email", "Enter a valid email address.", nil)
		return
	}

	ws, err := h.Workspaces.Get(ctx, wsID)
	if errors.Is(err, store.ErrNotFound) {
		writeError(w, http.StatusNotFound, "workspace_not_found", "This workspace no longer exists.", nil)
		return
	} else if err != nil {
		writeInternal(w, r, err)
		return
	}
	if !h.Authz.Can(ctx, user, "workspace:share", ws.ID) {
		writeError(w, http.StatusForbidden, "forbidden", "", nil)
		return
	}
	if len(ws.AllowedDomains) > 0 && !domainAllowed(email, ws.AllowedDomains) {
		writeError(w, http.StatusUnprocessableEntity, "domain_not_allowed",
			"Invites to this workspace are limited to approved email domains.",
			map[string]any{"allowed_domains": ws.AllowedDomains})
		return
	}

	share, err := h.Shares.Create(ctx, ws.ID, email, req.Role, user.ID)
	if errors.Is(err, store.ErrAlreadyShared) {
		writeError(w, http.StatusConflict, "already_shared", email+" already has access to this workspace.", nil)
		return
	} else if err != nil {
		writeInternal(w, r, err)
		return
	}

	writeJSON(w, http.StatusCreated, shareResponse{Share: shareJSON{
		ID: share.ID, Email: share.Email, Role: share.Role, Status: "pending", CreatedAt: share.CreatedAt,
	}})
}

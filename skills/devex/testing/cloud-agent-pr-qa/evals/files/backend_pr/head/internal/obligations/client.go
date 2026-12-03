package obligations

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/url"
	"strconv"
)

type Obligation struct {
	ID     string `json:"id"`
	Name   string `json:"name"`
	Status string `json:"status"`
}

type Page struct {
	Items      []Obligation `json:"items"`
	NextCursor string       `json:"nextCursor,omitempty"`
}

type ListOptions struct {
	PageSize int
	Cursor   string
	// Status, when set, limits the list to obligations with that status.
	Status string
}

// Client calls grc-evergreen.
type Client struct {
	BaseURL string
	HTTP    *http.Client
}

func (c *Client) List(ctx context.Context, orgID string, opts ListOptions) (Page, error) {
	q := url.Values{}
	if opts.PageSize > 0 {
		q.Set("pageSize", strconv.Itoa(opts.PageSize))
	}
	if opts.Cursor != "" {
		q.Set("cursor", opts.Cursor)
	}
	if opts.Status != "" {
		q.Set("filter", fmt.Sprintf("status eq '%s'", opts.Status))
	}
	u := fmt.Sprintf("%s/organizations/%s/obligations?%s", c.BaseURL, url.PathEscape(orgID), q.Encode())
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, u, nil)
	if err != nil {
		return Page{}, err
	}
	resp, err := c.HTTP.Do(req)
	if err != nil {
		return Page{}, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return Page{}, fmt.Errorf("grc-evergreen returned %d", resp.StatusCode)
	}
	var page Page
	return page, json.NewDecoder(resp.Body).Decode(&page)
}

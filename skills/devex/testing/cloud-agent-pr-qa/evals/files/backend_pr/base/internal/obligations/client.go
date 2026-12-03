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

// Client calls grc-evergreen.
type Client struct {
	BaseURL string
	HTTP    *http.Client
}

func (c *Client) List(ctx context.Context, orgID string, pageSize int, cursor string) (Page, error) {
	q := url.Values{}
	if pageSize > 0 {
		q.Set("pageSize", strconv.Itoa(pageSize))
	}
	if cursor != "" {
		q.Set("cursor", cursor)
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

// Package retry wraps an http.Client.
package retry

import (
	"net/http"
)

// Client sends requests through HTTP.
type Client struct{ HTTP *http.Client }

// Do sends req once.
func (c *Client) Do(req *http.Request) (*http.Response, error) {
	return c.HTTP.Do(req)
}

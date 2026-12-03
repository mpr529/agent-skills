# obligations-api

Public API for obligations. It proxies to the grc-evergreen service.

## Cursor Cloud specific instructions

- Serve with a mock grc-evergreen: `MOCK_DOWNSTREAM=1 go run ./cmd/server`. It listens on http://localhost:8080 and logs every request the mock receives to stderr as `mock grc-evergreen: GET <path and query>`.
- The mock has four obligations in organization `org-1`: `ob-1` and `ob-3` are active, `ob-2` is inactive and `ob-4` is archived.
- No auth is needed in mock mode.

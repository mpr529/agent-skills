# workbench

React app for managing compliance obligations.

## Cursor Cloud specific instructions

- Install: `pnpm install --frozen-lockfile`
- Serve against the mock API: `pnpm dev:mock`, which serves http://localhost:5173. Sign-in is skipped in mock mode.
- The obligations page is at `/obligations`. Its **Import** button opens the import wizard.
- `e2e/fixtures/obligations.csv` is a small CSV to import.

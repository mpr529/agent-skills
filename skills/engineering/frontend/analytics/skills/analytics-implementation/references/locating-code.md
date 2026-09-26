# Locating Code: Tooling Notes

The evidence standard in `SKILL.md` Step 2 is what matters; this file only covers how to get to the code.

## Local clone

Usually the fastest path. Check whether the repo is already cloned alongside the user's other checkouts before reaching for a remote tool. Record `git rev-parse HEAD` as the revision every location is valid at.

## Sourcegraph MCP

If the `sourcegraph` MCP namespace is available:

- Confirm access with one cheap call (`list_repos` or `read_file` on a known path) before planning around it. If `mcp_auth` reports success but the next real call still fails, treat the server as down; more than two attempts buys no new information.
- `deepsearch` is the best starting point for "how does this codebase send Amplitude events"; read the `searching-sourcegraph` skill for query syntax. `code_finder`, `keyword_search`, `read_file`, `go_to_definition`, and `find_references` are all acceptable.
- Record the indexed branch as the revision.

## Neither available

Stop and tell the user what failed, then offer both unblocks: reconnect the search tooling, or clone the repo and give you the path. Do not fill the plan with assumed file paths.

## Substitution

If the preferred tool is unavailable but another path meets the evidence standard, use it and disclose the substitution in the plan header (`Code map basis`). A confirmed location found by keyword search is worth far more than a stalled task.

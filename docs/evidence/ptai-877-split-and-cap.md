# PTAI-877: split connect.py, $2 cap, and the auth-text ordering fix

| Field | Value |
| --- | --- |
| Branch and PR | `cursor/ptai-877-skill-pack-fix-7a6b`, pushed to `cursor/ptai-877-skill-pack-c5d3` (PR #209, draft) |
| Start head | `31831865f4e4044ad46f8f39f3a223d511f30a5a` |
| Final code head this file was written on | `2accd3b52f810064c8fac711beb5c07e897351e8` |
| Raw evidence | [before](ptai-877-split-and-cap-before.txt), [split](ptai-877-split-and-cap-split.txt), [before the fix](ptai-877-split-and-cap-before-fix.txt), [after](ptai-877-split-and-cap-after.txt), [diffs](ptai-877-split-and-cap-diffs.txt) |
| Earlier evidence, kept | the `ptai-877-verify-*` and `ptai-877-connect-mcp-fix*` files |

## Commits

| Commit | What |
| --- | --- |
| `9c5206c` | Split `connect.py` into modules. Behavior unchanged, proved against `31831865`. |
| `f0a0018` | Typed `TerminalResult` model in `claude_client.py`. Behavior unchanged, proved against the split. |
| `381e3e9` | `--max-budget-usd 2` on the `claude -p` call, budget-hit selftest, SKILL.md cap wording. |
| `6d747ec` | Auth-text fix: result text decides nothing unless the subtype is a known success. Three failing tests first, then the fix. |
| `2accd3b` | SKILL.md corrects the measured cost to $0.019. |
| this commit | Evidence only. |

## Line counts, `scripts/`

| File | Before (`31831865`) | Final (`2accd3b`) |
| --- | --- | --- |
| `connect.py` | 1,721 | 319 |
| `models.py` | not present | 43 |
| `config_file.py` | not present | 154 |
| `clients.py` | not present | 292 |
| `catalog.py` | not present | 458 |
| `mcp_http.py` | not present | 204 |
| `claude_client.py` | not present | 226 |
| `verify_servers.py` | not present | 84 |
| `reconcile.py` | not present | 124 |
| **Total** | **1,721** | **1,904** |

The total grows because each new module has its own imports and a docstring. The largest file is `catalog.py` at 458 lines, so every file is under 1,000.

Not in `scripts/`: `tests/connect-mcp/connect_selftest.py` is 3,268 lines. It is the fixture harness, outside the rule you set for `scripts/`. It is not split here.

## The split, and where it stops

The seams are the ones the code already had. Each top-level definition moved byte for byte, with its comment block, into the module that owns it. The only text edit is a `config_file.` prefix on the config calls inside `apply()`, so the harness can patch the owning module.

| Module | Holds | Why this seam |
| --- | --- | --- |
| `models.py` | `Status`, `Verdict`, `Transport`, `ClientRun`, `Refused`, `CatalogError` | shared types, no logic |
| `config_file.py` | the sibling lock, the atomic write, the refusal | the file-safety primitives |
| `clients.py` | client detection, planning, apply | per-client config |
| `catalog.py` | `servers.json` and the read-only allowlist, parse and validate | the catalog contract |
| `mcp_http.py` | the streamable-HTTP handshake and the read-tool call | the HTTP transport |
| `claude_client.py` | argv, run, stream parse, `TerminalResult`, outcome, `ClaudeCode` | the Claude Code adapter |
| `verify_servers.py` | per-server verify dispatch and the client gating | the verify decision |
| `reconcile.py` | the snapshot schema and drift | the drift check |
| `connect.py` | the CLI, and a re-export block for the harness and the quickstart gate | the entry point |

The split stops there. The next candidate seam would be the `apply` orchestration, but it sits between detect, plan, and the writer, and cutting it would have meant rewriting call sites. You asked for no arbitrary cuts, and every file is already under the limit.

The `connect.py` re-export block exists because the selftest harness and the quickstart gate import these names through `connect.py`. It is commented in the file.

## Proof that the split did not change behavior

The bundle covers: selftest under `python3` and `python3 -O`, `validate`, the CI unit loop (`tests/*/`), the pack verifier, the quickstart gate, the CLI transcripts (`detect`, `plan`, `apply` twice, the lock and temp file check, `snapshot`, `reconcile`, and three error paths), `--help` and `verify --help`, and the skill scan.

Diff A, `31831865` (before) against `9c5206c` (split), after normalizing temporary paths and test timings:

- Pack verifier: `76 files` becomes `84 files`. The eight new modules are in the tarball.
- Scanner: the three known findings move from `scripts/connect.py:201, 207, 274` to `scripts/clients.py:88, 94, 161`. The code is the same, and no new finding appeared.

Nothing else differs. Selftest is `118` in both, under both interpreters. `validate`, the unit loop (4, 117, and 3 tests), the quickstart gate (8 checks, 7 rules), every CLI transcript, every exit code, and both `--help` texts are byte-identical.

The typed model (`f0a0018`) was checked the same way against the split: diff E is empty.

## The $2 cap

Measured with the real Claude Code 2.1.303 CLI. A mock model reports the input size, and a local MCP server answers the one read tool. Each row is the full two-turn verify call.

| Input tokens per turn | Output tokens | Total cost | Verdict |
| --- | --- | --- | --- |
| 2,300 (the 8,175-character request) | 5 | $0.0186 | ok |
| 2,300 | 2,000 | $0.0984 | ok |
| 30,000 | 5 | $0.2402 | ok |
| 200,000 | 5 | $1.6002 (first turn about $0.80) | ok |
| 500,000 | 5 | $2.0001, cap reached after `tool_use` | unreachable, `error_max_budget_usd` |
| 600,000 | 5 | $2.4001, cap reached after `tool_use` | unreachable, `error_max_budget_usd` |

What I chose, and why:

- **$2.** A normal call is $0.019, about 100 times below the cap. The cap is only reached near 500,000 input tokens in one turn, which is about 2.5 times the first-turn cost of the 200,000-token case that the earlier $0.50 cap cut off.
- **Input size of the request.** The CLI sent an 8,175-character request, which is about 2,300 input tokens at 3.5 characters per token. That is an estimate from characters, not a token count.
- **Price.** The CLI's price table for this model works out to about $4 per million input tokens (500,000 tokens reach $2.00).
- **What the cap can do now.** If the cap is reached before the read tool's result, the verdict is `unreachable` with `error_max_budget_usd` named. It is never `ok`.

Selftests: `verify-signed-in-stream-ok` now asserts `--max-budget-usd 2` in the argv. The new `verify-budget-hit-unreachable` runs a first turn over the cap and asserts `unreachable` with `error_max_budget_usd` named. The bite sets the cap to `0.001`, below a normal first turn, and `verify-signed-in-stream-ok` fails by name.

Also checked: `claude --help` in 2.1.303 lists no `--max-turns` option, and the only spend option is `--max-budget-usd` (raw output in the after file).

## The auth-text fix

**Status for a missing or unknown subtype:** `unreachable`, with the subtype named. The rule is that result text can refine a status only from a known success. Without a known success, the terminal result is not valid, so no text decides.

**Where it applies:**

- No tool call, result subtype missing or unknown: `unreachable`, whatever the text says.
- No tool call, known success with `is_error` and a sign-in phrase: `needs-auth`, unchanged.
- Tool call and no tool result: unchanged. Its branch never read the text.
- Tool call and a matching tool result: unchanged. A matching tool result decides its own status, so an ok result is ok, and an error result keeps its `needs-auth` or `broken` classification. The terminal subtype does not change that.

The last point is a boundary you should review. Matrix row Q is a tool result that says `401 Unauthorized`, with the result event's subtype missing. It returns `needs-auth`, because the tool's own answer decides, and the result event's text does not. If you want the terminal gate to override a tool-result error too, that is a one-line change.

**Tests.** Three new no-call cases fail on `381e3e9` and pass on the fix. They are missing subtype with a sign-in phrase and `is_error`, unknown subtype with a sign-in phrase, and missing subtype with a sign-in phrase and no `is_error`. The guard `verify-result-missing-subtype-auth-text-unreachable` passes on both.

Before (`381e3e9` with the new tests), the three fail with the exact reviewer bug, for example:

```
FAIL verify-no-call-missing-subtype-auth-text-unreachable: got Verdict(server='jira', status='needs-auth', path='client-native', detail='Claude Code is not signed in: Not logged in · Please run /login'), want Verdict(server='jira', status='unreachable', ...)
```

After (`2accd3b`), they pass, and the verdict matrix (before and after) is in the raw files.

## Selftest counts

| Run | python3 | python3 -O |
| --- | --- | --- |
| Start head `31831865` | 118 pass | 118 pass |
| Split `9c5206c` | 118 pass | 118 pass |
| Before the fix (`381e3e9` with new tests) | 3 fail, 120 pass | 3 fail, 120 pass |
| Final `2accd3b` | 123 pass | 123 pass |

The 123 is 118, plus the budget-hit case, plus three auth-text cases, plus the guard.

## Other checks, final head `2accd3b`

- `validate`: pass. Eleven servers, three routes, and the allowlist covers eleven hosted servers.
- CI unit loop: `tests/connect-mcp` 4 pass, `tests/pr-lifecycle` 117 pass, `tests/skills` 3 pass. Loop exit 0.
- Pack verifier: pass, 84 files, no development-only paths, four marketplace skills.
- Quickstart gate: pass, 8 checks and 7 rules.
- Skill scan: three known config-path findings, at `scripts/clients.py` 88, 94, and 161. No new finding.
- Real CLI, mock model: the cost table above, and the earlier local-MCP `ok` path, both on `2accd3b`.

## Proof tier

- Split: **unit-test-verified**, by the output comparison. The before and split bundles, including the CLI transcripts and exit codes, match apart from the pack count and scanner location.
- Cap: **live-verified** for the cost and the cap-hit path, on the real CLI with a mock model and a local MCP server. Not a signed-in account.
- Auth-text fix: **unit-test-verified**. The fake client emits stream shapes captured from the real CLI earlier.
- Signed-in proof on Ryan's Mac: **verifier-blocked** until he reruns it.

## Ryan's local commands

Blocks 1, 2, and 4 are unchanged. Block 3 changed: the verify call now carries `--max-budget-usd 2`, so the diagnostic has to mirror it. Pasteable block for Block 3:

```
claude -p "Call the tool mcp__jira__jira_get_current_user once with exactly this JSON as its arguments: {}. Call no other tool, then reply with the word done." --output-format stream-json --verbose --tools "" --allowedTools mcp__jira__jira_get_current_user --permission-prompts none --no-session-persistence --max-budget-usd 2 > /tmp/jira-verify-stream.jsonl; echo "claude exit=$?"
python3 -c 'import json; ev=[json.loads(l) for l in open("/tmp/jira-verify-stream.jsonl") if l.strip()]; print([e.get("type") for e in ev]); r=[e for e in ev if e.get("type")=="result"][-1]; print({k: r.get(k) for k in ("subtype","is_error","num_turns","permission_denials")})'
```

Block 2 prints the same ok line on success. Its failure messages have new wording, and the earlier evidence file lists the messages to expect.

## PR body

Three changes: the scanner findings now point at `scripts/clients.py` 88, 94, and 161, the selftest count is 123, and the Live proof section names this head and says the signed-in proof stays verifier-blocked until Ryan reruns it.

## Not verified

- A signed-in Jira or Claude account. The live runs used a mock model and a local MCP server.
- The Mac run. Ryan's real stream is still unseen.
- The tool-result boundary described above: whether you want the terminal gate to override a tool-result error too.
- Real token counts for the request. The 2,300 figure is an estimate from characters.

# PTAI-877: response to the review of PR #209 at 21f192d

| Field | Value |
| --- | --- |
| Review | [Workiva/agent-skills#209 comment 6273685167](https://github.com/Workiva/agent-skills/pull/209#issuecomment-6273685167), request-changes |
| Review head | `21f192ddc111c9cee6dc5b9b261324ae2c05fdb7` |
| Code commit this answers | `f766765569dd69eceb009094acb483eefa0398ce` |
| Branch and PR | `cursor/ptai-877-skill-pack-fix-7a6b`, pushed to `cursor/ptai-877-skill-pack-c5d3` (PR #209, draft) |
| Raw before | [ptai-877-verify-subtype-before.txt](ptai-877-verify-subtype-before.txt) (review head, new tests) |
| Raw after | [ptai-877-verify-subtype-after.txt](ptai-877-verify-subtype-after.txt) (fix commit) |
| Earlier evidence, kept | [ptai-877-verify-false-needs-auth.md](ptai-877-verify-false-needs-auth.md) and its before and after files |

## Proof tier

- Subtype classification: **unit-test-verified**. The fake client emits the stream shapes listed below. Those shapes were captured earlier from the real CLI, and they are not new live data.
- Real CLI, mock model, local HTTP MCP, fix commit: **live-verified** for the path that matters, `ok`. The raw output is in the after file. No signed-in run was done here.
- Signed-in proof on Ryan's Mac: **verifier-blocked** until Ryan reruns it.

## How each review item was resolved

Blocking items first.

| # | Item | Resolution |
| --- | --- | --- |
| B1 | Missing `result.subtype` is treated like success, so a tool_use with no tool_result returns `needs-auth` (`connect.py` near line 1222 at the review head). | **Fixed.** Only the explicit `subtype == "success"`, exit 0, and no `is_error: true` counts as a completed run. Every other terminal state is `unreachable`, and the message names the subtype. |
| B2 | The `None` special case (`subtype not in (None, "success")`), the code-judo blocker. | **Fixed** in the same change. The `None` acceptance is gone, and a missing subtype is its own named branch. |
| B3 | `connect.py` is 1,686 lines at the review head (1,721 at the fix commit), and the Claude adapter should be split out. | **Not done, as you instructed.** A proposal is below. This item stays open for your decision, and it still blocks merge under the review. |

Suggestions and notes.

| # | Item | Resolution |
| --- | --- | --- |
| S1 | Test each success and missing or non-success branch separately, with `is_error` absent or false. | **Addressed.** 17 new cases, listed below. |
| S2 | The 180 s timeout bounds time, not spend. Use a turn bound if the CLI has one. | **Partly addressed.** `claude --help` in 2.1.303 has no turn option. The only spend option is `--max-budget-usd`, and it ended the run before the read tool returned. So no bound is set. The uncapped exposure is now written into SKILL.md as an accepted exposure. |
| Q1 | Is uncapped spend an accepted product decision? | **Not decided here.** SKILL.md records it as current behavior, pending a product decision. Ryan or the product owner needs to answer this. |
| Rubric B legibility | Replace loose dict events with a typed terminal-result boundary. | **Deferred.** The typed model belongs with the adapter split, which you have reserved for Ryan. Doing it inside `connect.py` now would churn the file that is due to be split. The proposal names the typed model as the first step of the split. |
| Rubric A nit | None. | None. |
| Rubric A info | No new credential or keychain read. Exit-code change documented in SKILL.md. | No action. |

## Status for a missing or unknown subtype

`unreachable`, with the reason named. The Claude run did not finish with a result the verifier can prove, so the check could not reach the server through the client. `broken` would say the server answered with an error, and the server did not answer here. `needs-auth` would tell the user to sign in, which was the false claim. Exit code 1, so it is never a pass. `ok` still requires a matching `tool_result` that is not an error.

Verdicts by result shape, from `subtype_matrix.py` on the review head and the fix commit:

| Shape | Review head `21f192d` | Fix `f766765` |
| --- | --- | --- |
| tool_result present, success | ok | ok |
| tool_use, no tool_result, success, is_error false | needs-auth | needs-auth, names `subtype success` |
| tool_use, no tool_result, success, is_error absent | needs-auth | needs-auth, names `subtype success` |
| tool_use, no tool_result, error_max_budget_usd, is_error true | unreachable | unreachable, `budget cap reached` |
| tool_use, no tool_result, error_during_execution, is_error true | unreachable | unreachable, `run errored during execution` |
| tool_use, no tool_result, missing subtype, is_error false | **needs-auth** | **unreachable**, `subtype none: result has no subtype` |
| tool_use, no tool_result, missing subtype, is_error absent | **needs-auth** | **unreachable**, `subtype none: result has no subtype` |
| tool_use, no tool_result, unknown subtype | unreachable, subtype named but no reason | unreachable, `subtype rate_limited_v9: unknown subtype` |
| tool_use, no result event | unreachable | unreachable, `subtype none: no result event` |
| no tool call, missing subtype | **needs-auth** | **unreachable**, `subtype none: result has no subtype` |
| no tool call, unknown subtype | **needs-auth** | **unreachable**, `subtype rate_limited_v9: unknown subtype` |
| no tool call, success | needs-auth | needs-auth, names `subtype success` |

## Selftests

Total: **118 cases**, 101 before this change plus 17 new. Both interpreters pass 118 on the fix commit.

Before, against the review head with the same harness: **21 fail and 97 pass** under `python3`, and the same under `python3 -O`. The 21 are the 17 new cases plus four existing cases whose literal messages now name the subtype.

| Case | Fails before | Passes after |
| --- | --- | --- |
| `verify-result-success-needs-auth` | yes | yes |
| `verify-result-success-no-is-error-needs-auth` | yes | yes |
| `verify-result-success-denials-counted` | yes | yes |
| `verify-result-success-nonzero-exit-unreachable` | yes | yes |
| `verify-result-budget-stop-unreachable` | yes | yes |
| `verify-result-error-subtype-is-error-unreachable` | yes | yes |
| `verify-result-error-subtype-no-is-error-unreachable` | yes | yes |
| `verify-result-missing-subtype-unreachable` | yes | yes |
| `verify-result-missing-subtype-no-is-error-unreachable` | yes | yes |
| `verify-result-missing-subtype-is-error-unreachable` | yes | yes |
| `verify-result-unknown-subtype-unreachable` | yes | yes |
| `verify-result-event-missing-unreachable` | yes | yes |
| `verify-no-call-success-needs-auth` | yes | yes |
| `verify-no-call-missing-subtype-unreachable` | yes | yes |
| `verify-no-call-unknown-subtype-unreachable` | yes | yes |
| `verify-no-call-budget-stop-unreachable` | yes | yes |
| `verify-no-call-event-missing-unreachable` | yes | yes |

Existing cases whose literal messages changed, and which also fail before: `verify-client-native-cli-failure-unreachable`, `verify-budget-stop-not-signin`, `verify-client-native-no-call-needs-auth`, and `verify-signed-in-json-not-proof`.

Every case that fails before names its subtype in the message it expects, so a regression back to the old wording fails it by name.

The bite from the previous change still holds: `verify-signed-in-bite-budget-cap` restores the cap and fails `verify-signed-in-stream-ok` by name.

## Other checks

Full command output is in the raw files.

| Check | Review head `21f192d` (before) | Fix `f766765` (after) |
| --- | --- | --- |
| `connect.py selftest`, python3 | 21 FAIL of 118 | 118 pass |
| `connect.py selftest`, python3 -O | 21 FAIL of 118 | 118 pass |
| `connect.py validate` | pass | pass |
| CI unit loop, `tests/*/` | `tests/connect-mcp/` fails 2 (the two selftest tests), other dirs pass | all pass: 4, 117, 3 |
| Pack verifier, Node | pass, 76 files | pass, 76 files |
| Skill scan | 3 known findings, at lines 201, 207, 274 | 3 known findings, at lines 201, 207, 274 |
| Real CLI, mock model, local HTTP MCP | ok | ok |

Skill scan findings at the fix commit: `scripts/connect.py:201`, `scripts/connect.py:207`, and `scripts/connect.py:274`. Those are the three known config-path matches, and there are no new findings.

`pnpm test:pack` was not run, because the pnpm registry needs credentials on this VM. The Node verifier it wraps was run.

## Proposal: split `connect.py` at the Claude adapter seam

This is a proposal only. Nothing was moved.

Current size: `connect.py` is 1,721 lines at the fix commit.

The seam is the Claude section, which runs from `_CLAUDE_TIMEOUT_S` through `_claude_outcome`. It is 162 lines, and it is all Claude-only code.

| File | Status | Approx. lines | What it holds |
| --- | --- | --- | --- |
| `scripts/claude_client.py` | new | ~162 | `_CLAUDE_TIMEOUT_S`, `_AUTH_WORDS`, `_run_claude`, `_claude_argv`, `_claude_events`, `_message_blocks`, `_result_text`, `_short`, `_SUBTYPE_REASONS`, `_terminal_label`, `_denied_count`, `_claude_outcome`, and the `ClientRun` alias. `_claude_outcome` returns `(status, detail)` only, so the module does not import `Verdict`, `Hosted`, or `ReadTool`, which avoids a cycle. |
| `scripts/connect.py` | keeps | ~1,559 | Everything else, plus `ClaudeCode` (6 lines), `_claude_verdict` (13 lines, which wraps the outcome in a `Verdict`), `_claude_code` gating (19 lines), `verify_server`, and `verify`. |

Notes for the split:

- `connect.py` runs as a script, so `import claude_client` works from its own directory. The selftest harness loads `connect.py` by file path, so it must put `scripts/` on `sys.path` first.
- The harness's bite case patches `_claude_argv` on `connect`. After the split it has to patch the `claude_client` module instead.
- The typed terminal-result model from the Rubric B note is the next step inside `claude_client.py`, about 25 lines, and it would replace the loose dict probing.
- After the Claude seam moves, `connect.py` is still about 1,560 lines. The 1,000-line target needs more seams, such as the config lock and atomic write, or catalog parsing. This proposal does not cover them.

## Cost exposure, stated

Verify makes one model call per server that has an allowlisted read tool, with no dollar cap and no turn cap. The 180-second timeout limits time. Claude Code 2.1.303 has no turn option. Spend is uncapped until a product decision says otherwise. SKILL.md records this.

## PR body

Three changes, limited to what the review asked for:

1. The scanner line numbers, now 201, 207, and 274 from the scan at the fix commit.
2. The Live proof section, which says the signed-in proof stays verifier-blocked until Ryan reruns it, and names the new head.
3. The selftest count, now 118. The count was stale after the previous change.

## Ryan's local commands

The commands did not change. Block 1 (update the branch), Block 2 (`verify --server jira`), Block 3 (the raw stream), and Block 4 (the `--no-client` control) are the same as in [ptai-877-verify-false-needs-auth.md](ptai-877-verify-false-needs-auth.md).

Only the expected messages changed. A missing or unknown subtype now prints `unreachable` with the subtype named, for example `claude -p ended before jira_get_current_user returned a result (subtype none: result has no subtype, 0 permission denial(s))`. A success with no tool result prints `needs-auth` with `(subtype success, N permission denial(s))` in the message. Block 3's output is the way to read the subtype.

---
name: pr-browser-qa
description: End-to-end browser QA of a GitHub pull request. Plans every scenario and logic branch the PR introduces, sets up a worktree and dev servers, opens a debuggable Chrome the user signs in to, then hands the testing to a fresh Opus subagent. The subagent drives the real app through the Playwright MCP, uses network mocks for states a test user can't reach, screenshots each scenario, and writes a paste-ready QA comment with upload placeholders. Bugs found in the user's own PR can be fixed by a subagent, with QA re-run until it passes; for someone else's PR, the user can post a review instead. Use when the user asks to "QA this PR", "test this PR in the browser", "capture QA screenshots", "write a QA comment", "self-QA my PR", or to verify a PR's UI behaviour, error states, or copy end to end.
---

# PR browser QA

Test a pull request's behaviour in the real running app, cover every branch it adds, and leave the user with:
- `<repo root>/pr-<N>-qa-comment.md`: a comment to paste into GitHub. Each `[upload <file>]` line is a placeholder: the user deletes it and drags the matching screenshot onto that spot.
- `<repo root>/pr-<N>-qa-screenshots/`: the screenshots, named to match the placeholders.

You (the main session) handle everything that involves the user: planning, setup, sign-in, triage, fixes, reviews. The browser testing itself goes to the `pr-browser-qa-tester` subagent, which starts with a clean context and only the plan you give it. Don't drive the browser yourself, except for the attachment check in step 6.

This skill's files:
- `scripts/launch-debug-chrome.sh`: launches Chrome with a CDP port and an isolated profile.
- `references/network-mocking.md`: Playwright mock recipes, for the tester and for you while planning.
- `references/qa-comment-format.md`: the comment and screenshot format.

Agents: `pr-browser-qa-tester` (testing) and `pr-browser-qa-fixer` (fixes), both in `~/.claude/agents/`.

## Requirements

Check these up front and stop with a clear message if one is missing:
- `git` and an authenticated `gh` (`gh auth status`).
- A Playwright MCP server whose tools are available in this session (`browser_tabs`, `browser_navigate`, `browser_run_code_unsafe`, …). The Chrome DevTools MCP is optional.
- For both MCPs to share the user's signed-in browser, they must attach to the CDP port instead of launching their own browser. The Playwright MCP needs the arg `--cdp-endpoint=http://127.0.0.1:<port>`, and the Chrome DevTools MCP needs `--browser-url=http://127.0.0.1:<port>`. The port is `PR_BROWSER_QA_CDP_PORT`, default 9222. Step 6 verifies this.

The PR must change something you can see or exercise in a browser. If it's purely backend, a library, or CI, say so and stop.

## 1. Identify the PR and who's running QA

```bash
gh pr view <number|url> --json number,title,url,author,headRefName,headRefOid,baseRefName,isCrossRepository,body,files
gh api user --jq .login
```

If no PR is given, use the current branch's PR (`gh pr view`). **isAuthor** is true when the PR author's login equals the current user's. It decides what happens when bugs are found (step 9).

## 2. Paths

- **Repo root**: the main working tree, even when this session runs inside a worktree. Use the first entry of `git worktree list --porcelain`.
- **Final outputs**: `<root>/pr-<N>-qa-comment.md` and `<root>/pr-<N>-qa-screenshots/`.
- **Run directories**: `<root>/.pr-browser-qa/pr-<N>/run-<K>/`, starting at K = 1, holding `qa-plan.md`, `screenshots/`, `qa-comment.md`, and `results.md`. Each QA pass gets a new one, so a failed run's evidence is kept.
- **Keep all of these out of git without touching tracked files.** Append these lines to `$(git rev-parse --git-common-dir)/info/exclude` if they're missing:
  ```
  /pr-*-qa-comment.md
  /pr-*-qa-screenshots/
  /.pr-browser-qa/
  ```

## 3. Worktree

Test in a dedicated worktree so the user's checkout is untouched.

```bash
git fetch origin "pull/<N>/head:pr-browser-qa/<N>"   # works for fork PRs too
git worktree add "<root>/../<repo-name>-pr-<N>-qa" "pr-browser-qa/<N>"
```

- **If the branch or worktree already exists** from an earlier run: if it's clean with no local commits, fast-forward it to the PR head. Otherwise ask the user before resetting anything.
- **Install what the app needs to run**, following the repo's docs (CLAUDE.md, AGENTS.md, README, CONTRIBUTING, package scripts, Makefile). Typical steps are a package-manager install, codegen, and env files.
  - Env files and gitignored generated sources aren't in a fresh worktree.
  - If a generated artifact needs tooling that isn't available, ask the user before copying it from another checkout. Say where it would come from.
- Confirm `git -C <worktree> rev-parse HEAD` equals the PR's `headRefOid`.

## 4. Plan the scenarios

Read the PR description, the full diff (`git -C <worktree> diff origin/<base>...HEAD`), and its tests. List every behaviour a user could observe:
- **Each new or changed branch:** permission allowed and denied, feature flag on and off, loading, empty, error by status code (401, 403, 404, 409, 429, 5xx, network failure), missing or blank fields, and fallbacks.
- **New copy:** button labels, tooltips, errors, toasts, dialogs.
- **Interactions:** open, cancel, reopen, confirm, retry. Include requests that must or must not be sent.
- **Regression checks** for existing behaviour the PR touches.
- **The PR's own acceptance criteria**, each one.

For each scenario, decide **real** (reachable with a real test user and data) or **mocked**, and note the exact endpoint, method, and response to mock. Take those from the PR's code and tests. Leave out what only unit tests can reach, and list it under "covered by automated tests" instead.

Write `run-1/qa-plan.md` containing:
- the PR, the head SHA, the worktree path, and the app URL plus the route(s) where the change appears
- the test user it needs: role, org or tenant type, and data
- a scenario table with columns: id | title | real/mocked | setup (mocks, data) | steps | expected result, including exact copy | screenshot slug
  - The slug only describes the shot (e.g. `on-load-modal`). Leave out the scenario id and any number. The tester numbers the files by their order in the comment, as `references/qa-comment-format.md` describes.
- notes: known environment quirks, and ids or fixtures the mocks must reuse

Show the user a compact version of the plan (scenario titles with real/mocked) and ask for additions or removals before going on.

## 5. Dev servers

Ask the user (AskUserQuestion) how the dev servers will run:
- **Start them for me (Recommended):** find the commands in the repo's docs, then start each from the **worktree** with `run_in_background`. Wait until each is ready by polling its port or URL. Don't sleep blindly. Note the background task ids so you can stop them at the end.
- **I'll start them:** give the exact copy-paste commands, each beginning with `cd <worktree>`, and wait for the user to say they're up.
- **They're already running:** ask which checkout they serve. If it isn't the worktree, it must be at the PR head. Warn the user that fixes (step 9) are made in the worktree, so servers running elsewhere won't pick them up.

Check that the app URL responds before moving on.

## 6. Browser

```bash
curl -fsS --max-time 2 "http://127.0.0.1:${PR_BROWSER_QA_CDP_PORT:-9222}/json/version"
```

If nothing is listening, run `scripts/launch-debug-chrome.sh "<app url>"` from this skill's directory. It's idempotent: it reuses a browser that's already on the port.

Then check that the Playwright MCP is attached to *that* browser. Call `browser_tabs` (list) and look for the app URL among the tabs.
- If the MCP launched its own separate browser instead, the user's MCP config lacks the CDP endpoint. Show them the arg from **Requirements**, and tell them to restart Claude Code after adding it.
- If `browser_tabs` fails because no browser is reachable, the browser either isn't running on the expected port or was closed. Re-run the script.

## 7. Pause for sign-in

Tell the user exactly what to do in that Chrome window. Draw it from the plan:
- which kind of test user to sign in as
- where to navigate (the URL or route where the change appears)
- PR-specific prerequisites, e.g. "a user with the Org Admin role", "an org with at least two workspaces", "the `x` flag on for your test user"

Ask them to leave the tab open and tell you when they're ready. End your turn and wait.

## 8. Run the tester

Create `run-<K>/screenshots/`, then spawn the `pr-browser-qa-tester` agent. Its prompt contains only what it needs:
- the run directory, plus `qa-plan.md` and `screenshots/` inside it
- the worktree path, the PR number, the base branch, the head SHA, and the app URL with the tab to use
- the absolute paths of the two reference files in this skill's `references/`
- the PR number to use in screenshot names, and the environment name for the comment's first line. Don't give the tester its own naming pattern; the reference's pattern keeps the folder sorted in comment order.
- for K > 1: the previous run's `results.md` path, and which findings were fixed (so it checks them closely). **Every scenario is still tested again.**

Wait for it to finish; don't poll. If it hangs or the user's browser gets signed out, ask the user to fix the browser state, then spawn a fresh tester for the same run.

## 9. Triage

Read `run-<K>/results.md`, and look at the screenshots behind any fail and a sample of the passes, to confirm they show what the comment claims. Check that every `[upload …]` line in the comment names a file that exists.

Statuses: `pass`, `fail` (a defect in the PR), `env` (an environment or test-data problem, not the PR), and `skipped`. Only `fail` findings count as bugs. Report `env` items to the user, since they're often worth raising with whoever owns that environment, but they don't block.

**No fails:** go to step 10.

**Fails, isAuthor:** Show the findings: title, severity, expected vs actual, and screenshot path. Then ask (AskUserQuestion):
- **Fix all of them:** spawn `pr-browser-qa-fixer`.
- **Fix some:** they name which, then spawn `pr-browser-qa-fixer` for those.
- **Don't fix; write the comment as-is:** go to step 10. The comment states the failures.

Also ask whether the fixer may make local commits in the worktree or should leave the changes uncommitted.

After the fixer finishes:
1. Relay its summary.
2. Prepare the re-run. Make sure the dev servers serve the new code: hot reload, or restart them if the fixer says so (ask the user if they run the servers). Confirm the browser tab is still signed in with `browser_tabs`.
3. Copy `qa-plan.md` into `run-<K+1>/`, adding scenarios for any new behaviour the fixes introduced.
4. Go back to step 8 with a new tester, testing everything again.

Repeat until a run has no fails, or the user chooses to stop.

When it passes after fixes, the tested code includes changes that aren't on GitHub yet:
- Ask whether to push them (`git -C <worktree> push origin HEAD:<headRefName>` for a same-repo PR). For a fork PR, the user pushes.
- If the user pushes, the comment's SHA must match what was pushed.
- If not, the comment's first line says the tested commit is local and unpushed.
- Never push without an explicit yes.

**Fails, not isAuthor:** Show the findings, then ask whether to leave a review on the PR for the author:
- Draft the review. Use a short summary, then one inline comment per finding at its suspected file:line, each with repro, expected vs actual, and the screenshot file name. Put findings without a clear line in the review body.
- Suggest **Request changes** for any blocker or major, and **Comment** for minor-only. The user picks.
- Show the full draft and post only after an explicit yes, using `gh api repos/<owner>/<repo>/pulls/<N>/reviews` with `event`, `body`, and `comments[]`.
- The GitHub API can't attach images. Tell the user they can edit the review to drag in the named screenshots.
- Then go to step 10, so the user also has the QA comment, which states the failures.

## 10. Final outputs

Use the last run's results:
1. Replace `<root>/pr-<N>-qa-screenshots/` with a copy of `run-<K>/screenshots/`. Clear the old contents first, so no stale shots are left.
2. Copy `run-<K>/qa-comment.md` to `<root>/pr-<N>-qa-comment.md` verbatim.
3. Check again that every placeholder matches a file in the final folder, and that the folder sorted by name lists the files in the same order as the placeholders.
4. Stop the dev servers you started in step 5 (`TaskStop` with their task ids), without asking. Testing is over, and the comment and screenshots are now in the user's hands. Then confirm their ports no longer listen. Leave alone any servers the user started or that were already running.

Report to the user:
- the two output paths, and how many screenshots there are
- the counts of pass, fail, env, and skipped
- any `env` notes worth raising elsewhere
- whether fixes were made, pushed, or left local, and any review that was posted
- which dev servers you stopped, with the commands to start them again if the user needs them (e.g. to re-take a screenshot)

Then offer cleanup, and do it only on a yes:
- remove the worktree (`git worktree remove`) and the `pr-browser-qa/<N>` branch, but only if it has no unpushed commits the user wants to keep
- remove `<root>/.pr-browser-qa/pr-<N>/`

Leave the browser and its profile alone; the user may reuse the sign-in.

## Ground rules

- Mocks live only in the browser. Never change real server-side state to reach a scenario: flags, roles, data, or settings.
- Nothing is posted, pushed, or committed without the user's explicit yes for that specific action. The fixer's local commits need the yes from step 9.
- The tester never edits code, and the fixer never pushes.
- Keep captured response bodies and user data out of the final outputs.

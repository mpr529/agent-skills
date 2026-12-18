---
name: pr-browser-qa
description: Browser QA of a front-end GitHub pull request. Plans every branch the PR adds, reads the backend handlers through a Sourcegraph MCP when present so mocks cover every status and payload they return, runs the app from a worktree, and hands testing to a tester subagent that drives the UI through Playwright, mocks states a test user can't reach, screenshots each scenario (or records one annotated video) and writes a QA comment. Runs locally, where the user signs in to a debuggable Chrome and pastes the comment, or in a cloud agent (Cursor Cloud Agent, Claude Code on the web), where it signs in with test-account secrets and posts the comment itself. On the user's own PR a fixer subagent fixes defects and QA re-runs; on someone else's it drafts a review. Use for "QA this PR", "test this PR in the browser", "self-QA my PR", "capture QA screenshots", "record a QA video", "write a QA comment", or checking a PR's UI states, error handling or copy end to end. Not for backend-only, library or CI-only PRs.
metadata:
  owner: forrestmusgrove-wk
  version: "1.2.1"
---

# Skill: pr-browser-qa

Test a pull request's behaviour in the real running app, cover every branch it adds, and finish with a QA comment plus a screenshot per scenario. Locally, the user can pick an annotated walkthrough video as the evidence instead (step 5). In a Cursor Cloud Agent, the video is the default.

**Portability.** Built for Claude Code. It relies on subagents, a structured question tool (AskUserQuestion), background tasks (`run_in_background`, `TaskStop`), and the Playwright MCP attached to a browser over CDP; the Chrome DevTools MCP is optional. In other tools: Cursor, Copilot, Codex and Gemini CLI all support MCP and subagents, so it works there with these substitutions. Ask questions as plain chat messages and wait for the answer. Have the user start dev servers in their own terminal (the "I'll start them" option in step 6). If the tool has no subagents, do the tester's and fixer's work yourself, in a fresh pass, following their agent files.

**Invocation.** `/pr-browser-qa [PR number or URL] [mode=local|cloud] [keep_servers=true] [narrate_failures=true]` in Claude Code, `@pr-browser-qa` in Cursor. Default PR: the current branch's PR. `mode=` overrides the detection in step 0.

`keep_servers` and `narrate_failures` are **off by default**. Turn one on only when the invocation explicitly passes it as `=true`, from the user or from a skill that calls this one. Never infer either from the request: don't keep servers because the user might ask follow-ups, and don't narrate because they asked for a video. If the request is ambiguous, leave them off.
- `keep_servers=true`: at the end, leave the dev servers you started running on the PR head instead of stopping them (step 11).
- `narrate_failures=true`: in video mode, speak a short voice-over for each failing scenario: what should happen, and what happened instead (`references/video-walkthrough.md`, "Narration"). It has no effect on screenshots.

## Files and agents

Find this skill's directory once and reuse it. Shell state may not carry between calls, so re-run these lines in any call that uses `$SKILL_DIR`:

```bash
SKILL_DIR=; for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/pr-browser-qa" ] && { SKILL_DIR="$b/pr-browser-qa"; break; }; done; true
[ -z "$CLAUDE_SKILL_DIR" ] || SKILL_DIR=$CLAUDE_SKILL_DIR
```

- `references/planning.md`: how to find every scenario, and the `qa-plan.md` format.
- `references/backend-contracts.md`: tracing each endpoint the UI calls to its backend handler, to learn every status and payload it can return.
- `references/network-mocking.md`: Playwright mock recipes.
- `references/qa-comment-format.md`: the comment and screenshot naming.
- `references/results-format.md`: the `results.md` the tester writes and triage parses.
- `references/repo-config.md`: the optional `.claude/pr-browser-qa.yml`.
- `references/optional-checks.md`: the accessibility pass and the viewport and colour-scheme matrix.
- `references/triage.md`: fixes, re-runs, resuming an interrupted run, and reviews of someone else's PR.
- `references/cloud-mode.md`: everything that differs when no human is present.
- `references/video-walkthrough.md`: video mode. How the tester records the walkthrough, and the comment that goes with it. Cloud mode's differences are in its last section.
- `scripts/launch-debug-chrome.sh`: launches Chrome with a CDP port and an isolated profile (local mode).
- `scripts/setup-recorder.sh`: installs the video recorder (a pinned Playwright, in `~/.cache/pr-browser-qa-recorder`, or `PR_BROWSER_QA_RECORDER_DIR`) and copies in `scripts/recorder/`. In cloud mode, `--into "$QA_TMP"` installs nothing and reuses the Playwright the tests use. `--narrate` also sets up text-to-speech for `narrate_failures=true`.
- `scripts/recorder/`: `capture-session.mjs` (local only: copies the signed-in session out of the debug browser), `recorder.mjs` (the recording helpers and the caption strip), and `overlay.js` (the cursor and evidence boxes drawn on the app).
- `agents/pr-browser-qa-tester.md` and `agents/pr-browser-qa-fixer.md`: the two subagents.

**Spawning an agent.** Use the most capable model available. For each role (`tester`, `fixer`):
1. If the available agent types include one named `pr-browser-qa-<role>`, or one ending in `:pr-browser-qa-<role>` (a plugin install namespaces it, e.g. `eng-pr-browser-qa:pr-browser-qa-tester`), spawn it.
2. Otherwise spawn a general-purpose subagent. Its prompt is the body of `$SKILL_DIR/agents/pr-browser-qa-<role>.md` (everything after the frontmatter), followed by the run-specific brief. Skill installers such as `pnpx skills` copy the `agents/` folder but don't register the agents, so this is the normal path for those installs. Mention once that copying the file into `~/.claude/agents/` makes it a named agent.
3. If the tool has no subagents, follow that file yourself in a fresh pass.

You (the main session) handle everything that involves the user: planning, setup, sign-in, triage, fixes and reviews. Don't drive the browser yourself, except for the attachment check in step 7.

## 0. Mode

Check these signals yourself (run the commands; don't infer the mode from how the request is worded). Pick **cloud** when any of them hold, and name the one that did, e.g. "cloud mode: `CLAUDE_CODE_REMOTE=true`":
- a Cursor Cloud Agent id is available: `curl -sf --unix-socket "${CURSOR_AGENT_SOCKET:-/run/cursor/api.sock}" http://cursor-agent/v1/meta-data/agent/id` prints one, or the Cursor Cloud MCP's `run-info` tool returns one;
- `CLAUDE_CODE_REMOTE` is `true` (Claude Code on the web);
- `mode=cloud` was passed.

Otherwise pick **local**, and list the signals you checked, e.g. "local mode: `CLAUDE_CODE_REMOTE` unset, no Cursor agent socket". In cloud mode, read `references/cloud-mode.md` now; it replaces steps 6–8 and changes 9–11. The other steps are the same in both modes.

## Requirements

Check these up front, and stop with a clear message if one is missing:
- `git`, and an authenticated `gh` (`gh auth status`).
- **Local:** a Playwright MCP server with its tools available (`browser_tabs`, `browser_navigate`, `browser_run_code_unsafe`, `browser_take_screenshot`, …). For the MCPs to share the user's signed-in browser, they must attach to the CDP port instead of launching their own: the Playwright MCP needs `--cdp-endpoint=http://127.0.0.1:<port>`, and the optional Chrome DevTools MCP needs `--browser-url=http://127.0.0.1:<port>`. The port is `PR_BROWSER_QA_CDP_PORT`, default 9222. Step 7 verifies the attachment.
- **Cloud:** Node, and Playwright available to the repo or installable (see `references/cloud-mode.md`).
- **Video mode:** `ffmpeg`, which is required: it stacks the caption strip under the app. Locally, also `node` and npm registry access (for the recorder) and an installed Chrome. Step 7 checks these, only once video is chosen. In cloud mode the recorder reuses the Playwright and browser the tests use. With `narrate_failures=true`, also `python3` with `venv` for Piper (macOS `say` or `espeak-ng` work as fallbacks); if none works, the video is recorded without narration and the comment says so.

The PR must change something you can see or exercise in a browser. If it only touches a backend, a library, tests or CI, say so, name what it changes instead, and stop. Write nothing and set nothing up.

## 1. The PR and who's running QA

```bash
gh pr view <number|url> --json number,title,url,author,headRefName,headRefOid,baseRefName,isCrossRepository,body,files
gh api user --jq .login
```

**isAuthor** is true when the PR author's login equals the current user's. It decides what happens to failures (step 10).

## 2. Paths

- **Repo root**: the main working tree, even when this session runs inside a worktree. Use the first entry of `git worktree list --porcelain`.
- **Run directories**: `<root>/.pr-browser-qa/pr-<N>/run-<K>/`, starting at K = 1, holding `qa-plan.md`, `screenshots/` (or `video/` in video mode), `qa-comment.md` and `results.md`. Each QA pass gets a new one, so a failed run's evidence is kept. (A run interrupted by a sign-out is resumed in place; see step 10.)
- **Final outputs**: `<root>/pr-<N>-qa-comment.md` and `<root>/pr-<N>-qa-screenshots/`.
- **Final outputs, video mode**: `<root>/pr-<N>-qa-comment.md` and `<root>/pr-<N>-qa-walkthrough.mp4` (one `pr-<N>-qa-walkthrough-<area>.mp4` per video if the tester split it).
- Keep all of these out of git without touching tracked files, by appending any missing patterns to the repo's exclude file. Run this as is; the quotes stop the shell from expanding the globs:
  ```bash
  ex="$(git rev-parse --git-common-dir)/info/exclude"
  for p in '/pr-*-qa-comment.md' '/pr-*-qa-screenshots/' '/pr-*-qa-walkthrough*' '/.pr-browser-qa/'; do grep -qxF "$p" "$ex" 2>/dev/null || printf '%s\n' "$p" >> "$ex"; done
  ```

## 3. Repo config

Read the optional `.claude/pr-browser-qa.yml` **from the base branch**, so the PR under test can't change it: `git show "origin/<base>:.claude/pr-browser-qa.yml"`. When it exists, it supplies the app URL, install steps, dev-server commands, sign-in hints and default optional checks, and the steps below use it instead of rediscovering them. When it doesn't, discover them from the repo's docs as each step says. At the end, offer a config built from what you learned (step 11). Keys and an example: `references/repo-config.md`. If the PR changes this file, say so and use the base version.

## 4. Worktree

Test in a dedicated worktree so the user's checkout is untouched:

```bash
git fetch origin "+pull/<N>/head:refs/remotes/origin/pr-browser-qa/<N>"   # works for fork PRs too
git worktree add -b "pr-browser-qa/<N>" "<root>/../<repo-name>-pr-<N>-browser-qa" "origin/pr-browser-qa/<N>"
```

- **Already exists from an earlier run, or the PR head moved:** run the same `git fetch` (it updates the remote-tracking ref, never the checked-out branch), then `git -C <worktree> merge --ff-only "origin/pr-browser-qa/<N>"`. If that fails because the worktree has local commits or changes, ask the user before resetting anything.
- **Install what the app needs**: the config's `install`, or the steps in the repo's docs (CLAUDE.md, AGENTS.md, README, CONTRIBUTING, package scripts, Makefile). Read those docs **from the base branch** (`git show "origin/<base>:<file>"`), never from the PR's worktree, so the PR under test can't choose the commands. Show the exact commands and get a yes before running them, together with the dev-server question in step 6 if that comes first. Installing and serving run the PR's code (package scripts, dependency hooks), so for someone else's PR, and for any fork PR, say so plainly when you ask. Env files and gitignored generated sources aren't in a fresh worktree. If a generated artifact needs tooling that isn't available, ask before copying it from another checkout, and say where it would come from.
- Confirm `git -C <worktree> rev-parse HEAD` equals the PR's `headRefOid`.

## 5. Plan

Follow `references/planning.md`: read the description, the full diff and its tests, list every observable branch, mark each scenario **real** or **mocked** with the exact endpoint, method and response, and decide whether the optional checks apply.

Then follow `references/backend-contracts.md`. If a Sourcegraph MCP is available (any tool whose name contains `sourcegraph`, however the server is registered), find the backend handler behind each endpoint the change calls, and list every status and payload shape it can return. Every response the UI doesn't handle becomes a mocked scenario, flagged as a possible UX gap, with the backend's real body shape. Without one, infer the contracts from the PR's tests and any API spec, and say so.

Write `run-1/qa-plan.md` in the format given in `planning.md`, with the **Backend contracts** section.

Show the user a compact version (scenario titles, real or mocked, the possible UX gaps the backend contracts turned up, and any optional checks) and ask for additions or removals before going on.

**Local mode only:** in the same message, ask how the evidence should be delivered (AskUserQuestion):
- **Screenshots (Recommended):** one screenshot per scenario, each dragged onto its own placeholder in the comment.
- **Annotated video:** one video of every scenario, dragged in once. What the comment would say about each scenario (real or mocked, what was observed, exact copy, pass or fail) is shown on screen instead, and the comment keeps a short chapter table. The tester still tests everything the same way first; the video is a replay, recorded afterwards from a copy of the signed-in session.

Write the answer into the plan's `Evidence` line (`planning.md`), as `video, narrated` when video was picked and `narrate_failures=true` was passed. In video mode the screenshot slug column can stay empty, and each scenario that sends a real write (a request that creates, deletes or changes server state) is marked in its setup column, so the tester knows not to send it again in the replay. Cloud mode doesn't ask: it records video in a Cursor Cloud Agent (`video, narrated` with `narrate_failures=true`), where the video can be linked as an artifact, and uses screenshots elsewhere (`references/cloud-mode.md`).

## 6. Dev servers

Ask the user (AskUserQuestion) how the dev servers will run. Show each server you'd start, from the config's `dev_servers` or the base branch's docs (step 4): its name, exact command, working directory and ready URL.
- **Start them for me (Recommended):** start each from the **worktree** with `run_in_background`, and wait until each is ready by polling its `ready_url` or port. Don't sleep blindly. Note the task ids so you can stop them at the end.
- **I'll start them:** give copy-paste commands, each starting with `cd <worktree>`, and wait for the user to say they're up.
- **They're already running:** ask which checkout they serve. If it isn't the worktree, it must be at the PR head. Warn that fixes (step 10) are made in the worktree, so servers running elsewhere won't pick them up.

Check that the app URL responds, and that it serves the PR's code, not a stale build: fetch a changed file or bundle from the server and look for a string that exists only in the PR's version.

## 7. Browser

```bash
curl -fsS --max-time 2 "http://127.0.0.1:${PR_BROWSER_QA_CDP_PORT:-9222}/json/version"
```

If nothing is listening, run `"$SKILL_DIR/scripts/launch-debug-chrome.sh" "<app url>"`. It's idempotent: it reuses a browser that's already on the port.

Then check that the Playwright MCP is attached to *that* browser. List the CDP browser's tabs with `curl -fsS "http://127.0.0.1:${PR_BROWSER_QA_CDP_PORT:-9222}/json/list"`, then call `browser_tabs` (list), and compare. Attached means the MCP sees the same tabs: the same URLs, whatever they are. Before sign-in they're often a login or SSO page, or `about:blank` if Chrome was already running. Don't expect the app URL yet.
- If `browser_tabs` shows a different set of tabs (typically a single fresh `about:blank` while the CDP list has others), the MCP launched its own separate browser: the user's MCP config lacks the CDP endpoint. Show them the arg from **Requirements**, and tell them to restart their session after adding it.
- If `browser_tabs` fails because no browser is reachable, the browser isn't running on the expected port, or it was closed. Re-run the script.

**Video mode only:** run `"$SKILL_DIR/scripts/setup-recorder.sh"` now (with `--narrate` when the plan says `video, narrated`), before the user signs in, so a setup problem shows up early. If it reports that narration is unavailable, carry on: the video is recorded without it. Its last line is the recorder directory, which goes to the tester. If it fails (no `node`, no `ffmpeg`, no npm registry access, or no Chrome that launches headless), tell the user and offer to switch to screenshots. (Cloud mode sets the recorder up after it installs Playwright, and falls back to screenshots without asking; see `references/cloud-mode.md`.)

## 8. Pause for sign-in

Tell the user exactly what to do in that Chrome window, drawn from the plan and the config's `sign_in` keys. Fill in every line of this message:

```markdown
Chrome is open at <app url>. Please:
1. **Sign in** as <kind of test user>. You'll know it worked when <the plan's signed-in check>.
2. **Go to** <full URL of the route where the change appears>.
3. **Make sure** <PR-specific prerequisites, e.g. "the test user has the Org Admin role", "the `x` flag is on"; or "nothing else is needed">.

Leave that tab open and tell me when you're ready. I'll wait.
```

Then end your turn. Don't continue to step 9 until they reply.

## 9. Run the tester

Create `run-<K>/screenshots/` (`run-<K>/video/` in video mode), then spawn the tester (see **Spawning an agent**). Its prompt holds only what it needs:
- the mode, the run directory, and `qa-plan.md` and `screenshots/` (or `video/`) inside it;
- the worktree path, the PR number, the base branch, the head SHA, and the app URL with the tab to use;
- the absolute paths of `network-mocking.md`, `qa-comment-format.md`, `results-format.md`, and `optional-checks.md` when the plan enables an optional check;
- in local video mode: the absolute path of `video-walkthrough.md`, the recorder directory from step 7, the CDP endpoint (`http://127.0.0.1:<PR_BROWSER_QA_CDP_PORT or 9222>`), and the app URL prefix that identifies the signed-in tab. In cloud video mode: the path of `video-walkthrough.md` and `$QA_TMP` as the recorder directory (the storage-state path is already in the brief);
- the PR number to use in screenshot names, and the environment name for the comment's first line. Don't give the tester its own naming pattern; the reference's keeps the folder sorted in comment order.
- for K > 1: the previous run's `results.md` path, and which findings were fixed so it checks them closely. **Every scenario is still tested again.**
- when resuming an interrupted run: the ids of the `not-run` scenarios to test (step 10);
- in cloud mode: the storage-state path and login command (`references/cloud-mode.md`). The tester then drives Playwright from Node scripts instead of the MCP.

Wait for it to finish; don't poll. If it hangs, ask the user about the browser state, then spawn a fresh tester for the same run.

## 10. Triage

Parse `run-<K>/results.md` (format: `references/results-format.md`). Check that the counts match the scenario rows, that every `[upload …]` line in the comment names an existing file, and look at the screenshots behind every fail and a sample of the passes to confirm they show what the comment claims.

In video mode, for a run that didn't stop early:
- look at the stills in `run-<K>/video/stills/` instead of screenshots (every fail, and a sample of the passes);
- check that `run-<K>/session/` is gone, since it held live session tokens. Delete it if the tester didn't;
- check that the video exists, is under 10 MB, and that the comment's chapter times match that video's `video/<name>.chapters.json`;
- when the plan says `video, narrated` and a scenario failed, check that the video has an audio track (`ffprobe -v error -show_entries stream=codec_type -of csv=p=0 <video>` lists `audio`), or that the comment says why it was recorded without narration;
- if the tester reported the user's tab was signed out after recording, ask the user to sign in again before any re-run.

- **Stopped early** (`signed-out`, `browser-closed` or `app-unreachable`): an interruption, not a PR defect. Follow "Resuming an interrupted run" in `references/triage.md`.
- Only `fail` counts as a bug. Report `env` items separately; they're often worth raising with whoever owns that environment, but they don't block.
- **No fails:** go to step 11.
- **Fails:** follow `references/triage.md`. On the user's own PR, it offers the fixer and re-runs QA until it passes. On someone else's, it drafts a review and posts it only after an explicit yes.

## 11. Final outputs

Use the last run's results:
1. Replace `<root>/pr-<N>-qa-screenshots/` with a copy of `run-<K>/screenshots/`. Clear the old contents first, so no stale shots are left.
2. Copy `run-<K>/qa-comment.md` to `<root>/pr-<N>-qa-comment.md` verbatim.
3. Check again: every placeholder names a file in the final folder, no file is unreferenced, and the folder sorted by name lists the files in placeholder order. If not:
   - Rename files to the reference's pattern, matching them to placeholders by slug, and update the placeholders to match.
   - Delete unreferenced files from the final folder, and tell the user which.
   - For a placeholder whose screenshot doesn't exist, remove the `[upload …]` line, add "(screenshot missing)" to that scenario's sentence, and tell the user which scenario it was and offer to re-take it. Never create a stand-in file.
4. Stop the dev servers you started in step 6 (`TaskStop` with their task ids), without asking, and confirm their ports no longer listen. Leave alone servers the user started or that were already running. **With `keep_servers=true`**, leave the ones you started running instead: check that the worktree is at the PR head you tested and that the app URL still serves it (the same check as step 6), and report how to stop them.

In video mode, do these instead of items 1 and 3:
- Copy each `run-<K>/video/pr<N>-qa-walkthrough*.mp4` to `<root>/pr-<N>-qa-walkthrough*.mp4`, replacing any older ones.
- Check that the comment has one placeholder per video and that each names its file.
- Check that no `run-*/session/` directory is left under `<root>/.pr-browser-qa/pr-<N>/`.

Report to the user:
- the two output paths, and how many screenshots there are (in video mode, the video's length and size);
- the counts of pass, fail, env and skipped;
- any `env` notes worth raising elsewhere;
- whether fixes were made, pushed or left local, and any review that was posted;
- which dev servers you stopped, with the commands to start them again (e.g. to re-take a screenshot), or, with `keep_servers=true`, which are still running, at which URL, and how to stop them.

If the base branch has no repo config (check with `git show "origin/<base>:.claude/pr-browser-qa.yml"` if this session hasn't read it), offer the `.claude/pr-browser-qa.yml` you'd write from what this run learned, for the user to commit. If it has one, don't offer a new one. Then offer cleanup of what actually exists (check first, and leave out anything that doesn't), and do it only on a yes:
- the worktree (`git worktree remove`) and the `pr-browser-qa/<N>` branch, but only if it has no unpushed commits the user wants to keep, and not while servers kept by `keep_servers=true` run from it;
- `<root>/.pr-browser-qa/pr-<N>/`.

Leave the browser and its profile alone; the user may reuse the sign-in.

## Ground rules

- Mocks live only in the browser. Never change real server-side state to reach a scenario: flags, roles, data or settings.
- Local mode: nothing is posted, pushed or committed without the user's explicit yes for that specific action. The fixer's local commits need the yes from triage. Cloud mode posts the QA comment itself and never pushes or commits (`references/cloud-mode.md`).
- The tester never edits code, and the fixer never pushes.
- Keep captured response bodies, credentials and user data out of the outputs.
- In video mode, the captured session file stays inside `.pr-browser-qa/` (in cloud mode, `auth.json` stays in `$QA_TMP`), is never printed or copied elsewhere, and is deleted right after recording. The replay never sends a real write a second time.

---
name: qa-pr
description: QA a GitHub pull request in a Cursor Cloud Agent. Run anywhere else (the Cursor CLI or IDE, Claude Code, or another coding agent), it launches a Cloud Agent through the Cursor API to do the QA. In the Cloud Agent, it serves the app, checks that the PR behaves the way its author expects (in the UI, or through its API or CLI for backend changes), records short annotated videos as evidence when the PR changes a UI, and posts a QA results comment on the PR. Use when the user asks to QA a PR or runs /qa-pr, with a PR link or on a branch that has a PR.
disable-model-invocation: true
metadata:
  owner: josephnaberhaus-wk
  version: "1.0.0"
---

# QA a PR

Input: a GitHub PR URL. If none is given, use the PR whose head is the current branch: get the branch with `git status -sb` and the repo from `git remote get-url origin`, then find the PR with the GitHub MCP `list_pull_requests` tool (`head: "<owner>:<branch>"`, `state: "all"`). If no PR exists for the branch, ask the user for a URL. The goal is to find out whether the PR does what the author and the linked ticket say it should. A human will verify your work mainly through your evidence: annotated videos for UI changes, and the exact requests and responses (or commands and output) for backend changes. The evidence matters as much as the testing.

## Where this runs

The QA itself only runs in a Cursor Cloud Agent, never on someone's laptop, so this skill has two roles. Step 0 works out which one you're in.

- **Runner:** you're in a Cursor Cloud Agent, so you do the QA in steps 1 to 6. You got here either because `launch-cloud-agent.sh` started you (your prompt then includes this skill inline), or because someone started a Cloud Agent directly and gave it this skill.
- **Launcher:** you're anywhere else: the Cursor CLI, a local agent in the Cursor IDE, Claude Code, or another coding agent. All of these do the same thing. You start a Cloud Agent through the Cursor API with `launch-cloud-agent.sh`, give the user its URL, and stop. The script does all the work, so the only differences between launchers are how they run a long shell command, covered in step 0.

```
Progress:
- [ ] 0. Work out whether you're the runner (in a Cloud Agent) or a launcher (if a launcher, launch a Cloud Agent and stop)
- [ ] 1. Decide whether videos apply, then post the "QA in progress" comment
- [ ] 2. Work out what the PR should do and list the checks CI doesn't already cover (if there are none, skip to step 6)
- [ ] 3. Check out the PR, serve the app, and confirm it serves the PR's code
- [ ] 4. QA every check interactively (and on the merge base if useful)
- [ ] 5. Record the videos, then review them (UI changes only)
- [ ] 6. Re-check the PR head (re-run everything on new commits until it stops moving), post the QA results comment, and leave the PR code running
```

## 0. Work out whether you're the runner or a launcher

Get the Cloud Agent's ID:

```bash
curl -sf --unix-socket "${CURSOR_AGENT_SOCKET:-/run/cursor/api.sock}" http://cursor-agent/v1/meta-data/agent/id
```

If that fails and you have the Cursor Cloud MCP, try its `run-info` tool. If either one returns an ID, you're the runner. The session URL is `https://cursor.com/agents/<agent-id>`. Continue to step 1.

If neither returns an ID, you're a launcher. **Don't QA, serve anything, or comment on the PR.** Instead, launch a Cloud Agent to do the QA. The script is in the `scripts/` folder next to this `SKILL.md`, for example `~/.cursor/skills/qa-pr/` for Cursor or `~/.claude/skills/qa-pr/` for Claude Code:

```bash
"<this skill's directory>/scripts/launch-cloud-agent.sh" <pr-url> [model-id]
```

**Getting the Cloud Agent running is the whole job here, so don't give up on it easily.** The user asked for QA, not for a report that the launch failed. Telling them it didn't start is a last resort, only for after the retries below are used up or for an error that no amount of waiting will fix.

### What the launcher needs

- **A shell with network access.** The script runs `bash`, `curl`, `jq`, and `git`, and it calls `api.cursor.com` and `github.com`. If you're in a mode that can't run shell commands, such as Cursor's Ask or Plan mode or a read-only mode in another agent, ask the user to switch to an agent mode instead of trying something else. If a sandbox blocks network access, ask for this one command to run with network access (or outside the sandbox) rather than giving up.
- **A Cursor API key** in `CURSOR_API_KEY`. If the script exits with code 3, the key isn't set in the shell you ran it from. Tell the user to:
  1. Create a key at [cursor.com/dashboard/api](https://cursor.com/dashboard/api).
  2. Export it in their shell profile, for example `export CURSOR_API_KEY=...` in `~/.zshrc`.
  3. Restart whatever runs you, so its shells pick up the new variable. In the Cursor IDE, that means quitting and reopening the IDE, not just opening a new chat. In the Cursor CLI or Claude Code, it means starting a new session from a new terminal.

  Don't ask them to paste the key into chat.

### Run it in the background

With rate limits, the script can take up to 45 minutes, which is longer than most agents let a foreground command run. Start it in the background and wait on its output until it prints the JSON with the agent's `url`, or exits:

- **Cursor (CLI or IDE):** start it with `block_until_ms: 0`, then wait with `AwaitShell` and a pattern on `"url"`.
- **Claude Code:** start it with the Bash tool's `run_in_background: true`, then check its output with `BashOutput` until the JSON appears.
- **Any other agent,** or if those don't work: detach it and poll a log file with short commands.

  ```bash
  nohup bash -c '"<this skill's directory>/scripts/launch-cloud-agent.sh" <pr-url>; echo "launcher exit code: $?"' \
    > /tmp/qa-pr-launch-<number>.log 2>&1 &
  tail -n 20 /tmp/qa-pr-launch-<number>.log   # repeat every minute or so until the exit code line appears
  ```

### How the script behaves

- **Model:** the script defaults to `claude-opus-5-5`. Only pass a different ID if the user asked for one; `launch-cloud-agent.sh --list-models` lists the valid IDs.
- **Rate limits:** GitHub often rate-limits Cursor for the whole Workiva org for several minutes. The script retries in rounds for up to 45 minutes (`QA_LAUNCH_MAX_WAIT`, in seconds), falling back to launching on the PR's head commit with `startingRef`, and prints a line per round. Tell the user it's waiting out a GitHub rate limit, then keep waiting.
- **Exit code 4** means it was still rate-limited after 45 minutes. Run it again, once. Only if that run also exits with 4, tell the user the launch failed and include the last API error.
- **Exit code 1** means an error that waiting won't fix, such as an invalid model or a PR that doesn't exist. Read the API error and fix what you can before giving up: for example, pick a valid ID from `--list-models`, or correct the PR URL. If you can't fix it, tell the user the API error and stop.
- **Result:** the script prints the new agent's `id` and `url`, and whether it fell back to `startingRef`. Reply with the URL and say that the agent will post the results on the PR, then stop.
- **Prompt:** the PR comment credits the requester as `git config user.name`, or `QA_REQUESTED_BY` if set. `--print-prompt <pr-url>` shows exactly what the script sends.

## 1. Decide whether videos apply, then post the "QA in progress" comment

Before posting anything, read the PR title, description, and list of changed files, and decide whether videos are relevant:

- **Videos apply** when the PR changes something a user sees or does in a browser or desktop UI, such as components, styles, pages, or frontend behavior.
- **Videos don't apply** when the PR has no UI: backend services, API handlers or specs (for example OpenAPI YAML), gateways and proxies, configuration, CLIs, libraries, jobs, infrastructure, or tests only. **Never build a UI just to have something to record.** That includes HTML pages, request viewers, dashboards, and terminal recordings that display requests and responses. The evidence for backend checks is the collapsed request and response blocks described in step 6.
- **Mixed PRs** get videos for the UI checks only. The backend checks use request and response blocks.

Carry this decision through the rest of the QA, and never promise videos you won't record.

If the title, description, and changed files already make it clear that CI covers everything there is to QA (see "Leave to CI what CI already covers" in step 2), don't post this comment. Go straight to the CI-only results comment in step 6.

Post a PR comment with whatever write-capable tool you have. Try them in this order:
1. A built-in pull request tool that can post comments, for example a `ManagePullRequest`-style tool with a `post_comment` action.
2. The GitHub MCP `add_issue_comment` tool. PR comments are issue comments.
3. `gh pr comment`.

`gh` is sometimes authenticated read-only, so a failure there doesn't mean the other tools will fail.

```markdown
**AI (<model name>):** <requester> asked a Cursor Cloud Agent to QA this PR. I'll post the results <and videos | and the commands I ran> here when I'm done.

Follow along: https://cursor.com/agents/<agent-id>
```

Say "and videos" only if videos apply. Otherwise say "and the requests and responses I tested with" (or "and the commands I ran" for CLIs and jobs).

`<requester>` is the person named in your prompt's "This QA was requested by ..." line. If your prompt doesn't name anyone, use "A Cursor Cloud Agent is QAing this PR." instead of guessing.

If every option fails with a permissions error, keep going with the QA. In that case, put the final comment in chat instead and tell the user why: the Cloud Agent's GitHub token can't write comments. A `GH_TOKEN` runtime secret fixes that.

## 2. Work out what the PR should do

Read the PR title and description, any linked Jira tickets (use the `atlassian` MCP if it's available), the diff, the review comments, and any tests the PR adds. Then write a list of **checks**. Each check is one behavior a user can see, together with its expected outcome. Include:

- Every behavior the PR description or ticket promises.
- Edge cases the diff clearly handles, such as invalid input, empty states, editing an existing value, going back and forward, reloading, or permissions.
- One or two nearby behaviors the diff could plausibly break.

When the expected behavior is ambiguous, pick the most reasonable reading and state that assumption in the final comment. Don't stop to ask.

### Leave to CI what CI already covers

**Don't run anything CI runs**: unit tests, integration tests, linters, formatters, type checks, builds, spec or schema validators, and any other test suites. To see what CI covers, look at the PR's status checks and the repo's CI config (for example `.github/workflows/`, `skynet.yaml`, or the `Dockerfile`). Don't investigate or rerun CI failures either. If a CI check is failing or still running, mention it in one sentence in the results comment and move on.

Your job is to cover what CI can't: the behavior a user or client actually sees when the real app or service runs. Drop a check from your list when a test that runs in CI already exercises that behavior the same way you would, for example an end-to-end test that drives the same UI flow, or an integration test that sends the same request to the real service. A unit test with mocked dependencies doesn't count as covering what a user sees. List the behaviors you left to CI, and the tests that cover them, in the Setup section of the results comment.

Sometimes CI covers everything there is to QA. Examples are PRs that only change tests, lint or formatter config, CI config, docs, or types, and library code with no runnable interface that its CI tests fully exercise. **That's a passing QA result, not a blocked or skipped one.** Skip steps 3 to 5, don't serve the app, and post the CI-only results comment described in step 6.

If the PR has no UI, test it through its real interface, such as an API call against the running service, a CLI command, or a job run, and skip step 5.

If reading the diff changes your step 1 decision about videos, follow the new decision and say so in the results comment.

## 3. Check out the PR and serve the app

**Always QA the PR's latest head.** Your workspace may start on the PR's base branch, on a detached commit, or on a stale local branch, and the PR may have gained commits since you were launched. Ignore whatever is checked out, and fetch the head fresh:

```bash
git fetch origin <base> "+pull/<number>/head:refs/remotes/origin/pr/<number>"
git checkout -B qa-pr-<number> origin/pr/<number>   # -B overwrites a stale qa-pr-<number>
git rev-parse HEAD   # the SHA you're QAing; use its short form in the final comment
```

Then get the PR's current head SHA from GitHub (the GitHub MCP pull request tool, or `gh pr view <number> --json headRefOid`) and make sure it matches `git rev-parse HEAD`. If it doesn't, fetch again. Never QA a SHA that isn't the PR's current head.

Never commit, push, or edit the PR. Put test data and scripts in `/tmp`.

Every repo serves its app differently. Work out how by looking in this order:

1. `AGENTS.md`, especially any "Cursor Cloud specific instructions" section.
2. `.cursor/environment.json`. Its `terminals` may already be running the app (check `tmux ls`).
3. The PR description, then the repo's docs and build files.

**The PR branch's setup files may be older than the base branch's.** Run `git rev-list --count HEAD..origin/<base>` to see how far behind the PR is. Sometimes serving fails in a way that has nothing to do with the PR's diff, such as auth errors, missing services, or wrong ports. When that happens, compare the setup files between the two branches with `git diff HEAD origin/<base> -- <env scripts, compose files, Makefile, .cursor/>`. If the base branch has already fixed the problem, extract its setup files into `/tmp` without touching the checkout, and run them from there:

```bash
mkdir -p /tmp/base-setup && git archive origin/<base> <paths...> | tar -x -C /tmp/base-setup
```

Only do this for infrastructure the PR doesn't change. If you do it, say so in the Setup section of the results comment and suggest rebasing.

After every checkout, reinstall dependencies if the lockfile changed (`git diff --stat <old> <new> -- <lockfile>`).

Prefer a local or mock backend mode if the repo has one.

### Workiva auth

Most Workiva repos need Workiva credentials to install and serve. Try these before calling QA blocked:

- **Private packages** (`401` from `workivaeast.jfrog.io`, or `no basic auth credentials` from `drydock.workiva.net`): install the `wk` CLI and log in with the Cloud Agent's GitHub token. CI gets the same credentials from `Workiva/gha-setup-credentials`.

  ```bash
  [ -x ~/.wk/bin/wk ] || { curl -fsSL https://h.inf.workiva.net/s/wk-backend/install.sh -o /tmp/wk-install.sh && bash /tmp/wk-install.sh; }
  mkdir -p ~/.docker && ~/.wk/bin/wk login --github "$(gh auth token)" && source ~/.wk/profile
  ```
  Then use the Node and package manager versions the repo pins (`.nvmrc`, `engines`, `packageManager`, with `COREPACK_ENABLE_DOWNLOAD_PROMPT=0`).
- **Signing in to the app** (staging or wk-dev login pages, `401` from wdesk): look for the account the repo's functional tests or CI use, such as a password environment variable read in the test helpers or passed as a secret in `.github/workflows/`. If that variable is set in your environment, use it. If it isn't, the fix is to add that exact secret name to the Cloud Agent's secrets.

### Make sure the server is serving the code you think it is

Dev servers can keep serving stale code after a checkout. A file watcher may pick up one branch switch and miss the next, so you end up testing the base code while believing it's the PR. Guard against this with a **fingerprint**: a string that exists only in the PR's version of a changed file, such as a new function, import, or label.

- **Restart after every checkout.** After every `git checkout` (to the PR, to the base, and back again), restart the dev server or rebuild. Don't trust hot reload or file watchers across checkouts.
- **Check what's served, not what's on disk.** Confirm the fingerprint is present on the PR head and absent on the base by checking what the server actually serves, not the file on disk. For example:
  - Vite: `curl -s http://localhost:<port>/@fs/<absolute path to changed file> | grep -c <fingerprint>`
  - Built bundles: `grep -rc <fingerprint> <dist dir>`
  - Backend: hit an endpoint whose response or log output the PR changed.
- **Check it first when surprised.** If a result surprises you, check the fingerprint before anything else.

### When QA is blocked

If you still can't serve the app or sign in after a real effort, don't stop at describing the errors. The requester's next step is to make the repo QA-able by Cloud Agents, so the blocked comment has to tell them exactly how. Work it out before posting:

- **Does the repo have a Cloud Agent environment?** Check for `.cursor/environment.json` and a "Cursor Cloud specific instructions" section in `AGENTS.md`, on both the PR and the base branch. If neither exists, the main fix is to add them, not to add secrets by hand.
- **What would that environment have to do?** Write the steps you ran, or would have run, as an `install` script (runs once per environment build: toolchain, `wk login`, dependency install, Playwright browsers), a `start` script (runs every boot: refresh `wk login`, whose tokens last about a day), and a `terminals` entry that serves the app. Mark which steps you actually got working and which you couldn't reach.
- **Which secrets are missing?** Name them by the exact environment variable the repo already reads, and say what each one is and where it's read. Never propose a new kind of credential (for example, a raw npm token) when `wk login` or an existing CI secret already covers it.

Then post the blocked comment and stop. Use the same tools as in step 1. Never report a check as passing unless you actually exercised it.

````markdown
**AI (<model name>):** QA is blocked for <short-sha> ([agent run](https://cursor.com/agents/<agent-id>))

I couldn't <serve the app | sign in to <environment>> in the Cloud Agent, so I didn't test anything and recorded no videos.

### What blocked it
- **<Short title>.** <What failed, with the exact error and the command that hit it.> <What you tried to get past it.>

### What this repo needs so Cloud Agents can QA it
1. **<Add a Cloud Agent environment | Fix the Cloud Agent environment>** (a PR to this repo). <What it has to do, in a sentence or two.> <If the repo has none:> [sus-management-frontend's `.cursor/`](https://github.com/Workiva/sus-management-frontend/tree/77dc6cd17f6880d1305b3aff104abfaebf1be537/.cursor) is a working example for a Workiva frontend.
2. **Add <N> Cloud Agent secrets** (Cursor Dashboard > Cloud Agents > Secrets): `<NAME>`, <what it is, and where the repo reads it, e.g. "the `service_entity_360` staging password that `functional/utils/constants.ts` reads and CI passes in `.github/workflows/functional-tests.yaml`">.
3. **Re-run the QA** from the agent run link above once those are in.

<details><summary>Proposed Cloud Agent environment</summary>

`.cursor/environment.json`
```json
{ "install": "bash ./.cursor/install.sh", "start": "bash ./.cursor/start.sh", "terminals": [{ "name": "dev-server", "command": "<serve command>" }] }
```

`.cursor/install.sh`
```bash
<the commands, with a comment on each step you couldn't verify>
```

`.cursor/start.sh`
```bash
<the per-boot commands>
```
</details>

<details><summary>What CI already covers, and what still needs a manual pass</summary>

<The CI checks that passed on this SHA and what they exercise, then the checks from step 2 that only a manual pass can cover.>
</details>
````

Leave out step 1 of "What this repo needs" if the environment is fine and only secrets are missing, and leave out step 2 if no secrets are needed. Keep the proposed environment to the steps this repo actually needs.

## 4. QA every check interactively

For UI checks, use the browser, computer use, or ad-hoc Playwright to go through every check. While doing that, learn the exact selectors, test data, login steps, and timings you'll need for recording. For checks without a UI, run the requests or commands directly, and keep a script in `/tmp` so you can re-run them against the merge base. Have the script print, for each check, the request (method, URL, the headers that matter, and body) and the response (status, the headers that matter, and body), so the results comment can quote them verbatim. When the service proxies to or calls a downstream service you've mocked, and a check depends on what the downstream received, log that request too.

- **Use a Playwright script for longer flows.** For anything with more than a few steps, write a plain Playwright script and re-run it, rather than driving an interactive browser CLI. Re-running a whole flow is cheap, and the script becomes the recording.
- **Write the flow as reusable functions.** Put exploration steps in a shared module, such as `/tmp/qa-recorder/common.mjs`, as small functions that take an optional `qa` recorder. Without `qa`, they just perform the actions. With `qa`, they also call `qa.click(...)` and `qa.step(...)`. The recording scripts can then import the exact flow you've already proved works.
- **Measure outcomes in code where you can.** Read element sizes, order, counts, cell text, or classes with `locator.evaluateAll(...)`, and print them before and after each action. Numbers make subtle regressions visible, such as a layout snapping back, and they make comparing with the base trivial.

To compare with the base, use the merge base, not the tip of the base branch. The tip can be far ahead of the PR, with different dependencies and unrelated changes.
1. Run `git checkout --detach $(git merge-base HEAD origin/<base>)`, restart the server, and check that the fingerprint is absent.
2. Run the same script.
3. Run `git checkout qa-pr-<number>`, restart the server, and check that the fingerprint is present again.

**For a bug-fix PR, always reproduce the original bug on the merge base**, even if everything passes on the PR. Record a short video of it if videos apply, or save the requests and responses (or commands and output) if they don't. Either one proves both that the bug existed and that your test would have caught it.

When something doesn't work, reproduce it a second time, check the fingerprint, and run the same steps on the merge base. Problems that also happen there go under "Bug that was already there." Note the likely cause in the code if you can find it, but don't fix it.

## 5. Record the videos (UI changes only)

Skip this step if you decided in step 1 that videos don't apply.

Record separately from exploration, using a script that replays the flow you already know works. Use the bundled recorder. It uses Playwright and injects an annotation overlay with three parts:
- A panel in the bottom-right corner showing the goal and the current step.
- A visible cursor that moves to each element and pulses when it clicks.
- Green or red callout boxes that mark passes and failures.

```bash
mkdir -p /tmp/qa-recorder && cp <this skill's directory>/scripts/* /tmp/qa-recorder/ && cd /tmp/qa-recorder
npm init -y >/dev/null && npm i playwright && npx playwright install --with-deps chromium
```

If your prompt included the scripts as `<file>` blocks, write those files instead of running the `cp`.

If `npm i playwright` fails because of registry restrictions or no network, reuse the repo's copy instead of installing one:

```bash
P=$(cd <repo> && node -p "require.resolve('playwright/package.json')" 2>/dev/null | xargs dirname)
# pnpm repos: P=$(ls -d <repo>/node_modules/.pnpm/playwright@*/node_modules/playwright | head -1)
mkdir -p /tmp/qa-recorder/node_modules && ln -sfn "$P" /tmp/qa-recorder/node_modules/playwright
cd /tmp/qa-recorder && node -e "import('playwright').then(async p => { const b = await p.chromium.launch(); console.log(b.version()); await b.close(); })"
```

Skip `npx playwright install` if that check launches a browser.

Write one script per video in `/tmp/qa-recorder/` and run it with `node <script>.mjs`. Each video is saved as `/opt/cursor/artifacts/<name>.webm`.

```js
import { startRecording } from './recorder.mjs';

const qa = await startRecording({
  name: 'obligation-import-e2e',
  baseURL: 'http://localhost:3000',
  storageState: 'auth.json', // omit if the app has no login
});
const { page } = qa;

await qa.goal('Check 1: Imported labels show for every spelling');
await qa.click(page.getByRole('button', { name: 'Import' }), 'Opening the import wizard');
const labels = await page.getByRole('gridcell').allTextContents();
if (labels.includes('SEMI_ANNUAL')) throw new Error(`Raw key shown: ${labels}`);
await qa.pass(page.getByRole('grid'), 'Every row shows the label, not the key');

console.log(await qa.finish());
```

| Helper | What it does |
|---|---|
| `goal(text)` | Sets the top line of the annotation and clears the step. Use one per check, worded like its table row. |
| `step(text)` | Sets the second line just before an action, e.g. "Clicking Save". |
| `click(locator, text)` / `type(locator, value, text)` / `fill(...)` / `press(key, text)` | Shows the step, moves the cursor, does the action, then pauses briefly. |
| `drag(locator, target, text, { from, to })` | Real mouse drag with the cursor following it. `target` is a locator or `{ dx, dy }`. Use it for resize handles, sliders, and drag-and-drop, where `locator.dragTo` often doesn't work. |
| `pass(locator, label)` / `fail(locator, label)` | Green ✓ or red ✗ box around the evidence. |
| `callout(locator, label, { color, hold })` | Neutral box. `hold: 0` keeps it until `clearCallouts()`. |
| `pause(ms)` | Waits, e.g. to let the viewer read a result. |
| `qa.page` | The Playwright page, for anything the helpers don't cover. |

To keep login out of the video, log in first in a separate, unrecorded Playwright context, save its `storageState` to `auth.json`, and pass that to `startRecording`.

### What makes a good video

- **No dead time.** There are only a couple of seconds between UI actions, and the helper defaults already give you that. Pass `pace: 0.7` (or lower) to make simple flows faster. Wait on conditions (`locator.waitFor()`), not fixed sleeps. When something genuinely takes a while, such as a save or an import, set the step to say what you're waiting for.
- **Label the setup too.** If the video starts with navigation, call `qa.goal('Setup: <where you are going>')` before the first action and give each click a step. An unlabeled loading screen looks like dead time.
- **Assert what you pass.** Before each `qa.pass(...)`, check the actual value in code and throw if it's wrong, so a recording can never show a green check on a broken state. If an assertion fails during recording but passed during exploration, stop and find out what's different before reporting anything. Check the server fingerprint, timing, and test data.
- **Failures are obvious.** Show the broken behavior, mark it with `fail`, and pause long enough for the viewer to see it. A short, dedicated video for each failure is fine.
- **Short and focused.** One video usually covers the whole PR. Split it into a few videos only if a single one would run past about 3 minutes or mix unrelated areas. Merge-base videos are always separate.
- **Name files after their content.** Use kebab-case names that describe what the video shows, not the result you expect, or choose the name once the result is final. A video named `...-not-kept.webm` that shows the value being kept is confusing.
- Type short values visibly with `type`. Use `fill` for long text the viewer doesn't need to watch.
- If the app can't be driven by Playwright, use the built-in screen recording tool instead, and say in the comment that the video has no annotations.

### Review every video before posting

```bash
ffprobe -v error -show_entries format=duration -of csv=p=0 /opt/cursor/artifacts/<name>.webm
mkdir -p /tmp/frames/<name> && ffmpeg -v error -y -i /opt/cursor/artifacts/<name>.webm -vf fps=1/3 /tmp/frames/<name>/%03d.png
```

Look at a spread of the extracted frames, including the first and last ones. Re-record if any of these is true:
- The annotation is missing or describes the wrong step.
- The panel covers the UI being tested. Scroll the content, or use a larger `viewport`.
- There are stretches where nothing happens, especially unlabeled navigation or loading at the start.
- The video is longer than it needs to be.

## 6. Re-check the PR head, then post the QA results comment

### Re-check the PR head before posting

**Do this every time, right before posting, including for the CI-only comment.** Authors often push while QA is running, and the results must describe the code that's on the PR now.

1. Get the PR's current head SHA from GitHub (the GitHub MCP pull request tool, or `gh pr view <number> --json headRefOid`).
2. If it matches the SHA you tested, go ahead and post.
3. If it doesn't, new commits landed while you were testing. Fetch and check out the new head as in step 3, reinstall dependencies if the lockfile changed, restart the server, and check the fingerprint. Then re-run every check on the new head, and re-record every video of the PR (videos of the merge base stay valid as long as the merge base hasn't changed). For the CI-only comment, read the new diff and confirm CI still covers everything, or go back to step 2 if it doesn't. Then go back to 1.

Keep looping until the head stops moving. Never post results for a SHA that isn't the PR's current head.

**The comment names only the SHA you ended on.** Use it in the header, in every code link, and anywhere else the comment refers to the PR's code. Don't mention the SHA you started on or any SHAs in between, not even in Setup, and don't describe the re-runs. The only other SHA that belongs in the comment is the merge base, for base comparisons.

### Post the comment

Post a **new** comment rather than editing the first one, so people get notified. Use the same tools, in the same order, as in step 1. If you recorded videos, link each one like this:

`https://cursor.com/agents/<agent-id>/artifacts?path=%2Fopt%2Fcursor%2Fartifacts%2F<file>`

Use this format. Leave out any section that would be empty.

````markdown
**AI (<model name>):** QA results for <short-sha> ([agent run](https://cursor.com/agents/<agent-id>))

**Verdict: <works as described | partly works | doesn't work as described>.** I found <N blocking issues | no blocking issues>, <N suggestions | no suggestions>, and <N bugs | no bugs> that were already there. <For bug fixes: On the base commit I confirmed the original bug reproduces, and with this PR it's fixed.>

### What I tested
**Video 1: <What it covers, e.g. "Resize, reorder, edits, filter tabs, and sorting"> (this PR):**
[<file>.webm](<artifact link>)

**Video 2: The same steps on the base commit `<merge-base short-sha>`, before the fix:**
[<file>.webm](<artifact link>)

| Video | Check | Result |
|---|---|---|
| 1 | Check 1: <Behavior and expected outcome>. <The concrete evidence, e.g. "Auditor stays at 288px, the error highlight clears, and Errors goes from 2 to 1."> | ✅ |
| 1 | Check 2: <...> | ✅ |
| 2 | Base, without the fix: <what happened, with numbers, e.g. "after the first edit, the width resets (288px back to 138px)"> | ❌ (expected, this is the bug being fixed) |

<details><summary>Setup</summary>

- <How you served the app: commands, ports, backend mode, flags, and versions.>
- <Anything you worked around, and why it doesn't affect the PR's code, e.g. running the base branch's setup script. Suggest rebasing if that's the fix.>
- <The test data you used, and which rows or values exercise which checks.>
- <The flow: how to reach the feature, and how you did each interaction. Mention what you measured from the DOM. For backend PRs, say where the request script lives in `/tmp` and how you ran it.>
- <For base comparisons: the merge base you checked out, and how you confirmed with the fingerprint that the server served each version.>
- <The behaviors you left to CI, and the CI tests that cover them. Mention any CI checks that are failing or still running.>
- <Assumptions about expected behavior.>
- <What you didn't test and why, e.g. listed as out of scope in the description.>
</details>

### Problems found
1. **<Short title>.** <What happened and what should have happened. Steps to reproduce. Where it shows in the video (for example "at 0:42 in Video 1"), or which check's request and response block shows it. Likely cause, with a link to the code pinned to the PR head SHA.>

### Suggestions (non-blocking)
1. **<Short title>.** <What and why, plus a concrete fix if there's an obvious one.>

### Bug that was already there (not caused by this PR)
<What it is, how you confirmed it also happens on the merge base, and whether it deserves its own ticket.>
````

Formatting rules:
- **Agent run link:** the first line always ends with the link to this agent run, so the requester can open it to kick off a re-run. Every results or blocked comment includes it.
- **Results:** use ✅ for pass, ❌ for fail, and ⚠️ for "works, with a caveat". Explain every ❌ for the PR under "Problems found" and every ⚠️ under "Suggestions".
- **Base rows:** when a video reproduces the original bug on the merge base, add a row for it marked `❌ (expected, this is the bug being fixed)`. Don't list it under "Problems found". Mention it in the verdict sentence, as in the template.
- **No videos (backend PRs):** don't include any video titles, links, or `Video` column. Under "What I tested", put the results table first. After it, add one collapsed `<details>` block per check, in table order, labeled with the check's text. Each block is collapsed by default (no `open` attribute), so the comment stays short and anyone who wants the evidence can expand it. Base-commit rows get their own blocks too. Each block contains:
  - **Request:** the exact command you ran (for example `curl`), so a reader can re-run it. If that hides details that matter, also show the method, URL, relevant headers, and body as sent.
  - **Response:** the status line, the headers the check depends on, and the body.
  - **Downstream request** (only when the check depends on it): what the mocked downstream service received, for example to show that a field was stripped or forwarded.

  Trim long bodies to the part that proves the check, and mark the cuts with `…`. Replace tokens and other secrets with placeholders such as `$TOKEN`. Use `json` or `http` code fences for pretty-printed bodies. For CLIs and jobs, show the command and its output instead. For example:

  ````markdown
  <details><summary>Check 1: Listing obligations returns the seeded obligations</summary>

  **Request**
  ```bash
  curl -si -H "Authorization: Bearer $TOKEN" -H "X-Version: 2026-09-01.entities.preview" \
    "http://localhost:8080/organizations/org-1/businessData/obligations?%24maxpagesize=2"
  ```

  **Response**
  ```http
  HTTP/1.1 200 OK
  Content-Type: application/json
  ```
  ```json
  {
    "@nextLink": "https://api.<cluster>/organizations/org-1/businessData/obligations?%24next=CURSOR-2",
    "value": [
      { "id": "ob-1", "name": "Annual report", "status": "active", … },
      { "id": "ob-2", "name": "Interim report", "status": "inactive", … }
    ]
  }
  ```

  **What the mock grc-evergreen received**
  ```http
  GET /organizations/org-1/obligations?%24maxpagesize=2
  ```
  </details>
  ````
- **Videos:** give each one a numbered bold title that says whether it shows "(this PR)" or the base commit, followed by its link. List all the links first, then one table with a `Video` column. With only one video, drop the `Video` column.
- **Table rows:** start each row with the check's text ("Check N: ..."), matching the `goal` text in the video or the label of its collapsed request and response block, so a reader can find it. Follow it with the concrete evidence you measured, such as sizes, counts, order, or text.
- **Writing:** use plain, complete sentences, the way the description explains things to a teammate. Put code names in backticks.

### When CI covers everything

If step 2 found nothing left to QA beyond what CI covers, post this short comment instead of the full template:

```markdown
**AI (<model name>):** QA results for <short-sha> ([agent run](https://cursor.com/agents/<agent-id>))

**Verdict: works as described.** CI already covers everything this PR changes, so there was nothing left to QA by hand.

<One or two sentences on why: what the PR changes, and which CI checks or tests cover it, with links to the tests pinned to the PR head SHA.> <If any CI check is failing or still running, say which one.>
```

After posting, get the comment's URL so you can give it to the user:

```bash
gh api repos/<owner>/<repo>/issues/<number>/comments --jq '.[-1].html_url'
```

If you served the app, leave the environment the way the next person will expect it before you finish:
1. Check out `qa-pr-<number>` again.
2. Restart the dev server so it serves the PR head.
3. Check the fingerprint.

The next person, or a follow-up question, will expect the PR's code to be running.

After posting, reply in chat with a link to the comment and the verdict.

# Cloud mode

Scratch files live in `QA_TMP="${TMPDIR:-/tmp}/pr-browser-qa/pr-<N>"` (create it; set it in every shell that uses it), never in the repo or the run directory.

Use this when step 0 picks cloud: a Cursor Cloud Agent, Claude Code on the web, or `mode=cloud`. Nobody is watching, so the run signs in on its own, tests in a headless browser, and **posts the QA comment on the PR itself**. Steps 1–5 are the same as in local mode, with these differences:
- Don't stop to have the plan approved. State any assumptions in the comment instead.
- Don't ask questions mid-run. Where local mode would ask, take the default given here.
- Evidence defaults to video in a Cursor Cloud Agent (`Evidence: video` in the plan, or `video, narrated` with `narrate_failures=true`), because the agent's artifacts can host the file. Elsewhere there's no host to link a video from, so it's screenshots (`Evidence: screenshots`), even if the user asked for video: say in the reply and the comment that video needs a Cursor Cloud Agent. Don't ask. If the recorder setup in section 5 fails, change the plan's line to screenshots and say why in the comment. See `video-walkthrough.md`, "In cloud mode".

## 1. "QA in progress" comment

Once the plan is written, post a short comment so people know QA is running:

```markdown
**Browser QA (AI):** testing #<N> at `<short sha>` in a <Cursor Cloud Agent | Claude Code cloud session>. Results will follow in a new comment.
```

To post, try these in order: a built-in pull-request tool that can comment; the GitHub MCP `add_issue_comment` (PR comments are issue comments); `gh pr comment <N> --body-file <file>`. If every one fails with a permissions error, keep going, put the final comment in chat at the end, and say why: the agent's GitHub token can't write comments.

## 2. Fork PRs and the PR's code

Installing and serving run the PR's code (package scripts and dependency hooks), and in cloud mode nobody is there to approve that. So:
- **Fork PRs (`isCrossRepository: true`) aren't QA'd in cloud mode.** Post a blocked comment (section 9) saying that fork PRs need local QA, and stop. A same-repo PR's author already has write access, so their code is inside the same trust boundary as the repo's CI.
- **Install and serve commands come only from the base branch**: the base-branch config, or the base branch's docs read with `git show "origin/<base>:<file>"`, never the worktree's copies.
- **Run every PR-code process without the secrets.** Install commands and dev servers start with the test-account variables and GitHub tokens removed from their environment, e.g. `env -u QA_TEST_USER -u QA_TEST_PASSWORD -u GH_TOKEN -u GITHUB_TOKEN pnpm install --frozen-lockfile`. Only the login script (section 5) sees the credentials, and it loads nothing from the worktree.

## 3. Check the credentials first

Before installing or serving anything, find the test account and check that its variables are set (section 5, "Find the test account"). If the app needs a login and they're missing, QA is blocked: go straight to section 9, without writing the full plan or posting the in-progress comment. The plan's scenario list can go in the blocked comment's details, as what would have been tested. Don't spend the run serving an app you can't sign in to.

## 4. Serve the app

Find out how, in this order, reading every file from the base branch (section 2): the repo config (`repo-config.md`); `AGENTS.md`, especially any section for cloud agents; `.cursor/environment.json`, whose `terminals` may already be serving the app (check `tmux ls`); then the repo's other docs. Prefer a local or mock backend mode if the repo has one.

Start servers from the worktree in the background, and poll each `ready_url` until it responds. Then confirm the server serves the PR's code, not a stale build: fetch a changed file or bundle from the server and look for a string that exists only in the PR's version. Restart the servers after any checkout.

## 5. Sign in without a human

Skip this if the app has no login, e.g. it runs against a mock backend.

**Find the test account.** Use the env var names in the config's `sign_in.cloud` (`username_env`, `password_env`, `login_url`). Without them, look for the account the repo's functional or end-to-end tests use: env vars read in the test helpers, or secrets passed in `.github/workflows/`. Then check that the variables are set, without printing them:

```bash
for v in QA_TEST_USER QA_TEST_PASSWORD; do [ -n "$(printenv "$v")" ] && echo "$v set" || echo "$v missing"; done
```

If any is missing, QA is blocked (section 9).

**Log in with a script.** The credentials stay inside the script's process. Never echo, log or write their values. Never pass them as command-line arguments, and never put them in the plan, results, comment or chat. Write `$QA_TMP/login.mjs`:

```js
import { createRequire } from 'node:module';
// Only the Playwright installed into $QA_TMP: never resolve it from the PR's worktree,
// because this process holds the credentials and writes the session file.
const { chromium } = createRequire(process.env.QA_TMP + '/package.json')('playwright');
const { LOGIN_URL, USER_ENV, PASS_ENV, SIGNED_IN_SELECTOR } = process.env;  // AUTH_STATE: where to save the session
const browser = await chromium.launch();
const context = await browser.newContext();
const page = await context.newPage();
await page.goto(LOGIN_URL);
await page.getByLabel(/email|user/i).fill(process.env[USER_ENV]);
await page.getByLabel(/password/i).fill(process.env[PASS_ENV]);
await page.getByRole('button', { name: /sign in|log in|continue/i }).click();
await page.waitForSelector(SIGNED_IN_SELECTOR, { timeout: 60000 });
await context.storageState({ path: process.env.AUTH_STATE });
await browser.close();
```

- Run it with `QA_TMP="$QA_TMP" LOGIN_URL=… USER_ENV=QA_TEST_USER PASS_ENV=QA_TEST_PASSWORD SIGNED_IN_SELECTOR='[data-testid="account-menu"]' AUTH_STATE="$QA_TMP/auth.json" node "$QA_TMP/login.mjs"`.
- `SIGNED_IN_SELECTOR` must be a real CSS or Playwright selector, not prose. Turn the config's `signed_in_check` into one by finding the element in the app's code or the repo's e2e helpers (a `data-testid`, or a role and name). The env var *names* go on the command line; the values never do.
- Adjust the locators to the real login form, which the repo's own e2e login helper usually shows.
- **Install Playwright into `$QA_TMP` first, always**, at a pinned version (the one the base branch's lockfile uses, if any; otherwise the current release), and never from the worktree: `npm init -y --prefix "$QA_TMP" >/dev/null && npm i --prefix "$QA_TMP" playwright@<version> && npx --prefix "$QA_TMP" playwright install chromium`. Every cloud browser script, including the tester's, loads Playwright from there, because they all handle the session file.
- **Video:** when the plan says `Evidence: video`, run `"$SKILL_DIR/scripts/setup-recorder.sh" --into "$QA_TMP"` right after the Playwright install above. It installs nothing: it copies the recorder into `$QA_TMP`, so testing and recording share one Playwright and one Chromium, and it checks that `ffmpeg` exists. If it fails, fall back to screenshots. For `video, narrated`, add `--narrate`, which installs Piper into `$QA_TMP/piper`. If it reports narration unavailable (often `python3 -m venv` is missing on the VM), install `python3-venv` or `espeak-ng` with the system package manager and run it again once; if that fails too, record without narration and say so in the comment.
- `auth.json` holds session cookies. Treat it as a secret: keep it in `$QA_TMP`, never copy it into the repo or the run directory, and delete it at the end.

## 6. Run the tester

Spawn the tester as in step 9, with `mode: cloud`, the `$QA_TMP` path (load Playwright only from there), the storage-state path, the login command (to re-run if the session expires), and, in a Cursor agent, the agent id. In video mode, also give it the path of `video-walkthrough.md` and `$QA_TMP` as the recorder directory. In cloud mode the tester drives Playwright from Node scripts in `$QA_TMP/`, opening every context with `storageState` set to `$QA_TMP/auth.json`. The mocking recipes in `network-mocking.md` are the same `page.route` calls.

## 7. Triage

- **Fails, whoever the author is:** don't run the fixer, and don't draft a review. The comment states each failure plainly, with its severity and suspected location.
- **Stopped early with `signed-out`:** re-run the login script once, then resume the same run as `triage.md` describes. If it fails again, mark the remaining scenarios `skipped`, with the note "session couldn't be restored", and carry on.
- **`browser-closed` or `app-unreachable`:** restart what you started, once, and resume. Otherwise skip as above.

## 8. Screenshots or videos, and posting the results

**Screenshots and videos.** GitHub's API can't attach images or videos to a comment. Videos are handled like screenshots, with no 10 MB limit.
- In a Cursor Cloud Agent: copy each screenshot (or, in video mode, each `video/pr<N>-qa-walkthrough*.mp4`) to `/opt/cursor/artifacts/`, and link it as `https://cursor.com/agents/<agent-id>/artifacts?path=%2Fopt%2Fcursor%2Fartifacts%2F<file>`.
- Elsewhere: there's no image host. Name each screenshot in a code span, and end the comment with the run directory path so a reviewer with access to the session can find the files.

**Comment.** Use `qa-comment-format.md` with two changes:
- Each `[upload <file>]` line becomes `[<file>](<artifact link>)`, or `` `<file>` `` when there's no host. In video mode the chapter table stays as `video-walkthrough.md` describes.
- The first line ends with a link to the agent run when there is one, e.g. `([agent run](https://cursor.com/agents/<agent-id>))`.

**Re-check the head right before posting:** `gh pr view <N> --json headRefOid --jq .headRefOid`.
- If it moved, new commits landed while you tested. Fetch the new head and fast-forward the worktree as step 4 describes, reinstall if the lockfile changed (with the secrets stripped, as in section 2), restart the servers, and re-run every scenario in a new run directory. Repeat until the head stops moving, at most 3 times. If it is still moving after that, post the results and say plainly which SHA was tested.
- Never describe a SHA you didn't test.

**Produce the final outputs first**, as step 11 items 1–3 describe, so `<root>/pr-<N>-qa-comment.md` exists, with the cloud placeholders from above. Then **post** the results as a **new** comment, so people are notified, using the tools in section 1, e.g. `gh pr comment <N> --body-file "<root>/pr-<N>-qa-comment.md"`. Then get its URL (`gh api repos/<owner>/<repo>/issues/<N>/comments --jq '.[-1].html_url'`), and reply in chat with the link and the pass, fail, env and skipped counts.

Never push, commit or edit the PR.

## 9. Blocked

If you can't serve the app or sign in after a real effort, don't report anything as passing. Post a blocked comment instead, and stop:

```markdown
**Browser QA (AI):** I couldn't <serve the app | sign in | QA a fork PR from a cloud agent> for #<N> at `<short sha>`, so nothing was tested.

### What blocked it
<the error, in a sentence or two>

### What this repo needs so cloud agents can QA it
1. <Environment setup, e.g. a cloud-agent section in AGENTS.md or `.cursor/environment.json` with install and serve steps>
2. <Secrets to add, by the exact env var name the repo reads, e.g. `QA_TEST_USER` and `QA_TEST_PASSWORD`: the test account the e2e helpers in `e2e/login.ts` read>
```

Name secrets by the exact variable names the repo or config already uses. Never propose a new kind of credential.

## 10. Cleanup

Stop the servers you started, and delete `$QA_TMP/auth.json`. Leave the run directory and the outputs in place.

With `keep_servers=true`, leave the servers running instead, still serving the PR head you tested (check it as in section 4), and say in the chat reply which URL each one serves. Still delete `auth.json`: it's only needed to sign in, and the login command can make a new one.

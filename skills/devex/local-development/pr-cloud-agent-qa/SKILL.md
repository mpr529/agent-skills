---
name: pr-cloud-agent-qa
description: QA a GitHub pull request in a Cursor Cloud Agent. Run anywhere else (the Cursor CLI or IDE, Claude Code, or another coding agent), it launches a Cloud Agent through the Cursor API and returns its URL. In the Cloud Agent, it QAs the PR's latest head and posts the results on the PR, @mentioning the requester. UI changes go through the pr-browser-qa skill in cloud mode (an annotated video, with a voice-over for each failure). Backend, API and CLI changes are tested through their real interface, with the exact requests and responses as evidence. PRs that CI fully covers get a short CI-only comment. It reproduces a bug-fix PR's bug on the merge base, checks whether each bug it finds was already there, and leaves the PR's code running at the end. Use when the user asks to QA a PR in a cloud agent or runs /pr-cloud-agent-qa, with a PR link or on a branch that has a PR.
disable-model-invocation: true
metadata:
  owner: josephnaberhaus-wk
  version: "1.0.0"
---

# Skill: pr-cloud-agent-qa

Input: a GitHub PR URL. If none is given, use the PR whose head is the current branch: get the branch with `git status -sb` and the repo from `git remote get-url origin`, then find the PR (the GitHub MCP `list_pull_requests` tool with `head: "<owner>:<branch>"` and `state: "all"`, or `gh pr view --json url`). If no PR exists for the branch, ask the user for a URL.

The goal is to find out whether the PR does what its author and its linked ticket say it should. A human verifies your work mainly through the evidence: annotated videos for UI changes, and the exact requests and responses (or commands and output) for backend changes. The evidence matters as much as the testing.

This skill builds on **`pr-browser-qa`**, which does the browser testing: planning every branch the PR adds, mocking states a test user can't reach, the tester subagent, and the annotated video. This skill adds what a hands-off Cloud Agent run needs around it: launching the Cloud Agent from anywhere, Workiva credentials, PRs without a UI, merge-base comparisons and bug reproductions, and the comments. Where the two disagree, this skill wins, except for `pr-browser-qa`'s rule that the PR's code never runs with secrets. That rule always holds, including for the Workiva credentials.

## Where this runs

The QA only runs in a Cursor Cloud Agent, never on someone's laptop, so this skill has two roles. Step 0 works out which one you're in.

- **Runner:** you're in a Cursor Cloud Agent, so you do the QA (steps 1–8). Either `launch-cloud-agent.sh` started you, and your prompt includes this skill and `pr-browser-qa` inline, or someone started a Cloud Agent directly with this skill installed.
- **Launcher:** you're anywhere else. You start a Cloud Agent through the Cursor API with `scripts/launch-cloud-agent.sh`, give the user its URL, and stop.

```
Progress:
- [ ] 0. Runner or launcher (a launcher launches a Cloud Agent and stops)
- [ ] 1. Get both skills from Workiva/agent-skills (or the fallback pair)
- [ ] 2. Work out what the PR should do, what kind of PR it is, and what CI already covers
- [ ] 3. Post the "QA in progress" comment
- [ ] 4. UI checks: run pr-browser-qa in cloud mode
- [ ] 5. Backend, API and CLI checks
- [ ] 6. Merge base: reproduce the original bug, and check each bug found
- [ ] 7. Re-check the PR head (re-run on new commits until it stops moving), then post the results
- [ ] 8. Leave the PR's code running, and reply
```

## 0. Runner or launcher

Get the Cloud Agent's id:

```bash
curl -sf --unix-socket "${CURSOR_AGENT_SOCKET:-/run/cursor/api.sock}" http://cursor-agent/v1/meta-data/agent/id
```

If that fails and you have the Cursor Cloud MCP, try its `run-info` tool. If either returns an id, you're the runner, and the run's URL is `https://cursor.com/agents/<agent-id>`. Continue to step 1.

If neither returns an id, you're a launcher. **Don't QA, serve anything, or comment on the PR.** Follow `references/launcher.md`: it runs `scripts/launch-cloud-agent.sh` (next to this file) with the requester's GitHub login, waits out rate limits, and replies with the agent's URL. Getting the Cloud Agent running is the whole job, so don't give up on it easily.

## 1. Get both skills from Workiva/agent-skills

This skill and `pr-browser-qa` are released together, and this skill relies on the exact options and formats of the matching `pr-browser-qa`. So get both from the same ref of the `Workiva/agent-skills` repo: the ref your prompt names, or `master` if it names none.

```bash
ref=master  # or the ref your prompt names
src=/tmp/pr-cloud-agent-qa/agent-skills
rm -rf "$src" && mkdir -p "$src" &&
  gh api "repos/Workiva/agent-skills/tarball/$ref" | tar -xz -C "$src" --strip-components=1 &&
  ls "$src/skills/devex/local-development/pr-cloud-agent-qa/SKILL.md" "$src/skills/devex/local-development/pr-browser-qa/SKILL.md" &&
  gh api "repos/Workiva/agent-skills/commits/$ref" --jq .sha
```

**If it prints both paths and a SHA**, `PBQA_DIR` is `$src/skills/devex/local-development/pr-browser-qa`. Read `$src/skills/devex/local-development/pr-cloud-agent-qa/SKILL.md` and follow it from step 2 on, instead of the copy you started with, and read its `references/` from that folder too.

**If the download fails** (the Cloud Agent's GitHub access may not cover that repo, or the ref doesn't exist), use the pair you already have. Never mix a downloaded skill with a fallback one, and never use another installed `pr-browser-qa`, even a newer one:

- **Launched with `launch-cloud-agent.sh`:** your prompt includes the `pr-browser-qa` files. Write each one to the path shown, under `/tmp/pr-cloud-agent-qa/pr-browser-qa/`, with exactly the contents shown, and make the `.sh` files executable. `PBQA_DIR` is `/tmp/pr-cloud-agent-qa/pr-browser-qa`.
- **Otherwise:** `PBQA_DIR` is the `pr-browser-qa` folder next to this skill's folder (`<this skill's directory>/../pr-browser-qa`). The `pr-cloud-agent-qa` plugin and the `skills/devex/local-development` folder install the two side by side.

If neither works, QA is blocked: post the blocked comment (`references/comments.md`) saying that the Cloud Agent couldn't download `Workiva/agent-skills` and had no `pr-browser-qa` installed with this skill (install the `pr-cloud-agent-qa` plugin).

Note which pair you used, `Workiva/agent-skills@<short SHA>` or the fallback and why the download failed, for the results comment's Setup section.

`pr-browser-qa` normally looks itself up in the usual skills directories, which could find a different copy. Wherever it sets `SKILL_DIR`, set it to the absolute path of `PBQA_DIR` instead.

## 2. Work out what the PR should do

Read the PR's title, description, changed files and diff, its review comments, any tests it adds, and any linked Jira tickets (with the `atlassian` MCP if it's available). Then sort the PR's behaviours into:

- **UI checks:** something a user sees or does in a browser. These go to `pr-browser-qa` in step 4, which plans them in detail.
- **Backend checks:** behaviour of a service, API, gateway, CLI or job, seen through its real interface. Step 5 covers them. **Never build a UI just to have something to record**, such as an HTML page, a request viewer or a terminal recording that displays requests and responses. The evidence for backend checks is the request and response blocks.

A PR can have both. When the expected behaviour is ambiguous, pick the most reasonable reading, and state that assumption in the results comment. Don't stop to ask.

### Leave to CI what CI already covers

Don't run anything CI runs: unit tests, integration tests, linters, formatters, type checks, builds, schema validators, or other test suites. To see what CI covers, look at the PR's status checks and the repo's CI config (`.github/workflows/`, `skynet.yaml`, the `Dockerfile`). Don't investigate or rerun CI failures either. If a CI check is failing or still running, say so in one sentence in the results comment.

Your job is what CI can't cover: what a user or client sees when the real app or service runs. Drop a check when a test that runs in CI already exercises it the same way you would, for example an end-to-end test that drives the same UI flow, or an integration test that sends the same request to the real service. A unit test with mocked dependencies doesn't count. List what you left to CI, and the tests that cover it, in the results comment's Setup section.

**When CI covers everything** (PRs that only change tests, lint or CI config, docs or types, or library code with no runnable interface that its CI tests fully exercise), that's a passing QA result, not a blocked one. Skip steps 3 to 6, serve nothing, and go to step 7 with the CI-only comment.

## 3. Post the "QA in progress" comment

Post it before any long work, in the format in `references/comments.md`. It replaces the in-progress comment `pr-browser-qa`'s cloud mode would post, so don't post that one too. Follow the posting rules in `comments.md` for every comment this skill posts: the tools to try, never posting a file path or placeholder as the body, and fetching each comment right after posting to check it.

## 4. UI checks: run pr-browser-qa in cloud mode

Skip this step if the PR has no UI checks.

Read `$PBQA_DIR/SKILL.md` and follow it as if invoked with:

```
/pr-browser-qa <PR URL> mode=cloud keep_servers=true narrate_failures=true
```

In a Cursor Cloud Agent, it records an annotated video, speaks a voice-over over each failing scenario, posts nothing until its section 8, and leaves the dev servers running at the end. Write that invocation line in `qa-plan.md`, so anyone reading the plan knows which options were on. Follow it with these changes:

- **Comments.** Every comment uses this skill's formats (`references/comments.md`): the in-progress one is already posted (step 3); the results go out in step 7, built from `pr-browser-qa`'s `qa-comment.md`; and a blocked run uses this skill's blocked comment instead of its section 9. Never post its `**Browser QA (AI):**` lines.
- **Workiva credentials.** If its install step needs private packages, follow "Workiva credentials" below. That changes how the install runs (download with scripts off, delete the tokens, then run the scripts), but the dev servers and every lifecycle script still run without any credentials.
- **Setup files older than the base branch.** If serving fails in a way that has nothing to do with the diff, follow "When the PR's setup is older than the base" below before calling QA blocked.
- **Minimal reproductions.** In the tester brief, ask for each failing scenario's chapter to be its minimal reproduction: the fewest steps from a direct URL that still show the failure, with the simplest test data that triggers it.
- **Order.** After its triage (step 10), and before it would post (cloud-mode section 8), do this skill's steps 5 (for a PR with backend checks too) and 6. Then go to step 7, which replaces its posting and its head re-check.

## 5. Backend, API and CLI checks

Skip this step if the PR has no backend checks. For a PR with no UI checks, set up the service here as "Serving the app" below describes.

Test each check through its real interface: an API request against the running service, a CLI command, or a job run. Keep a script in `/tmp` that runs them all, so you can re-run it on the merge base and on a new head. For each check, have it print the request (the method, URL, the headers that matter, and the body) and the response (the status, the headers that matter, and the body), so the results comment can quote them verbatim. When the service calls a downstream service you've mocked, and a check depends on what that service received, log that request too.

Prefer a local or mock backend mode if the repo has one. Run the PR's code without the secrets, as `pr-browser-qa`'s cloud mode does (section 2 of its `references/cloud-mode.md`): install and serve commands come from the base branch, and processes running the PR's code start with test-account variables and GitHub tokens removed from their environment. Fork PRs aren't QA'd from a Cloud Agent: post the blocked comment saying that they need local QA.

### Serving the app

`pr-browser-qa` serves the app for UI checks. For a PR with only backend checks, do it yourself:

1. **QA the PR's latest head.** Ignore whatever your workspace starts on, and fetch the head fresh:
   ```bash
   git fetch origin <base> "+pull/<N>/head:refs/remotes/origin/pr/<N>"
   git checkout -B qa-pr-<N> origin/pr/<N>
   git rev-parse HEAD
   ```
   Check that it matches the PR's `headRefOid` (`gh pr view <N> --json headRefOid`). Never commit, push or edit the PR. Put test data and scripts in `/tmp`.
2. **Find out how to serve it**, reading from the base branch (`git show "origin/<base>:<file>"`): `AGENTS.md`, especially any section for Cloud Agents; `.cursor/environment.json`, whose `terminals` may already be serving the app (check `tmux ls`); then the repo's other docs and build files.
3. **Check that the server serves the PR's code.** Pick a **fingerprint**, a string that exists only in the PR's version of a changed file (a new function, import, field or log line), and check what the server actually serves, not the file on disk: hit an endpoint whose response or log output the PR changed. Restart the server after every checkout, and reinstall dependencies when the lockfile changed (`git diff --stat <old> <new> -- <lockfile>`). Don't trust file watchers across checkouts. If a result surprises you, check the fingerprint before anything else.

### Workiva credentials

Most Workiva repos need Workiva credentials to install and serve. Try these before calling QA blocked:

- **Private packages** (`401` from `workivaeast.jfrog.io`, or `no basic auth credentials` from `drydock.workiva.net`): get registry tokens with the `wk` CLI and the Cloud Agent's GitHub token, but only use them to download dependencies. **The PR's code never sees them**: no lifecycle script, build step or dev server may run while they exist, because a same-repo PR could add code that reads them and sends them elsewhere.
  1. **Only when the repo's PR CI already gets them.** On the base branch, look for a `pull_request` job (not `pull_request_target`) in `.github/workflows/` that runs `Workiva/gha-setup-credentials` before installing or building the PR's code, or another CI config that gives PR builds the same registry credentials. If there isn't one, don't mint tokens: post the blocked comment, saying the repo's CI doesn't give PR code these credentials, so the Cloud Agent won't either, and the PR needs local QA.
  2. **Not when the PR changes package-manager config**, such as `.npmrc`, `.yarnrc`, `.yarnrc.yml`, `pnpm-workspace.yaml`, `pip.conf`, `uv.toml` or index settings in `pyproject.toml`. npm, for one, expands environment variables in `.npmrc`, so a changed config can send a token to another host with no script at all. Post the blocked comment instead.
  3. **Mint them into a private directory**, never your real home directory, and never source its profile into a shell that runs the PR's code. Install `wk` there with the verified bootstrap from Workiva/wk's [`docs/cloud-agent-install.md`](https://github.com/Workiva/wk/blob/master/docs/cloud-agent-install.md), copied unchanged. Take it from that doc or from here, never from the repo under test, whose copy the PR can change. Keep `GH_CONFIG_DIR` on your real `gh` config: with only `HOME` changed, `gh auth token` can't find it and the bootstrap fails. If `gh attestation verify` fails, don't work around it: QA is blocked, so post the blocked comment with its output.
     ```bash
     WK_HOME=$(mktemp -d /tmp/wk-home.XXXXXX) && mkdir -p "$WK_HOME/.docker"
     cat > "$WK_HOME/wk-bootstrap.sh" <<'EOF'
     # Cloud Agent VMs only.
     [ "$(uname -s)" = "Linux" ] || { echo "refusing: not a Linux Cloud Agent VM" >&2; exit 1; }
     [ "$(hostname)" = "cursor" ] || { echo "refusing: hostname is not 'cursor'" >&2; exit 1; }

     if [ ! -x "$HOME/.wk/bin/wk" ]; then
       (
         set -euo pipefail
         case "$(uname -m)" in
           x86_64) arch=amd64 ;;
           aarch64 | arm64) arch=arm64 ;;
           *) echo "unsupported arch: $(uname -m)" >&2; exit 1 ;;
         esac
         asset="wk.linux-$arch"
         backend="https://h.inf.workiva.net/s/wk-backend"
         auth="Authorization:Token $(gh auth token)"
         tmp="$(mktemp -d)"
         trap 'rm -rf "$tmp"' EXIT
         tag="$(curl -fsSL -H "$auth" "$backend/cli/version/latest" |
           python3 -c 'import json, sys; print(json.load(sys.stdin)["version"])')"
         case "$tag" in
           v[0-9]*) ;;
           *) echo "unexpected wk version: $tag" >&2; exit 1 ;;
         esac
         curl -fsSL -H "$auth" -o "$tmp/$asset" "$backend/dl/wk/$tag/$asset"
         curl -fsSL -H "$auth" -o "$tmp/$asset.sigstore.json" "$backend/dl/wk/$tag/$asset.sigstore.json"
         gh attestation verify "$tmp/$asset" --bundle "$tmp/$asset.sigstore.json" \
           --repo Workiva/wk \
           --signer-workflow Workiva/wk/.github/workflows/workflow.yml \
           --source-ref "refs/tags/$tag"
         install -D -m 0755 "$tmp/$asset" "$HOME/.wk/bin/wk"
       )
     fi
     EOF
     gh_config="${GH_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/gh}"
     GH_CONFIG_DIR="$gh_config" HOME="$WK_HOME" bash "$WK_HOME/wk-bootstrap.sh" && HOME="$WK_HOME" "$WK_HOME/.wk/bin/wk" login --github "$(gh auth token)"
     ```
  4. **Download with scripts turned off**, in a subshell that sources the profile and strips the secrets as `pr-browser-qa` does: `( source "$WK_HOME/.wk/profile" && env -u QA_TEST_USER -u QA_TEST_PASSWORD -u GH_TOKEN -u GITHUB_TOKEN pnpm install --frozen-lockfile --ignore-scripts )`. Use `npm ci --ignore-scripts`, `yarn install --frozen-lockfile --ignore-scripts`, or `YARN_ENABLE_SCRIPTS=0 yarn install --immutable` for other package managers. `dart pub get` and `go mod download` don't run package code; for `uv sync`, add `--no-build`. Pull the base branch's images with `DOCKER_CONFIG="$WK_HOME/.docker" docker compose pull`. Use the Node and package manager versions the repo pins (`.nvmrc`, `engines`, `packageManager`, with `COREPACK_ENABLE_DOWNLOAD_PROMPT=0`).
  5. **Delete the tokens**, `rm -rf "$WK_HOME"`, and check that `~/.wk/profile` and `~/.docker/config.json` hold no Workiva tokens. **Only then** run the skipped lifecycle scripts (`pnpm rebuild`, `npm rebuild` or `yarn rebuild`), build, and start the dev servers, all with the secrets stripped.

  If a step that runs the PR's code needs the registry while it runs (a build that downloads packages, a Docker build of the PR's Dockerfile, a server that pulls images on start), QA is blocked: post the blocked comment naming that step. If the Cloud Agent's environment already left Workiva tokens in the home directory before you started (for example the repo's `.cursor/environment.json` runs `wk login`), that was the repo's own choice; say so in the results comment's Setup section. Repeat steps 3 to 5 for every reinstall.
- **Signing in to the app** (staging or wk-dev login pages, `401` from wdesk): use the account the repo's functional tests or CI use, such as a password variable read in the test helpers or passed as a secret in `.github/workflows/`. If that variable is set, use it. If it isn't, the fix is to add that exact secret name to the Cloud Agent's secrets.

### When the PR's setup is older than the base

Run `git rev-list --count HEAD..origin/<base>` to see how far behind the PR is. When serving fails in a way that has nothing to do with the diff (auth errors, missing services, wrong ports), compare the setup files between the branches with `git diff HEAD origin/<base> -- <env scripts, compose files, Makefile, .cursor/>`. If the base branch has already fixed it, extract its setup files into `/tmp` without touching the checkout, and run them from there:

```bash
mkdir -p /tmp/base-setup && git archive origin/<base> <paths...> | tar -x -C /tmp/base-setup
```

Only do this for infrastructure the PR doesn't change. Say so in the results comment's Setup section, and suggest rebasing.

## 6. Merge base: reproduce the original bug, and check each bug found

Compare with the merge base, not the tip of the base branch, which can be far ahead of the PR with unrelated changes:

1. In the checkout that serves the app (`pr-browser-qa`'s worktree for UI checks), run `git checkout --detach $(git merge-base HEAD origin/<base>)`, restart the servers, and check that the fingerprint is gone.
2. Run the same steps: the tester's recording script or replay notes for UI checks, and the `/tmp` script for backend checks.
3. Run `git checkout <the PR branch>` (`pr-browser-qa/<N>` or `qa-pr-<N>`) and check that `git rev-parse HEAD` is the SHA you tested; the fingerprint alone only shows you're on some commit of the PR. Then restart the servers and check that the fingerprint is back.

Do this:
- **For a bug-fix PR, always**, even when everything passed: reproduce the original bug on the merge base. It proves both that the bug existed and that the test would have caught it.
- **For each failure**, to tell whether this PR caused it or it was already there. Reproduce it a second time first, and check the fingerprint. If you can find the likely cause in the code, note it, but don't fix it.

**Evidence.** For UI checks, record one narrated video of the merge base, `pr<N>-qa-merge-base.mp4`, with the recorder `pr-browser-qa` set up in `$QA_TMP`. Write it as `$QA_TMP/record-merge-base.mjs`, reusing the tester's flow, with `narrate: true`, one chapter per reproduction, the intro saying it's the merge base and its short SHA, and a `say` line at the start of each chapter (what should happen) and on its result (what happens instead on the merge base). Review it and deliver it like the main video (`video-walkthrough.md`, "Review the video" and "In cloud mode"). For backend checks, keep the merge base's requests and responses for the comment.

## 7. Re-check the PR head, then post the results

**Every time, right before posting, including the CI-only comment:**

1. Get the PR's current head SHA (`gh pr view <N> --json headRefOid --jq .headRefOid`, or the GitHub MCP).
2. If it matches the SHA you tested, post. Compare it before posting, in a separate step or behind `&&` on an explicit comparison; never chain the check and the post with `;`, which posts whatever the check found.
3. If it doesn't, new commits landed while you were testing. Fetch and check out the new head, reinstall if the lockfile changed (with the secrets stripped, and Workiva credentials handled as in "Workiva credentials"), restart the servers, and check the fingerprint. Re-run every check on the new head and re-record every video of the PR, in a new `pr-browser-qa` run directory. Videos of the merge base stay valid while the merge base is the same. For the CI-only comment, read the new diff and confirm CI still covers everything, or go back to step 2. Then go back to 1.

Keep looping until the head stops moving. **The comment names only the SHA you ended on**, everywhere, plus the merge base for base comparisons. Don't mention the SHAs you started on or passed through, and don't describe the re-runs.

Then post the results as a **new** comment, so people are notified, in the format in `references/comments.md`: the full results comment, the backend variant, or the CI-only comment. Check it right after posting, as `comments.md` describes, and get its URL.

## 8. Leave the PR's code running, and reply

If you served the app, leave it the way the next person, or a follow-up question, will expect it: the PR branch checked out at the SHA you tested, the servers restarted on it, and the fingerprint present. `keep_servers=true` already leaves `pr-browser-qa`'s servers running. After the merge-base checkouts, check again that `git rev-parse HEAD` in their checkout is the SHA you tested and that the servers serve the fingerprint.

Reply in chat with the comment's link, the verdict, and the URL each running server serves.

If the user later asks for a video to be redone, re-record it under the same file name. The artifact link in the posted comment then shows the new video, so don't post a new comment; just tell the user in chat.

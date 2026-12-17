# Comments

Every comment this skill posts: the "QA in progress" comment, the results comment (full, backend or CI-only), and the blocked comment. They replace `pr-browser-qa`'s cloud-mode comments.

## Posting

Use whatever write-capable tool you have, in this order:
1. A built-in pull request tool that can post comments, e.g. a `ManagePullRequest`-style tool with a `post_comment` action.
2. The GitHub MCP `add_issue_comment` tool (PR comments are issue comments).
3. `gh pr comment <N> --body-file <file>`.

`gh` is sometimes authenticated read-only, so a failure there doesn't mean the other tools will fail. If every one fails with a permissions error, keep going with the QA, put the final comment in chat instead, and say why: the Cloud Agent's GitHub token can't write comments. A `GH_TOKEN` Cloud Agent secret fixes that.

**The body is the full literal markdown.** Never pass a file path or a placeholder such as `$file:...`, `@file` or `<contents of ...>` as the body, with any tool, whatever a tool description says about expanding them: the tool posts it as given. Drafting in a file is fine, in a new one each time (`mktemp`) so you never post a draft left by an earlier run, but read the draft back and paste the full text into the body argument. The only way to post from a file is `gh pr comment --body-file <path>`. If a draft feels too long to paste, shorten it (see "Size" below).

**Check every comment right after posting it**, before doing anything else. Fetch it (`gh api repos/<owner>/<repo>/issues/<N>/comments --jq '.[-1].body'`, or the GitHub MCP equivalent) and confirm it starts with `**AI (` and contains the line it must have: the "Follow along" link for the in-progress comment, the `**Verdict:` line for results, and `QA is blocked` for the blocked comment. If it doesn't, for example because it's empty or starts with `$file:`, post the corrected full comment right away. Start it with a one-line note asking readers to ignore the broken comment above it, and tell the user in chat that the broken one needs deleting by hand, since your GitHub access may not allow deleting it. Once a results comment checks out, get its URL: `gh api repos/<owner>/<repo>/issues/<N>/comments --jq '.[-1].html_url'`.

## The requester

Your prompt's "This QA was requested by …" line names the requester, and may give their GitHub login.
- The in-progress comment names them **without** an `@`, so they get one notification, when the results are ready.
- Every results and blocked comment (including the CI-only one) starts with `@<requester-login>` right after the AI label. Keep it in plain text, not in backticks or a code block, or GitHub won't notify them.
- If your prompt names no one, the in-progress comment says "A Cursor Cloud Agent is QAing this PR." If it gives no GitHub login, leave the mention out. Never guess a login from a name.

`<model name>` is the model you're running as, e.g. `Claude Opus 5.5`.

## "QA in progress"

```markdown
**AI (<model name>):** <requester> asked a Cursor Cloud Agent to QA this PR. I'll post the results <and videos | and the requests and responses I tested with | and the commands I ran> here when I'm done.

Follow along: https://cursor.com/agents/<agent-id>
```

Say "and videos" only if the PR has UI checks. Use "and the commands I ran" for CLIs and jobs. If the PR's title, description and files already show that CI covers everything, don't post this comment; post the CI-only comment instead.

## Results

Post a new comment rather than editing the in-progress one. Leave out any section that would be empty. Link each video as `[<file>](https://cursor.com/agents/<agent-id>/artifacts?path=%2Fopt%2Fcursor%2Fartifacts%2F<file>)`.

For UI checks, build it from the final `pr-<N>-qa-comment.md` that `pr-browser-qa` produced (its video shape, with artifact links): its "Tested #…" line, video links and chapter table go under "What I tested", and its failure sentences become the bugs.

````markdown
**AI (<model name>):** @<requester-login> QA results for <short-sha> ([agent run](https://cursor.com/agents/<agent-id>))

**Verdict: <works as described | partly works | doesn't work as described>.** I found <N blocking issues | no blocking issues>, <N suggestions | no suggestions>, and <N bugs | no bugs> that were already there. <For bug fixes: On the merge base I confirmed the original bug reproduces, and with this PR it's fixed.>

### Problems found
#### Bug 1: <Short title>
[pr<N>-qa-walkthrough.mp4](<artifact link>), scenario <n> at <m:ss> (narrated)

<What happened and what should have happened, in a sentence or two. Whether the merge base has it too.>

**Likely cause:** <The code responsible, with a link pinned to the PR head SHA, plus a concrete fix if there's an obvious one.>

### Suggestions (non-blocking)
1. **<Short title>.** <What and why, plus a concrete fix if there's an obvious one.>

### Bug that was already there (not caused by this PR)
#### Bug 2: <Short title>
[pr<N>-qa-merge-base.mp4](<artifact link>), at <m:ss> (narrated)

<What it is, that it also happens on the merge base, and whether it deserves its own ticket.>

**Likely cause:** <The code responsible, with a link pinned to the PR head SHA.>

### What I tested
<pr-browser-qa's "Tested #<N> head `<short-sha>` on <environment>…" line, its video link or links, and its Time | Scenario | Result table.>

#### The merge base `<merge-base short-sha>`<, before the fix>
[pr<N>-qa-merge-base.mp4](<artifact link>) (narrated)

| Time | Check | Result |
|---|---|---|
| 0:04 | Base, without the fix: <what happened, with numbers> | ❌ (expected, this is the bug being fixed) |
| 0:19 | Base: <bug 2's reproduction> | ❌ (already there) |

<details><summary>Setup</summary>

- <How you served the app: commands, ports, backend mode, flags, versions, and the Workiva credentials step if you used it.>
- <Anything you worked around, and why it doesn't affect the PR's code, e.g. running the base branch's setup files. Suggest rebasing if that's the fix.>
- <The test data, and which values exercise which checks. Which states were mocked.>
- <For merge-base comparisons: the merge base, and how the fingerprint showed the server served each version.>
- <The behaviours left to CI, and the CI tests that cover them. Any CI checks failing or still running.>
- <Assumptions about expected behaviour, and what you didn't test and why.>
- <The text-to-speech engine for the voice-overs, or why a video has none.>
</details>
````

- **Bugs come first.** "Problems found", then "Suggestions", then "Bug that was already there" go above "What I tested", so a reader sees the bugs before the checks that passed. Each bug gets a `#### Bug N: <title>` heading, numbered in order, with its evidence on the next line: the video and the chapter time where its narrated reproduction starts, or, for backend checks, a pointer to its request and response block. Leave out steps to reproduce; the video or the block shows them.
- **Results:** ✅ pass, ❌ fail, ⚠️ works with a caveat, ⏭️ skipped. Explain every ❌ for the PR under "Problems found", and every ⚠️ under "Suggestions". A failure that the merge base also has goes under "Bug that was already there", not "Problems found".
- **Base rows:** a reproduction of a bug-fix PR's original bug on the merge base is marked `❌ (expected, this is the bug being fixed)`, mentioned in the verdict, and never listed as a problem.
- **Writing:** plain, complete sentences, the way you'd explain it to a teammate. Code names in backticks. Code links are pinned to the PR head SHA.

### Backend checks

For a PR with no UI checks, use the same template without any video: no video links, merge-base video or chapter tables. Under "What I tested", put a results table (`| Check | Result |`, each row starting "Check N: …" with the concrete evidence), and then one collapsed `<details>` block per check, in table order, labelled with the check's text. Merge-base rows get their own blocks. For a PR with both, put the backend table and blocks after the UI part of "What I tested", under `#### API checks`.

Each block holds:
- **Request:** the exact command you ran (for example `curl`), so a reader can re-run it. If that hides details that matter, also show the method, URL, headers and body as sent.
- **Response:** the status line, the headers the check depends on, and the body.
- **Downstream request** (only when the check depends on it): what the mocked downstream service received.

Trim long bodies to the part that proves the check, marking cuts with `…`. Replace tokens and other secrets with placeholders such as `$TOKEN`. Use `json` or `http` fences. For CLIs and jobs, show the command and its output. For example:

````markdown
<details><summary>Check 1: Listing obligations returns the seeded obligations</summary>

**Request**
```bash
curl -si -H "Authorization: Bearer $TOKEN" "http://localhost:8080/organizations/org-1/businessData/obligations?%24maxpagesize=2"
```

**Response**
```http
HTTP/1.1 200 OK
Content-Type: application/json
```
```json
{ "value": [ { "id": "ob-1", "name": "Annual report", … }, { "id": "ob-2", "name": "Interim report", … } ] }
```

**What the mock grc-evergreen received**
```http
GET /organizations/org-1/obligations?%24maxpagesize=2
```
</details>
````

### Size

Keep the whole comment under about 20 KB (`wc -c` on the draft), well under GitHub's 65,536-character limit. Backend blocks are usually what pushes it over: trim each to the lines that prove its check, print long JSON compactly, and combine checks that send the same request. If it's still too long, write the full log to `/opt/cursor/artifacts/qa-requests.log`, link it from the Setup section, and keep only the key lines in each block.

### When CI covers everything

```markdown
**AI (<model name>):** @<requester-login> QA results for <short-sha> ([agent run](https://cursor.com/agents/<agent-id>))

**Verdict: works as described.** CI already covers everything this PR changes, so there was nothing left to QA by hand.

<One or two sentences on why: what the PR changes, and which CI checks or tests cover it, with links to the tests pinned to the PR head SHA.> <If any CI check is failing or still running, say which.>
```

## Blocked

If you can't serve the app or sign in after a real effort, don't stop at describing the errors. The requester's next step is to make the repo QA-able by Cloud Agents, so work out exactly how before posting:

- **Does the repo have a Cloud Agent environment?** Check for `.cursor/environment.json`, and a Cloud Agent section in `AGENTS.md`, on both the PR and the base branch. If neither exists, the main fix is to add them, not to add secrets by hand.
- **What would it have to do?** Write the steps you ran, or would have run, as an `install` script (runs once per environment build: toolchain, `wk login`, dependency install, Playwright browsers), a `start` script (runs every boot: refresh `wk login`, whose tokens last about a day), and a `terminals` entry that serves the app. Mark which steps you got working and which you couldn't reach.
- **Which secrets are missing?** Name each by the exact environment variable the repo or its `.claude/pr-browser-qa.yml` already reads, and say what it is and where it's read. Never propose a new kind of credential (such as a raw npm token) when `wk login` or an existing CI secret covers it.

Then post this and stop. Never report a check as passing unless you exercised it.

````markdown
**AI (<model name>):** @<requester-login> QA is blocked for <short-sha> ([agent run](https://cursor.com/agents/<agent-id>))

I couldn't <serve the app | sign in to <environment> | QA a fork PR from a Cloud Agent> in the Cloud Agent, so I didn't test anything and recorded no videos.

### What blocked it
- **<Short title>.** <What failed, with the exact error and the command that hit it.> <What you tried to get past it.>

### What this repo needs so Cloud Agents can QA it
1. **<Add | Fix> a Cloud Agent environment** (a PR to this repo). <What it has to do, in a sentence or two.> <If the repo has none:> [sus-management-frontend's `.cursor/`](https://github.com/Workiva/sus-management-frontend/tree/77dc6cd17f6880d1305b3aff104abfaebf1be537/.cursor) is a working example for a Workiva frontend.
2. **Add <N> Cloud Agent secrets** (Cursor Dashboard > Cloud Agents > Secrets): `<NAME>`, <what it is, and where the repo reads it>.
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

<The CI checks that passed on this SHA and what they exercise, then the checks that only a manual pass can cover: for UI checks, the scenario list from pr-browser-qa's plan.>
</details>
````

Leave out item 1 of "What this repo needs" when the environment is fine and only secrets are missing, and item 2 when no secrets are needed. For a fork PR, the whole comment is the first two lines plus one sentence: fork PRs run code from outside the repo, so they need local QA (`pr-browser-qa` locally). Keep the proposed environment to the steps this repo actually needs.

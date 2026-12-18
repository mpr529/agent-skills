# Mary pre-check

Automated pre-check for pull requests and pushes to `master` in
[Workiva/agent-skills](https://github.com/Workiva/agent-skills). This is an
automated pre-check, not a security review. It does not satisfy, waive, or
replace a human security review, and it is not authorization to merge.

Tickets: [PTAI-1846](https://jira.atl.workiva.net/browse/PTAI-1846),
[PTAI-1847](https://jira.atl.workiva.net/browse/PTAI-1847). The verdict
contract is `mary-gate/v1` from infosec-agent-poc pull request 41.

Pull requests show two jobs from this workflow: `Mary gate triage` and `Mary Infosec Review`. `Mary Infosec Review` is the native GitHub Actions job check that `merge-gate` evaluates. It passes only when Mary returns OK and the highest severity is `none`, `info`, or `low`. It fails on any Moderate, High, or Critical finding, on a header verdict of NOT OK, and on any Mary error, timeout, or cap exhaustion. The check concludes `skipped` (with the triage summary `Deferred: changes Mary's own gate, needs code-owner review`) only when every changed path is a gate file (and `Mary gate triage` succeeds), none of those paths is an honored `CODEOWNERS` file, each path is last-matched to `@Workiva/ai-enablement` in the base `.github/CODEOWNERS` on that raw slash-separated path, and every pattern in that file is one this check can evaluate. A rename counts `previous_filename` as well as the new path. Mary is not called for that pull request. If any changed path is not a gate file, or any changed path is an honored `CODEOWNERS` file, the pull request is not deferred: the tripwire runs and Mary is called on the whole diff, so a mixed pull request cannot skip Mary. A pull request that changes an honored `CODEOWNERS` file still calls Mary, including when every other path is also a gate file. A gate-only pull request with a path that is not owned that way, or whose base `CODEOWNERS` contains a pattern this check cannot evaluate, fails with `invalid_path` and is not skipped. If `Mary gate triage` fails or is cancelled, `Mary Infosec Review` still runs (`if: always() && ...`) and fails closed.

Because `Mary Infosec Review` is a native GitHub Actions job check (not posted via `POST /check-runs`), GitHub Actions binds its `check_suite.id` to this workflow run's `check_suite_id` and sets `details_url` to this run's job URL (`https://github.com/Workiva/agent-skills/actions/runs/<run id>/job/<job id>`). A same-named check belongs to this workflow when its `check_suite.id` equals the `check_suite_id` of a run of `.github/workflows/mary-pre-check.yml` for this head whose event is `pull_request_target` on any head branch, or `push` when that run's branch is `master` ([source](https://docs.github.com/en/rest/actions/workflow-runs#list-workflow-runs-for-a-workflow)). This run and an earlier `pull_request_target` run, or an earlier `push` run on `master`, are both trusted. A check whose suite belongs to any other workflow, app, or event, including `pull_request` or a `push` on another branch, is a spoof, and `report.mjs` exits 1. `details_url` is not used for spoof detection. An incomplete run list or a check with no suite id fails closed. `Mary Infosec Review` is not itself a required status check. `merge-gate` is. `merge-gate` accepts `success` and `skipped` for `Mary Infosec Review`. `merge-gate` accepts a same-named check from `.github/workflows/mary-pre-check.yml` on `pull_request_target` for any head branch, and accepts a `push` check only when that run's branch is `master`. It ignores every other same-named check. `REQUIRED_CHECKS` is set in PTAI-1939's format. The release job does not trust check runs. It reads this workflow's own `push` run and that run's `verdict.json`.

## Workflows and jobs

`.github/workflows/mary-pre-check.yml` (workflow `Mary Infosec Review`) runs on `pull_request_target` and pushes to `master`. It has two jobs: `Mary gate triage` (`triage`) and `Mary Infosec Review` (`review`), so GitHub Actions natively binds the `Mary Infosec Review` check run to this workflow's own check suite and job URL and concludes `skipped` only on an explicit gate-file deferral. The untrusted install and the step that holds the Cursor key live in `.github/workflows/mary-pre-check-worker.yml`, which only runs on `workflow_dispatch`. GitHub does not attach dispatched runs to a pull request, so its jobs appear only in the Actions tab. Neither workflow has `checks: write`.

| Workflow | Job | Runner | What it does |
| --- | --- | --- | --- |
| `mary-pre-check.yml` | `Mary gate triage` | `small-al2023` | Runs the fork check and `collect.mjs` from the trusted checkout at `github.sha`, publishing triage outputs. Writes `Deferred: changes Mary's own gate, needs code-owner review` to the job summary on a gate-file deferral. Permissions: `contents: read`, `pull-requests: read`, `actions: read`. No secrets. |
| `mary-pre-check.yml` | `Mary Infosec Review` | `small-al2023` | `needs: triage`, skipped only when `triage` succeeded with `reason=gate_files` and `call_mary=false`; runs (`always()`) and fails closed if `triage` fails or is cancelled. When Mary should be called, `dispatch-worker.mjs` first re-reads the live pull request (or `master`'s head on a push), then dispatches the worker at `master`, waits for it, checks that the run is the trusted worker (path, `workflow_dispatch`, branch `master`, actor `github-actions[bot]`), and downloads its verdict. `report.mjs` writes the job summary and exits 0 only on a green determination, and 1 otherwise. On `push` it re-uploads the verdict for the release guard. Permissions: `contents: read`, `pull-requests: read`, `checks: read`, `actions: write`. No secrets. |
| `mary-pre-check-worker.yml` | `verify` | `small-al2023` | Runs only when the actor is `github-actions[bot]` and the ref is `master`. Checks that the dispatching run is an in-progress run of `mary-pre-check.yml` for the same head SHA, then re-runs every collect check from the API, without the debounce, and refuses inputs that do not match. No secrets. |
| `mary-pre-check-worker.yml` | `install` | `small-al2023` | Downloads packages from Artifactory, checks each tarball's sha512 against the lockfile, then `pnpm fetch` and an offline `--ignore-scripts` install. Uploads the verified tarballs and the installed tree. No Cursor key. |
| `mary-pre-check-worker.yml` | `ask` | `ubuntu-24.04` | Re-checks the tarballs against the lockfile from this job's checkout, extracts the tree under the runner temp directory, binds it with the trusted script, then calls Mary. Uses a repo-wide concurrency group (`mary-ask`, `cancel-in-progress: false`, `queue: max`) so up to 100 `ask` jobs can wait in line and run one at a time across the repository; if queue wait plus execution exceeds the dispatcher's 80-minute limit (`WORKER_TIMEOUT_MS` in `lib/config.mjs`; the review job's own timeout is 95 minutes), the dispatcher cancels the worker and fails closed. No pnpm. The Cursor key is on the Ask step only. |

The review job, `verify`, and `install` use Workiva's self-hosted
`small-al2023` runner. `install` needs Vault through `gha-setup-credentials` so
it can pull from Artifactory. `ask` is the only job that holds the Cursor key,
so it runs on a GitHub-hosted `ubuntu-24.04` runner: that runner is single-use
for the job, which keeps the key off the self-hosted fleet. This is the
permitted exception to Workiva's self-hosted default. Move `ask` only if BTR
confirms Workiva runners are single-use per job.

The review job holds its runner while the worker runs, typically 5 to 60
minutes. It cancels the worker if the review job is cancelled, and cancels it
and goes red if the worker has not finished after 80 minutes.

Anyone with write access can dispatch the worker by hand, and so can a
workflow on a branch. A hand dispatch fails the actor guard. A dispatch from
another workflow still has to name an in-progress review run for the same head
SHA and pass every collect check again, and the daily caps still apply.

Every checkout uses `actions/checkout` at `ref: ${{ github.sha }}` (the trusted commit that supplied the workflow), with `persist-credentials: false` and a non-cone sparse checkout of `/.github/mary-pre-check` and `/.github/CODEOWNERS`. The leading slash keeps `CODEOWNERS` to that one file. On `pull_request_target`, `github.sha` is the base branch, `master`, so a pull request's copy of the gate-file list, the workflow, or `CODEOWNERS` is not what runs. Neither workflow checks out a pull request head, a merge ref, or `refs/pull/*`. Dispatch inputs reach scripts only through `env:`.

Top-level permissions are empty in both workflows.

## Modes

`MARY_REVIEW_MODE` is `enforce`. The posted `Mary Infosec Review` check is `success`, `failure`, or `neutral`. Neutral is only the gate-file deferral: `Deferred: changes Mary's own gate, needs code-owner review`. Any other review mode is a failure with `unknown_mode`. The runner job can be green while `Mary Infosec Review` is neutral. Merge uses the check of that name, not the runner job.

`MARY_PRE_CHECK_MODE` stays `shadow`. Only the tag release guard in `ci.yml`
reads it (see Release). It also has to be `shadow` or `enforce` for `collect`
to run.

The job summary starts with the title (`Green: no findings`,
`Green: max severity <severity>`, `Red: Draft: not reviewed`, or
`Red (<reason>)`). It then states whether Mary made a determination, the max
severity, the reason code with the fixed description from
`lib/reason-text.mjs`, and a link to the worker run as Mary's report, followed
by any findings. When the check shows a verdict that carries an allow-listed
session id, the summary adds two lines immediately after Mary's report, before
any findings: `Mary session: <id>` and
`Mary session lookup: agent-sdk session get <id> --prod --slug mary_infosec --team 11975558 --view events`.
A hosted `ses_` session has no `cursor.com/agents` URL, so the session id and
that command are the reference. A missing or rejected id adds no session line.
A High or Critical result on a push to `master` writes an
`::error::` annotation with fixed text plus the SHA, and the summary says the
release would be blocked.

## Fail closed

| Condition | Result |
| --- | --- |
| Fork pull request | Fail. Checked before anything else. The worker never runs for a fork. |
| Dependabot pull request | Fail. Needs a human. No Dependabot copy of the key. |
| Draft, or converted to draft | No call. Red `Draft: not reviewed`. Runs again on `ready_for_review`. |
| Bad SHA, non-numeric PR, repo other than `Workiva/agent-skills`, base other than `master` | Fail. |
| Push with a missing or zero `before`, `forced: true`, or a `before` that is not an ancestor | Fail. |
| Pull request where every changed path is a gate file, and none is an honored `CODEOWNERS` file (`.github/workflows/**`, `.github/mary-pre-check/**`, root or `.github/**` `package.json`/`pnpm-workspace.yaml`, or `.npmrc`/lockfiles/`.pnpmfile.cjs`/`pubspec.yaml`/`pubspec.lock` at any depth, counting a rename's `previous_filename`) | Neutral only when every path is a clean slash-separated path and is last-matched to `@Workiva/ai-enablement` in the base `.github/CODEOWNERS` on that same raw path. Mary is not called, including when the diff contains injection text or the daily cap is exhausted. The summary is `Deferred: changes Mary's own gate, needs code-owner review`. A backslash is not a directory separator, and a path that does not normalize is not a gate file. A gate-only pull request with a path that is not owned that way, or whose base `CODEOWNERS` contains a pattern this check cannot evaluate, fails with `invalid_path` and is not neutral. The running workflow and `isGateFile` come from the base checkout, so a pull request cannot exempt itself by editing the gate-file list or this workflow. |
| Pull request changes a gate file and also changes a path that is not a gate file | Not deferred. The tripwire, the cap, and the rest of collect run, then Mary is called with `ready_gate_files`. Injection, a timeout, or cap exhaustion fails closed. A mixed pull request cannot skip Mary. |
| Pull request changes an honored `CODEOWNERS` path (`CODEOWNERS`, `.github/CODEOWNERS`, `docs/CODEOWNERS`), including a rename's `previous_filename` | Calls Mary with `ready_gate_files`, including when every other path is also a gate file and when the pull request also changes paths that are not gate files. `collect` deterministically flags any removed or narrowed owner lines (`CODEOWNERS ownership reduced: <pattern>`) in the check summary. |
| Push to `master` changes those files | Flagged on the summary and in `verdict.json`, and Mary is still called. A release commit that bumps `package.json` gets its own verdict. Nothing is inherited from a parent commit. |
| Tripwire (injection marker, HTML comment, reviewer-directed text, planted `mary-gate` JSON or `Gate review:` line, including zero-width and homoglyph variants) in the diff, title, body, commit messages, or file names | Fail. Benign look-alikes are listed in the tests. |
| GitHub API error, incomplete diff, file or size cap, unreadable Mary-call count | Fail. |
| More than the daily cap | Fail. Caps live only in `lib/config.mjs`: 6 Mary calls per pull request per UTC day and 60 Mary calls per UTC day. A call is a worker run whose `ask` job was not skipped. The worker's run name carries the PR number (`Mary worker pr=<n> head=<sha> entry=<run id>`), and a called run with any other name makes the count unreadable. |
| Worker not started, not the trusted worker, timed out, or its `verify` failed | Fail. When `verify` refuses a dispatch, it logs its reason and writes it as an `::error title=Mary verify::<reason>` annotation; the review job reads that annotation back and shows it as `Verify reason:` in the summary, but only if the text is an allow-listed collect reason. |
| Head moved during the ~180s debounce | Fail as superseded. |
| Before dispatching, the pull request is no longer open, its head or base moved, or it became a draft; or, on a push, the commit is no longer `master`'s head | Fail as `superseded` (or `draft`) without dispatching a worker. This covers a re-run of only the review job, which reuses `triage`'s outputs from the first attempt. |
| Missing or unknown mode, missing gate script, install error, CLI other than 0.7.7, credential material in the tarball archive, missing key, CLI failure, delivery `skipped` or `failed`, HTTP 402 or 429, timeout, no final message, unrecognised CLI JSON | Fail. |
| `mary-gate/v1` caller MUST FAIL rules, including a nonce that is not this run's | Fail. |
| Pull request closed or merged, head moved, or base changed before the verdict is accepted | Fail. |
| Secret-shaped string in the validated JSON | Withhold the JSON and fail. |
| Another `Mary Infosec Review` check on the head commit whose `check_suite.id` is not the `check_suite_id` of a `.github/workflows/mary-pre-check.yml` run on `pull_request_target`, or on `push` when that run's branch is `master` | Fail. `details_url` is ignored. An earlier `pull_request_target` run of this workflow is trusted on any head branch. An earlier `push` run is trusted only when that run's branch is `master`. A suite from any other workflow, app, or event, including `pull_request` or a `push` on another branch, is a spoof. An incomplete run list or a check with no suite id fails closed. |
| Cancelled run, or a skipped `install`/`ask` when a call was expected | Fail. |

The `mary-gate/v1` verdict passes at `none`, `info`, `low`, and `moderate` when
every contract rule holds, and fails at `high` and `critical`. The release
guard uses that verdict outcome. The review check is stricter: it is green only
at `none`, `info`, and `low`, and a valid `moderate` verdict is red with
`severity_moderate`.

## Escaping

Mary's `title`, `status_reason`, and any other text from the reply move only
through files or `env:`. They are never interpolated with `${{ }}` inside
`run:`. Workflow commands are neutralized by replacing `::` with a colon, a
zero-width space, and a colon. Echoed blocks are wrapped in
`::stop-commands::` with a random token. HTML and Markdown control characters
are escaped before the job summary, annotations, or the check output.
Newlines are stripped. `status_reason` is capped at 200 characters, titles at
120, and the check summary at 4 KB.

## Tarballs and the installed tree

`install` downloads every platform-matching tarball from Artifactory and
checks its sha512 against `pnpm-lock.yaml`, then runs `pnpm fetch` and an offline
`pnpm install --ignore-scripts`. It unsets Artifactory credentials before
packing, strips pnpm metadata, `.bin` shims, and dependency symlinks, packs
`node_modules` with hard links expanded, and runs the credential scan in
separate `Scan tarball archive` and `Scan installed tree` steps. The scanner
reads the job's live credential values in memory only from step `env:` (failing
closed if the set is empty, any value is under 8 characters, or either
`ARTIFACTORY_PRO_PASS` or a `NPM_CONFIG_USERCONFIG` `_auth`/`_authToken` value
is missing), matches raw, base64 (including `user:token`), URL-encoded, and
JSON-escaped forms, line-anchored and URL-prefixed npm auth assignments, JFrog
`AKCp`/`cmVmdGtu` tokens, `.npmrc` entries, and `$HOME` on every file, and
scopes JWTs, loose `_auth=`/`_authToken=`/`_password=` forms, and the bare-word
`ARTIFACTORY` rule to paths outside `node_modules/` plus `.npmrc`, `.yarnrc*`,
`.pnpmrc`, and `*.env` files at any depth. A match exits 1 and prints
`tar_credentials rule=<id> entry=<name>` (without printing the matched bytes or
surrounding content).
Both archives contain only `node_modules/` entries. `ask` has no pnpm. It
extracts each archive into an empty directory under the runner temp
directory, never into the trusted checkout. The extractor rejects a path
outside `node_modules/`, a `..` or absolute symlink target, a write through
a symlink, and an overwrite. The trusted `bind-tree.mjs` then compares every
package file, including its executable bit, with the verified tarball and
creates the lockfile's dependency links. The CLI is `node` on the package
`bin` entry from `MARY_PACKAGE_ROOT`. A `.bin` shim is rejected.

## Nonce

Each `ask` run draws 32 bytes from `crypto.randomBytes` (64 hex characters).
The nonce stays in memory and a mode `0600` file. It is not written to
stdout, step outputs, or an artifact before the verdict is read. The message
is passed with the CLI's `--messages-file` (a JSON array of one string) so
the nonce is not placed on the process argument list. A second session with
the same nonce is refused. No cross-run ledger is kept: the nonce is 256
bits and is compared only with the value this run sent, so a value from an
earlier run cannot match. Ask Mary writes the session id to its own mode
`0600` file only when the id is `ses_` followed by 1 to 128 letters, digits,
underscores, or hyphens and the id holds no fragment of the API key. It still
passes the in-memory id to `session get` when that file is skipped. Ask Mary
prints neither the session id nor the nonce. The Validate step prints the
session id after the nonce check passes, and only when the reply was not
withheld. For `timeout`, `delivery_failed`, and `no_final_message`, that step
also prints the delivery id, and the session id and the same lookup command
when a session was allocated. Those lines are not part of the Ask Mary step log.

## CLI

`@grok/agent-sdk` 0.7.7. `ask` resolves the `bin` entry from
`node_modules/@grok/agent-sdk/package.json` and runs `node` on that file. It
does not invoke the package through a shim path.

`session create` help (offline): `--slug`, `--team`, `--message`, `--wait`,
`--timeout-ms`, `--json`. `--wait` only waits until the delivery names a
session (exit 3 and `{"error":{"code":"pending"}}` on timeout). `ask` waits up
to 15 minutes (`DELIVERY_TIMEOUT_MS` in `lib/config.mjs`), because Mary's
deployment has taken several minutes to allocate a session. A skipped or
failed delivery still ends the wait at once. Waiting for a session, the
15-minute turn limit (`TURN_TIMEOUT_MS`), and setup fit inside the `ask` job's
45-minute `timeout-minutes`, which in turn fits inside the dispatcher's
80-minute limit. The command
module also accepts a hidden `--messages-file` whose value is a JSON array of
one string. Success JSON contains `deliveryId`, `workflowId`, `sessionMode`
(`event` or `continuation`), and `sessionId`. A delivery status of `skipped`
or `failed` is a non-zero exit whose message says the delivery was skipped or
failed. HTTP 429 is `code: rate_limited`. HTTP 402 is `code: failed` with
`(402)` in the message.

`session get --view events --json` is rejected by this CLI (exit 2, the two
flags are mutually exclusive). The events view already prints
`{ sessionId, events }` JSON, so `ask` uses
`session get <id> --prod --slug mary_infosec --team 11975558 --view events`.
The reply is `data.result` on the last `turn.completed` event. Any other
shape fails closed. There is no per-session cancel command. The deployment-wide
cancel would stop every active session, so the `always()` step records that
and does not call it.

When a CLI call fails, `ask-mary.mjs` prints a single sanitized `detail:` line
after the reason code on stdout: which call failed (`session create` vs
`session get poll`), the exit code, any `error.code`, the delivery id, the first
line of `error.message`, and the first non-empty stderr line. Under `--json` the
CLI writes its error to stdout, so `error.message` usually carries the cause.
The delivery id comes from `error.details.deliveryId` on a `pending` wait, or
from the `Delivery <id> was skipped|failed` message, so a failed delivery can
be looked up on the agent platform. The CLI does not report a workflow id on
failure. Token-like strings (long base64/hex runs, `Bearer` values, `key=value`
secrets, and any value matching `CURSOR_API_KEY`) are redacted from the message
and stderr, and the line is capped at 300 characters. The delivery id is printed
whole only when it is a plain id of at most 64 letters, digits, `_`, or `-` that
holds no fragment of the key; otherwise it is dropped. The detail line does
not include the session id. A safe delivery id is also written to a mode
`0600` file on create success and on create failure, for the Validate step to
read after Ask Mary has exited. `MARY_STATUS_FILE`,
reason codes, and the verdict contract are unchanged.

The call is `--slug mary_infosec --team 11975558 --wait --json`. The message
is exactly:

```text
Gate review:
nonce: <64 hex chars>
repo: Workiva/agent-skills
pr: <number or none>
base_sha: <lowercase 40-hex>
head_sha: <lowercase 40-hex>
```

## Release

`.github/workflows/ci.yml` has a tag-only job, `mary-release-guard` (shown as
`Release verdict guard`), that `package` depends on. It is skipped for pull requests and for pushes to
`master`. Its permissions are `actions: read` and `contents: read`, so it
does not inherit an `id-token: write` permission. `id-token: write` now sits
on `validate`, `package`, `plugin-versions`, and `tests`, which are the jobs
that need it. The guard lists runs of this workflow file for `event=push` and
the tagged SHA, keeps a completed run whose path, event, branch, and SHA
match, takes the newest, and reads that run's `verdict.json`. The review job
re-uploads the worker's verdict into its own `push` run for this. `outcome`
must be `pass` and `head_sha` must be the tagged commit. The run's own
conclusion is ignored, because the review job's red or green follows the
stricter review rule. A tagged commit that was never a push head has no run
and fails. While `MARY_PRE_CHECK_MODE` is `shadow`, every release-guard failure
is a warning and the job exits 0.

## Human Steps Before the Secret Exists

Fork safety under `pull_request_target` rests on this workflow's own guards, not on the organization fork-PR setting. Required code-owner review on `master` is the ruleset in the admin steps below, not a separate rule that covers only `.github/**`.

1. A repository admin creates the `mary-pre-check` environment with deployment branch `master` only and no required reviewers, and checks that a `pull_request` run cannot use it.
2. Dustin puts the dedicated service key into that environment as `MARY_PRE_CHECK_CURSOR_API_KEY`, from Vault at `github-actions/Workiva/agent-skills/<secret>`, by the route Dustin picks. The Vault sync documents repository and organization secrets only. This pull request does not create a repository secret. Until the key exists, every run that would call Mary reports a missing-key failure.

`MARY_PRE_CHECK_MODE` stays `shadow`. Rulesets and `REQUIRED_CHECKS` are repository settings, not files in this repository. An admin sets them once, after [PTAI-1939](https://jira.atl.workiva.net/browse/PTAI-1939)'s `merge-gate` exists. `Mary Infosec Review` is not itself a required status check. `merge-gate` is.

1. Set the repository variable `REQUIRED_CHECKS` in PTAI-1939's format to `{"checks": ["Mary Infosec Review"], "allow": ["skipped"]}` so `Mary Infosec Review` is required and the accepted conclusions are `success` and `skipped`. The example array allows `success` only. `merge-gate` accepts `success` and `skipped` for `Mary Infosec Review`. A missing check, or `failure`, `cancelled`, `timed_out`, `action_required`, blocks. `merge-gate` accepts a same-named check from `.github/workflows/mary-pre-check.yml` on `pull_request_target` for any head branch, and accepts a `push` check only when that run's branch is `master`. It ignores every other same-named check.
2. Add a ruleset on `master` that requires a pull request and requires review from Code Owners, dismisses stale pull request approvals when new commits are pushed, and requires approval of the most recent reviewable push, with an empty bypass list. That is required code-owner review on `master`. After that setting is on, every current `.github/CODEOWNERS` line is required, including skill owners. A file with no owner can still be self-merged.
3. Add a second ruleset on `master` that requires the `merge-gate` status check. The merge-gate ruleset's only bypass actor is the repository Admin role, bypass mode `pull_request` (For pull requests only), not `exempt`. `exempt` does not write GitHub's bypass audit entry. For pull requests only, GitHub says the actor must open a pull request, "creating a clear trail of their changes in the pull request and audit log" ([source](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository)). GitHub records each use on the pull request timeline and in the audit log. This bypass is for when Mary errors, times out, or the cap is exhausted. It does not skip code-owner review. No label, comment, file, or workflow input may skip Mary.

The repository cap is 60 Mary calls per UTC day, and the per-PR cap is 6 Mary calls per pull request per UTC day.

A ruleset that limits who can create release tags is still separate. `ci.yml` runs from the tagged commit, so someone who can push a tag could tag a commit whose `ci.yml` has no release guard. That gap predates this design. Turning the release guard from `shadow` to `enforce` is a later pull request.

`CODEOWNERS` gives `@Workiva/ai-enablement` the gate paths, including `.github/`, root and `docs/CODEOWNERS`, and lockfiles and npmrc files in any directory. A nested `package.json` outside the repo root and `.github/` is not a gate file and is not retargeted.

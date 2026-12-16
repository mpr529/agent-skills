# Mary pre-check

Automated pre-check for pull requests and pushes to `master` in
[Workiva/agent-skills](https://github.com/Workiva/agent-skills). This is an
automated pre-check, not a security review. It does not satisfy, waive, or
replace a human security review, and it is not authorization to merge.

Tickets: [PTAI-1846](https://jira.atl.workiva.net/browse/PTAI-1846),
[PTAI-1847](https://jira.atl.workiva.net/browse/PTAI-1847). The verdict
contract is `mary-gate/v1` from infosec-agent-poc pull request 41.

Pull requests show one check from this gate: the `Mary Infosec Review` job.
It is green only when Mary made a determination and the highest severity is
`none`, `info`, or `low`. Everything else is red: `moderate` or higher, a
draft, a gate-file change, a tripwire, a fork, a skipped or failed install or
ask, a missing or invalid verdict, a timeout, a withheld verdict, or any other
fail-closed condition. There is no neutral or skipped result.

The check is a job check, so a workflow on a branch can still run a job with
the same name. The review job flags any other `Mary Infosec Review` check on
the head commit that did not come from this workflow on `pull_request_target`
or `push`, and goes red. The check must not be made required until a
non-forgeable identity exists (a dedicated GitHub App, or an organization
ruleset that requires this workflow). `merge-gate` counts this name only for a
run of this workflow on `pull_request_target`, and the repository ruleset for
that gate has to require the workflow file rather than the job name. See
[CONTRIBUTING.md](../../CONTRIBUTING.md#merge-gate). The release job does not
trust check runs. It reads this workflow's own `push` run and that run's
`verdict.json`.

## Workflows and jobs

`.github/workflows/mary-pre-check.yml` (workflow `Mary Infosec Review`) runs on
`pull_request_target` and pushes to `master`. It has one job, so it is the only
check a pull request shows. The untrusted install and the step that holds the
Cursor key live in `.github/workflows/mary-pre-check-worker.yml`, which only
runs on `workflow_dispatch`. GitHub does not attach dispatched runs to a pull
request, so its jobs appear only in the Actions tab.

| Workflow | Job | Runner | What it does |
| --- | --- | --- | --- |
| `mary-pre-check.yml` | `Mary Infosec Review` | `small-al2023` | Runs `collect.mjs`. When Mary should be called, `dispatch-worker.mjs` dispatches the worker at `master`, waits for it, checks that the run is the trusted worker (path, `workflow_dispatch`, branch `master`, actor `github-actions[bot]`), and downloads its verdict. `report.mjs` writes the job summary and exits 0 (green) or 1 (red). On `push` it re-uploads the verdict for the release guard. Permissions: `contents: read`, `pull-requests: read`, `checks: read`, `actions: write`. No secrets. |
| `mary-pre-check-worker.yml` | `verify` | `small-al2023` | Runs only when the actor is `github-actions[bot]` and the ref is `master`. Checks that the dispatching run is an in-progress run of `mary-pre-check.yml` for the same head SHA, then re-runs every collect check from the API, without the debounce, and refuses inputs that do not match. No secrets. |
| `mary-pre-check-worker.yml` | `install` | `small-al2023` | Downloads packages from Artifactory, checks each tarball's sha512 against the lockfile, then `pnpm fetch` and an offline `--ignore-scripts` install. Uploads the verified tarballs and the installed tree. No Cursor key. |
| `mary-pre-check-worker.yml` | `ask` | `ubuntu-24.04` | Re-checks the tarballs against the lockfile from this job's checkout, extracts the tree under the runner temp directory, binds it with the trusted script, then calls Mary. Uses a repo-wide concurrency group (`mary-ask`, `cancel-in-progress: false`, `queue: max`) so up to 100 `ask` jobs can wait in line and run one at a time across the repository; if queue wait plus execution exceeds the review job's 80-minute dispatcher timeout, the dispatcher cancels the worker and fails closed. No pnpm. The Cursor key is on the Ask step only. |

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

Every checkout uses `actions/checkout` at `ref: ${{ github.sha }}` (the
trusted commit that supplied the workflow), with
`sparse-checkout: .github/mary-pre-check` and `persist-credentials: false`.
Neither workflow checks out a pull request head, a merge ref, or
`refs/pull/*`. Dispatch inputs reach scripts only through `env:`.

Top-level permissions are empty in both workflows.

## Modes

`MARY_REVIEW_MODE` is `enforce`. The review job is green or red and never
neutral. Any other value is red with `unknown_mode`.

`MARY_PRE_CHECK_MODE` stays `shadow`. Only the tag release guard in `ci.yml`
reads it (see Release). It also has to be `shadow` or `enforce` for `collect`
to run.

The job summary starts with the title (`Green: no findings`,
`Green: max severity <severity>`, `Red: Draft: not reviewed`, or
`Red (<reason>)`). It then states whether Mary made a determination, the max
severity, the reason code with the fixed description from
`lib/reason-text.mjs`, and a link to the worker run as Mary's report, followed
by any findings. A High or Critical result on a push to `master` writes an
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
| Pull request changes gate files (`.github/workflows/**`, `.github/merge-gate/**`, `.github/mary-pre-check/**`, root or `.github/**` `package.json`/`pnpm-workspace.yaml`, or `.npmrc`/lockfiles/`.pnpmfile.cjs`/`pubspec.yaml`/`pubspec.lock` at any depth) | Fail. Always red, including pull requests that change this gate. Needs AI-Enablement approval. The check is not required, so a reviewer can merge past it. |
| Pull request's only gate-file changes are honored `CODEOWNERS` paths (`CODEOWNERS`, `.github/CODEOWNERS`, `docs/CODEOWNERS`) | Calls Mary with `ready_gate_files`. `collect` deterministically flags any removed or narrowed owner lines (`CODEOWNERS ownership reduced: <pattern>`) in the check summary. |
| Push to `master` changes those files | Flagged on the summary and in `verdict.json`, and Mary is still called. A release commit that bumps `package.json` gets its own verdict. Nothing is inherited from a parent commit. |
| Tripwire (injection marker, HTML comment, reviewer-directed text, planted `mary-gate` JSON or `Gate review:` line, including zero-width and homoglyph variants) in the diff, title, body, commit messages, or file names | Fail. Benign look-alikes are listed in the tests. |
| GitHub API error, incomplete diff, file or size cap, unreadable Mary-call count | Fail. |
| More than the daily cap | Fail. Caps live only in `lib/config.mjs`: 6 per PR and 30 per repository per UTC day. A call is a worker run whose `ask` job was not skipped. The worker's run name carries the PR number (`Mary worker pr=<n> head=<sha> entry=<run id>`), and a called run with any other name makes the count unreadable. Dustin has not confirmed the numbers. |
| Worker not started, not the trusted worker, timed out, or its `verify` failed | Fail. |
| Head moved during the ~180s debounce | Fail as superseded. |
| Missing or unknown mode, missing gate script, install error, CLI other than 0.7.7, credential material in the tarball archive, missing key, CLI failure, delivery `skipped` or `failed`, HTTP 402 or 429, timeout, no final message, unrecognised CLI JSON | Fail. |
| `mary-gate/v1` caller MUST FAIL rules, including a nonce that is not this run's | Fail. |
| Pull request closed or merged, head moved, or base changed before the verdict is accepted | Fail. |
| Secret-shaped string in the validated JSON | Withhold the JSON and fail. |
| Another `Mary Infosec Review` check on the head commit that is not from this workflow on `pull_request_target` or `push` | Fail. Earlier runs and re-runs of this workflow are exempt. |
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
earlier run cannot match.

## CLI

`@grok/agent-sdk` 0.7.7. `ask` resolves the `bin` entry from
`node_modules/@grok/agent-sdk/package.json` and runs `node` on that file. It
does not invoke the package through a shim path.

`session create` help (offline): `--slug`, `--team`, `--message`, `--wait`,
`--timeout-ms`, `--json`. `--wait` only waits until the delivery names a
session (exit 3 and `{"error":{"code":"pending"}}` on timeout). The command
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
`session get poll`), the exit code, any `error.code`, and the first non-empty
stderr line. Token-like strings (long base64/hex runs, `Bearer` values,
`key=value` secrets, and any value matching `CURSOR_API_KEY`) are redacted and
the line is capped at 300 characters. `MARY_STATUS_FILE`, reason codes, and the
verdict contract are unchanged.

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

## Human steps before the secret exists

1. A repository admin adds a ruleset on `master` that requires code-owner
   review for `.github/**`. Fork safety under `pull_request_target` rests on
   this workflow's own guards, not on the organization fork-PR setting.
2. A repository admin creates the `mary-pre-check` environment with
   deployment branch `master` only and no required reviewers, and checks that
   a `pull_request` run cannot use it.
3. Dustin puts the dedicated service key into that environment as
   `MARY_PRE_CHECK_CURSOR_API_KEY`, from Vault at
   `github-actions/Workiva/agent-skills/<secret>`, by the route Dustin picks.
   The Vault sync documents repository and organization secrets only. This
   pull request does not create a repository secret. Until the key exists,
   every run that would call Mary reports a missing-key failure.

These are out of scope. They block making the check required and turning the
release guard to enforce:

- A check identity a pull request cannot forge (a dedicated GitHub App, or an
  organization ruleset that requires this workflow).
- A ruleset that limits who can create release tags. `ci.yml` runs from the
  tagged commit, so someone who can push a tag could tag a commit whose
  `ci.yml` has no release guard. That gap predates this design.
- Dustin's written OK to make the check required.

Enforcing the review check on pull requests (SFBET-362) needs Mary InfoSec's
review of the dispatch design and Dustin's written OK, recorded on the pull
request that introduces it. Later, after the shadow exit bar (at least 30 pull
requests or two weeks, at most one false alarm per 20 pull requests, no missed
Critical, recorded on PTAI-1846), Dustin's written OK, and a non-forgeable
check identity, an admin makes `Mary Infosec Review` required and a pull
request sets `MARY_PRE_CHECK_MODE` to `enforce` for the release guard.

`CODEOWNERS` already gives `@Workiva/ai-enablement` `.github/`. This directory
does not add another rule.

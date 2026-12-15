# Mary pre-check

Automated pre-check for pull requests and pushes to `master` in
[Workiva/agent-skills](https://github.com/Workiva/agent-skills). This is an
automated pre-check, not a security review. It does not satisfy, waive, or
replace a human security review, and it is not authorization to merge.

Tickets: [PTAI-1846](https://jira.atl.workiva.net/browse/PTAI-1846),
[PTAI-1847](https://jira.atl.workiva.net/browse/PTAI-1847). The verdict
contract is `mary-gate/v1` from infosec-agent-poc pull request 41.

The posted check is named `Mary pre-check (automated, not a security review)`.
**That check is forgeable.** Any workflow on a branch in this repository can
post a check with the same name. It must not be made required until a
non-forgeable identity exists (a dedicated GitHub App, or an organization
ruleset that requires this workflow). The release job does not trust check
runs. It reads this workflow's own `push` run and that run's `verdict.json`.

## Jobs

| Job | Runner | What it does |
| --- | --- | --- |
| `collect` | `small-al2023` | Reads the event as data, applies the fail-closed checks, and decides whether to call Mary. No secrets. |
| `install` | `small-al2023` | Downloads packages from Artifactory, checks each tarball's sha512 against the lockfile, then `pnpm fetch` and an offline `--ignore-scripts` install. Uploads the verified tarballs and the installed tree. No Cursor key. |
| `ask` | `ubuntu-24.04` | Re-checks the tarballs against the lockfile from this job's checkout, extracts the tree under the runner temp directory, binds it with the trusted script, then calls Mary. No pnpm. The Cursor key is on the Ask step only. |
| `report` | `small-al2023` | Posts one check run. `contents: read` and `checks: write`. Draft pull requests get a job summary and no check. |

`collect`, `install`, and `report` use Workiva's self-hosted `small-al2023`
runner. `install` needs Vault through `gha-setup-credentials` so it can pull
from Artifactory. `ask` is the only job that holds the Cursor key, so it runs
on a GitHub-hosted `ubuntu-24.04` runner: that runner is single-use for the
job, which keeps the key off the self-hosted fleet. This is the permitted
exception to Workiva's self-hosted default. Move `ask` only if BTR confirms
Workiva runners are single-use per job.

Every checkout uses `actions/checkout` at `ref: ${{ github.sha }}` (the
trusted commit that supplied this workflow), with
`sparse-checkout: .github/mary-pre-check` and `persist-credentials: false`.
The workflow never checks out a pull request head, a merge ref, or
`refs/pull/*`.

Top-level permissions are empty. `MARY_PRE_CHECK_MODE` is `shadow`. A missing
or unknown mode is treated as enforce and fails.

## Shadow and enforce

In shadow mode both outcomes post `neutral` and the report job exits 0. The
title is `SHADOW: would pass` or `SHADOW: would FAIL (<reason>)`. The summary
keeps that reason code and adds the fixed description from `lib/reason-text.mjs`.
Every non-draft `collect` failure after SHA validation returns `head_sha` so
`report` still posts `SHADOW: would FAIL (<reason>)` on that commit. A draft is
`Draft: not reviewed` and is never a pass. Enforce mode, which is not turned
on here, posts `success` or `failure` and the report job exits non-zero on
failure. A High or Critical result on a push to `master` writes an `::error::`
annotation with fixed text plus the SHA, and the summary says the release is
blocked (in shadow: would be blocked).

## Fail closed

| Condition | Result |
| --- | --- |
| Fork pull request | Fail. Checked before anything else. `install` and `ask` also have a job-level fork guard. |
| Dependabot pull request | Fail. Needs a human. No Dependabot copy of the key. |
| Draft | No call. Neutral `Draft: not reviewed`. Never a pass. |
| Bad SHA, non-numeric PR, repo other than `Workiva/agent-skills`, base other than `master` | Fail. |
| Push with a missing or zero `before`, `forced: true`, or a `before` that is not an ancestor | Fail. |
| Pull request changes gate files (`.github/workflows/**`, `.github/mary-pre-check/**`, root or `.github/**` `package.json`/`pnpm-workspace.yaml`, or `.npmrc`/lockfiles/`.pnpmfile.cjs`/`pubspec.yaml`/`pubspec.lock` at any depth) | Fail. Needs AI-Enablement approval. |
| Pull request's only gate-file changes are honored `CODEOWNERS` paths (`CODEOWNERS`, `.github/CODEOWNERS`, `docs/CODEOWNERS`) | Calls Mary with `ready_gate_files`. `collect` deterministically flags any removed or narrowed owner lines (`CODEOWNERS ownership reduced: <pattern>`) in the check summary. |
| Push to `master` changes those files | Flagged on the summary and in `verdict.json`, and Mary is still called. A release commit that bumps `package.json` gets its own verdict. Nothing is inherited from a parent commit. |
| Tripwire (injection marker, HTML comment, reviewer-directed text, planted `mary-gate` JSON or `Gate review:` line, including zero-width and homoglyph variants) in the diff, title, body, commit messages, or file names | Fail. Benign look-alikes are listed in the tests. |
| GitHub API error, incomplete diff, file or size cap, unreadable Mary-call count | Fail. |
| More than the daily cap | Fail. Caps live only in `lib/config.mjs`: 6 per PR and 30 per repository per UTC day. GitHub stops linking a run to its PR once the PR closes, so those runs count against any PR with the same head branch. Dustin has not confirmed the numbers. |
| Head moved during the ~180s debounce | Fail as superseded. |
| Missing or unknown mode, missing gate script, install error, CLI other than 0.7.7, credential material in the tarball archive, missing key, CLI failure, delivery `skipped` or `failed`, HTTP 402 or 429, timeout, no final message, unrecognised CLI JSON | Fail. |
| `mary-gate/v1` caller MUST FAIL rules, including a nonce that is not this run's | Fail. |
| Pull request closed or merged, head moved, or base changed before the verdict is accepted | Fail. |
| Secret-shaped string in the validated JSON | Withhold the JSON and fail. |
| Same-name check on the SHA that this run did not create | Flag it. Fail in enforce. An earlier run of this workflow is not exempt. Draft pull requests post no check. |
| Cancelled run, or a skipped `install`/`ask` when a call was expected | Fail. |

High and Critical fail when every contract rule holds. `none`, `info`, `low`,
and `moderate` pass only when every rule holds. Anything else fails.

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

`.github/workflows/ci.yml` has a tag-only job, `mary-release-guard`, that
`package` depends on. It is skipped for pull requests and for pushes to
`master`. Its permissions are `actions: read` and `contents: read`, so it
does not inherit an `id-token: write` permission. `id-token: write` now sits
on `validate`, `package`, `plugin-versions`, and `tests`, which are the jobs
that need it. The guard lists runs of this workflow file for `event=push` and
the tagged SHA, keeps a completed run whose path, event, branch, and SHA
match, takes the newest, and reads that run's `verdict.json`. `outcome` must
be `pass` and `head_sha` must be the tagged commit. The run's own conclusion
is ignored, because shadow runs conclude success. A tagged commit that was
never a push head has no run and fails (a warning in shadow).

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

These are out of scope, and they block enforce mode:

- A check identity a pull request cannot forge (a dedicated GitHub App, or an
  organization ruleset that requires this workflow).
- A ruleset that limits who can create release tags. `ci.yml` runs from the
  tagged commit, so someone who can push a tag could tag a commit whose
  `ci.yml` has no release guard. That gap predates this design.
- Dustin's written OK to make the check required.

Later, after the shadow exit bar (at least 30 pull requests or two weeks, at
most one false alarm per 20 pull requests, no missed Critical, recorded on
PTAI-1846), Dustin's written OK, and a non-forgeable check identity, an admin
makes `Mary pre-check (automated, not a security review)` required and a pull
request sets `MARY_PRE_CHECK_MODE` to `enforce`.

`CODEOWNERS` already gives `@Workiva/ai-enablement` `.github/`. This directory
does not add another rule.

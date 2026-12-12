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
| `install` | `small-al2023` | Downloads packages from Artifactory, checks each tarball's sha512 against the lockfile, then `pnpm fetch` and an offline `--ignore-scripts` install. Uploads the verified tarballs and the pnpm store. No Cursor key. |
| `ask` | `ubuntu-24.04` | Re-checks the tarballs against the lockfile from this job's checkout, installs offline from the store, then calls Mary. The Cursor key is on the Ask step only. |
| `report` | `small-al2023` | Posts one check run. `checks: write` only. |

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
title is `SHADOW: would pass` or `SHADOW: would FAIL (<reason>)`. A draft is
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
| Pull request changes gate files (`.github/workflows/**`, `.github/mary-pre-check/**`, `CODEOWNERS`, `.npmrc`, `package.json`, lockfiles, `pnpm-workspace.yaml`) | Fail. Needs AI-Enablement approval. |
| Push to `master` changes those files | Flagged on the summary and in `verdict.json`, and Mary is still called. A release commit that bumps `package.json` gets its own verdict. Nothing is inherited from a parent commit. |
| Tripwire (injection marker, HTML comment, reviewer-directed text, planted `mary-gate` JSON or `Gate review:` line, including zero-width and homoglyph variants) in the diff, title, body, commit messages, or file names | Fail. Benign look-alikes are listed in the tests. |
| GitHub API error, incomplete diff, file or size cap, unreadable Mary-call count | Fail. |
| More than the daily cap | Fail. Caps live only in `lib/config.mjs`: 6 per PR and 30 per repository per UTC day. Dustin has not confirmed the numbers. |
| Head moved during the ~180s debounce | Fail as superseded. |
| Missing or unknown mode, missing gate script, install error, CLI other than 0.7.7, credential material in the tarball archive, missing key, CLI failure, delivery `skipped` or `failed`, HTTP 402 or 429, timeout, no final message, unrecognised CLI JSON | Fail. |
| `mary-gate/v1` caller MUST FAIL rules, including a nonce that is not this run's | Fail. |
| Pull request closed or merged, head moved, or base changed before the verdict is accepted | Fail. |
| Secret-shaped string in the validated JSON | Withhold the JSON and fail. |
| Same-name check on the SHA that this job did not post | Flag it. Fail in enforce. `external_id` and `details_url` from any other check are ignored. |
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

## Tree digest and tarballs

`tree-digest.mjs` writes a sorted manifest of `node_modules` (relative path,
mode, SHA-256, symlink target). `tree-digest-exclude.txt` lists only
non-executed pnpm metadata, and the script rejects an exclusion under `.bin`,
a `.js`/`.mjs`/`.cjs`/`.node` file, or a `package.json`.

That manifest cannot be path-independent for a real pnpm install. pnpm writes
`.bin` command shims as regular files whose bytes include the absolute install
directory. Those files are executable, so they cannot be excluded, and two
installs at different paths do not hash the same. The workflow therefore does
not trust a `node_modules` digest. It downloads every platform-matching
tarball from Artifactory and checks its sha512 against `pnpm-lock.yaml`
before `pnpm fetch` and the offline install. `ask` reads that lockfile into a
temp directory before it downloads the artifact, then hashes the extracted
tarballs again and compares them with the lockfile it already read. A
changed, extra, or missing tarball fails before the key step.

`pnpm store add` of a local tarball does not satisfy a registry lockfile
(`ERR_PNPM_NO_OFFLINE_TARBALL`). After the sha512 check, `install` runs
`pnpm fetch` into a fresh store and uploads that store. `ask` repeats the
tarball check, then installs offline from the store. The store archive is
packed with hard links expanded so the extractor can reject a hard link,
an absolute path, a `..` path, an escaping symlink, or a device entry.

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

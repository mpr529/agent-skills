# Contributing

This repository is for **recommended, vetted, and maintained** agent skills that are safe to use broadly at Workiva. It is not a place to experiment.

## What Belongs Here

Contribute a skill only if it:

- Solves a real problem in production workflows
- Has already been used successfully outside this repo
- Provides value beyond one team or a niche use case
- Works across supported tools when practical, or clearly justifies tool-specific behavior
- Has a clear owner who will maintain it
- Follows the [Agent Skills Specification](https://agentskills.io/specification)

Do not open a PR for skills that are experimental, unproven, team-specific, duplicative, or effectively unowned.

## How to Add or Change a Skill

1. Develop and validate the skill outside this repository. See [Using general-skill-creator to validate a skill before contributing](docs/using-skill-creator.md) for a concrete workflow.
2. Confirm the skill has repeatable value in real workflows and check whether an existing skill already covers the same use case.
3. Place the skill in its appropriate domain folder under `skills/` (currently `skills/devex/` — `agent-readiness`, `documentation`, `local-development` — and `skills/engineering/` — `architecture`, `cloud-agents`, `frontend`, `operations`, `sre`, `standards`) and identify a primary owner (and ideally a backup owner) in skill frontmatter.
4. Test the skill with multiple models and supported agent environments when possible. See Anthropic's guidance on [agent skill best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices).
5. Add or update evals for the skill (see [Evals Are Required for Skill Changes](#evals-are-required-for-skill-changes)).
6. Bump the plugin version if required (see [Plugin Versions](#plugin-versions)).
7. Open a pull request explaining:
   - What the skill does and what problem it solves
   - Who it is for
   - An example of how to use it
   - Where it applies and where it does not
   - Who owns it
   - Eval results for the change
8. Verify CI checks are green, then merge your PR. A path with a `CODEOWNERS` entry needs that owner's review once required code-owner review on `master` is enabled. A file with no owner can still be self-merged. See [Sensitive Paths](#sensitive-paths) and [Mary Infosec Review](#mary-infosec-review).

The standard is simple: if we would not confidently recommend the skill to most engineers, it does not belong here.

## Evals Are Required for Skill Changes

Every change to a skill (a new skill, or a change to `SKILL.md`, `references/`, `scripts/`, `agents/`, `assets/`, `templates/`, top-level skill scripts, or `evals/`) must include evals. Docs-only and CI-only changes are exempt.

For a new or changed skill, commit `evals/evals.json` (plus any required fixtures under `evals/files/`) following the repository convention:

- **Always present:** top-level `skill_name` and `evals[]`, with each entry containing `id` and `prompt` (and `expected_output` in nearly all existing suites).
- **Optional:** `files` (input fixture paths when needed), `setup`, `assertions`, and `expected_output`.

Include the eval results in your pull request description. See [Using general-skill-creator to validate a skill before contributing](docs/using-skill-creator.md) for the evaluation workflow, and [`skills/devex/agent-readiness/agentic-repo-optimizer/evals/evals.json`](skills/devex/agent-readiness/agentic-repo-optimizer/evals/evals.json) for a concrete example.

Some existing skills in this repository do not have evals yet. Any change to one of those skills should add them.

CI does not run or verify evals today. Contributors are responsible for running their evals and showing the results in the PR.

## Plugin Versions

If the plugin your skill belongs to declares a `version:` in [`marketplace.yaml`](marketplace.yaml), bump it in the same PR as any change to that plugin's skills or agents (not `evals/`). CI fails when the files change and the version does not, or when the version goes down. Check locally with `make check-plugin-versions`. See [Plugin versions](README.md#plugin-versions).

## CI Checks to Have Green Before Merging

As of Dec 12, 2026, branch protection on `master` has **no required status checks** and **no required reviews** (inferred from current PR behavior; not confirmed by a repository admin). GitHub will not block a merge if repository checks are failing, so ensuring CI is clean before merging is a contributor responsibility. This stays true until a repository admin finishes the steps under [Merge Gate](#merge-gate). This section will change if an admin adds rulesets (for example, required code-owner review on sensitive paths or making `scan` a required check).

The only check enforced at the organization level today is `semgrep` (an org required workflow; inferred, not confirmed by a repository admin), which must pass. That organization rule stays in place. Once a repository admin enables the merge gate, the status check named `merge-gate` is the only repository-level required check.

In addition to `semgrep` and `merge-gate`, make sure each of the following checks is green before merging:

- `Validate Agent Skills / Validate Skills` — validates all `SKILL.md` files against the Agent Skills Specification
- `tests` — runs the repository test suites
- `Check plugin versions` — verifies that any plugin in `marketplace.yaml` with a `version:` has been bumped when its skills or agents change (`make check-plugin-versions`)
- `scan` — runs the skill security scan only when its path filter matches (`skills/**`, `.github/scripts/skill-scanner/**`, or `.github/workflows/skill-scan.yml`). When it does not run, the check is absent rather than green. See [Security Gates](#security-gates).
- `Package Agent Skills / Package and Publish NPM` — verifies the `@workiva/agent-skills` npm tarball contents
- `Merge gate tests` — runs the `merge-gate` unit tests on the pull request. It is not part of the initial `REQUIRED_CHECKS` value.

**Note on `Semgrep OSS`:** `Semgrep OSS` reports **neutral** (`1 configuration not found`) on every PR because the weekly Semgrep cron's configuration exists only on `master`, so GitHub can't work out which alerts this PR introduces. Neutral is not a pass. Open **View all branch alerts** from the check and review alerts on the files you changed.

### Merge Gate

The copy that judges a pull request is the one on `master`. The workflow's only trigger is `pull_request_target`. For that event, `GITHUB_SHA` is the "Last commit on default branch", and "This event runs in the context of the default branch of the base repository, rather than in the context of the merge commit, as the `pull_request` event does." ([source](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request_target)). The job checks out `github.sha` and runs `.github/merge-gate/evaluate.mjs` from that commit. A pull request that edits `.github/workflows/merge-gate.yml` or the script does not change its own gate result. The job uses the default `GITHUB_TOKEN` with read access only: `contents: read`, `checks: read`, `statuses: read`, `pull-requests: read`, and `actions: read`. There is no write scope. `actions: read` lists workflow runs for the head SHA so the gate can tell which workflow produced a check.

The required check is the job name `merge-gate`. "Required status checks do not take workflow, matrix, or event trigger types into account." ([source](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/troubleshooting-rules#troubleshooting-required-status-checks)). "Using the same job name in multiple workflows can cause ambiguous status check results and block pull requests from being merged." ([source](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)). A same-repository pull request can add another job named `merge-gate` that exits 0. GitHub may show that check as the required result while this job is still polling, and a later failure does not unmerge. Requiring the status check does not pin `.github/workflows/merge-gate.yml`. Keep this job name stable, and do not add another job with the same name. Organization rules such as `semgrep` stay as they are.

The job reads the Actions repository variable `REQUIRED_CHECKS`. "To create secrets or variables on GitHub for an organization repository, you must have `write` access." ([source](https://docs.github.com/en/actions/learn-github-actions/variables#creating-configuration-variables-for-a-repository)). Anyone with write access can create or update `REQUIRED_CHECKS`. Removing a name loosens the gate. That edit is the audited control. Review the repository audit log for that change. GitHub records it as `repo.update_actions_variable`: "A GitHub Actions variable was updated for a repository." ([source](https://docs.github.com/en/organizations/keeping-your-organization-secure/managing-security-settings-for-your-organization/audit-log-events-for-your-organization)). A repository admin still does the one-time setup below.

Unset, empty, and unparseable values fail closed.

A value whose trim starts with `[` is a JSON array of 1 to 20 distinct non-empty check names. That form allows the conclusion `success` only.

A value whose trim starts with `{` is an object with `checks` (that same array) and an optional `allow`. `allow` may list `skipped` and/or `neutral`. Any other key or conclusion fails. `skipped` or `neutral` passes only when `allow` contains it.

Any other value is a newline list. Trim each line, drop blank lines, and apply the same limits. That form allows `success` only.

`success` is always allowed. `failure`, `cancelled`, `timed_out`, `action_required`, and `stale` always fail. `skipped` and `neutral` fail unless listed in `allow`. Any other conclusion fails. The name `merge-gate` fails in every form.

The example file [`.github/merge-gate/REQUIRED_CHECKS.example`](.github/merge-gate/REQUIRED_CHECKS.example) shows the success-only array:

```json
["Mary Infosec Review"]
```

A gate-file pull request concludes `skipped` on the native `Mary Infosec Review` job, so the value an admin sets is the object form. `skipped` passes only from that form:

```json
{"checks": ["Mary Infosec Review"], "allow": ["skipped"]}
```

`Mary Infosec Review` passes only when the newest workflow run of `.github/workflows/mary-pre-check.yml` on `pull_request_target` for that head SHA has finished and its check run is allowed. `filter=latest` keeps one check run per check suite, so an older failure stays listed beside a later run on the same commit. The gate ignores those older suites of the same workflow and event. A queued or in-progress run of that workflow keeps the name unfinished, including when it has not created a check run yet. A completed check of that name from any other workflow, app, or suite fails the gate.

Any other required name passes when every producing workflow's newest run of that path and event is allowed. An older suite of the same path and event does not keep the name red after a newer run of that workflow has passed. A name that another workflow can report before the real workflow has created a check run can still pass early. A name with no check run stays missing until the deadline.

A commit status with a required context cannot satisfy the name by itself. "Any person or integration with write permissions to a repository can set the state of any status check in the repository" ([source](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)). A concluded status other than `success` fails the gate. A `pending` status waits until the deadline. A name that is only a commit status, with no check run, stays missing until the deadline and then fails closed.

The job waits while a required name is missing or unfinished. A disallowed conclusion fails when nothing the gate is waiting on is still running. A completed check from a workflow that does not satisfy `Mary Infosec Review` fails immediately. The job limit is 100 minutes. A later re-run of a named check does not move a gate that is already green. Running `merge-gate` again evaluates that head. A new push cancels the in-progress poll for that pull request, and the replacement run evaluates the new head.

A repository admin enables the gate in this order. Requiring the check before the variable is set blocks every pull request, because an unset variable fails closed. The workflow does not call the branch protection API.

1. Merge this workflow to `master`.
2. Set `REQUIRED_CHECKS` to `{"checks": ["Mary Infosec Review"], "allow": ["skipped"]}`. The example array allows `success` only, so a skipped gate-file deferral would fail the gate.
3. Require the status check named `merge-gate` on `master`, and leave it the only repository-level required check. Leave organization rules such as `semgrep` in place.

#### Outage bypass

A named check is broken, or Mary is red on a gate-file or Dependabot pull request. A repository admin removes that name from `REQUIRED_CHECKS`, merges, then restores the previous value.

The gate itself is red because the variable is missing or the workflow on `master` is wrong. A repository admin removes the `merge-gate` required check, merges a fix to `master`, sets the variable, and adds the required check back. Editing the workflow on the open pull request leaves the running gate unchanged.

## Sensitive Paths

Changes to paths in the sensitive block in [`.github/CODEOWNERS`](.github/CODEOWNERS) require an approval from a `@Workiva/ai-enablement` member who is not an author or co-author of the change:

- `/.github/` (workflows, scripts, the skill scanner, and `CODEOWNERS` itself)
- `marketplace.yaml`
- `package.json`, `pnpm-lock.yaml`, `pnpm-workspace.yaml`, `patches/`, `.npmrc`
- `aviary.yaml`, `Makefile`, and root `/AGENTS.md` (not `skills/**/AGENTS.md`)
- Gate files outside that block: `/CODEOWNERS`, `/docs/CODEOWNERS`, and `.npmrc`, `.pnpmfile.cjs`, lockfiles, `pubspec.yaml`, and `pubspec.lock` in any directory

This applies regardless of who authored the change, including AI agents. After required code-owner review on `master` is enabled, that approval is enforced for every current `CODEOWNERS` line, including skill owners. A file with no owner can still be self-merged.

## Merging Your Own PR

This repository is out of audit scope (`in-audit-scope=false`, exemption reason `"Internal Dev Tooling"`), and Rosie's merge requirements are disabled for this repository (inferred, not confirmed by a repository admin).

For a file with no owner in [`.github/CODEOWNERS`](.github/CODEOWNERS), contributors (both humans and AI agents) may merge their own PR once:

- Required evals are committed and results are shown in the PR (for skill changes)
- `semgrep` and the recommended repository CI checks above are green
- If the `merge-gate` required status check is active on `master`, that check has passed
- Any security gate findings have been resolved or reviewed

A file that has an owner needs that owner's review once required code-owner review on `master` is enabled. That includes skill owners, not only the sensitive-path block.

## Optional Human Review

On a path with no `CODEOWNERS` entry, human review is optional and encouraged whenever you want a second pair of eyes—for example, on a new skill or a broad workflow change.

On a path that has an owner, that review is required code-owner review on `master` after the admin enables it. Tagging the owner is how that review starts.

## Mary Infosec Review

Mary blocks a merge when the `Mary Infosec Review` job check fails. The check passes only when Mary returns OK and the highest severity is `none`, `info`, or `low`. It fails on any Moderate, High, or Critical finding, on a header verdict of NOT OK, and on any Mary error, timeout, or cap exhaustion. The repository cap is 60 Mary calls per UTC day, and the per-PR cap is 6 Mary calls per pull request per UTC day.

The check concludes `skipped` (with the triage summary `Deferred: changes Mary's own gate, needs code-owner review`) only when every changed path is a gate file (and `Mary gate triage` succeeds), none of those paths is an honored `CODEOWNERS` file, each path is last-matched to `@Workiva/ai-enablement` in the base `.github/CODEOWNERS` on that raw slash-separated path, and every pattern in that file is one this check can evaluate. A rename counts `previous_filename` as well as the new path. Mary is not called for that pull request. If any changed path is not a gate file, or any changed path is an honored `CODEOWNERS` file, the pull request is not deferred: the tripwire runs and Mary is called on the whole diff, so a mixed pull request cannot skip Mary. A pull request that changes an honored `CODEOWNERS` file still calls Mary, including when every other path is also a gate file, and so does a push to `master` that touches gate files. A gate-only pull request with a path that is not owned that way, or whose base `CODEOWNERS` contains a pattern this check cannot evaluate, fails with `invalid_path` and is not skipped. If triage itself fails or is cancelled, `Mary Infosec Review` still runs and fails closed. The workflow checks out `github.sha` on `pull_request_target`, which is the base branch (`master`), so the pull request's copy of the gate-file list, the workflow, or `CODEOWNERS` is not what runs. No label, comment, file, or workflow input may skip Mary.

`Mary Infosec Review` is not itself a required status check. `merge-gate` is. `merge-gate` accepts `success` and `skipped` for `Mary Infosec Review`. A missing check, or `failure`, `cancelled`, `timed_out`, `action_required`, or `neutral` (unless configured), blocks. `merge-gate` accepts a same-named check from `.github/workflows/mary-pre-check.yml` on `pull_request_target` for any head branch, and accepts a `push` check only when that run's branch is `master`. It ignores every other same-named check. `MARY_PRE_CHECK_MODE` stays `shadow`. Rulesets and `REQUIRED_CHECKS` are repository settings, not files in this repository. An admin sets them once, after PTAI-1939's `merge-gate` exists:

1. Set the repository variable `REQUIRED_CHECKS` in PTAI-1939's format to `{"checks": ["Mary Infosec Review"], "allow": ["skipped"]}` so `Mary Infosec Review` is required and the accepted conclusions are `success` and `skipped`. The example array allows `success` only.
2. Add a ruleset on `master` that requires a pull request and requires review from Code Owners, dismisses stale pull request approvals when new commits are pushed, and requires approval of the most recent reviewable push, with an empty bypass list. That is required code-owner review on `master`. After that setting is on, every current `.github/CODEOWNERS` line is required, including skill owners. A file with no owner can still be self-merged.
3. Add a second ruleset on `master` that requires the `merge-gate` status check. The merge-gate ruleset's only bypass actor is the repository Admin role, bypass mode `pull_request` (For pull requests only), not `exempt`. `exempt` does not write GitHub's bypass audit entry. For pull requests only, GitHub says the actor must open a pull request, "creating a clear trail of their changes in the pull request and audit log" ([source](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository)). GitHub records each use on the pull request timeline and in the audit log. This bypass is for when Mary errors, times out, or the cap is exhausted. It does not skip code-owner review.

See [`.github/mary-pre-check/README.md`](.github/mary-pre-check/README.md) for the gate's workflow, caps, and fail-closed table.

## Security Gates

Security findings are hard stops, not checkboxes to work around:

- **`scan` (Skill Security Scan):** A critical or high finding is a security gate. Stop and ask for a human security review.
- **`semgrep`:** If `semgrep` fails, stop and ask for a human security review before merging.
- **Code scanning alerts:** If an open code scanning alert affects a file you changed, stop and ask for a human security review before merging.

Never remove, rename, or weaken flagged code to get past a security gate.

## Ownership and Maintenance

Ownership is required because recommended skills must stay current as tools and workflows change.

Owners are expected to:

- Keep the skill accurate and up to date
- Respond to questions and proposed changes
- Periodically validate that the skill still works well
- Deprecate or remove the skill when it no longer meets the bar

Anyone can propose improvements to skills. Merging a path that has an owner needs that owner's review once required code-owner review on `master` is enabled. A file with no owner can still be self-merged once evals and CI are clean.

If a skill no longer has an active owner, it should be flagged and may be deprecated or removed.

## Deprecation and Removal

Skills may be removed when they are outdated, broken, low-value, superseded, incompatible with current tools, or no longer actively maintained.

To remove a skill:

1. Open a pull request.
2. Explain why the skill is being removed.
3. Link to a better alternative when one exists.

A skill may be removed immediately if it is harmful, produces incorrect outcomes, or is fundamentally broken.

## Questions and Discussion

Use issues, pull requests, or discussion in [#ai-code-assistant-community](https://slack.com/app_redirect?channel=ai-code-assistant-community) if you want feedback on whether a skill is ready for this repository.

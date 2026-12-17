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

`merge-gate` is the required status check once an admin sets the `REQUIRED_CHECKS` repository variable. `Mary Infosec Review` is not itself a required status check. `merge-gate` accepts `success` and `neutral` for `Mary Infosec Review`. A missing check, or `failure`, `cancelled`, `timed_out`, `action_required`, or `skipped`, blocks the merge. The check passes only when Mary returns OK and nothing is above Low (`none`, `info`, or `low`). It fails on any Moderate, High, or Critical finding, on a header verdict of NOT OK, and on any Mary error, timeout, or cap exhaustion. The repository cap is 60 Mary calls per UTC day, and the per-PR cap is 6 Mary calls per pull request per UTC day.

The organization also requires `semgrep`.

In addition to `semgrep` and `merge-gate`, make sure each of the following checks is green before merging:

- `Validate Agent Skills / Validate Skills` — validates all `SKILL.md` files against the Agent Skills Specification
- `tests` — runs the repository test suites
- `Check plugin versions` — verifies that any plugin in `marketplace.yaml` with a `version:` has been bumped when its skills or agents change (`make check-plugin-versions`)
- `scan` — runs the skill security scan only when its path filter matches (`skills/**`, `.github/scripts/skill-scanner/**`, or `.github/workflows/skill-scan.yml`). When it does not run, the check is absent rather than green. See [Security Gates](#security-gates).
- `Package Agent Skills / Package and Publish NPM` — verifies the `@workiva/agent-skills` npm tarball contents

**Note on `Semgrep OSS`:** `Semgrep OSS` reports **neutral** (`1 configuration not found`) on every PR because the weekly Semgrep cron's configuration exists only on `master`, so GitHub can't work out which alerts this PR introduces. Neutral is not a pass. Open **View all branch alerts** from the check and review alerts on the files you changed.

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
- `semgrep`, `merge-gate`, and the repository CI checks above are green
- Any security gate findings have been resolved or reviewed

A file that has an owner needs that owner's review once required code-owner review on `master` is enabled. That includes skill owners, not only the sensitive-path block.

## Optional Human Review

On a path with no `CODEOWNERS` entry, human review is optional and encouraged whenever you want a second pair of eyes—for example, on a new skill or a broad workflow change.

On a path that has an owner, that review is required code-owner review on `master` after the admin enables it. Tagging the owner is how that review starts.

## Mary Infosec Review

Mary blocks a merge when the posted `Mary Infosec Review` check fails. The check passes only when Mary returns OK and the highest severity is `none`, `info`, or `low`. It fails on any Moderate, High, or Critical finding, on a header verdict of NOT OK, and on any Mary error, timeout, or cap exhaustion. The repository cap is 60 Mary calls per UTC day, and the per-PR cap is 6 Mary calls per pull request per UTC day.

The check concludes neutral with the summary `Deferred: changes Mary's own gate, needs code-owner review` only when every changed path is a gate file, none of those paths is an honored `CODEOWNERS` file, each path is last-matched to `@Workiva/ai-enablement` in the base `.github/CODEOWNERS` on that raw slash-separated path, and every pattern in that file is one this check can evaluate. A rename counts `previous_filename` as well as the new path. Mary is not called for that pull request. If any changed path is not a gate file, or any changed path is an honored `CODEOWNERS` file, the pull request is not deferred: the tripwire runs and Mary is called on the whole diff, so a mixed pull request cannot skip Mary. A pull request that changes an honored `CODEOWNERS` file still calls Mary, including when every other path is also a gate file, and so does a push to `master` that touches gate files. A gate-only pull request with a path that is not owned that way, or whose base `CODEOWNERS` contains a pattern this check cannot evaluate, fails with `invalid_path` and is not neutral. The workflow checks out `github.sha` on `pull_request_target`, which is the base branch (`master`), so the pull request's copy of the gate-file list, the workflow, or `CODEOWNERS` is not what runs. No label, comment, file, or workflow input may skip Mary.

`Mary Infosec Review` is not itself a required status check. `merge-gate` is. `merge-gate` accepts `success` and `neutral` for `Mary Infosec Review`. A missing check, or `failure`, `cancelled`, `timed_out`, `action_required`, or `skipped`, blocks. `merge-gate` accepts a same-named check from `.github/workflows/mary-pre-check.yml` on `pull_request_target` for any head branch, and accepts a `push` check only when that run's branch is `master`. It ignores every other same-named check. `MARY_PRE_CHECK_MODE` stays `shadow`. Rulesets and `REQUIRED_CHECKS` are repository settings, not files in this repository. An admin sets them once, after PTAI-1939's `merge-gate` exists:

1. Set the repository variable `REQUIRED_CHECKS` in PTAI-1939's format so `Mary Infosec Review` is required and the accepted conclusions are `success` and `neutral`.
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

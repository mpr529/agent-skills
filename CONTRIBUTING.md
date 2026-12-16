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
8. Verify CI checks are green, then merge your PR (or request an optional human review first). If your PR touches a sensitive path, get approval from `@Workiva/ai-enablement` before merging (see [Sensitive Paths](#sensitive-paths)).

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

The only check enforced at the organization level today is `semgrep` (an org required workflow; inferred, not confirmed by a repository admin), which must pass. That organization rule stays in place. Once a repository admin enables the merge gate, a repository ruleset requires the workflow `.github/workflows/merge-gate.yml` from `refs/heads/master`. The repository does not require a status check that matches only the name `merge-gate`.

In addition to `semgrep`, make sure each of the following recommended checks is green before merging (none of these are technically required by branch protection):

- `Validate Agent Skills / Validate Skills` — validates all `SKILL.md` files against the Agent Skills Specification
- `tests` — runs the repository test suites
- `Check plugin versions` — verifies that any plugin in `marketplace.yaml` with a `version:` has been bumped when its skills or agents change (`make check-plugin-versions`)
- `scan` — runs the skill security scan only when its path filter matches (`skills/**`, `.github/scripts/skill-scanner/**`, or `.github/workflows/skill-scan.yml`). When it does not run, the check is absent rather than green. See [Security Gates](#security-gates).
- `Package Agent Skills / Package and Publish NPM` — verifies the `@workiva/agent-skills` npm tarball contents
- `Merge gate tests` — runs the `merge-gate` unit tests on the pull request. It is not part of the initial `REQUIRED_CHECKS` value.

**Note on `Semgrep OSS`:** `Semgrep OSS` reports **neutral** (`1 configuration not found`) on every PR because the weekly Semgrep cron's configuration exists only on `master`, so GitHub can't work out which alerts this PR introduces. Neutral is not a pass. Open **View all branch alerts** from the check and review alerts on the files you changed.

### Merge Gate

The copy that judges a pull request is the one on `master`. The workflow's only trigger is `pull_request_target`. For that event, `GITHUB_SHA` is the "Last commit on default branch", and "This event runs in the context of the default branch of the base repository, rather than in the context of the merge commit, as the `pull_request` event does." ([source](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request_target)). The job checks out `github.sha` and runs `.github/merge-gate/evaluate.mjs` from that commit. A pull request that edits `.github/workflows/merge-gate.yml` or the script does not change its own gate result. The same master copy reads the pull request diff and fails closed when that diff touches `.github/merge-gate/` or `.github/workflows/merge-gate.yml`. Mary treats `.github/merge-gate/**` as a gate file, the same as `.github/workflows/**`, and stays red without calling the model.

The job uses the default `GITHUB_TOKEN` with read access only: `contents: read`, `checks: read`, `statuses: read`, `pull-requests: read`, and `actions: read`. There is no write scope and no `id-token`. "Get a workflow run" requires "Actions" repository permissions (read) ([source](https://docs.github.com/en/rest/actions/workflow-runs#get-a-workflow-run)).

Do not add a required status check that matches only the name `merge-gate`. "Required status checks do not take workflow, matrix, or event trigger types into account." ([source](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/troubleshooting-rules#troubleshooting-required-status-checks)). A pull request can publish another job with that name. The admin step below binds the producer with a repository ruleset workflows rule. "Require all changes made to a targeted branch to pass the specified workflows before they can be merged." The rule names `path` ("The path to the workflow file"), `ref` ("The ref (branch or tag) of the workflow file to use"), and `repository_id` ("The ID of the repository where the workflow is defined") ([source](https://docs.github.com/en/rest/repos/rules#create-a-repository-ruleset)). "Ruleset workflows support using the `pull_request`, `pull_request_target` and `merge_group` events." ([source](https://docs.github.com/en/enterprise-cloud@latest/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/troubleshooting-rules#supported-ruleset-workflow-events)). This workflow uses `pull_request_target`. "People with admin access to a repository, or a custom role with the "edit repository rules" permission, can create, edit, and delete rulesets for a repository." ([source](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)).

The other binding is a required status check from a dedicated GitHub App. "When you add a required status check rule, you can select an app as the expected source of status updates." ([source](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets#require-status-checks-to-pass-before-merging)). That integration id has to be an App a pull request token cannot impersonate. This change does not create that App. The job's `GITHUB_TOKEN` is not such an App. Use the repository ruleset. Organization rules such as `semgrep` stay as they are. Keep the job name `merge-gate` stable, and do not add another job with that name. "Using the same job name in multiple workflows can cause ambiguous status check results and block pull requests from being merged." ([source](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)).

The job reads the Actions repository variable `REQUIRED_CHECKS`. "To create secrets or variables on GitHub for an organization repository, you must have `write` access." ([source](https://docs.github.com/en/actions/learn-github-actions/variables#creating-configuration-variables-for-a-repository)). A repository admin sets this variable. An edit is the audited control for loosening the gate. Review the repository audit log for that change. GitHub records it as `repo.update_actions_variable`: "A GitHub Actions variable was updated for a repository." ([source](https://docs.github.com/en/organizations/keeping-your-organization-secure/managing-security-settings-for-your-organization/audit-log-events-for-your-organization)).

Unset, empty, and unparseable values fail closed.

A value whose trim starts with `[` is a JSON array of 1 to 20 distinct non-empty check names. That form allows the conclusion `success` only.

A value whose trim starts with `{` is an object with `checks` (that same array) and an optional `allow`. `allow` may list only `neutral`. Any other key or conclusion fails. `neutral` passes only when `allow` contains it.

Any other value is a newline list. Trim each line, drop blank lines, and apply the same limits. That form allows `success` only.

`success` is always allowed. `skipped`, `failure`, `cancelled`, `timed_out`, `action_required`, and `stale` always fail. Any other conclusion fails. The name `merge-gate` fails in every form.

The initial value is the file [`.github/merge-gate/REQUIRED_CHECKS.example`](.github/merge-gate/REQUIRED_CHECKS.example):

```json
["Mary Infosec Review"]
```

Admins who need `neutral` for a later name use the object form. That form is not the initial value:

```json
{"checks": ["Mary Infosec Review"], "allow": ["neutral"]}
```

`Mary Infosec Review` is present only when a latest check run of that exact name comes from `.github/workflows/mary-pre-check.yml` on `pull_request_target` for this head SHA. The gate reads `path` and `event` from the workflow run behind the check's job URL (`details_url` of the form `https://github.com/Workiva/agent-skills/actions/runs/<run_id>/job/<job_id>`). The `2022-11-28` workflow run response uses the workflow file alone. The documented example also ends `path` with `@` and a branch ([source](https://docs.github.com/en/rest/actions/workflow-runs#get-a-workflow-run)), so this gate also accepts `@master` and `@refs/heads/master`. Any other ref, workflow, or event does not satisfy the name. If that trusted run is missing or not completed, the gate waits until the deadline and then fails. A green run of the same name does not hide a red one.

A commit status with that context cannot satisfy the name by itself. "Any person or integration with write permissions to a repository can set the state of any status check in the repository" ([source](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)). A concluded status other than `success` fails the gate. A `pending` status waits until the deadline. A name that is only a commit status, with no check run, stays missing until the deadline and then fails closed. Other names in `REQUIRED_CHECKS` are still matched by check name. A pull request can redefine a `pull_request` workflow that produces those names.

The job waits until each named check has finished. A missing check, a disallowed conclusion, or a check that is still running when the deadline passes fails the job. The job limit is 100 minutes. A later re-run of a named check does not move a gate that is already green. Running `merge-gate` again evaluates that head. A new push cancels the in-progress poll for that pull request, and the replacement run evaluates the new head.

A repository admin enables the gate in this order. Enabling the workflows rule before the variable is set blocks every pull request, because an unset variable fails closed. The workflow does not call the branch protection API or the ruleset API.

1. Merge this workflow to `master`.
2. Set `REQUIRED_CHECKS` from [`.github/merge-gate/REQUIRED_CHECKS.example`](.github/merge-gate/REQUIRED_CHECKS.example).
3. Add a repository ruleset on `refs/heads/master` whose workflows rule requires path `.github/workflows/merge-gate.yml` from this repository (`repository_id` of `Workiva/agent-skills`) at ref `refs/heads/master`. Do not add a required status check that matches only the name `merge-gate`. Leave organization rules such as `semgrep` in place.

"If you create a rule while a pull request is open, the required workflow will not run automatically." Push a new commit, update the branch, or close and reopen the pull request ([source](https://docs.github.com/en/enterprise-cloud@latest/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/troubleshooting-rules#ruleset-workflows-for-open-pull-requests)).

#### Outage bypass

A named check is broken, or Mary is red on a gate-file or Dependabot pull request that does not change `.github/merge-gate/` or `.github/workflows/merge-gate.yml`. A repository admin removes that name from `REQUIRED_CHECKS`, merges, then restores the previous value.

The gate itself is red because the variable is missing, the workflow on `master` is wrong, or the pull request changes `.github/merge-gate/` or `.github/workflows/merge-gate.yml`. A repository admin disables that workflows rule, merges a fix to `master`, sets the variable, and enables the rule again. Editing the workflow or `.github/merge-gate/` on the open pull request leaves the running gate unchanged, and that diff fails closed.

## Sensitive Paths

Changes to paths in the sensitive block in [`.github/CODEOWNERS`](.github/CODEOWNERS) require an approval from a `@Workiva/ai-enablement` member who is not an author or co-author of the change:

- `/.github/` (workflows, scripts, the skill scanner, and `CODEOWNERS` itself)
- `marketplace.yaml`
- `package.json`, `pnpm-lock.yaml`, `pnpm-workspace.yaml`, `patches/`, `.npmrc`
- `aviary.yaml`, `Makefile`, and root `/AGENTS.md` (not `skills/**/AGENTS.md`)

This applies regardless of who authored the change, including AI agents. As of Dec 12, 2026, no GitHub ruleset appears to enforce this yet (inferred, not confirmed by a repository admin), so obtaining `@Workiva/ai-enablement` approval on these paths is a contributor obligation.

## Merging Your Own PR

This repository is out of audit scope (`in-audit-scope=false`, exemption reason `"Internal Dev Tooling"`), and Rosie's merge requirements are disabled for this repository (inferred, not confirmed by a repository admin).

For changes outside the [Sensitive Paths](#sensitive-paths) block, contributors (both humans and AI agents) may merge their own PR once:

- Required evals are committed and results are shown in the PR (for skill changes)
- `semgrep` and the recommended repository CI checks above are green
- If the merge-gate repository ruleset is active on `master`, that workflow has passed
- Any security gate findings have been resolved or reviewed

No human reviewer approval is required outside the sensitive paths block.

## Optional Human Review

Outside the sensitive paths block, human review is optional and encouraged whenever you want a second pair of eyes—for example, on a new skill or a broad workflow change.

For skill and domain paths outside the sensitive block, [`.github/CODEOWNERS`](.github/CODEOWNERS) is advisory—owners listed there are good people to tag when you want feedback.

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

Anyone can propose and merge improvements to skills once evals and CI are clean; tagging the skill owner for an optional review is encouraged.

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

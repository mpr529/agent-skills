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
3. Place the skill in its appropriate domain folder (for example, `backend`, `frontend`, `platform`, `SRE`, `product`, or `UX`) and identify a primary owner (and ideally a backup owner) in skill frontmatter.
4. Test the skill with multiple models and supported agent environments when possible. See Anthropic's guidance on [agent skill best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices).
5. Add or update evals for the skill (see [Evals Are Required](#evals-are-required)).
6. Bump the plugin version if required (see [Plugin Versions](#plugin-versions)).
7. Open a pull request explaining:
   - What the skill does and what problem it solves
   - Who it is for
   - An example of how to use it
   - Where it applies and where it does not
   - Who owns it
   - Eval results for the change
8. Verify all CI checks are green, then merge your PR (or request an optional human review first).

The standard is simple: if we would not confidently recommend the skill to most engineers, it does not belong here.

## Evals Are Required

Every change must include evals.

For a new or changed skill, commit `evals/evals.json` (plus any required fixtures under `evals/files/`) following the repository convention:

- `skill_name`: the skill identifier
- `evals[]`: array of test cases, each with `id`, `prompt`, `expected_output`, `files`, `setup`, and `assertions`

Include the eval results in your pull request description. See [Using general-skill-creator to validate a skill before contributing](docs/using-skill-creator.md) for the evaluation workflow, and [`skills/devex/agent-readiness/agentic-repo-optimizer/evals/evals.json`](skills/devex/agent-readiness/agentic-repo-optimizer/evals/evals.json) for a concrete example.

Some existing skills in this repository do not have evals yet. Any change to one of those skills should add them.

CI does not run or verify evals today. Evals are a required part of every PR that contributors and reviewers check by hand.

## Plugin Versions

If the plugin your skill belongs to declares a `version:` in [`marketplace.yaml`](marketplace.yaml), bump it in the same PR as any change to that plugin's skills or agents (not `evals/`). CI fails when the files change and the version does not, or when the version goes down. Check locally with `make check-plugin-versions`. See [Plugin versions](README.md#plugin-versions).

## CI Checks to Have Green Before Merging

Branch protection on `master` has **no required status checks** and **no required reviews**. GitHub will not block a merge if repository checks are failing, so ensuring CI is clean before merging is a contributor responsibility.

The only check enforced at the organization level is `semgrep` (an org required workflow), which must pass.

In addition to `semgrep`, make sure each of the following checks is green before merging (none of these are technically required by branch protection):

- `Validate Agent Skills / Validate Skills` — validates all `SKILL.md` files against the Agent Skills Specification
- `tests` — runs the repository test suites
- `Check plugin versions` — verifies that any plugin in `marketplace.yaml` with a `version:` has been bumped when its skills or agents change (`make check-plugin-versions`)
- `scan` — runs the skill security scan when `skills/**` changes (see [Security Gates](#security-gates))
- `Package Agent Skills / Package and Publish NPM` — verifies the `@workiva/agent-skills` npm tarball contents

**Note on `Semgrep OSS`:** `Semgrep OSS` currently reports **neutral** (`1 configuration not found`) on every PR because `master`'s baseline comes only from the weekly Semgrep cron. Neutral here is a known state, not a pass. Always read any new findings it lists and fix them or ask for a security review.

## Merging Your Own PR

This repository is out of audit scope (`in-audit-scope=false`, exemption reason `"Internal Dev Tooling"`), and automated merge requirements are disabled.

Contributors may merge their own PR once:

- All required evals are committed and results are shown in the PR
- `semgrep` and all repository CI checks listed above are green
- Any security findings have been resolved or reviewed

No human reviewer approval is required to merge.

## Optional Human Review

Human review is optional and encouraged whenever you want a second pair of eyes—for example, on a new skill, a broad workflow change, or a sensitive path.

[`.github/CODEOWNERS`](.github/CODEOWNERS) is advisory (including `@Workiva/ai-enablement` on sensitive paths such as `.github/`, `marketplace.yaml`, `package.json`, `Makefile`, and `AGENTS.md`, as well as skill and domain owners). Owners listed there are good people to tag when you want feedback.

## Security Gates

Security findings are hard stops, not checkboxes to work around:

- **`scan` (Skill Security Scan):** A critical or high finding is a security gate. Stop and ask for a human security review.
- **`semgrep` / `Semgrep OSS`:** If `semgrep` fails or `Semgrep OSS` lists new security findings, stop and ask for a human security review before merging.

Never remove, rename, or weaken flagged code to get past a security gate.

## Ownership and Maintenance

Ownership is required because recommended skills must stay current as tools and workflows change.

Owners are expected to:

- Keep the skill accurate and up to date
- Respond to questions and proposed changes
- Periodically validate that the skill still works well
- Deprecate or remove the skill when it no longer meets the bar

Anyone can propose and merge improvements once evals and CI are clean; tagging the skill owner for an optional review is encouraged.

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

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

## Contribution Flow

1. Develop and validate the skill outside this repository. See [Using general-skill-creator to validate a skill before contributing](docs/using-skill-creator.md) for a concrete workflow.
2. Confirm the skill has repeatable value in real workflows.
3. Make sure the skill has a primary owner and, ideally, a backup owner.
4. Submit a pull request with the required context.
5. Get approval from the relevant reviewers before merge.

The standard is simple: if we would not confidently recommend the skill to most engineers, it does not belong here.

## Before You Submit

Contributors are expected to:

- Read [Using general-skill-creator to validate a skill before contributing](docs/using-skill-creator.md) when you want a structured validation loop before opening a PR
- Test the skill with multiple models and supported agent environments when possible
- Provide clear instructions, examples, and intended scope
- Show that the skill is broadly useful and not just tailored to one team
- Identify the owner responsible for ongoing maintenance and include in skill frontmatter
- Check whether an existing skill already covers the same use case

See Anthropic's guidance on [agent skill best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices), especially testing across the models and tools you plan to support.

## What to Include in a PR

Every pull request should explain:

- What the skill does
- What problem it solves
- Who it is for
- An example of how to use it
- Where it applies and where it does not
- Who owns it

Reviewers may also look for signs of adoption, measurable impact, and alignment with existing Workiva patterns, but those are nice to have rather than strict requirements.

## Plugin Versions

If the plugin your skill belongs to declares a `version:` in [`marketplace.yaml`](marketplace.yaml), bump it in the same PR as any change to that plugin's skills or agents (not `evals/`). CI fails when the files change and the version does not, or when the version goes down. Check locally with `make check-plugin-versions`. See [Plugin versions](README.md#plugin-versions).

## Review and Approval

All changes go through pull request review.

Each skill must be placed withing its domain folder so the right reviewers can evaluate it. Domains include areas such as backend, frontend, platform, SRE, product, and UX.

Reviewers are responsible for confirming that a skill is:

- Proven in real workflows
- Useful across multiple teams or contexts
- Clear, maintainable, and reasonably simple
- Compatible with supported tools where appropriate
- Owned by an individual or team willing to maintain it

Skill owners are required reviewers for changes to their skills. Domain owners help ensure quality and consistency across their area.

## Ownership and Maintenance

Ownership is required because recommended skills must stay current as tools and workflows change.

Owners are expected to:

- Keep the skill accurate and up to date
- Review and respond to proposed changes
- Periodically validate that the skill still works well
- Deprecate or remove the skill when it no longer meets the bar

Anyone can propose improvements, but ownership approval is still required before merge.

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

# AGENTS.md

## Cursor Cloud specific instructions

This repository (`agent-skills`) is a **content/documentation repository**, not a runnable
application. The "products" are Markdown skill packages under `skills/` (leaf folders containing
`SKILL.md`, plus one lowercase `skill.md` at `skills/devex/documentation/adr-authoring/`). There
are **no services, servers, databases, or ports** to run, and CI
(`.github/workflows/ci.yml`) only stores/uploads artifacts — it has no build, test, or lint step.

### What is runnable

The only executable code is the Python tooling for the `general-skill-creator` skill, under
`skills/devex/local-development/general-skill-creator/scripts/`. It uses the Python standard
library plus **PyYAML** (the update script installs it). There is no root dependency manifest.

Run the tooling from the skill directory
(`skills/devex/local-development/general-skill-creator`):

- Validate a skill's `SKILL.md` frontmatter: `python3 scripts/quick_validate.py <path-to-skill-dir>`
- Package a skill into a distributable `.skill` zip: `python3 -m scripts.package_skill <path-to-skill-dir> [output-dir]`
  - Note: `package_skill` imports `scripts.quick_validate`, so it must be invoked as a module
    (`python3 -m scripts.package_skill ...`) from the `general-skill-creator` directory, not as a
    plain script path.

The full eval loop (`run_eval.py` / `run_loop.py`) and the eval viewer shell out to external
`claude` / `cursor-agent` CLIs and AWS Bedrock, which are not installed/authenticated here. Skip
those unless those external tools are provisioned.

### TypeScript eval fixtures (not the product)

`skills/engineering/frontend/add-analytics/evals/files/*` are throwaway eval **fixtures**. Some
(`reference_mfe_ts`) depend on a pnpm workspace `catalog:` and Workiva's private `@workiva/*`
registry, so `pnpm install` will fail without private-registry access. Do not treat these as part
of the dev environment.

### Known content note

`quick_validate.py` flags `skills/engineering/architecture/assessment/SKILL.md` because its
frontmatter contains `disable-model-invocation`, which is not in the validator's allowed-property
list. This is pre-existing repo state, not an environment problem.

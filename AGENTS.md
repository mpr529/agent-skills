# Agent guidance for this repository

This repository contains recommended, vetted, and maintained Workiva agent skills.
It is the promotion destination for proven skills, not the place to experiment with
new ideas for the first time.

## Before adding or changing a skill

Do this prework before writing a skill PR:

1. Read `README.md` and `CONTRIBUTING.md` to confirm the proposed skill belongs
   in this repository.
2. Read `docs/using-skill-creator.md` for the human workflow that explains how to
   validate a skill before contributing it.
3. Check `skills/` for an existing skill that already covers the use case.
4. Confirm the skill:
   - solves a real production workflow problem,
   - has already shown repeatable value outside this repository,
   - is useful beyond one narrow team or one-off request,
   - has a primary owner and preferably a backup owner,
   - follows the Agent Skills Specification linked from `CONTRIBUTING.md`.
5. If the skill is still experimental, team-specific, duplicative, or unowned,
   keep it outside this repository until it is proven.

## Creating or improving a skill

Use the local skill creator as the default workflow:

```text
@skills/devex/local-development/general-skill-creator/SKILL.md
```

When creating a skill, first capture the intent:

- what the skill should help the assistant do,
- when the skill should trigger,
- what output format or workflow the user expects,
- what examples, edge cases, inputs, dependencies, or constraints matter,
- how success can be evaluated.

Then create the skill in the appropriate domain folder under `skills/`. A typical
skill directory looks like:

```text
skills/<domain>/<area>/<skill-name>/
|-- SKILL.md
|-- evals/
|   |-- evals.json
|   `-- files/
`-- references/
```

`SKILL.md` needs YAML frontmatter with at least:

- `name`: the skill identifier,
- `description`: a direct description of what the skill does and when agents
  should use it. This description is the main trigger, so include concrete
  triggering contexts.

Keep the skill body focused and readable. Put large supporting material in
`references/`, reusable deterministic work in `scripts/`, and sample or template
assets in `assets/` when needed.

## Required validation prework

For non-trivial skills, create realistic evals before opening a PR:

1. Add 2-4 realistic user prompts to `evals/evals.json`.
2. Include input files under `evals/files/` when the skill modifies or analyzes a
   project, document, or other artifact.
3. Run the skill creator evaluation loop:
   - with-skill runs,
   - baseline runs without the skill, or old-skill runs when improving an
     existing skill,
   - grading against assertions,
   - benchmark aggregation,
   - human review with `eval-viewer/generate_review.py`.
4. While runs are in progress, write objective assertions that check correctness
   and completeness, not just the presence of keywords or files.
5. Review the outputs, benchmark, grader feedback, and transcripts. Improve the
   skill and rerun the loop until the skill consistently beats the baseline and
   assertion gaps are resolved.
6. Consider running the description optimizer after the skill content is stable,
   especially when triggering behavior is important.

If task tracking is available, include this item explicitly:

```text
Create evals JSON and run `eval-viewer/generate_review.py` so human can review test cases
```

## Pull request expectations

A skill PR should include:

- what the skill does,
- what problem it solves,
- who it is for,
- where it applies and where it does not,
- an example of how to use it,
- owner information,
- validation evidence from the skill-creator workflow,
- the committed `evals/evals.json` file and any required eval fixtures.

Be clear when a limited environment prevented the full validation loop. Preserve
whatever artifacts were produced so reviewers can understand the tradeoffs.

## Cursor Cloud specific instructions

This repository (`agent-skills`) is a **content/documentation repository**, not a runnable
application. The "products" are Markdown skill packages under `skills/` (leaf folders containing
`SKILL.md`, plus one lowercase `skill.md` at `skills/devex/documentation/adr-authoring/`). There
are **no services, servers, databases, or ports** to run.

### Running `general-skill-creator` Python tooling

The Python tooling for the `general-skill-creator` skill lives under
`skills/devex/local-development/general-skill-creator/scripts/` and uses the Python standard
library plus **PyYAML**.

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

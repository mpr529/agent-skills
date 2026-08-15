# repositoryDependencies (hybrid suggest)

Not a separate injected skill. Destesting `/env-setup` often dropped a fourth
skill from `<agent_skills>`. Keep this procedure behind the setup skill.

Suggest-only until you write `.cursor/environment.json`. Schema, two-phase
token handoff, and banned workarounds stay in `cloud-agent-setup`.

## Output

A deduplicated list of `"github.com/Workiva/<repo>"` slugs (string array for
`repositoryDependencies`). Never `repos: [{ "url": ... }]`.

## Coverage

Parsed go.mod require/replace (Workiva GitHub modules, `/vN` stripped) and
parsimony.yml `git.repo` values. Optionally detects Parsimony GitHub
install/clone from non-manifest files.

## Unknowns (agent may ADD)

- Python `git+https://github.com/Workiva/*` in pyproject.toml / requirements*.txt
- Dart `git:` dependencies pointing at `github.com/Workiva/*` in pubspec.yaml
- Submodules or unusual vendoring that still need Cloud Agent token scope
- Optional/docs-only private deps that install will not fetch in this env

## Agent guidance

- Treat suggestions as the baseline for private GitHub deps from go.mod + Parsimony.
- You may ADD slugs listed under unknowns (or other evidence) with a clear reason.
- Do not DROP a scripted suggestion without an explicit reason (e.g. optional path not used by this environment's install).

## Files to read (skip `vendor/`)

| File | What you extract |
|------|------------------|
| every `go.mod` | `require` and `replace` `github.com/Workiva/*` |
| every `parsimony.yml` / `parsimony.yaml` | distinct `git.repo` values |
| install / update / Makefile / `setup.sh` (not go.mod, not parsimony manifests) | Parsimony-from-GitHub install signals only |

## go.mod

1. Find `module …`. Strip a trailing `//` comment **before** computing this repo's own slug, or a commented module line fails to exclude itself.
2. Collect `require` and `replace` paths (single-line and block forms).
3. On `replace old => new`: keep both sides if they are GitHub slugs. Drop filesystem replaces (`./foo`, `../bar`, `/abs`).
4. Normalize: strip `https://`, `git@github.com:`, `.git`, trailing `/`, and Go major suffix `/v2`, `/v3`, …. Keep only `github.com/Workiva/<repo>` (first three path segments).
5. Drop this repo's own slug. Dedupe.

## parsimony.yml

Match `repo:` values (quoted or bare). A trailing YAML `# …` comment on the same line **still counts**.

Normalize with the same slug rules as go.mod.

## Parsimony-from-GitHub (add `github.com/Workiva/parsimony`)

Only scan **non-**`go.mod` / **non-**`parsimony.y{a,}ml` files. Manifests mention the slug without installing the tool.

Signals (case-insensitive): `go install github.com/Workiva/parsimony`, `git` / `github.com:Workiva/parsimony` / `github.com/Workiva/parsimony`, `https://github.com/Workiva/parsimony`. End the match so `parsimony-tools` does **not** match. `git@github.com:Workiva/parsimony` already matches via the `github.com:Workiva/parsimony` substring.

`wk plugin install parsimony` is **not** a GitHub-install signal.

## Not GitHub token scope

Do **not** list Artifactory/Pub packages (`@workiva/*`, `pub.workiva.org`) in
`repositoryDependencies`. Those need `wk`, not GitHub token scope.

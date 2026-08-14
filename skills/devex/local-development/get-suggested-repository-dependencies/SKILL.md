---
name: get-suggested-repository-dependencies
description: Environment setup only. Hybrid suggest for repositoryDependencies in .cursor/environment.json: parses go.mod + parsimony.yml into a baseline list, and returns coverage/unknowns/agentGuidance so you can amend. Suggest-only — does not write files. Read every go.mod and **/parsimony.yml (skip vendor/). Optionally include Makefiles or update/install scripts so Parsimony GitHub installs can be auto-detected. Treat github.com/Workiva/parsimony as a GitHub install when the environment installs/clones it from GitHub (not only via wk plugin). Use after the environment-setup skill. Keep scripted suggestions unless you have a reason to drop; add Python git+/Dart git: and similar when evidence warrants.
metadata:
  owner: taylorweil
  version: "0.3.0"
  jira: PTAI-265
  experiment: skill-replaces-mcp
  mcpTool: get_suggested_repository_dependencies
  mcpSnapshot: "0.1.5"
---

# Suggested repositoryDependencies

Snapshot of `workiva-env-setup` `deps.py` (MCP 0.1.5). You run this by reading
files; do not call `get_suggested_repository_dependencies`. Suggest-only —
do not write `.cursor/environment.json` until you have applied the hybrid
amend rules below, then write slugs via the setup-guide skill.

Use after `cca-env-setup-canary`.

## Output

A deduplicated list of `"github.com/Workiva/<repo>"` slugs (string array for
`repositoryDependencies`). Never `repos: [{ "url": ... }]`.

## Coverage

Parsed go.mod require/replace (Workiva GitHub modules, /vN stripped) and
parsimony.yml git.repo values. Optionally detects Parsimony GitHub
install/clone from non-manifest files.

## Unknowns (agent may ADD)

- Python git+https://github.com/Workiva/* in pyproject.toml / requirements*.txt
- Dart git: dependencies pointing at github.com/Workiva/* in pubspec.yaml
- Submodules or unusual vendoring that still need Cloud Agent token scope
- Optional/docs-only private deps that install will not fetch in this env

## Agent guidance

- Treat suggestions as the baseline for private GitHub deps from go.mod + Parsimony.
- You may ADD slugs listed under unknowns (or other evidence) with a clear reason.
- Do not DROP a scripted suggestion without an explicit reason (e.g. optional path not used by this environment's install).
- Still follow `cca-env-setup-canary` for schema, two-phase token handoff, and banned workarounds.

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

Do **not** list Artifactory/Pub packages (`@workiva/*`, `pub.workiva.org`) in `repositoryDependencies`. Those need `wk`, not GitHub token scope.

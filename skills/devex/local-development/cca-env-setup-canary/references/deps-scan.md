# Private GitHub deps scan (snapshot of workiva-env-setup `deps.py`)

Destesting experiment. Same algorithm as `get_suggested_repository_dependencies`
(MCP 0.1.4-dev). You run it by reading files; do not call the MCP tool.

Output must be a string array of `"github.com/Org/repo"` slugs in
`.cursor/environment.json` (`repositoryDependencies`). Never
`repos: [{ "url": ... }]`.

## Files to read (skip `vendor/`)

| File | What you extract |
|------|------------------|
| every `go.mod` | `require` and `replace` `github.com/Workiva/*` |
| every `parsimony.yml` / `parsimony.yaml` | distinct `git.repo` values |
| install / update / Makefile / `setup.sh` (not go.mod, not parsimony manifests) | Parsimony-from-GitHub install signals only |

## go.mod

1. Find `module …`. Strip a trailing `//` comment **before** computing this
   repo's own slug, or a commented module line fails to exclude itself.
2. Collect `require` and `replace` paths (single-line and block forms).
3. On `replace old => new`: keep both sides if they are GitHub slugs. Drop
   filesystem replaces (`./foo`, `../bar`, `/abs`).
4. Normalize each path: strip `https://`, `git@github.com:`, `.git`, trailing
   `/`, and Go major suffix `/v2`, `/v3`, … Keep only
   `github.com/Workiva/<repo>` (first three path segments).
5. Drop this repo's own slug. Dedupe.

## parsimony.yml

Match `repo:` values (quoted or bare). A trailing YAML `# …` comment on the
same line **still counts**. Do not use a `$` anchor that would drop those
lines.

Normalize with the same slug rules as go.mod.

## Parsimony-from-GitHub (add `github.com/Workiva/parsimony`)

Only scan **non-**`go.mod` / **non-**`parsimony.y{a,}ml` files. Manifests
mention the slug without installing the tool.

Signals (case-insensitive):

- `go install github.com/Workiva/parsimony`
- `git` / `github.com:Workiva/parsimony` / `github.com/Workiva/parsimony`
- `https://github.com/Workiva/parsimony`

End the match with a path boundary so `parsimony-tools` does **not** match.
`git@github.com:Workiva/parsimony` already matches via the
`github.com:Workiva/parsimony` substring.

`wk plugin install parsimony` is **not** a GitHub-install signal.

## Agent amend (hybrid)

Scripted list is the **baseline**. You may:

- **ADD** Python `git+https://github.com/Workiva/*` and Dart `git:` deps
  pointing at `github.com/Workiva/*`, plus submodules / unusual vendoring
  that still need Cloud Agent token scope. Read `DEPENDENCIES.md` / Makefile.
- **DROP** a scripted hit only with a stated reason (docs-only / unused by
  this environment's install).

Do **not** list Artifactory/Pub packages (`@workiva/*`, `pub.workiva.org`) in
`repositoryDependencies`. Those need `wk`, not GitHub token scope.

## Two-phase reminder

Adding slugs in this session does not grant fetch access until a **new**
setup agent runs. Write the complete list, then handoff. Do not stub, vendor
by hand, or drop private deps to look green.

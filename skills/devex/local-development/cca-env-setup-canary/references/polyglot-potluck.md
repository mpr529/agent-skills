# polyglot-potluck (destesting bake-off target)

Product voice in the repo. Do **not** add CCA coaching files beyond
`.cursor/environment.json` + the install/start scripts the environment needs.
No committed `.cursor/` on potluck master today — you may create those as
part of setup.

## What this repo is

- Multi-stack kitchen (Go, Python/uv, TypeScript/pnpm, Dart).
- wk-local **consumer**: `.wk-local/` is a marker, not a producer compose.
- Documented stack is the built-in empty profile + redis feature. Do **not**
  open PRs against `Workiva/wk-local` for potluck. Do **not** invent a
  producer profile.

## Auth then toolchains

```sh
wk login --github "$(gh auth token)" && source ~/.wk/profile
```

Prefer Makefile targets. Raw equivalents after `~/.wk/profile`:

```sh
go mod download
uv --directory python sync
pnpm --dir typescript install
(cd dart && dart pub get)
```

Workiva CI gotchas that also apply on CCA:

- `uv` 401s unless `UV_INDEX_URL` is set from `PIP_INDEX_URL` **after**
  credentials (`~/.wk/profile`). Do not bake an empty `UV_INDEX_URL` before
  login.
- `pnpm` / corepack must not hit `registry.npmjs.org` (blocked). Use the
  Workiva registry from `wk`.
- Dart private packages: prefer hosted `pub.workiva.org`. Exit 69 / HTTP 500
  finding private packages is a known flake — retry. `dart_dev_workiva` must
  stay a Dart **dev_dependency**.

## wk-local stack

```sh
wk plugin install local
export DOCKER_CONFIG=~/.wk/config/docker
wk local up --no-resource-limits -p=empty -f redis
```

Redis cluster on host `6379` / `6380` / `6381`. Also starts Valkey cluster
nodes (same wk-local feature table). `empty` avoids default `slimfast`
Drydock blast radius.

Public/`empty` + redis does **not** need Drydock pulls.

## Proof

| Command | Needs redis? |
|---------|----------------|
| `make check` | No (units + parsimony staging) |
| `make integration` | Yes |
| `POTLUCK_REQUIRE_PANTRY=1 ./menu` | Yes (grill/casserole/plating fail closed without pantry) |

Parsimony: `go install github.com/Workiva/parsimony@…` or
`wk plugin install parsimony`. `make parsimony` / `make check` need it on
PATH (`GITHUB_PASS` or `gh auth token`). Add
`github.com/Workiva/parsimony` to `repositoryDependencies` if you install
it from GitHub.

## `repositoryDependencies` baseline (`DEPENDENCIES.md`)

Still scan files (`references/deps-scan.md`); amend, do not copy blindly:

- `github.com/Workiva/go-errcontext`
- `github.com/Workiva/frugal` (`frugal/v3` → slug without `/v3`)
- `github.com/Workiva/messaging-sdk` (parsimony IDL)
- `github.com/Workiva/wContent_frugal`

Artifactory/Pub via wk, **not** `repositoryDependencies`:
`@workiva/logging`, `frugal-sdk-python`, `dart_dev_workiva`.

## Two-phase on this repo

First agent cannot fetch those private GitHub repos until the list is saved
and a second setup agent runs. Still install wk, Artifactory/Pub toolchains,
DinD, and `-p=empty -f redis` in phase 1. Handoff in normal chat — no
`<external_action>`.

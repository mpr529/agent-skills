# Agent router

The agent router picks where a developer's first prompt goes. That can be a skill, a playbook, a subagent, a clarifying question, or no route at all. Deterministic guards read the user's turn first. The agent then proposes one ID from a closed catalog, and the router checks that proposal before anything runs. The agent never invents a route, and only a guard rule can grant unattended work.

## Install

Install the skill with the rest of the skills its catalog routes to. The starter catalog in `references/catalog.yaml` names skills from this repository, so installing the whole `skills/devex/local-development` folder covers most of it:

```sh
pnpx skills install https://github.com/Workiva/agent-skills/tree/master/skills/devex/local-development
```

To install the router alone:

```sh
pnpx skills install https://github.com/Workiva/agent-skills/tree/master/skills/devex/local-development/agent-router
```

In Cursor, copy `assets/agent-router.mdc` to `.cursor/rules/agent-router.mdc` in your repository. Cursor does not load the skill reliably from its description alone, and the rule tells it to run the router before any other skill. The rule reads `.cursor/skills/agent-router/SKILL.md`. If you installed the skill somewhere else, such as `~/.cursor/skills/agent-router`, change that path in your copy of the rule.

In Claude Code, the skill description is the trigger and the agent passes `--tool claude`. The proving eval ran in Cursor only, so Claude Code routing is supported by the code but has not been measured.

The runtime needs Python 3.10 or newer and nothing outside the standard library. PyYAML is needed only to run `build`.

## Make the catalog your team's

The starter catalog is an example, not a policy. Each route the router can pick has to exist where it runs, or the agent will be told to start a skill it cannot find.

1. In `references/catalog.yaml`, delete the routes for skills your team does not install, and add your own. The comment at the top of the file shows the shape of one route. Use `invocation: user-only` with a `command` for a skill that sets `disable-model-invocation`, so the router recommends it instead of starting it.
2. In `references/guards.yaml`, add a slash rule (`S-<id>`) and a phrase rule (`P-<id>`) for each route you add, and delete the rules for routes you removed. The opt-out, quote-stripping, and mode rules work with any catalog. `allowed_routes` on `M-grant-imperative-auto-mode` lists the only routes that may run unattended. The starter list is `guided-review` and `monitor-ci`, because both are built to loop without a person.
3. Rebuild and check from the skill's `scripts` directory:

```sh
cd <skill-dir>/scripts
python3 -m router build
python3 -m router check
```

`build` writes `references/catalog.json` and `references/routes.md`. `check` exits non-zero when either file drifts from a fresh build, or when two routes share so many words in their `intent` and `not_for` text that the agent would confuse them. That fail band starts at 0.25 word overlap. Reword the pair until `check` exits 0, and commit all four files together.

## Python

Put `scripts/` on the path and import the package. Callers use the four names in `router.__all__` and the types in `router.decision`. Modules named `_*.py` are internal, and `tests/agent-router/test_public_surface.py` fails if code outside the router package or its tests imports one.

```python
import json
from pathlib import Path

from router import build, check, route, score
from router.decision import Proposal, RunMeta, Turn

skill = Path("skills/devex/local-development/agent-router")
catalog_json, routes_md = build(skill / "references/catalog.yaml", skill / "references/guards.yaml")
problems = check(skill)
with open(skill / "references/catalog.json", encoding="utf-8") as f:
    catalog = json.load(f)
dispatch = route(Turn("the user's turn, verbatim"), Proposal(route_id="project-intro", reason="new repo tour"), catalog, "cursor")
row = score(events, catalog, RunMeta(run_id="run-1", tool="cursor"))
```

`route` returns a `Dispatch`. Its `decision.action` is one of `invoke`, `recommend`, `ask`, or `forward`. Only a guard can set `mode="unattended"`, and only with the `rule_id` of the guard rule that fired. `RouteDecision` checks this when it is constructed and raises `ValueError` otherwise. Only the guard evaluator constructs a `ModeGrant`, and `tests/agent-router/test_guards.py` fails if any other router module does.

`build` returns the text of `catalog.json` and `routes.md`. `check` returns one problem string per committed file that differs from a fresh build, then one per route pair in the collision fail band, so an empty list means the catalog is clean. `score` turns one eval run's event stream into a results row.

Run metadata gets logged, and the user's text must not be. So `RunMeta` has no field for it. It also rejects an `extra` key that spells a prompt name in any case or separator style, such as `prompt`, `userText`, `user-message`, or `raw_prompt`. Any key that is not ASCII is rejected too, which rules out look-alike letters and zero-width characters. `extra` accepts a mapping or `(key, value)` pairs of strings and is stored as a sorted tuple of pairs, so `dict(meta.extra)` gives a mapping back.

## Command line

Run these from the root of this repository.

```bash
export PYTHONPATH=skills/devex/local-development/agent-router/scripts
python3 -m router --help
echo "the user's turn" | python3 -m router route --tool cursor --proposal project-intro --reason 'new repo tour'
python3 -m router build
python3 -m router check
python3 -m router score --stream raw/run-1.jsonl --run-id run-1 --tool cursor
```

`route` reads the turn from stdin unless you pass `--turn`. `build` and `check` default to this folder, and `--root` points them elsewhere. `route` and `score` read `references/catalog.json` unless you pass `--catalog`.

`python3 -I` ignores `PYTHONPATH`. To check that the package needs nothing outside the standard library, add the path inside the interpreter instead:

```bash
python3 -I -c "import sys; sys.path.insert(0, 'skills/devex/local-development/agent-router/scripts'); import router"
```

## Checks

```bash
python3 -m unittest discover -s tests/agent-router -v
PYTHONPATH=skills/devex/local-development/agent-router/scripts python3 -m router check
```

The tests find the scripts directory on their own. A few test classes cover the eval harness that stays in Workiva/PTAI, and they skip themselves here.

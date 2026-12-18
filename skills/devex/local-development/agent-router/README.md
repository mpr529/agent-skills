# Agent router

The agent router picks the model for a developer's first prompt. It classifies the kind of work in the prompt into one class from a model table, returns the model that class runs on, and forwards the prompt unchanged. It never picks a skill, a playbook, or a subagent type.

The model table is [references/model-table.json](references/model-table.json). It is one per-kind-of-work table: each class lists its candidate models in preference order, and each candidate carries its effort tier, its family, a clearance flag, and a snapshot date. The loader accepts only cleared candidates from approved families, and it refuses `auto` and any slug that does not end in its effort tier. A class the table does not know falls back to `inherit`, which keeps the current model.

Owners: `@ryanburgett-wk` and `@Workiva/ai-enablement`, per `.github/CODEOWNERS`.

## Python

The runtime is Python 3.10 or newer, standard library only. Put `scripts/` on the path and import the package. The public surface is `router.__all__`: `check`, `load_table`, `route`, and `score`. Modules named `_*.py` are internal, and `tests/agent-router/test_public_surface.py` fails if code outside the router package or its tests imports one.

```python
from pathlib import Path

from router import check, load_table, route, score
from router.decision import Proposal, Turn

skill = Path("skills/devex/local-development/agent-router")
problems = check(skill)
table = load_table(skill / "references/model-table.json")
dispatch = route(Turn("the user's first prompt"), Proposal("hard-multi-file", "Multi-package move."), table)
print(dispatch.choice.model, dispatch.prompt)
```

`route` returns a `Dispatch`. Its `choice` holds the class, the model, the effort, and a `fallback` value of `none` or `unknown_class`. Its `prompt` is the turn, byte for byte. `Turn` rejects an empty turn.

`check` returns one problem string per way the committed table breaks its schema or clearance rules, so an empty list means the table is valid.

`score` turns one eval run's event stream into a results row. It reads the first completed `router route` tool call and takes the class and model it printed as the observation.

`RunMeta` has no field for the user's text, and it rejects non-ASCII `extra` keys and keys whose ASCII words match its `PROMPT_BEARING_KEYS` list (`prompt`, `prompts`, `usertext`, `userprompt`, `usermessage`, `message`, `messages`). That check is a key-name guard, not a general content filter; `to_tsv` writes only the fixed `COLUMNS` list.

## Model picks and clearance

The committed table records the 2026-12-11 Cursor model picks and their fallback order:

- `everyday-edit`: `gemini-4-neon-medium`, fallback `claude-opus-5-5-medium`
- `hard-multi-file`: `gemini-4-neon-high`, fallbacks `gemini-4-neon-xhigh` and `claude-opus-5-5-xhigh`
- `bulk-subagent`: `claude-haiku-5-5-thinking-xhigh`, fallback `claude-haiku-5-5-thinking-max`
- `long-autonomous`: `claude-opus-5-5-max`

Clearance: AI Enablement sign-off for the `gemini-4` and `claude-5.5` families on 2026-12-11 was reported by Ryan Burgett, with no written record linked yet. The Approved AI Tooling Inventory (Confluence PTAI page 508335876, https://wiki.atl.workiva.net/spaces/PTAI/pages/508335876, last checked 2026-12-02) does not list these model versions yet.

Cursor note: while a personal Anthropic or Google API key is enabled in Cursor, subagents silently keep the parent model, and a personal Google key also removes Gemini models from the Task tool list. Turn personal API keys off for sessions that need per-subagent models.

## Command line

Run these from the skill's `scripts` directory.

```bash
cd skills/devex/local-development/agent-router/scripts
python3 -m router check
python3 -m router route --turn-file '<tmp-dir>/turn.txt' --proposal-file '<tmp-dir>/proposal.json'
```

`route` requires `--turn-file` (the user's turn, verbatim) and `--proposal-file` (a JSON object with exact keys `class` and `reason`). Passing all model-chosen and user-supplied text via files keeps untrusted content out of shell syntax. It validates `class` as a lowercase kebab-case class ID, prints one JSON line with `work_class`, `model`, `effort`, `fallback`, `reason`, and `prompt`, and exits 1 when the turn is empty, an input is not UTF-8 or unreadable, the proposal JSON or `class` is malformed, or the table fails to load.

`check` reads `references/model-table.json` under `--root`, which defaults to this folder.

## Checks

From the repository root:

```bash
python3 -m unittest discover -s tests/agent-router -v
```

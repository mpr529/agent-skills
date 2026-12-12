# Cursor Adapter

Use this reference when you want to run the built-in Cursor adapter instead of the generic backend.

## What the adapter does

- Uses `cursor-agent` as the execution engine.
- Injects temporary test skills under `.cursor/skills/<temp-skill>/SKILL.md`.
- Detects trigger events from Cursor's `tool_call.readToolCall` stream output.
- Uses `cursor-agent` as the default description improver command.

## Requirements

- `cursor-agent` must be installed and available on `PATH`.
- The workspace must already be trusted in Cursor. Headless `cursor-agent` runs fail in an untrusted workspace. To trust it for these runs only, add `--trust-workspace`, which passes `--trust` to `cursor-agent`. Use it only for a workspace whose contents you trust: headless `cursor-agent` has full tool access, including shell commands and file writes.
- The project root must be the workspace where Cursor should discover `.cursor/skills/`.
- Commands run without a shell. Custom `--eval-command` and `--improver-command` templates are split into arguments and each placeholder fills exactly one argument, so pipes, redirection and `VAR=value` prefixes do not work; put them in a wrapper script instead.

## Minimum command

Run the full trigger-optimization loop:

```bash
python -m scripts.run_loop \
  --eval-set /absolute/path/to/evals.json \
  --skill-path /absolute/path/to/your-skill \
  --backend cursor \
  --project-root /absolute/path/to/workspace
```

## Common options

Use a specific model:

```bash
python -m scripts.run_loop \
  --eval-set /absolute/path/to/evals.json \
  --skill-path /absolute/path/to/your-skill \
  --backend cursor \
  --project-root /absolute/path/to/workspace \
  --model gpt-5
```

Save outputs to a results directory:

```bash
python -m scripts.run_loop \
  --eval-set /absolute/path/to/evals.json \
  --skill-path /absolute/path/to/your-skill \
  --backend cursor \
  --project-root /absolute/path/to/workspace \
  --results-dir /absolute/path/to/results
```

Disable the live HTML report:

```bash
python -m scripts.run_loop \
  --eval-set /absolute/path/to/evals.json \
  --skill-path /absolute/path/to/your-skill \
  --backend cursor \
  --project-root /absolute/path/to/workspace \
  --report none
```

## Run only trigger evaluation

Use this to test whether the current skill description triggers correctly without running the improvement loop:

```bash
python -m scripts.run_eval \
  --eval-set /absolute/path/to/evals.json \
  --skill-path /absolute/path/to/your-skill \
  --backend cursor \
  --project-root /absolute/path/to/workspace \
  --runs-per-query 3
```

## Run only description improvement

Use this when you already have `eval-results.json` from `run_eval` and want Cursor to rewrite the description:

```bash
python -m scripts.improve_description \
  --eval-results /absolute/path/to/eval-results.json \
  --skill-path /absolute/path/to/your-skill \
  --project-root /absolute/path/to/workspace \
  --assistant-label "Cursor Agent" \
  --improver-command "cursor-agent -p --output-format text {trust_arg} --workspace {project_root} {model_arg}"
```

## Expected layout

The adapter expects Cursor-style skill folders, not Claude-style single markdown files:

```text
.cursor/skills/my-skill/SKILL.md
```

During evaluation, the adapter creates temporary sibling folders under `.cursor/skills/` and removes them after each run.

## Troubleshooting

If trigger rate is `0.0` unexpectedly:

- Check that `cursor-agent --help` works in the same shell.
- Check that `--project-root` points to the workspace where `.cursor/skills/` should live.
- Check that the skill path points to a directory containing `SKILL.md`, not to a standalone markdown file.
- Re-run with `--runs-per-query 1 --verbose` first to shorten the feedback loop.

If description improvement fails:

- Confirm that `cursor-agent -p` works non-interactively in the current shell.
- Add `--model <model-id>` only if that model is available to your Cursor account.
- If needed, override the default improver command with `--improver-command`.

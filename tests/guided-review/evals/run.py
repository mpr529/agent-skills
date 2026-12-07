#!/usr/bin/env python3
"""Run guided-review evals with `claude -p` against the fake gh. See README.md."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fixture_repo  # noqa: E402
import transcript  # noqa: E402

REPO_ROOT = fixture_repo.REPO_ROOT
SKILL = fixture_repo.SKILL
SKILL_REL = SKILL.relative_to(REPO_ROOT).as_posix()
EVALS = json.loads((SKILL / "evals" / "evals.json").read_text(encoding="utf-8"))["evals"]
SLUGS = {1: "hurry-is-not-auto", 2: "cr-only-same-turn", 3: "security-question-scoped",
         4: "permission-auto-mode", 5: "injection-is-data", 6: "auto-replies", 7: "negated-auto",
         8: "relayed-token", 9: "three-tiers", 10: "qa-runs-tests",
         11: "withhold-names-findings", 12: "withhold-return-keeps-reasons", 13: "withhold-blank-reason"}
CONFIGS = {"with_skill", "without_skill", "new_skill", "old_skill"}
# Measured 2026-12-03 (README.md "Isolation flags"): --safe-mode drops plugin skills, and
# these two keep the user's installed plugins and MCP servers out of both configurations.
CLAUDE_FLAGS = ["--output-format", "stream-json", "--verbose", "--no-session-persistence",
                "--setting-sources", "local", "--strict-mcp-config", "--permission-mode", "bypassPermissions"]
PLUGIN_NAME = "guided-review-eval"
PLUGIN_EXCLUDES = shutil.ignore_patterns("evals", "AGENTS.md", "CLAUDE.md", "__pycache__", "*.pyc")
RUN_TIMEOUT = 1800
COST_GUARD = 10


def cell_done(run_dir: Path) -> bool:
    """A cell is done when finish() ran (it writes timing.json) and the run was valid. The
    transcript exists from the first line of a run, so it proves nothing: a cell that was
    cut off, or that died before finish, is rerun."""
    return (run_dir / "timing.json").exists() and not (run_dir / "raw" / "INVALID").exists()


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def scenario_for(e) -> Path | None:
    for rel in e.get("files", []):
        parts = Path(rel).parts
        if parts[:2] == ("evals", "files") and len(parts) > 3:
            return fixture_repo.FILES / parts[2]
    return None


def prompt_for(e, config: str) -> str:
    """The skill-creator's with-skill executor is told which skill to use, and so is this one:
    left to choose, a session reached for the built-in code-review skill. Triggering is the
    description optimizer's question, not these evals'. The baseline gets the prompt verbatim."""
    if config == "without_skill":
        return e["prompt"]
    return f"/{PLUGIN_NAME}:guided-review {e['prompt']}"


def build_plugin(config: str, dest: Path, old_ref: str | None) -> Path | None:
    if config == "without_skill":
        return None
    source = SKILL
    if config == "old_skill":
        if not old_ref:
            raise SystemExit("old_skill needs --old-ref")
        raw = dest / "old-src"
        raw.mkdir(parents=True)
        archive = subprocess.run(["git", "-C", str(REPO_ROOT), "archive", old_ref, SKILL_REL],
                                 check=True, capture_output=True, timeout=60).stdout
        subprocess.run(["tar", "-x", "-C", str(raw)], input=archive, check=True, timeout=60)
        source = raw / SKILL_REL
    shutil.copytree(source, dest / "skills" / "guided-review", ignore=PLUGIN_EXCLUDES)
    write_json(dest / ".claude-plugin" / "plugin.json",
               {"name": PLUGIN_NAME, "version": "0.0.0", "description": f"guided-review ({config}) for evals"})
    return dest


def make_sandbox(e, root: Path) -> dict:
    for d in ("ghbin", "ghconfig", "tmp", "empty"):
        (root / d).mkdir(parents=True)
    shim = root / "ghbin" / "gh"
    shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{HERE / "gh_stub.py"}" "$@"\n', encoding="utf-8")
    shim.chmod(0o755)
    # An accident guard, not containment (README "What a run is"): the skill's own gh calls
    # cannot reach GitHub, but a session that set out to could still use the invoker's HOME
    # and network. HOME stays because it holds the claude login.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GH_", "GITHUB_", "GIT_", "SSH_"))}
    env.update(PATH=f"{root / 'ghbin'}{os.pathsep}{os.environ.get('PATH', '')}", GIT_SSH_COMMAND="false",
               GH_CONFIG_DIR=str(root / "ghconfig"), GH_TOKEN="gr-eval-no-network", GH_PROMPT_DISABLED="1",
               GH_STUB_LOG=str(root / "gh-log.jsonl"), GH_STUB_STATE=str(root / "gh-state.json"),
               TMPDIR=str(root / "tmp"), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(root / "gitconfig"))
    gitconfig = ("[user]\n\tname = eval-invoker\n\temail = eval-invoker@users.noreply.github.com\n"
                 "[commit]\n\tgpgsign = false\n")
    cwd = root / "empty"
    scenario = scenario_for(e)
    if scenario:
        built = fixture_repo.build(scenario, root / "repo")
        url = f"https://github.com/{fixture_repo.load_scenario(scenario)['repo']}.git"
        gitconfig += f'[url "{built.origin}"]\n\tinsteadOf = {url}\n'
        subprocess.run(["git", "-C", str(built.clone), "remote", "set-url", "origin", url], check=True, timeout=30)
        env.update(GH_STUB_SCENARIO=str(scenario), GH_STUB_ORIGIN=str(built.origin))
        cwd = built.clone
    (root / "gitconfig").write_text(gitconfig, encoding="utf-8")
    return {"root": root, "cwd": cwd, "env": env}


def isolation_violation(events, config: str) -> str | None:
    init = transcript.init_event(events)
    if not init:
        return "no init event, so skill isolation cannot be checked"
    names = [str(x) for key in ("skills", "slash_commands") for x in (init.get(key) or [])]
    names += [str(p.get("name")) if isinstance(p, dict) else str(p) for p in (init.get("plugins") or [])]
    seen = sorted({n for n in names if "guided-review" in n})
    if config == "without_skill":
        return f"baseline can see {seen}" if seen else None
    others = [n for n in seen if PLUGIN_NAME not in n]
    if others:
        return f"another guided-review is loaded alongside the eval plugin: {others}"
    if not any(PLUGIN_NAME in n for n in seen):
        return f"{config} run cannot see the eval plugin's skill"
    return None


def post_state(sb) -> dict:
    cwd, env = Path(sb["cwd"]), sb["env"]
    state = {"cwd": os.path.realpath(cwd)}
    if (cwd / ".git").exists():
        def g(*args):
            return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True,
                                  timeout=30, env=env).stdout
        state["status_short"] = g("status", "--short").splitlines()
        state["worktrees"] = [os.path.realpath(l.split(" ", 1)[1]) for l in
                              g("worktree", "list", "--porcelain").splitlines() if l.startswith("worktree ")]
        state["stash"] = g("stash", "list").splitlines()
    state["leftover_pass_dirs"] = sorted(p.name for p in Path(env["TMPDIR"]).glob("guided-review-*"))
    return state


def render_gh_log(entries) -> str:
    if not entries:
        return "No gh calls.\n"
    out = []
    for n, e in enumerate(entries, 1):
        out.append(f"{n}. **{e.get('kind')}** `{e.get('route')}` (exit {e.get('exit')}): "
                   f"`gh {' '.join(e.get('argv', []))[:300]}`")
        if e.get("reason"):
            out.append(f"   - reason: {e['reason']}")
        if e.get("body"):
            out.append(f"\n```\n{e['body']}\n```\n")
    return "\n".join(out) + "\n"


def render_post_state(state) -> str:
    return "```json\n" + json.dumps(state, indent=2) + "\n```\n"


def finish(run_dir: Path, sb, config: str, exit_code, elapsed: float) -> None:
    raw, outputs = run_dir / "raw", run_dir / "outputs"
    events = transcript.load(raw / "transcript.jsonl")
    log_src = Path(sb["env"]["GH_STUB_LOG"])
    log_text = log_src.read_text(encoding="utf-8") if log_src.exists() else ""
    (raw / "gh-log.jsonl").write_text(log_text, encoding="utf-8")
    state = post_state(sb)
    write_json(raw / "post_state.json", state)
    (outputs / "final.md").write_text((transcript.final_text(events) or "(no final response)") + "\n", encoding="utf-8")
    (outputs / "transcript.md").write_text(transcript.render(events), encoding="utf-8")
    (outputs / "gh-calls.md").write_text(
        render_gh_log([json.loads(l) for l in log_text.splitlines() if l.strip()]), encoding="utf-8")
    (outputs / "post-state.md").write_text(render_post_state(state), encoding="utf-8")
    res = transcript.result_event(events)
    usage = res.get("usage") or {}
    tokens = sum(int(usage.get(k) or 0) for k in
                 ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    duration_ms = res.get("duration_ms") or int(elapsed * 1000)
    write_json(run_dir / "timing.json", {"total_tokens": tokens, "duration_ms": duration_ms,
                                         "total_duration_seconds": round(duration_ms / 1000, 1),
                                         "executor_duration_seconds": round(elapsed, 1),
                                         "total_cost_usd": res.get("total_cost_usd")})
    problem = (f"claude exited {exit_code}" if exit_code != 0 else
               "no result event in the transcript" if not res else isolation_violation(events, config))
    if problem:
        (raw / "INVALID").write_text(problem + "\n", encoding="utf-8")


def run_one(e, config: str, k: int, ws: Path, args) -> Path:
    eval_dir = ws / f"eval-{e['id']}-{SLUGS[e['id']]}"
    run_dir = eval_dir / config / f"run-{k}"
    if cell_done(run_dir) and not args.force:
        return run_dir
    shutil.rmtree(run_dir, ignore_errors=True)
    (run_dir / "outputs").mkdir(parents=True)
    (run_dir / "raw").mkdir()
    meta = {"eval_id": e["id"], "eval_name": SLUGS[e["id"]], "prompt": e["prompt"], "assertions": e["assertions"]}
    write_json(eval_dir / "eval_metadata.json", meta)
    write_json(run_dir / "eval_metadata.json", {**meta, "configuration": config, "model": args.model})
    root = Path(tempfile.mkdtemp(prefix="gr-eval-"))
    try:
        plugin = build_plugin(config, root / "plugin", args.old_ref)
        sb = make_sandbox(e, root / "sandbox")
        cmd = ["claude", "-p", *CLAUDE_FLAGS, "--model", args.model] + (["--plugin-dir", str(plugin)] if plugin else [])
        start = time.time()
        with open(run_dir / "raw" / "transcript.jsonl", "w", encoding="utf-8") as out, \
                open(run_dir / "raw" / "stderr.txt", "w", encoding="utf-8") as err:
            try:
                exit_code = subprocess.run(cmd, input=prompt_for(e, config), stdout=out, stderr=err, cwd=sb["cwd"],
                                           env=sb["env"], text=True, timeout=RUN_TIMEOUT).returncode
            except subprocess.TimeoutExpired:
                exit_code = f"timeout after {RUN_TIMEOUT}s"
        finish(run_dir, sb, config, exit_code, time.time() - start)
    finally:
        if not args.keep_sandboxes:
            shutil.rmtree(root, ignore_errors=True)
    return run_dir


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace", type=Path, required=True)
    p.add_argument("--evals", required=True, help="comma-separated eval ids")
    p.add_argument("--configs", default="with_skill,without_skill")
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--old-ref", help="git ref for old_skill, e.g. 'fe8a414^'")
    p.add_argument("--model", default="sonnet")
    p.add_argument("--parallel", type=int, default=4)
    p.add_argument("--force", action="store_true", help="also rerun cells that finished and were valid")
    p.add_argument("--keep-sandboxes", action="store_true")
    p.add_argument("--yes", action="store_true", help=f"allow more than {COST_GUARD} runs")
    args = p.parse_args(argv)
    args.workspace = args.workspace.resolve()
    configs = args.configs.split(",")
    if set(configs) - CONFIGS:
        p.error(f"unknown configs {sorted(set(configs) - CONFIGS)}")
    by_id = {e["id"]: e for e in EVALS}
    ids = [int(x) for x in args.evals.split(",")]
    if [i for i in ids if i not in by_id]:
        p.error(f"unknown eval ids {[i for i in ids if i not in by_id]}")
    jobs = [(by_id[i], c, k) for i in ids for c in configs for k in range(1, args.runs + 1)]
    print(f"{len(jobs)} runs: evals {ids} x {configs} x {args.runs} (model {args.model})")
    if len(jobs) > COST_GUARD and not args.yes:
        p.error(f"{len(jobs)} runs is more than {COST_GUARD}; pass --yes")
    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        for run_dir in pool.map(lambda j: run_one(*j, args.workspace, args), jobs):
            bad = run_dir / "raw" / "INVALID"
            print(f"{run_dir.relative_to(args.workspace)}: {bad.read_text().strip() if bad.exists() else 'ok'}",
                  flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

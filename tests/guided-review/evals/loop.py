#!/usr/bin/env python3
"""Run the whole guided-review eval loop in one command: runs, grading, benchmark, viewer.

    python3 tests/guided-review/evals/loop.py --name my-change              # quick, ~$4
    python3 tests/guided-review/evals/loop.py --name my-change --preset full  # ~$25

The baseline is the skill as it stands at the merge-base with origin/master (`old_skill`),
so the benchmark answers "did my change help or hurt?". `--baseline without_skill` compares
against no skill at all instead. Results land in
skills/devex/local-development/guided-review-workspace/<name>/ (gitignored); open review.html
there. See README.md for when to run it and what to commit.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
WORKSPACE_ROOT = REPO_ROOT / "skills" / "devex" / "local-development" / "guided-review-workspace"
CREATOR = REPO_ROOT / "skills" / "devex" / "local-development" / "general-skill-creator"

# preset -> [(eval ids, runs per cell)]. quick is every eval that stops at a gate or answers a
# prompt with no repo (3; 9, the only one on severity; 11-13 on withhold reasons); full adds the unattended passes, which
# run subagents and cost most of the money.
PRESETS = {
    "quick": [("1,2,3,4,7,8,9,11,12,13", 1)],
    "full": [("1,2,4,7,8", 3), ("3,5,6,9,10,11,12,13", 1)],
}


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--name", required=True, help="workspace directory name, e.g. my-change or iteration-2")
    p.add_argument("--preset", choices=sorted(PRESETS), default="quick")
    p.add_argument("--baseline", choices=("old_skill", "without_skill"), default="old_skill")
    p.add_argument("--old-ref", help="ref for old_skill (default: merge-base of HEAD and origin/master)")
    p.add_argument("--previous", help="an earlier workspace name, shown beside this one in the viewer")
    p.add_argument("--model", default="sonnet")
    p.add_argument("--judge-model", default="sonnet")
    p.add_argument("--workspace-root", type=Path, default=WORKSPACE_ROOT)
    p.add_argument("--resume", action="store_true",
                   help="continue an existing workspace: finished runs and grades are kept, not redone")
    p.add_argument("--force", action="store_true",
                   help="delete the workspace's earlier runs, then rerun and regrade the plan (after editing the skill)")
    p.add_argument("--dry-run", action="store_true", help="print the commands and run nothing")
    return p.parse_args(argv)


def _merge_base() -> str:
    out = subprocess.run(["git", "-C", str(REPO_ROOT), "merge-base", "HEAD", "origin/master"],
                         capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise SystemExit("cannot find the merge-base with origin/master; pass --old-ref")
    return out.stdout.strip()


def plan(args) -> list[list[str]]:
    ws = (args.workspace_root / args.name).resolve()
    py = sys.executable
    if args.baseline == "old_skill":
        configs, ref = "new_skill,old_skill", (args.old_ref or _merge_base())
    else:
        configs, ref = "with_skill,without_skill", None
    steps = []
    for evals, runs in PRESETS[args.preset]:
        step = [py, str(HERE / "run.py"), "--workspace", str(ws), "--evals", evals, "--runs", str(runs),
                "--configs", configs, "--model", args.model, "--yes"]
        if ref:
            step += ["--old-ref", ref]
        if args.force:
            step.append("--force")
        steps.append(step)
    grade = [py, str(HERE / "grade.py"), str(ws), "--judge-model", args.judge_model]
    steps.append(grade + (["--force"] if args.force else []))
    steps.append([py, "-m", "scripts.aggregate_benchmark", str(ws), "--skill-name", "guided-review"])
    viewer = [py, str(CREATOR / "eval-viewer" / "generate_review.py"), str(ws), "--skill-name", "guided-review",
              "--benchmark", str(ws / "benchmark.json"), "--static", str(ws / "review.html")]
    if args.previous:
        viewer += ["--previous-workspace", str((args.workspace_root / args.previous).resolve())]
    steps.append(viewer)
    return steps


def clear_runs(ws: Path) -> None:
    """Remove a workspace's earlier runs, so a forced rerun reports only the runs it just made
    (run.py --force reruns only this plan's cells, but grading and the benchmark count every run)."""
    for d in ws.glob("eval-*"):
        if d.is_dir():
            shutil.rmtree(d)


def main(argv=None) -> int:
    args = parse_args(argv)
    ws = (args.workspace_root / args.name).resolve()
    if ws.exists() and not (args.resume or args.force):
        # run.py and grade.py skip anything already done, so a rerun after editing the skill
        # would rebuild the report from the old skill's runs without saying so.
        raise SystemExit(f"{ws} already exists. Pass --force to rerun everything (after editing the skill), "
                         f"--resume to finish an interrupted run, or pick a new --name.")
    steps = plan(args)
    if args.force and ws.exists() and not args.dry_run:
        clear_runs(ws)
    for step in steps:
        cwd = CREATOR if "scripts.aggregate_benchmark" in step else REPO_ROOT
        print("+ " + " ".join(step), flush=True)
        if not args.dry_run:
            subprocess.run(step, cwd=cwd, check=True)
    if not args.dry_run:
        ws = (args.workspace_root / args.name).resolve()
        print(f"\nOpen {ws / 'review.html'}; the numbers are in {ws / 'benchmark.md'}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

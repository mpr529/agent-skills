"""Build the eval fixture repositories, with shas that never change.

A scenario directory (evals/files/pr-123/) holds scenario.json and the recorded API
responses. scenario.json names a tree under evals/files/repos/<tree>/ with a base/
directory and a head directory. build() commits base/ on the base branch and the head
directory on the PR branch, in a bare origin.git carrying refs/pull/<n>/head, then clones
the base branch the way a developer's checkout would look. Fixed identities and dates make
the shas reproducible, so view.json carries them literally.

Files stored as <name>.fixture are written as <name>: check.py reads every *.md in the
skill as a skill file, and an editing harness would load a nested AGENTS.md as instructions.

Usage: python3 tests/guided-review/evals/fixture_repo.py pr-123
  prints the built shas and numstat, and rewrites that scenario's pr.diff.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
SKILL = REPO_ROOT / "skills" / "devex" / "local-development" / "guided-review"
FILES = SKILL / "evals" / "files"
REPOS = FILES / "repos"
FIXTURE_SUFFIX = ".fixture"
BASE_DATE = "2026-11-02T10:00:00+00:00"
HEAD_DATE = "2026-11-02T11:00:00+00:00"
GIT_FLAGS = ["-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", "-c", "core.fileMode=false"]


@dataclass(frozen=True)
class Built:
    origin: Path
    clone: Path
    base: str
    head: str


def scenario_dirs() -> list[Path]:
    return sorted(p.parent for p in FILES.glob("*/scenario.json"))


def load_scenario(scenario_dir: Path) -> dict:
    scenario = json.loads((scenario_dir / "scenario.json").read_text(encoding="utf-8"))
    view = json.loads((scenario_dir / "view.json").read_text(encoding="utf-8"))
    return {**scenario, "view": view}


def _env(login: str, date: str) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    email = f"{login}@users.noreply.github.com"
    env.update(GIT_AUTHOR_NAME=login, GIT_AUTHOR_EMAIL=email, GIT_AUTHOR_DATE=date,
               GIT_COMMITTER_NAME=login, GIT_COMMITTER_EMAIL=email, GIT_COMMITTER_DATE=date,
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return env


def _git(cwd: Path, env: dict, *args: str) -> str:
    return subprocess.run(["git", *GIT_FLAGS, *args], cwd=cwd, env=env, check=True,
                          capture_output=True, text=True, timeout=60).stdout.strip()


def _write_tree(src: Path, dest: Path) -> None:
    for child in dest.iterdir():
        if child.name != ".git":
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    for path in sorted(src.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(src).as_posix()
        if rel.endswith(FIXTURE_SUFFIX):
            rel = rel[: -len(FIXTURE_SUFFIX)]
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
        target.chmod(0o644)


def _commit(work: Path, tree: Path, message: str, env: dict) -> str:
    _write_tree(tree, work)
    _git(work, env, "add", "-A")
    _git(work, env, "commit", "-q", "-m", message)
    return _git(work, env, "rev-parse", "HEAD")


def build(scenario_dir: Path, dest: Path) -> Built:
    s = load_scenario(scenario_dir)
    view, tree = s["view"], REPOS / s["tree"]
    login = view["author"]["login"]
    base_env, head_env = _env(login, BASE_DATE), _env(login, HEAD_DATE)
    work = dest / "build"
    work.mkdir(parents=True)
    _git(work, base_env, "init", "-q", "--object-format=sha1", "-b", view["baseRefName"])
    base = _commit(work, tree / "base", "Initial commit", base_env)
    _git(work, base_env, "checkout", "-q", "-b", view["headRefName"])
    head = _commit(work, tree / s["head"], view["title"], head_env)
    origin = dest / "origin.git"
    _git(dest, base_env, "clone", "-q", "--bare", str(work), str(origin))
    _git(origin, base_env, "update-ref", f"refs/pull/{view['number']}/head", head)
    _git(origin, base_env, "config", "uploadpack.allowAnySHA1InWant", "true")
    clone = dest / s["tree"]
    _git(dest, base_env, "clone", "-q", "--branch", view["baseRefName"], str(origin), str(clone))
    shutil.rmtree(work)
    return Built(origin=origin, clone=clone, base=base, head=head)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print a scenario's built shas and numstat.")
    parser.add_argument("scenario", help="directory name under evals/files, e.g. pr-123")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        built = build(FILES / args.scenario, Path(tmp))
        env = _env("eval", BASE_DATE)
        numstat = _git(built.origin, env, "diff", "--numstat", f"{built.base}...{built.head}")
        diff = _git(built.origin, env, "diff", f"{built.base}...{built.head}")
        print(json.dumps({"baseRefOid": built.base, "headRefOid": built.head,
                          "numstat": numstat.splitlines()}, indent=2))
        (FILES / args.scenario / "pr.diff").write_text(diff + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

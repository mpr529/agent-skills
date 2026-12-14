#!/usr/bin/env python3
"""Validates the optional per-plugin `version:` in marketplace.yaml.

Always checks that every `version:` is valid semver. With `--base <ref>` it also
compares against the base branch with `git diff` and fails when, for a plugin that
declares a version:

  * the version is lower than on the base, or was removed, or
  * the plugin's skill/agent files (or its skill list) changed and the version did not.

A plugin with no `version:` on either side is not checked. Files under `evals/`,
Python bytecode and `AGENTS.md`/`CLAUDE.md` are not published, so changing them does not require a bump.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = "marketplace.yaml"

SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+[0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*)?$"
)


def parse_semver(value):
    """Return a sortable precedence key for a semver string, or None if invalid."""
    match = SEMVER.match(value) if isinstance(value, str) else None
    if not match:
        return None
    major, minor, patch, pre = match.groups()
    # A release outranks any prerelease of the same version; numeric identifiers
    # rank below alphanumeric ones.
    pre_key = (1,) if pre is None else (
        0,
        tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split(".")),
    )
    return (int(major), int(minor), int(patch), pre_key)


def git(*args):
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout


def load_plugins(text):
    plugins = (yaml.safe_load(text) or {}).get("plugins") or {}
    return {key: block or {} for key, block in plugins.items()}


def content_paths(block):
    return sorted(
        f"skills/{p}" for p in (block.get("skills") or []) + (block.get("agents") or [])
    )


def is_published(path):
    return (
        "/evals/" not in path
        and "/__pycache__/" not in path
        and not path.endswith(".pyc")
        and Path(path).name not in ("AGENTS.md", "CLAUDE.md")
    )


def touches(path, entry):
    return path == entry or path.startswith(entry + "/")


def check_semver(plugins):
    errors = []
    for key, block in plugins.items():
        if "version" in block and parse_semver(block["version"]) is None:
            errors.append(
                f"{key}: version {block['version']!r} is not valid semver (expected MAJOR.MINOR.PATCH)"
            )
    return errors


def check_against_base(head, base, changed_files):
    errors = []
    for key, block in head.items():
        old = base.get(key)
        if old is None or ("version" not in block and "version" not in old):
            continue
        if "version" not in block:
            errors.append(f"{key}: version was removed; it was {old['version']} on the base")
            continue
        new_key = parse_semver(block["version"])
        old_key = parse_semver(old.get("version")) if "version" in old else None
        if new_key is None:
            continue
        if old_key is not None and new_key < old_key:
            errors.append(
                f"{key}: version {block['version']} is lower than {old['version']} on the base"
            )
            continue
        if old_key is not None and new_key == old_key:
            old_paths, new_paths = content_paths(old), content_paths(block)
            changed = sorted(
                f
                for f in changed_files
                if is_published(f) and any(touches(f, e) for e in set(old_paths) | set(new_paths))
            )
            if old_paths != new_paths:
                changed.append(f"{MANIFEST} (skills/agents list)")
            if changed:
                shown = ", ".join(changed[:5]) + (f" and {len(changed) - 5} more" if len(changed) > 5 else "")
                errors.append(
                    f"{key}: content changed but version is still {block['version']}; "
                    f"bump it in {MANIFEST}. Changed: {shown}"
                )
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", help="base ref (for example origin/master) to diff against")
    args = parser.parse_args()

    head = load_plugins((ROOT / MANIFEST).read_text())
    errors = check_semver(head)

    if args.base:
        try:
            merge_base = git("merge-base", args.base, "HEAD").strip()
        except subprocess.CalledProcessError:
            print(
                f"Cannot compare against base {args.base!r}: it is missing or shares no history "
                "with HEAD. Fetch the base ref with full history (for example checkout "
                "fetch-depth: 0).",
                file=sys.stderr,
            )
            return 1
        base_has_manifest = subprocess.run(
            ["git", "cat-file", "-e", f"{merge_base}:{MANIFEST}"], cwd=ROOT, capture_output=True
        ).returncode == 0
        try:
            base = load_plugins(git("show", f"{merge_base}:{MANIFEST}")) if base_has_manifest else {}
        except (subprocess.CalledProcessError, yaml.YAMLError) as exc:
            print(f"Cannot read {MANIFEST} at merge-base {merge_base[:12]}: {exc}", file=sys.stderr)
            return 1
        # --no-renames lists a moved file as a delete plus an add, so moving a file out
        # of a plugin's paths still counts as a change to that plugin.
        changed = git("diff", "--name-only", "--no-renames", merge_base, "HEAD").splitlines()
        errors += check_against_base(head, base, changed)

    if args.base:
        for key in sorted(set(base) - set(head)):
            if "version" in base[key]:
                print(
                    f"Notice: plugin {key!r} (version {base[key]['version']}) is gone from {MANIFEST}. "
                    "Removal is allowed; a renamed key is indistinguishable from a removal plus a new plugin.",
                    file=sys.stderr,
                )

    if errors:
        print("Plugin version check failed:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    versioned = sum("version" in block for block in head.values())
    print(f"Plugin version check passed ({versioned} of {len(head)} plugins declare a version).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

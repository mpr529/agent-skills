#!/usr/bin/env python3
"""Verify aviary.yaml exclude patterns using gha-security-scanner walk semantics.

Mirrors Workiva/gha-security-scanner/src/main.ts: paths are repo-relative;
each exclude entry is a JavaScript regex tested with RegExp.test() against
directory paths (with trailing slash) and file paths.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("Install PyYAML: pip install pyyaml", file=sys.stderr)
    sys.exit(1)

REPO_ROOT = Path(__file__).resolve().parents[2]
AVIARY = REPO_ROOT / "aviary.yaml"

# Representative paths that must be excluded vs scanned.
EXPECTED_EXCLUDED = [
    "skills/engineering/frontend/add-analytics/evals/evals.json",
    "skills/engineering/frontend/add-analytics/evals/files/cli/src/index.ts",
    "skills/devex/local-development/bedrock-inference-profile/evals/evals.json",
    "skills/devex/local-development/fetch-quality-docs/evals/evals.json",
]

EXPECTED_SCANNED = [
    "skills/engineering/frontend/add-analytics/SKILL.md",
    "skills/devex/local-development/general-skill-creator/SKILL.md",
    "marketplace.yaml",
    "package.json",
]


def load_excludes() -> list[re.Pattern[str]]:
    with AVIARY.open(encoding="utf-8") as f:
        config = yaml.safe_load(f)
    patterns = config.get("exclude") or []
    return [re.compile(p) for p in patterns]


def walk_excluded(root: Path, excludes: list[re.Pattern[str]]) -> set[str]:
    """Return repo-relative paths that gha-security-scanner would exclude."""
    excluded: set[str] = set()

    def walk(directory: Path) -> None:
        for entry in sorted(directory.iterdir()):
            rel = entry.relative_to(root).as_posix()
            if entry.is_dir():
                path_for_match = f"{rel}/"
                if any(p.search(path_for_match) for p in excludes):
                    excluded.add(path_for_match)
                    continue
                walk(entry)
            else:
                if any(p.search(rel) for p in excludes):
                    excluded.add(rel)

    walk(root)
    return excluded


def main() -> int:
    if not AVIARY.is_file():
        print(f"ERROR: missing {AVIARY}", file=sys.stderr)
        return 1

    excludes = load_excludes()
    print(f"Loaded {len(excludes)} exclude pattern(s) from {AVIARY.name}:")
    for p in excludes:
        print(f"  - {p.pattern}")

    all_excluded = walk_excluded(REPO_ROOT, excludes)
    evals_excluded = sorted(p for p in all_excluded if "/evals/" in p or p.startswith("evals/"))

    print(f"\nExcluded paths under evals/ ({len(evals_excluded)} total):")
    for path in evals_excluded[:20]:
        print(f"  {path}")
    if len(evals_excluded) > 20:
        print(f"  ... and {len(evals_excluded) - 20} more")

    errors: list[str] = []
    for path in EXPECTED_EXCLUDED:
        if path not in all_excluded and not any(
            path.startswith(p) for p in all_excluded if p.endswith("/")
        ):
            # File may be covered by an excluded parent directory.
            parent_excluded = any(
                path.startswith(p) for p in all_excluded if p.endswith("/")
            )
            if not parent_excluded:
                errors.append(f"Expected excluded but scanned: {path}")

    for path in EXPECTED_SCANNED:
        if path in all_excluded:
            errors.append(f"Expected scanned but excluded: {path}")

    if errors:
        print("\nFAIL:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("\nPASS: evals/ fixtures excluded; production skill content still scanned.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

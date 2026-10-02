#!/usr/bin/env python3
"""Run a command with a minimal environment: only allowlisted secrets.

Usage:
    withenv.py <env-file> <NAME,NAME,...> -- <command> [args...]

Reads KEY=VALUE lines from <env-file> (optional `export ` prefix, optional
surrounding quotes; the value is everything after the first `=`), keeps only
the names in the allowlist, and runs the command with just PATH/HOME/LANG
plus those names and a fresh QA_RUN_ID. The file is parsed, never sourced, so
nothing else in it (and nothing else in the caller's environment, e.g. cloud
credentials) reaches the check runner.
"""

import os
import subprocess
import sys
import time


def load(path: str, allow: set[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    with open(os.path.expanduser(path)) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            line = line.removeprefix("export ").lstrip()
            key, _, val = line.partition("=")
            key = key.strip()
            if key not in allow:
                continue
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
                val = val[1:-1]
            out[key] = val
    return out


def main() -> int:
    if len(sys.argv) < 5 or sys.argv[3] != "--":
        print(__doc__, file=sys.stderr)
        return 2
    allow = {n for n in sys.argv[2].split(",") if n}
    try:
        secrets = load(sys.argv[1], allow)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "LC_ALL") if k in os.environ}
    env.update(secrets)
    env["QA_RUN_ID"] = os.environ.get("QA_RUN_ID") or str(int(time.time()))
    cmd = sys.argv[4:]
    try:
        # List argv, no shell; the child gets only the minimal env built above.
        rc = subprocess.run(cmd, env=env, check=False).returncode
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 127
    return rc if rc >= 0 else 128 - rc


if __name__ == "__main__":
    sys.exit(main())

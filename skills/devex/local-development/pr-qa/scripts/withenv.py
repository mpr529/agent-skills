#!/usr/bin/env python3
"""Run a command with a minimal environment: only allowlisted secrets.

Usage:
    withenv.py <env-file> <NAME,NAME,...> [--timeout <minutes>] -- <command> [args...]

Reads KEY=VALUE lines from <env-file> (optional `export ` prefix, optional
surrounding quotes; the value is everything after the first `=`), keeps only
the names in the allowlist, and runs the command with just PATH/HOME/LANG
plus those names and a fresh QA_RUN_ID. The file is parsed, never sourced, so
nothing else in it (and nothing else in the caller's environment, e.g. cloud
credentials) reaches the check runner. With --timeout the command runs in its
own process group; on expiry it gets SIGTERM, then SIGKILL after 15s (exit 124).
"""

import os
import signal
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
    argv = sys.argv
    timeout = None
    if len(argv) >= 5 and argv[3] == "--timeout":
        try:
            timeout = float(argv[4]) * 60
        except ValueError:
            timeout = -1
        if not (0 < timeout <= 24 * 3600):  # also rejects nan/inf
            print("error: --timeout needs a positive number of minutes", file=sys.stderr)
            return 2
        argv = argv[:3] + argv[5:]
    if len(argv) < 5 or argv[3] != "--":
        print(__doc__, file=sys.stderr)
        return 2
    allow = {n for n in argv[2].split(",") if n}
    try:
        secrets = load(argv[1], allow)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "LC_ALL") if k in os.environ}
    env.update(secrets)
    env["QA_RUN_ID"] = os.environ.get("QA_RUN_ID") or str(int(time.time()))
    cmd = argv[4:]
    try:
        # List argv, no shell; the child gets only the minimal env built above.
        if timeout is None:
            rc = subprocess.run(cmd, env=env, check=False).returncode
        else:
            proc = subprocess.Popen(cmd, env=env, start_new_session=True)

            def _forward(signum: int, _frame: object) -> None:
                # Default SIGTERM/SIGHUP would kill us without running the
                # cleanup below; turn them into an exception instead.
                raise SystemExit(128 + signum)

            signal.signal(signal.SIGTERM, _forward)
            signal.signal(signal.SIGHUP, _forward)

            def stop_group() -> None:
                # TERM first so the script can run its cleanup, then KILL.
                for sig, grace in ((signal.SIGTERM, 15), (signal.SIGKILL, None)):
                    try:
                        os.killpg(proc.pid, sig)
                    except ProcessLookupError:
                        return
                    if grace is None:
                        break
                    try:
                        proc.wait(timeout=grace)
                        return
                    except subprocess.TimeoutExpired:
                        pass
                proc.wait()

            try:
                rc = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                stop_group()
                print("error: command timed out", file=sys.stderr)
                return 124
            except BaseException:
                # Ctrl-C / SIGTERM to us must not orphan the detached group.
                stop_group()
                raise
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 127
    return rc if rc >= 0 else 128 - rc


if __name__ == "__main__":
    sys.exit(main())

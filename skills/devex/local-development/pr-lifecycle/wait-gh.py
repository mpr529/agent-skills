#!/usr/bin/env python3
"""One bounded wait slice for pr-lifecycle's "Waiting" section (stdlib only).

Usage: wait-gh.py {checks|nochecks|mergeable} PR [--slice-seconds N]

  checks     block on `gh pr checks --watch` until terminal or the slice ends
  nochecks   poll until GitHub reports at least one check
  mergeable  poll until `mergeable` is no longer UNKNOWN

Prints one line, `slice=<mode> elapsed=<s> end=<done|slice-ended|gh-error>`, and
exits 0 for done and slice-ended, 2 for gh-error. The caller re-reads PR state to
decide what happened; the exit code is never a verdict on the checks themselves.
"""
import argparse
import json
import subprocess
import sys
import time

POLL = 30


def gh(*args, deadline, cap=60):
    """Run gh, never past the slice deadline; None means the call timed out."""
    try:
        return subprocess.run(["gh", *args], capture_output=True, text=True,
                              timeout=max(1, min(cap, deadline - time.time())))
    except subprocess.TimeoutExpired:
        return None


def nochecks(pr, deadline):
    while True:
        r = gh("pr", "checks", pr, "--json", "bucket", deadline=deadline)
        if r is None:
            return "slice-ended"
        # exit 8 means checks pending; the JSON is still on stdout
        if r.returncode in (0, 8):
            try:
                if json.loads(r.stdout):
                    return "done"
            except ValueError:
                pass  # empty or garbled right after a push: keep polling
        elif "no checks reported" not in r.stderr:
            return "gh-error"
        if time.time() + POLL >= deadline:
            return "slice-ended"
        time.sleep(POLL)


def mergeable(pr, deadline):
    while True:
        r = gh("pr", "view", pr, "--json", "mergeable", "-q", ".mergeable", deadline=deadline)
        if r is None:
            return "slice-ended"
        if r.returncode != 0:
            return "gh-error"
        if r.stdout.strip() != "UNKNOWN":
            return "done"
        if time.time() + POLL >= deadline:
            return "slice-ended"
        time.sleep(POLL)


def checks(pr, deadline):
    r = gh("pr", "checks", pr, "--watch", "--interval", str(POLL), deadline=deadline, cap=1e9)
    if r is None or r.returncode == 8:
        return "slice-ended"
    if r.returncode == 0 or (r.returncode == 1 and r.stdout.strip()):
        return "done"  # all passed, or finished with failures
    if r.returncode == 1 and "no checks reported" in r.stderr:
        time.sleep(min(POLL, max(0, deadline - time.time())))  # keep the pacing
        return "slice-ended"
    return "gh-error"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["checks", "nochecks", "mergeable"])
    p.add_argument("pr")
    p.add_argument("--slice-seconds", type=int, default=500)
    a = p.parse_args()
    start = time.time()
    end = {"checks": checks, "nochecks": nochecks, "mergeable": mergeable}[a.mode](
        a.pr, start + a.slice_seconds)
    print(f"slice={a.mode} elapsed={int(time.time() - start)} end={end}")
    return 2 if end == "gh-error" else 0


if __name__ == "__main__":
    sys.exit(main())

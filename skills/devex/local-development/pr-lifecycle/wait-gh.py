#!/usr/bin/env python3
"""One bounded wait slice for pr-lifecycle's "Waiting" section (stdlib only).

Usage: wait-gh.py {checks|nochecks|mergeable} PR [--since EPOCH] [--slice-seconds N]
                  [--bound SECONDS]

  checks     block on `gh pr checks --watch` until terminal or the slice ends
  nochecks   poll until GitHub reports at least one check
  mergeable  poll until `mergeable` is no longer UNKNOWN

The script owns the wait clock because shell variables do not survive between the
caller's Bash calls. Omit --since on the first slice of a wait; pass back the
`since=` value it prints on every later slice. --bound defaults to 5400 s
(checks, nochecks) or 1500 s (mergeable).

Prints one line, `slice=<mode> since=<epoch> elapsed=<s> waited=<s> bound=<ok|hit>
end=<done|slice-ended|gh-error>`, and exits 0 for done and slice-ended, 2 for
gh-error. The caller re-reads PR state to decide what the checks did; a gh-error,
or a slice-ended that returns far under the slice length, means the slice did not
really wait.
"""
import argparse
import json
import os
import subprocess
import sys
import time

POLL = int(os.environ.get("WAIT_GH_POLL", "30"))
BOUNDS = {"checks": 5400, "nochecks": 5400, "mergeable": 1500}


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
        # exit 8 means checks pending, and some gh versions exit 1 when a check
        # failed; either way the JSON is still on stdout
        if r.returncode in (0, 8) or (r.returncode == 1 and r.stdout.strip()):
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
    while True:
        r = gh("pr", "checks", pr, "--watch", "--interval", str(POLL), deadline=deadline, cap=1e9)
        if r is None:
            return "slice-ended"
        if r.returncode == 0 or (r.returncode == 1 and r.stdout.strip()):
            return "done"  # all passed, or finished with failures
        # exit 8 (still pending) or "no checks reported" (a race right after a push)
        # is not terminal: keep watching until the slice ends, so the slice never
        # returns early and gets read as a gh error by the caller
        if r.returncode != 8 and not (r.returncode == 1 and "no checks reported" in r.stderr):
            return "gh-error"
        if time.time() + POLL >= deadline:
            time.sleep(max(0, deadline - time.time()))
            return "slice-ended"
        time.sleep(POLL)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["checks", "nochecks", "mergeable"])
    p.add_argument("pr", type=lambda v: str(int(v)))  # digits only, never a gh flag
    p.add_argument("--slice-seconds", type=int, default=450)
    p.add_argument("--since", type=int)
    p.add_argument("--bound", type=int)
    a = p.parse_args()
    start = time.time()
    since = a.since if a.since is not None else int(start)
    bound = a.bound if a.bound is not None else BOUNDS[a.mode]
    end = {"checks": checks, "nochecks": nochecks, "mergeable": mergeable}[a.mode](
        a.pr, start + a.slice_seconds)
    if end == "gh-error":  # never let a failing slice return unpaced
        time.sleep(min(POLL, max(0, start + a.slice_seconds - time.time())))
    now = time.time()
    waited = int(now - since)
    print(f"slice={a.mode} since={since} elapsed={int(now - start)} waited={waited} "
          f"bound={'hit' if waited >= bound else 'ok'} end={end}")
    return 2 if end == "gh-error" else 0


if __name__ == "__main__":
    sys.exit(main())

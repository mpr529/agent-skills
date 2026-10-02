#!/usr/bin/env python3
"""Run JSON HTTP check files against a deployed service.

Usage:
    httpcheck.py <checks.json>... --base <url> [--only auto,cluster] [--json-out results.json]

Files run in the order given and share captures. Repos typically pass their
qa/checks/*.json in sorted order; see the repo's qa/README.md for conventions.

Exit code: 0 if every executed check passed, 1 if any failed or none were
executed, 2 for invalid arguments or check files.

Check format (one object per check; `id` and `tag` required; `request` required
for `auto`). A `cluster` check with no `request` is a manual runbook item and is
listed as skipped even when `cluster` is selected.

    {
      "id": "tools-no-token",
      "tag": "auto",                        # auto | cluster | human (human is never executed)
      "description": "No token -> 401",
      "request": {
        "method": "GET",                    # default GET
        "path": "/api/v1/tools",
        "headers": {"Authorization": "Bearer ${SERVICE_TOKEN}"},
        "json": {...},                      # JSON body, or
        "body_bytes": 5000,                 # raw body of N 'x' bytes (for size-limit checks)
        "content_type": "application/json"
      },
      "repeat": 21,                         # optional: send N times, assert on the last
      "expect": {
        "status": 200,                      # int or list of ints
        "jq": [".servers | length > 0"],    # each must print `true` against the JSON body
        "not_contains": ["Traceback"]
      },
      "capture": {"TOOL_NAMES": "[.servers[].tools[].name] | sort"}
    }

${NAME} is substituted from captures first, then the environment. A capture
stores the jq output (compact JSON) so later checks can compare against it,
e.g.  "jq": ["([.servers[].tools[].name] | sort) == ${TOOL_NAMES}"].
Captured values (and env values) are substituted verbatim, with no escaping,
into jq expressions, headers, and paths. Capture only values you control or
trust; a response that echoes attacker text can otherwise inject into a later
check's jq expression or request.

Secrets from the environment are never printed: request headers are not
echoed, and response bodies are truncated in the report.
"""

import argparse
import http.client
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_TAGS = ("auto", "cluster", "human")


class MissingVar(Exception):
    pass


class CheckFileError(Exception):
    """A check file is unreadable or malformed."""


def _subst(value, captures):
    if isinstance(value, str):

        def repl(m):
            name = m.group(1)
            if name in captures:
                return captures[name]
            if name in os.environ:
                return os.environ[name]
            raise MissingVar(name)

        return _VAR_RE.sub(repl, value)
    if isinstance(value, dict):
        return {k: _subst(v, captures) for k, v in value.items()}
    if isinstance(value, list):
        return [_subst(v, captures) for v in value]
    return value


def _jq(expr: str, body: str) -> str:
    out = subprocess.run(
        ["jq", "-c", expr],
        input=body,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if out.returncode != 0:
        raise ValueError(f"jq failed: {out.stderr.strip()}")
    return out.stdout.strip()


def _send(base: str, req: dict) -> tuple[int, str]:
    method = req.get("method", "GET").upper()
    headers = dict(req.get("headers", {}))
    data = None
    if "json" in req:
        data = json.dumps(req["json"]).encode()
        headers.setdefault("Content-Type", "application/json")
    elif "body_bytes" in req:
        data = b"x" * int(req["body_bytes"])
        headers.setdefault(
            "Content-Type", req.get("content_type", "application/octet-stream")
        )
    if not base.startswith(("http://", "https://")):
        raise ValueError(f"--base must be http(s), got {base!r}")
    # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected  (scheme checked above)
    r = urllib.request.Request(
        base.rstrip("/") + req["path"], data=data, method=method, headers=headers
    )
    try:
        # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected  (scheme checked above)
        with urllib.request.urlopen(r, timeout=60) as resp:
            return resp.status, resp.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def run_check(check: dict, base: str, captures: dict) -> dict:
    result = {
        "id": check["id"],
        "tag": check.get("tag", "auto"),
        "description": check.get("description", ""),
    }
    raw_expect = check.get("expect") or {}
    try:
        req = _subst(check["request"], captures)
        expect = _subst(raw_expect, captures)
    except MissingVar as exc:
        return {**result, "passed": False, "detail": f"missing variable ${{{exc}}}"}

    status, body = 0, ""
    for _ in range(check.get("repeat", 1)):
        try:
            status, body = _send(base, req)
        # OSError covers URLError, timeouts, and a server resetting the
        # connection (e.g. rejecting an oversized body before reading it).
        except (OSError, http.client.HTTPException) as exc:
            return {**result, "passed": False, "detail": f"request failed: {exc!r}"}

    failures = []
    want = expect.get("status")
    if want is not None:
        allowed = want if isinstance(want, list) else [want]
        if status not in allowed:
            failures.append(f"status {status}, expected {want}")
    # Report the unsubstituted expression: the substituted one may contain
    # secrets from the environment.
    for expr, shown in zip(expect.get("jq", []), raw_expect.get("jq", [])):
        try:
            if _jq(expr, body) != "true":
                failures.append(f"jq not true: {shown}")
        except ValueError:
            failures.append(f"jq error: {shown}")
    for s, shown in zip(
        expect.get("not_contains", []), raw_expect.get("not_contains", [])
    ):
        if s in body:
            failures.append(f"body contains {shown!r}")

    if not failures:
        for name, expr in check.get("capture", {}).items():
            try:
                captures[name] = _jq(expr, body)
            except ValueError as exc:
                failures.append(f"capture {name}: {exc}")

    detail = "; ".join(failures) if failures else f"status {status}"
    if failures:
        detail += f" | body: {body[:300]!r}"
    return {**result, "passed": not failures, "status": status, "detail": detail}


def _load_checks(paths: list[str]) -> list[dict]:
    """Load and validate check files; raise CheckFileError naming the bad entry."""
    checks = []
    for path in paths:
        with open(path) as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError as exc:
                raise CheckFileError(f"{path}: invalid JSON: {exc}") from exc
        if not isinstance(data, list):
            raise CheckFileError(f"{path}: must be a JSON list of checks")
        for i, c in enumerate(data):
            where = f"{path}[{i}]"
            if not isinstance(c, dict) or not c.get("id"):
                raise CheckFileError(f"{where}: missing id")
            if c.get("tag", "auto") not in _TAGS:
                raise CheckFileError(
                    f"{where} ({c['id']}): unknown tag {c.get('tag')!r}"
                )
            if c.get("tag", "auto") == "auto":
                if "request" not in c:
                    raise CheckFileError(
                        f"{where} ({c['id']}): auto checks need a request"
                    )
                expect = c.get("expect") or {}
                if not any(k in expect for k in ("status", "jq", "not_contains")):
                    raise CheckFileError(
                        f"{where} ({c['id']}): auto checks need at least one of "
                        "expect.status, expect.jq, expect.not_contains"
                    )
            repeat = c.get("repeat", 1)
            if not isinstance(repeat, int) or isinstance(repeat, bool) or repeat < 1:
                raise CheckFileError(
                    f"{where} ({c['id']}): repeat must be an integer >= 1"
                )
            checks.append(c)
    ids = [c["id"] for c in checks]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise CheckFileError(f"duplicate check ids: {', '.join(dupes)}")
    return checks


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("checks", nargs="+")
    ap.add_argument("--base", required=True)
    ap.add_argument("--only", default="auto", help="comma-separated tags to execute")
    ap.add_argument("--json-out")
    a = ap.parse_args(argv)

    run_tags = set(a.only.split(","))
    unknown = run_tags - set(_TAGS)
    if unknown:
        print(f"unknown --only tags: {', '.join(sorted(unknown))}", file=sys.stderr)
        return 2
    try:
        checks = _load_checks(a.checks)
    except (OSError, CheckFileError) as exc:
        print(exc, file=sys.stderr)
        return 2
    captures: dict = {}
    results = []
    for c in checks:
        tag = c.get("tag", "auto")
        if tag == "human" or tag not in run_tags or "request" not in c:
            results.append(
                {
                    "id": c["id"],
                    "tag": tag,
                    "description": c.get("description", ""),
                    "passed": None,
                    "detail": "manual (no request)"
                    if "request" not in c and tag != "human"
                    else "not executed",
                }
            )
            continue
        results.append(run_check(c, a.base, captures))

    for r in results:
        mark = {True: "PASS", False: "FAIL", None: "SKIP"}[r["passed"]]
        print(
            f"{mark:4}  [{r['tag']}] {r['id']}: {r['detail'] if r['passed'] is not True else r['description']}"
        )
    if a.json_out:
        with open(a.json_out, "w") as f:
            json.dump(results, f, indent=2)
    executed = [r for r in results if r["passed"] is not None]
    if not executed:
        print("no checks executed", file=sys.stderr)
        return 1
    return 1 if any(r["passed"] is False for r in executed) else 0


if __name__ == "__main__":
    sys.exit(main())

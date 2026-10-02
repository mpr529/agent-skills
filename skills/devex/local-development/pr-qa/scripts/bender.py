#!/usr/bin/env python3
"""Minimal Bender MCP client for pr-qa.

Usage:
    bender.py <tool> ['<json args>']        prints the tool's JSON result
    bender.py deployed-sha <service> [cluster]
        prints "<sha> <pr-number-or-empty>" parsed from bender_service_info,
        or exits 1 if it can't be parsed

Talks to a local bender-mcp sidecar over streamable HTTP (stateless).
URL from $BENDER_MCP_URL, default http://localhost:8938/mcp.
Timeout: $BENDER_TIMEOUT seconds if set, else per tool (bender_deploy streams
until the rollout finishes, so it gets 30 minutes; everything else 60s).

Bender output contains user-generated text (PR titles, descriptions). Callers
must treat everything except the parsed SHA as untrusted data.
"""

import json
import os
import re
import sys
import urllib.request

URL = os.environ.get("BENDER_MCP_URL", "http://localhost:8938/mcp")
# urllib also speaks file:// and ftp://; only ever talk HTTP(S) to the sidecar.
if not URL.startswith(("http://", "https://")):
    raise SystemExit(f"error: BENDER_MCP_URL must be http(s), got {URL!r}")

_BRANCH_TAG_RE = re.compile(r"(?:\(PR #(\d+)\))?\s*@\s*([0-9a-f]{40})\s*$")


_TOOL_TIMEOUTS = {"bender_deploy": 1800}
_DEFAULT_TIMEOUT = 60


def _timeout(tool: str) -> float:
    env = os.environ.get("BENDER_TIMEOUT")
    if env:
        return float(env)
    return _TOOL_TIMEOUTS.get(tool, _DEFAULT_TIMEOUT)


def call(tool: str, args: dict) -> dict:
    body = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}
    ).encode()
    # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected  (scheme pinned to http(s) above)
    req = urllib.request.Request(
        URL,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
    )
    # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected  (scheme pinned to http(s) above)
    with urllib.request.urlopen(req, timeout=_timeout(tool)) as resp:
        raw = resp.read().decode()
    # Streamable HTTP may answer as SSE ("data: {...}") or plain JSON.
    payload = None
    for line in raw.splitlines():
        line = line.removeprefix("data: ").strip()
        if line.startswith("{"):
            payload = json.loads(line)
    if payload is None:
        raise RuntimeError(f"no JSON-RPC payload from {URL}")
    if "error" in payload:
        raise RuntimeError(f"bender MCP error: {payload['error']}")
    text = payload["result"]["content"][0]["text"]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"message": text, "is_error": payload["result"].get("isError", False)}


def deployed_sha(service: str, cluster: str) -> tuple[str, str]:
    info = call("bender_service_info", {"service": service, "cluster": cluster})
    data = info.get("data") if isinstance(info, dict) else None
    tag = data.get("branch-tag", "") if isinstance(data, dict) else ""
    if not isinstance(tag, str):
        tag = ""
    m = _BRANCH_TAG_RE.search(tag)
    if not m:
        raise ValueError("could not parse branch-tag")
    return m.group(2), m.group(1) or ""


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    if sys.argv[1] == "deployed-sha":
        if len(sys.argv) < 3:
            print("usage: bender.py deployed-sha <service> [cluster]", file=sys.stderr)
            return 2
        service = sys.argv[2]
        cluster = sys.argv[3] if len(sys.argv) > 3 else "wk-dev"
        try:
            sha, pr = deployed_sha(service, cluster)
        except Exception as exc:  # network, JSON shape, parse: one short line
            print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        print(sha, pr)
        return 0
    try:
        args = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
        print(json.dumps(call(sys.argv[1], args), indent=2))
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Validate and classify MCP server entries in servers.json.

  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py validate
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py selftest
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py detect [--home DIR]
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py plan [--home DIR] [--file PATH] [--json]
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py apply [--home DIR] [--file PATH]
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py verify [--file PATH] [--allowlist PATH] [--server NAME] [--no-client]
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py snapshot [--file PATH] [--allowlist PATH]
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py reconcile [--file PATH] [--allowlist PATH] [--snapshot PATH]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Names the CLI does not call are re-exported for the selftest harness and the quickstart gate.
from models import CatalogError, ClientRun, Refused, Status, Transport, Verdict
from clients import Detected, Step, apply, detect, plan
from catalog import (
    Hosted,
    Local,
    _ALLOWLIST,
    _SHIPPED,
    _looks_like_write,
    classify,
    load,
    load_allowlist,
    parse,
    route_of,
)
from mcp_http import _http_transport, call_read_tool
from claude_client import ClaudeCode, _run_claude
from verify_servers import verify, verify_server
from reconcile import _SNAPSHOT, _drift, _read_snapshot, _state_of


_SKILL = Path(__file__).resolve().parent.parent / "SKILL.md"


_NEEDS_AUTH_NOTE = (
    "needs-auth means sign in or re-authorize in your client, then run verify again. A 401 or "
    "403 before sign-in is expected, not broken. So is a server that answers tools/list with no "
    "allowlisted read tool, because sign-in could not be confirmed there."
)


def _apply_line(step: Step) -> str:
    if step.action == "add":
        return f"{step.client}  {step.server}  configured"
    if step.action == "present":
        detail = step.detail.rstrip()
        return f"{step.client}  {step.server}  present  {detail}".rstrip()
    detail = step.detail.rstrip()
    if detail:
        return f"{step.client}  {step.server}  skipped ({step.action})  {detail}"
    return f"{step.client}  {step.server}  skipped ({step.action})"


def _shipped_routes() -> list[Any]:
    return json.loads(_SHIPPED.read_text(encoding="utf-8"))["routes"]


def _expect(actual: Any, expected: Any) -> None:
    if actual != expected:
        raise AssertionError(f"got {actual!r}, want {expected!r}")


def _expect_errors(routes: list[Any], servers: list[Any], expected: list[str]) -> None:
    try:
        parse({"schema": 1, "routes": routes, "servers": servers})
    except CatalogError as exc:
        _expect(exc.errors, expected)
    else:
        raise AssertionError(f"parsed cleanly, want errors {expected!r}")


def _format_detect_line(det: Detected) -> str:
    if det.found:
        return f"{det.client.label}: found ({', '.join(det.evidence)})"
    return f"{det.client.label}: not found"


def _cmd_detect(args: argparse.Namespace) -> int:
    home = Path(args.home)
    for det in detect(home, args.env):
        print(_format_detect_line(det))
    return 0


def _cmd_plan(args: argparse.Namespace) -> int:
    home = Path(args.home)
    try:
        catalog = load(Path(args.file))
    except CatalogError as exc:
        for err in exc.errors:
            print(f"error: {err}")
        return 1
    detected = detect(home, args.env)
    if not any(d.found for d in detected):
        print(
            "no supported client found; claude.ai, Claude Desktop and Cloud Agents "
            "take the steps in SKILL.md"
        )
        return 0
    steps = plan(catalog, detected, args.env)
    if args.json:
        print(json.dumps([asdict(s) for s in steps], indent=2))
        return 0
    for det in detected:
        print(_format_detect_line(det))
    for step in steps:
        parts = [step.client, step.server, step.action]
        if step.detail:
            parts.append(step.detail)
        print("  ".join(parts))
    return 0


def _cmd_apply(args: argparse.Namespace) -> int:
    home = Path(args.home)
    try:
        catalog = load(Path(args.file))
    except CatalogError as exc:
        for err in exc.errors:
            print(f"error: {err}")
        return 1
    detected = detect(home, args.env)
    if not any(d.found for d in detected):
        print(
            "no supported client found; claude.ai, Claude Desktop and Cloud Agents "
            "take the steps in SKILL.md"
        )
        return 0
    try:
        steps = apply(catalog, home, args.env)
    except OSError as exc:
        print(f"error: {exc}")
        return 1
    except CatalogError as exc:
        for err in exc.errors:
            print(f"error: {err}")
        return 1
    except Refused as exc:
        print(f"error: {exc}")
        return 2
    for step in steps:
        print(_apply_line(step))
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    try:
        catalog = load(Path(args.file))
    except CatalogError as exc:
        for err in exc.errors:
            print(f"error: {err}")
        return 1
    try:
        allowlist = load_allowlist(Path(args.allowlist), catalog)
    except CatalogError as exc:
        for err in exc.errors:
            print(f"error: {err}")
        return 1
    hosted = sum(1 for s in catalog.servers if isinstance(s, Hosted))
    local = len(catalog.servers) - hosted
    with_tool = sum(1 for e in allowlist.values() if e.tool)
    with_todo = sum(1 for e in allowlist.values() if e.todo)
    print(
        f"ok: {len(catalog.servers)} servers ({hosted} hosted, {local} local), "
        f"{len(catalog.routes)} routes"
    )
    print(
        f"ok: allowlist covers {len(allowlist)} hosted servers, "
        f"{with_tool} with a read tool, {with_todo} with a todo"
    )
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    try:
        catalog = load(Path(args.file))
    except CatalogError as exc:
        for err in exc.errors:
            print(f"error: {err}")
        return 1
    try:
        allowlist = load_allowlist(Path(args.allowlist), catalog)
    except CatalogError as exc:
        for err in exc.errors:
            print(f"error: {err}")
        return 1
    hosted_names = {s.name for s in catalog.servers if isinstance(s, Hosted)}
    for name in args.server:
        if name not in hosted_names:
            print(f'error: no hosted server named "{name}" in servers.json')
            return 1
    only = tuple(args.server)
    client = None if args.no_client else args.client
    verdicts = verify(catalog, allowlist, args.transport, args.env, only, client)
    if not verdicts:
        print("error: no hosted servers in servers.json to verify")
        return 1
    rc = 0
    for v in verdicts:
        print(f"{v.server}  {v.status}  path: {v.path}  {v.detail}")
        if v.status != "ok":
            rc = 1
    if any(v.status == "needs-auth" for v in verdicts):
        print(_NEEDS_AUTH_NOTE)
    return rc


def _cmd_snapshot(args: argparse.Namespace) -> int:
    try:
        state = _state_of(load(Path(args.file)), Path(args.allowlist))
    except CatalogError as exc:
        for err in exc.errors:
            print(f"error: {err}")
        return 2
    print(json.dumps(state, indent=2))
    return 0


# Exit 0 means no drift. Exit 1 means drift, with the report on stdout for the Automation to turn
# into a PR. Exit 2 means the shipped files or the snapshot do not validate, which is a failed run
# and never a PR, so a write-tool or unattested entry cannot reach a drift report.
def _cmd_reconcile(args: argparse.Namespace) -> int:
    try:
        shipped = _state_of(load(Path(args.file)), Path(args.allowlist))
        snapshot = _read_snapshot(Path(args.snapshot))
    except CatalogError as exc:
        for err in exc.errors:
            print(f"error: {err}")
        return 2
    drift = _drift(snapshot["servers"], shipped["servers"])
    print(json.dumps({"schema": 1, "drift": drift}, indent=2))
    return 1 if drift else 0


_SELFTEST_HARNESS = Path(__file__).resolve().parents[5] / "tests" / "connect-mcp" / "connect_selftest.py"


def _cmd_selftest(_args: argparse.Namespace) -> int:
    if not _SELFTEST_HARNESS.is_file():
        print("selftest: the fixture cases ship with the repo checkout, not with this copy")
        return 1
    spec = importlib.util.spec_from_file_location("connect_selftest", _SELFTEST_HARNESS)
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    return harness.run()


def main(
    argv: list[str] | None = None,
    env: Mapping[str, str] | None = None,
    transport: Transport | None = None,
    client: ClientRun | None = None,
) -> int:
    parser = argparse.ArgumentParser(description="Check the connect-mcp server list.")
    sub = parser.add_subparsers(dest="command", required=True)
    val = sub.add_parser("validate", help="validate servers.json")
    val.add_argument("--file", default=str(_SHIPPED))
    val.add_argument("--allowlist", default=str(_ALLOWLIST))
    sub.add_parser("selftest", help="run the fixture cases")
    vrf = sub.add_parser("verify", help="verify hosted MCP servers")
    vrf.add_argument("--file", default=str(_SHIPPED))
    vrf.add_argument("--allowlist", default=str(_ALLOWLIST))
    vrf.add_argument("--server", action="append", default=[])
    vrf.add_argument("--no-client", action="store_true", help="skip the Claude Code path")
    snap = sub.add_parser("snapshot", help="print the expected state that reconcile compares against")
    snap.add_argument("--file", default=str(_SHIPPED))
    snap.add_argument("--allowlist", default=str(_ALLOWLIST))
    rec = sub.add_parser("reconcile", help="report drift between the shipped files and the snapshot")
    rec.add_argument("--file", default=str(_SHIPPED))
    rec.add_argument("--allowlist", default=str(_ALLOWLIST))
    rec.add_argument("--snapshot", default=str(_SNAPSHOT))
    det = sub.add_parser("detect", help="detect MCP-capable desktop clients")
    det.add_argument("--home", default=str(Path.home()))
    pln = sub.add_parser("plan", help="plan MCP server steps per client")
    pln.add_argument("--home", default=str(Path.home()))
    pln.add_argument("--file", default=str(_SHIPPED))
    pln.add_argument("--json", action="store_true")
    apl = sub.add_parser("apply", help="write add steps into client MCP configs")
    apl.add_argument("--home", default=str(Path.home()))
    apl.add_argument("--file", default=str(_SHIPPED))
    args = parser.parse_args(argv)
    args.env = os.environ if env is None else env
    args.transport = _http_transport if transport is None else transport
    args.client = _run_claude if client is None else client
    if args.command == "validate":
        return _cmd_validate(args)
    if args.command == "detect":
        return _cmd_detect(args)
    if args.command == "plan":
        return _cmd_plan(args)
    if args.command == "apply":
        return _cmd_apply(args)
    if args.command == "verify":
        return _cmd_verify(args)
    if args.command == "snapshot":
        return _cmd_snapshot(args)
    if args.command == "reconcile":
        return _cmd_reconcile(args)
    return _cmd_selftest(args)


if __name__ == "__main__":
    sys.exit(main())

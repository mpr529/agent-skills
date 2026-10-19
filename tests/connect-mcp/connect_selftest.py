"""Fixture cases for the connect-mcp script. Run them with connect.py selftest from a repo checkout."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, get_args

_CONNECT_PATH = Path(__file__).resolve().parents[2] / "skills/engineering/agent-tooling/connect-mcp/scripts/connect.py"
_spec = importlib.util.spec_from_file_location("connect", _CONNECT_PATH)
_CONNECT = importlib.util.module_from_spec(_spec)
sys.modules["connect"] = _CONNECT
_spec.loader.exec_module(_CONNECT)

_OWNER_MODULES = {
    "_write_atomic": "config_file", "_read_config_object": "config_file", "_config_lock": "config_file",
    "_wait_or_refuse": "config_file", "_lock_is_current": "config_file", "fcntl": "config_file",
    "_LOCK_TIMEOUT_S": "config_file", "_claude_argv": "claude_client",
}


def _owner(name: str) -> Any:
    return sys.modules[_OWNER_MODULES[name]] if name in _OWNER_MODULES else _CONNECT


CatalogError = _CONNECT.CatalogError
Hosted = _CONNECT.Hosted
Local = _CONNECT.Local
Refused = _CONNECT.Refused
Status = _CONNECT.Status
Step = _CONNECT.Step
Transport = _CONNECT.Transport
Verdict = _CONNECT.Verdict
_ALLOWLIST = _CONNECT._ALLOWLIST
_NEEDS_AUTH_NOTE = _CONNECT._NEEDS_AUTH_NOTE
_SHIPPED = _CONNECT._SHIPPED
_SKILL = _CONNECT._SKILL
_expect = _CONNECT._expect
_expect_errors = _CONNECT._expect_errors
_looks_like_write = _CONNECT._looks_like_write
_shipped_routes = _CONNECT._shipped_routes
apply = _CONNECT.apply
call_read_tool = _CONNECT.call_read_tool
classify = _CONNECT.classify
detect = _CONNECT.detect
load = _CONNECT.load
load_allowlist = _CONNECT.load_allowlist
main = _CONNECT.main
parse = _CONNECT.parse
plan = _CONNECT.plan
route_of = _CONNECT.route_of
verify_server = _CONNECT.verify_server


def _selftest_shipped_inventory() -> None:
    catalog = load(_SHIPPED)
    rows = sorted(
        (s.name, route_of(catalog, s), s.url) for s in catalog.servers if isinstance(s, Hosted)
    )
    _expect(rows, [
        ("amplitude", "amplitude", "https://mcp.amplitude.com/mcp"),
        ("confluence", "mcp-proxy", "https://app.wdesk.com/s/mcp-proxy/confluence/mcp"),
        ("datadog", "mcp-proxy", "https://app.wdesk.com/s/mcp-proxy/datadog/mcp"),
        ("datadog-gov", "mcp-proxy", "https://app.wdesk.com/s/mcp-proxy/datadog-gov/mcp"),
        ("gmail", "google", "https://gmailmcp.googleapis.com/mcp/v1"),
        ("google-calendar", "google", "https://calendarmcp.googleapis.com/mcp/v1"),
        ("google-docs", "google", "https://docsmcp.googleapis.com/mcp/v1"),
        ("google-drive", "google", "https://drivemcp.googleapis.com/mcp/v1"),
        ("google-sheets", "google", "https://sheetsmcp.googleapis.com/mcp/v1"),
        ("google-slides", "google", "https://slidesmcp.googleapis.com/mcp/v1"),
        ("jira", "mcp-proxy", "https://app.wdesk.com/s/mcp-proxy/jira/mcp"),
    ])
    counts: dict[str, int] = {}
    for _, route, _ in rows:
        counts[route] = counts.get(route, 0) + 1
    _expect(counts, {"amplitude": 1, "google": 6, "mcp-proxy": 4})


def _selftest_local_with_url_rejected() -> None:
    _expect_errors(
        _shipped_routes(),
        [{"name": "wk-thing", "kind": "local", "command": "wk",
          "url": "https://app.wdesk.com/s/mcp-proxy/x/mcp"}],
        ["server wk-thing: local server carries a url; a local server is launched by "
         "command, so make it hosted or drop the url"],
    )


def _selftest_local_loads() -> None:
    catalog = parse({"schema": 1, "routes": [], "servers": [
        {"name": "wk-thing", "kind": "local", "command": "wk",
         "args": ["mcp", "serve"], "env": ["WK_TOKEN"]},
    ]})
    _expect(catalog.servers, (Local("wk-thing", "wk", ("mcp", "serve"), ("WK_TOKEN",)),))


def _selftest_no_route() -> None:
    _expect_errors(
        _shipped_routes(),
        [{"name": "x", "kind": "hosted", "url": "https://example.com/mcp"}],
        ["server x: url matches no route"],
    )


def _selftest_not_https() -> None:
    _expect_errors(
        _shipped_routes(),
        [{"name": "x", "kind": "hosted", "url": "http://mcp.amplitude.com/mcp"}],
        ["server x: url must be https with no query, fragment, or credentials"],
    )


def _selftest_url_not_string() -> None:
    _expect_errors(
        _shipped_routes(),
        [{"name": "x", "kind": "hosted", "url": 5}],
        ["server x: url must be https with no query, fragment, or credentials"],
    )


def _selftest_duplicate() -> None:
    jira = {"name": "jira", "kind": "hosted", "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"}
    _expect_errors(_shipped_routes(), [jira, dict(jira)], ["duplicate server jira"])


def _selftest_env_value() -> None:
    _expect_errors(
        [],
        [{"name": "wk-thing", "kind": "local", "command": "wk", "env": ["WK_TOKEN=abc"]}],
        ["server wk-thing: env holds variable names, not 'WK_TOKEN=abc'"],
    )


def _selftest_classify() -> None:
    routes = load(_SHIPPED).routes
    _expect(classify(routes, "https://docsmcp.googleapis.com/mcp/v1"), ["google"])
    _expect(classify(routes, "https://app.wdesk.com/other/mcp"), [])


_UNREAD = "claude-code plugins unread; cannot rule out plugin-supplied server"


def _selftest_mkdir(home: Path, *parts: str) -> Path:
    path = home.joinpath(*parts)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _selftest_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _selftest_fake_exe(bin_dir: Path, name: str) -> None:
    exe = bin_dir / name
    exe.write_text("#!/bin/sh\n", encoding="utf-8")
    exe.chmod(0o755)


def _selftest_env(bin_dir: Path) -> dict[str, str]:
    return {"PATH": str(bin_dir)}


def _selftest_snapshot(home: Path) -> list[tuple[str, bool, bytes | None, int]]:
    rows: list[tuple[str, bool, bytes | None, int]] = []
    for path in sorted(home.rglob("*")):
        rel = path.relative_to(home).as_posix()
        st = path.stat()
        if path.is_dir():
            rows.append((rel, True, None, st.st_mtime_ns))
        else:
            rows.append((rel, False, path.read_bytes(), st.st_mtime_ns))
    return rows


def _selftest_detect_empty_home() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        env = _selftest_env(home / "bin")
        detected = detect(home, env)
        _expect(
            [(d.client.id, d.found) for d in detected],
            [("cursor", False), ("claude-code", False)],
        )
        catalog = load(_SHIPPED)
        _expect(plan(catalog, detected, env), ())


def _selftest_detect_installer_dirs_only() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".cursor", "skills")
        _selftest_mkdir(home, ".claude", "skills")
        env = _selftest_env(home / "bin")
        detected = detect(home, env)
        _expect(
            [(d.client.id, d.found) for d in detected],
            [("cursor", False), ("claude-code", False)],
        )


def _selftest_cursor_app_dir_fresh() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".config", "Cursor")
        env = _selftest_env(home / "bin")
        detected = detect(home, env)
        cursor = detected[0]
        _expect(cursor.found, True)
        _expect(cursor.evidence, ("~/.config/Cursor",))
        _expect(detected[1].found, False)
        steps = plan(load(_SHIPPED), detected, env)
        _expect(
            [(s.server, s.action) for s in steps],
            [(name, "add") for name in [
                "amplitude", "confluence", "datadog", "datadog-gov", "gmail",
                "google-calendar", "google-docs", "google-drive", "google-sheets",
                "google-slides", "jira",
            ]],
        )


def _selftest_cursor_on_path() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        bin_dir = home / "bin"
        bin_dir.mkdir()
        _selftest_fake_exe(bin_dir, "cursor")
        env = _selftest_env(bin_dir)
        detected = detect(home, env)
        _expect(detected[0].found, True)
        _expect(detected[0].evidence, ("cursor on PATH",))


def _selftest_cursor_plugin_cache() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".config", "Cursor")
        plugin_root = home / ".cursor/plugins/cache/mkt/p1/sha"
        _selftest_write_json(
            plugin_root / "mcp.json",
            {
                "mcpServers": {
                    "jira": {
                        "type": "http",
                        "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp",
                    }
                }
            },
        )
        _selftest_write_json(
            plugin_root / ".cursor-plugin/plugin.json",
            {"name": "mcp-jira"},
        )
        env = _selftest_env(home / "bin")
        detected = detect(home, env)
        steps = plan(load(_SHIPPED), detected, env)
        jira = next(s for s in steps if s.server == "jira")
        _expect(
            jira,
            Step("cursor", "jira", "mcp-proxy", "via-plugin", "plugin mcp-jira"),
        )
        _expect(
            [(s.server, s.action) for s in steps if s.server != "jira"],
            [(name, "add") for name in [
                "amplitude", "confluence", "datadog", "datadog-gov", "gmail",
                "google-calendar", "google-docs", "google-drive", "google-sheets",
                "google-slides",
            ]],
        )


def _selftest_cursor_existing_config() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".config", "Cursor")
        _selftest_write_json(
            home / ".cursor/mcp.json",
            {
                "mcpServers": {
                    "jira": {"url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"},
                    "datadog": {"url": "https://example.com/dd"},
                    "amp": {"url": "https://mcp.amplitude.com/mcp"},
                }
            },
        )
        env = _selftest_env(home / "bin")
        detected = detect(home, env)
        steps = plan(load(_SHIPPED), detected, env)
        _expect(
            [(s.server, s.action, s.detail) for s in steps],
            [
                ("amplitude", "present", "as amp"),
                ("confluence", "add", ""),
                ("datadog", "conflict", "~/.cursor/mcp.json has datadog pointing at https://example.com/dd"),
                ("datadog-gov", "add", ""),
                ("gmail", "add", ""),
                ("google-calendar", "add", ""),
                ("google-docs", "add", ""),
                ("google-drive", "add", ""),
                ("google-sheets", "add", ""),
                ("google-slides", "add", ""),
                ("jira", "present", ""),
            ],
        )


def _selftest_cursor_bad_json() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".config", "Cursor")
        cfg = home / ".cursor/mcp.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text("{not json", encoding="utf-8")
        env = _selftest_env(home / "bin")
        detected = detect(home, env)
        steps = plan(load(_SHIPPED), detected, env)
        _expect({s.action for s in steps}, {"blocked"})
        _expect(len(steps), 11)
        for s in steps:
            _expect(s.detail.startswith("cannot read ~/.cursor/mcp.json: "), True)


def _selftest_claude_json_config() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_write_json(
            home / ".claude.json",
            {
                "numStartups": 3,
                "projects": {},
                "mcpServers": {
                    "jira": {
                        "type": "http",
                        "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp",
                    }
                },
            },
        )
        env = _selftest_env(home / "bin")
        detected = detect(home, env)
        _expect(detected[0].found, False)
        claude = detected[1]
        _expect(claude.found, True)
        _expect(claude.evidence, ("~/.claude.json",))
        steps = plan(load(_SHIPPED), detected, env)
        _expect(
            [(s.server, s.action, s.detail) for s in steps],
            [
                ("amplitude", "add", ""),
                ("confluence", "add", ""),
                ("datadog", "add", ""),
                ("datadog-gov", "add", ""),
                ("gmail", "add", ""),
                ("google-calendar", "add", ""),
                ("google-docs", "add", ""),
                ("google-drive", "add", ""),
                ("google-sheets", "add", ""),
                ("google-slides", "add", ""),
                ("jira", "present", ""),
            ],
        )


def _selftest_claude_on_path_only() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        bin_dir = home / "bin"
        bin_dir.mkdir()
        _selftest_fake_exe(bin_dir, "claude")
        env = _selftest_env(bin_dir)
        detected = detect(home, env)
        _expect(detected[1].found, True)
        _expect(detected[1].evidence, ("claude on PATH",))
        steps = plan(load(_SHIPPED), detected, env)
        _expect(
            [(s.server, s.action, s.detail) for s in steps],
            [(name, "add", "") for name in [
                "amplitude", "confluence", "datadog", "datadog-gov", "gmail",
                "google-calendar", "google-docs", "google-drive", "google-sheets",
                "google-slides", "jira",
            ]],
        )


def _selftest_claude_mcpservers_not_object() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_write_json(home / ".claude.json", {"mcpServers": []})
        env = _selftest_env(home / "bin")
        detected = detect(home, env)
        steps = plan(load(_SHIPPED), detected, env)
        _expect(len(steps), 11)
        for s in steps:
            _expect(s.action, "blocked")
            _expect(
                s.detail,
                "cannot read ~/.claude.json: mcpServers is not an object",
            )


def _selftest_local_fixture() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".config", "Cursor")
        _selftest_write_json(
            home / ".cursor/mcp.json",
            {
                "mcpServers": {
                    "same": {
                        "type": "stdio",
                        "command": "wk-fake",
                        "args": ["a"],
                    },
                    "diff": {"command": "other-cmd"},
                }
            },
        )
        bin_dir = home / "bin"
        bin_dir.mkdir()
        _selftest_fake_exe(bin_dir, "wk-fake")
        env = _selftest_env(bin_dir)
        catalog = parse(
            {
                "schema": 1,
                "routes": [],
                "servers": [
                    {
                        "name": "on-path",
                        "kind": "local",
                        "command": "wk-fake",
                        "args": ["mcp"],
                        "env": ["WK_TOKEN"],
                    },
                    {"name": "off-path", "kind": "local", "command": "nope-cmd"},
                    {
                        "name": "same",
                        "kind": "local",
                        "command": "wk-fake",
                        "args": ["a"],
                    },
                    {"name": "diff", "kind": "local", "command": "wk-fake"},
                ],
            }
        )
        detected = detect(home, env)
        steps = plan(catalog, detected, env)
        _expect(
            steps,
            (
                Step("cursor", "on-path", None, "add", "needs env WK_TOKEN"),
                Step("cursor", "off-path", None, "blocked", "nope-cmd is not on PATH"),
                Step("cursor", "same", None, "present", ""),
                Step(
                    "cursor",
                    "diff",
                    None,
                    "conflict",
                    "~/.cursor/mcp.json has diff pointing at other-cmd",
                ),
            ),
        )


def _selftest_claude_plugins_unread_blocked() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_write_json(home / ".claude.json", {"mcpServers": {}})
        _selftest_mkdir(home, ".claude", "plugins")
        bin_dir = home / "bin"
        bin_dir.mkdir()
        _selftest_fake_exe(bin_dir, "wk-fake")
        env = _selftest_env(bin_dir)
        detected = detect(home, env)
        _expect((detected[1].found, detected[1].plugin_urls), (True, None))
        catalog = parse({"schema": 1, "routes": _shipped_routes(), "servers": [
            {"name": "jira", "kind": "hosted", "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"},
            {"name": "wk-thing", "kind": "local", "command": "wk-fake"},
        ]})
        _expect(plan(catalog, detected, env), (
            Step("claude-code", "jira", "mcp-proxy", "blocked", _UNREAD),
            Step("claude-code", "wk-thing", None, "blocked", _UNREAD),
        ))


def _selftest_no_writes() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".config", "Cursor")
        _selftest_write_json(home / ".cursor/mcp.json", {"mcpServers": {}})
        plugin_root = home / ".cursor/plugins/cache/mkt/p1/sha"
        _selftest_write_json(plugin_root / "mcp.json", {"mcpServers": {}})
        _selftest_write_json(home / ".claude.json", {"mcpServers": {}})
        bin_dir = home / "bin"
        bin_dir.mkdir()
        before = _selftest_snapshot(home)
        env = _selftest_env(bin_dir)
        plan(load(_SHIPPED), detect(home, env), env)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            main(["plan", "--home", str(home)], env)
            main(["detect", "--home", str(home)], env)
        after = _selftest_snapshot(home)
        _expect(after, before)

    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        bin_dir = home / "bin"
        bin_dir.mkdir()
        _selftest_fake_exe(bin_dir, "claude")
        _expect((home / ".claude.json").exists(), False)
        detect(home, _selftest_env(bin_dir))
        plan(load(_SHIPPED), detect(home, _selftest_env(bin_dir)), _selftest_env(bin_dir))
        _expect((home / ".claude.json").exists(), False)


def _selftest_apply_twice_identical() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".config", "Cursor")
        _selftest_write_json(
            home / ".claude.json",
            {"numStartups": 3, "mcpServers": {}},
        )
        env = _selftest_env(home / "bin")
        buf1 = io.StringIO()
        with contextlib.redirect_stdout(buf1):
            rc1 = main(["apply", "--home", str(home)], env)
        out1 = buf1.getvalue()
        b1_cursor = (home / ".cursor/mcp.json").read_bytes()
        b1_claude = (home / ".claude.json").read_bytes()
        buf2 = io.StringIO()
        calls, restore = _selftest_trap_writes()
        try:
            with contextlib.redirect_stdout(buf2):
                rc2 = main(["apply", "--home", str(home)], env)
        finally:
            restore()
        _expect(calls, [])
        out2 = buf2.getvalue()
        b2_cursor = (home / ".cursor/mcp.json").read_bytes()
        b2_claude = (home / ".claude.json").read_bytes()
        _expect(rc1, 0)
        _expect(rc2, 0)
        _expect(out2.splitlines(), [line.replace("  configured", "  present") for line in out1.splitlines()])
        _expect("configured" in out2, False)
        _expect(b2_cursor, b1_cursor)
        _expect(b2_claude, b1_claude)
        cursor_data = json.loads(b1_cursor.decode("utf-8"))
        _expect(
            cursor_data["mcpServers"]["jira"],
            {"type": "http", "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"},
        )
        _expect(len(cursor_data["mcpServers"]), 11)
        claude_data = json.loads(b1_claude.decode("utf-8"))
        _expect(len(claude_data["mcpServers"]), 11)
        _expect(out1.splitlines()[0], "cursor  amplitude  configured")
        catalog = load(_SHIPPED)
        detected = detect(home, env)
        _expect([s for s in plan(catalog, detected, env) if s.action == "add"], [])


def _selftest_trap_writes() -> tuple[list[Any], Any]:
    calls: list[Any] = []
    real = (_owner("_write_atomic").__dict__["_write_atomic"], os.replace)
    _owner("_write_atomic").__dict__["_write_atomic"] = lambda *a, **k: calls.append(("_write_atomic", a))
    os.replace = lambda *a, **k: calls.append(("os.replace", a))

    def restore() -> None:
        _owner("_write_atomic").__dict__["_write_atomic"], os.replace = real

    return calls, restore


def _selftest_apply_present_only_no_write() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".config", "Cursor")
        servers = {
            s.name: {"type": "http", "url": s.url, "headers": {"X-Keep": "1"}, "note": "mine"}
            for s in load(_SHIPPED).servers
        }
        configs = [home / ".cursor/mcp.json", home / ".claude.json"]
        for path in configs:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"keep": 1, "mcpServers": servers}, separators=(",", ":")))
            os.utime(path, ns=(1_000_000_000, 1_000_000_000))
        before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in configs]
        env = _selftest_env(home / "bin")
        actions = {s.action for s in plan(load(_SHIPPED), detect(home, env), env)}
        _expect(actions, {"present"})
        calls, restore = _selftest_trap_writes()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rc = main(["apply", "--home", str(home)], env)
        finally:
            restore()
        _expect((rc, calls), (0, []))
        _expect([(p.read_bytes(), p.stat().st_mtime_ns) for p in configs], before)


def _selftest_apply_preserves_conflict() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_write_json(
            home / ".claude.json",
            {
                "mcpServers": {
                    "datadog": {
                        "type": "http",
                        "url": "https://example.com/dd",
                    }
                }
            },
        )
        env = _selftest_env(home / "bin")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["apply", "--home", str(home)], env)
        _expect(rc, 0)
        data = json.loads((home / ".claude.json").read_text(encoding="utf-8"))
        _expect(
            data["mcpServers"]["datadog"],
            {"type": "http", "url": "https://example.com/dd"},
        )
        _expect(len(data["mcpServers"]), 11)
        lines = buf.getvalue().splitlines()
        _expect(
            "claude-code  datadog  skipped (conflict)  ~/.claude.json has datadog pointing at https://example.com/dd"
            in lines,
            True,
        )


def _selftest_apply_keeps_unrelated_keys() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        projects = {"/repo": {"mcpServers": {"p": {"command": "x"}}}}
        _selftest_write_json(
            home / ".claude.json",
            {
                "numStartups": 3,
                "projects": projects,
                "mcpServers": {"mine": {"command": "my-tool"}},
                "zLast": True,
            },
        )
        env = _selftest_env(home / "bin")
        with contextlib.redirect_stdout(io.StringIO()):
            main(["apply", "--home", str(home)], env)
        data = json.loads((home / ".claude.json").read_text(encoding="utf-8"))
        _expect(list(data.keys()), ["numStartups", "projects", "mcpServers", "zLast"])
        _expect(data["projects"], projects)
        _expect(data["zLast"], True)
        _expect(list(data["mcpServers"])[0], "mine")
        _expect(data["mcpServers"]["mine"], {"command": "my-tool"})
        _expect(len(data["mcpServers"]), 12)


def _selftest_apply_atomic() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_write_json(home / ".claude.json", {"keep": 1, "mcpServers": {}})
        target = home / ".claude.json"
        original = target.read_bytes()
        catalog = load(_SHIPPED)
        env = _selftest_env(home / "bin")

        real_replace = os.replace

        def crash_replace(src: str, dst: str) -> None:
            raise OSError("simulated crash")

        os.replace = crash_replace
        try:
            try:
                apply(catalog, home, env)
            except OSError:
                pass
            else:
                raise AssertionError("expected OSError from apply")
        finally:
            os.replace = real_replace
        _expect(target.read_bytes(), original)
        _expect(
            sorted(p.name for p in home.iterdir() if p.name.endswith(".tmp")),
            [],
        )

        real_fsync = os.fsync

        def crash_fsync(fd: int) -> None:
            raise OSError("simulated crash")

        os.fsync = crash_fsync
        try:
            try:
                apply(catalog, home, env)
            except OSError:
                pass
            else:
                raise AssertionError("expected OSError from apply")
        finally:
            os.fsync = real_fsync
        _expect(target.read_bytes(), original)
        _expect(
            sorted(p.name for p in home.iterdir() if p.name.endswith(".tmp")),
            [],
        )


def _selftest_claude_plugin_cache() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_write_json(home / ".claude.json", {"mcpServers": {}})
        plugin_root = home / ".claude/plugins/cache/mkt/mcp-jira/1.0.0"
        _selftest_write_json(
            plugin_root / ".claude-plugin/plugin.json",
            {
                "name": "mcp-jira",
                "mcpServers": {
                    "jira": {
                        "type": "http",
                        "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp",
                    }
                },
            },
        )
        env = _selftest_env(home / "bin")
        detected = detect(home, env)
        steps = plan(load(_SHIPPED), detected, env)
        jira = next(s for s in steps if s.server == "jira")
        _expect(
            jira,
            Step("claude-code", "jira", "mcp-proxy", "via-plugin", "plugin mcp-jira"),
        )
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            main(["apply", "--home", str(home)], env)
        data = json.loads((home / ".claude.json").read_text(encoding="utf-8"))
        _expect("jira" in data["mcpServers"], False)
        _expect(len(data["mcpServers"]), 10)
        _expect(
            "claude-code  jira  skipped (via-plugin)  plugin mcp-jira"
            in buf.getvalue().splitlines(),
            True,
        )


def _selftest_apply_blocked_untouched() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".config", "Cursor")
        cfg = home / ".cursor/mcp.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text("{not json", encoding="utf-8")
        original = cfg.read_bytes()
        env = _selftest_env(home / "bin")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["apply", "--home", str(home)], env)
        _expect(rc, 0)
        _expect(cfg.read_bytes(), original)
        lines = buf.getvalue().splitlines()
        _expect(len(lines), 11)
        for line in lines:
            _expect("skipped (blocked)" in line, True)


def _selftest_apply_unread_cache_blocked() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_write_json(home / ".claude.json", {"mcpServers": {}})
        _selftest_write_json(home / ".claude/plugins/installed_plugins.json", {"plugins": {}})
        original = (home / ".claude.json").read_bytes()
        env = _selftest_env(home / "bin")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["apply", "--home", str(home)], env)
        _expect(rc, 0)
        _expect((home / ".claude.json").read_bytes(), original)
        lines = buf.getvalue().splitlines()
        _expect(lines[0], f"claude-code  amplitude  skipped (blocked)  {_UNREAD}")
        _expect(len(lines), 11)
        _expect({line.split("  ", 2)[2] for line in lines}, {f"skipped (blocked)  {_UNREAD}"})


def _selftest_make_transport(
    script: dict[str, tuple[int, dict[str, str], bytes] | BaseException],
) -> tuple[Transport, list[tuple[str, dict[str, str], dict]]]:
    sent: list[tuple[str, dict[str, str], dict]] = []

    def transport(url: str, headers: dict[str, str], body: bytes) -> tuple[int, dict[str, str], bytes]:
        parsed = json.loads(body.decode("utf-8"))
        method = parsed["method"]
        outcome = script[method]
        if isinstance(outcome, BaseException):
            raise outcome
        sent.append((url, dict(headers), parsed))
        return outcome

    return transport, sent


def _selftest_json_rpc_result(result: dict) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}).encode("utf-8")


def _selftest_allowlist_shipped() -> None:
    catalog = load(_SHIPPED)
    al = load_allowlist(_ALLOWLIST, catalog)
    hosted = sorted(s.name for s in catalog.servers if isinstance(s, Hosted))
    _expect(sorted(al.keys()), hosted)
    _expect({n: (e.tool, e.arguments) for n, e in al.items()}, {
        "amplitude": (None, {}),
        "confluence": ("confluence_list_all_spaces", {}),
        "datadog": ("search_datadog_dashboards", {"count": 1}),
        "datadog-gov": (None, {}),
        "gmail": ("list_labels", {}),
        "google-calendar": ("list_calendars", {}),
        "google-docs": (None, {}),
        "google-drive": ("list_recent_files", {}),
        "google-sheets": (None, {}),
        "google-slides": (None, {}),
        "jira": ("jira_get_current_user", {}),
    })
    for name, entry in al.items():
        _expect(entry.todo is not None and entry.todo.startswith(f"{name}: "), True)
    raw = json.loads(_ALLOWLIST.read_text(encoding="utf-8"))["servers"]
    _expect(
        sorted(n for n, e in raw.items() if e.get("readonly") is True and e.get("source") and e.get("why")),
        ["confluence", "datadog", "gmail", "google-calendar", "google-drive", "jira"],
    )


def _selftest_allowlist_refuses_write_tools() -> None:
    catalog = load(_SHIPPED)
    base = json.loads(_ALLOWLIST.read_text(encoding="utf-8"))
    writes = [
        "reply", "forward", "jira_transition_issue", "jira_assign_issues", "jira_add_comment",
        "sendMessage", "archive-thread", "send_message", "create_draft", "trash_thread", "update_values", "delete_event",
        "jira_create_issue", "remove_member", "modify_labels", "move_file", "share_file",
        "post_comment", "copy_file", "respond_to_event", "write_file", "set_permissions",
        "patch_page", "label_thread", "apply_sensitive_thread_label", "insert_dimension",
    ]
    refused = []
    for tool in writes:
        servers = dict(base["servers"])
        servers["gmail"] = {
            "tool": tool, "arguments": {}, "readonly": True, "source": "s", "why": "w", "todo": "gmail: x",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "allowlist.json"
            path.write_text(json.dumps({"schema": 1, "status": "draft", "servers": servers}))
            try:
                load_allowlist(path, catalog)
            except CatalogError as exc:
                refused.extend(exc.errors)
    _expect(refused, [
        f"allowlist gmail: {t} looks like a write tool and cannot be allowlisted" for t in writes
    ])
    _expect(
        [t for t in ("confluence_list_all_spaces", "search_datadog_dashboards", "list_labels",
                     "list_calendars", "list_recent_files", "jira_get_current_user")
         if _looks_like_write(t)],
        [],
    )


def _selftest_allowlist_requires_attestation() -> None:
    catalog = load(_SHIPPED)
    base = json.loads(_ALLOWLIST.read_text(encoding="utf-8"))
    attested = {"tool": "list_labels", "arguments": {}, "readonly": True, "source": "s", "why": "w"}
    cases = [
        ({k: v for k, v in attested.items() if k != "readonly"}, ["allowlist gmail: list_labels needs readonly: true"]),
        ({**attested, "readonly": False}, ["allowlist gmail: list_labels needs readonly: true"]),
        ({**attested, "readonly": "true"}, ["allowlist gmail: list_labels needs readonly: true"]),
        ({k: v for k, v in attested.items() if k != "why"}, ["allowlist gmail: list_labels needs a why"]),
        ({**attested, "source": "  "}, ["allowlist gmail: list_labels needs a source"]),
    ]
    got = []
    for entry, _ in cases:
        servers = {**base["servers"], "gmail": entry}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "allowlist.json"
            path.write_text(json.dumps({"schema": 1, "status": "draft", "servers": servers}))
            try:
                load_allowlist(path, catalog)
                got.append([])
            except CatalogError as exc:
                got.append(exc.errors)
    _expect(got, [errors for _, errors in cases])


def _selftest_allowlist_rejects() -> None:
    catalog = load(_SHIPPED)
    base = json.loads(_ALLOWLIST.read_text(encoding="utf-8"))
    servers = dict(base["servers"])
    del servers["gmail"]
    servers["nope"] = {"tool": None, "arguments": {}, "todo": "nope: x"}
    servers["jira"] = {"tool": None, "arguments": {}}
    bad = {"schema": 1, "status": "draft", "servers": servers}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(bad, fh)
        path = Path(fh.name)
    try:
        try:
            load_allowlist(path, catalog)
        except CatalogError as exc:
            _expect(
                exc.errors,
                [
                    "allowlist jira: a server with no tool needs a todo",
                    "allowlist: no entry for gmail",
                    "allowlist: nope is not a hosted server",
                ],
            )
        else:
            raise AssertionError("expected CatalogError")
    finally:
        path.unlink()


def _selftest_verify_200_ok() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    jira = next(s for s in catalog.servers if s.name == "jira")
    init_body = _selftest_json_rpc_result(
        {"protocolVersion": "2025-06-18", "capabilities": {}}
    )
    list_body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "result": {
                "tools": [
                    {"name": "jira_get_current_user"},
                    {"name": "jira_create_issue"},
                ]
            },
        }
    ).encode()
    call_body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "result": {"content": [], "isError": False},
        }
    ).encode()
    transport, sent = _selftest_make_transport(
        {
            "initialize": (
                200,
                {"Content-Type": "application/json", "Mcp-Session-Id": "s-1"},
                init_body,
            ),
            "notifications/initialized": (202, {}, b""),
            "tools/list": (200, {"Content-Type": "application/json"}, list_body),
            "tools/call": (200, {"Content-Type": "application/json"}, call_body),
        }
    )
    v = verify_server(transport, jira, allowlist, None)
    _expect(v, Verdict("jira", "ok", "none", "jira_get_current_user answered"))
    _expect([b["method"] for _, _, b in sent], [
        "initialize",
        "notifications/initialized",
        "tools/list",
        "tools/call",
    ])
    call_req = next(b for _, _, b in sent if b["method"] == "tools/call")
    _expect(call_req["params"], {"name": "jira_get_current_user", "arguments": {}})
    for _, headers, body in sent[1:]:
        _expect(headers.get("Mcp-Session-Id"), "s-1")


def _selftest_verify_401_needs_auth() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    gmail = next(s for s in catalog.servers if s.name == "gmail")
    transport, sent = _selftest_make_transport({"initialize": (401, {}, b"")})
    v = verify_server(transport, gmail, allowlist, None)
    _expect(v, Verdict("gmail", "needs-auth", "none", "401 from initialize: not signed in yet"))
    _expect(len(sent), 1)


def _selftest_verify_403_needs_auth() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    gmail = next(s for s in catalog.servers if s.name == "gmail")
    json_h = {"Content-Type": "application/json"}
    transport, sent = _selftest_make_transport({
        "initialize": (200, json_h, json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}}).encode()),
        "notifications/initialized": (202, {}, b""),
        "tools/list": (200, json_h, json.dumps(
            {"jsonrpc": "2.0", "id": 2, "result": {"tools": [{"name": "list_labels"}]}}
        ).encode()),
        "tools/call": (403, {}, b"forbidden"),
    })
    _expect(
        verify_server(transport, gmail, allowlist, None),
        Verdict("gmail", "needs-auth", "none", "403 from list_labels: sign-in lacks access, re-authorize"),
    )
    _expect([b["method"] for _, _, b in sent][-1], "tools/call")


def _skill_status_problems(text: str, urls: list[str]) -> list[str]:
    problems: list[str] = []
    section = text.split("\n## Verify statuses\n", 1)[1].split("\n## ", 1)[0] if "\n## Verify statuses\n" in text else ""
    named = re.findall(r"^\| `([^`]+)` \|", section, re.M)
    if sorted(named) != sorted(get_args(Status)):
        problems.append(f"Verify statuses table names {sorted(named)}, verify emits {sorted(get_args(Status))}")
    if "unconfirmed" in text.lower():
        problems.append("SKILL.md names unconfirmed")
    problems.extend(f"SKILL.md copies {url} from servers.json" for url in urls if url in text)
    return problems


def _selftest_skill_statuses() -> None:
    urls = [s.url for s in load(_SHIPPED).servers if isinstance(s, Hosted)]
    _expect(_skill_status_problems(_SKILL.read_text(encoding="utf-8"), urls), [])
    table = "\n## Verify statuses\n\n| Status |\n| --- |\n| `ok` |\n| `needs-auth` |\n| `broken` |\n| `unreachable` |\n"
    _expect(_skill_status_problems(table, urls), [])
    _expect(_skill_status_problems(table + "| `unconfirmed` |\n", urls), [
        "Verify statuses table names ['broken', 'needs-auth', 'ok', 'unconfirmed', 'unreachable'], "
        "verify emits ['broken', 'needs-auth', 'ok', 'unreachable']",
        "SKILL.md names unconfirmed",
    ])


def _selftest_verify_500_broken() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    gmail = next(s for s in catalog.servers if s.name == "gmail")
    transport, sent = _selftest_make_transport({"initialize": (500, {}, b"oops")})
    v = verify_server(transport, gmail, allowlist, None)
    _expect(v, Verdict("gmail", "broken", "none", "500 from initialize"))
    _expect(len(sent), 1)


def _selftest_verify_200_no_message() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    docs = next(s for s in catalog.servers if s.name == "google-docs")
    json_h = {"Content-Type": "application/json"}
    transport, _ = _selftest_make_transport({
        "initialize": (200, json_h, json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}}).encode()),
        "notifications/initialized": (202, {}, b""),
        "tools/list": (200, {"Content-Type": "text/html"}, b"<html>sign in</html>"),
    })
    _expect(
        verify_server(transport, docs, allowlist, None),
        Verdict("google-docs", "broken", "none", "tools/list answered with no JSON-RPC message"),
    )


def _selftest_verify_unreachable() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    gmail = next(s for s in catalog.servers if s.name == "gmail")
    transport, sent = _selftest_make_transport(
        {"initialize": OSError("connection refused")}
    )
    v = verify_server(transport, gmail, allowlist, None)
    _expect(v, Verdict("gmail", "unreachable", "none", "initialize: connection refused"))
    _expect(sent, [])


def _selftest_verify_sse() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    datadog = next(s for s in catalog.servers if s.name == "datadog")
    init_body = _selftest_json_rpc_result({"protocolVersion": "2025-06-18"})
    sse = (
        b"event: message\ndata: "
        + json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "result": {"tools": [{"name": "search_datadog_dashboards"}]},
            }
        ).encode()
        + b"\n\n"
    )
    call_body = json.dumps(
        {"jsonrpc": "2.0", "id": 3, "result": {"content": [], "isError": False}}
    ).encode()
    transport, sent = _selftest_make_transport(
        {
            "initialize": (200, {"Content-Type": "application/json"}, init_body),
            "notifications/initialized": (200, {}, b""),
            "tools/list": (200, {"Content-Type": "text/event-stream"}, sse),
            "tools/call": (200, {"Content-Type": "application/json"}, call_body),
        }
    )
    v = verify_server(transport, datadog, allowlist, None)
    _expect(v, Verdict("datadog", "ok", "none", "search_datadog_dashboards answered"))
    call_req = next(b for _, _, b in sent if b["method"] == "tools/call")
    _expect(call_req["params"]["arguments"], {"count": 1})


def _selftest_verify_no_tool_yet() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    docs = next(s for s in catalog.servers if s.name == "google-docs")
    init_body = _selftest_json_rpc_result({"protocolVersion": "2025-06-18"})
    list_body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "result": {"tools": [{"name": "a"}, {"name": "b"}]},
        }
    ).encode()
    transport, sent = _selftest_make_transport(
        {
            "initialize": (200, {"Content-Type": "application/json"}, init_body),
            "notifications/initialized": (200, {}, b""),
            "tools/list": (200, {"Content-Type": "application/json"}, list_body),
        }
    )
    v = verify_server(transport, docs, allowlist, None)
    _expect(
        v,
        Verdict(
            "google-docs",
            "needs-auth",
            "none",
            "tools/list answered (2 tools) but sign-in could not be confirmed; "
            "no allowlisted read tool yet",
        ),
    )
    _expect("tools/call" in [b["method"] for _, _, b in sent], False)


def _selftest_verify_tool_missing() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    jira = next(s for s in catalog.servers if s.name == "jira")
    init_body = _selftest_json_rpc_result({"protocolVersion": "2025-06-18"})
    list_body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "result": {"tools": [{"name": "jira_create_issue"}]},
        }
    ).encode()
    transport, sent = _selftest_make_transport(
        {
            "initialize": (200, {"Content-Type": "application/json"}, init_body),
            "notifications/initialized": (200, {}, b""),
            "tools/list": (200, {"Content-Type": "application/json"}, list_body),
        }
    )
    v = verify_server(transport, jira, allowlist, None)
    _expect(
        v,
        Verdict("jira", "broken", "none", "allowlisted jira_get_current_user is not in tools/list"),
    )
    _expect("tools/call" in [b["method"] for _, _, b in sent], False)


def _selftest_allowlist_refuses_unlisted() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    jira = next(s for s in catalog.servers if s.name == "jira")
    transport, sent = _selftest_make_transport({})
    try:
        call_read_tool(
            transport,
            jira.url,
            {},
            allowlist,
            "jira",
            "jira_create_issue",
            {},
            1,
        )
    except Refused as exc:
        _expect(str(exc), "jira_create_issue is not on the read-only allowlist for jira")
    else:
        raise AssertionError("expected Refused")
    _expect(sent, [])
    try:
        call_read_tool(
            transport,
            jira.url,
            {},
            allowlist,
            "jira",
            "list_labels",
            {},
            1,
        )
    except Refused as exc:
        _expect(str(exc), "list_labels is not on the read-only allowlist for jira")
    else:
        raise AssertionError("expected Refused")
    _expect(sent, [])
    try:
        call_read_tool(
            transport,
            jira.url,
            {},
            allowlist,
            "jira",
            "jira_get_current_user",
            {"x": 1},
            1,
        )
    except Refused as exc:
        _expect(
            str(exc), "jira_get_current_user is not on the read-only allowlist for jira"
        )
    else:
        raise AssertionError("expected Refused")
    _expect(sent, [])


def _selftest_verify_token_redacted() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    jira = next(s for s in catalog.servers if s.name == "jira")
    init_body = _selftest_json_rpc_result({"protocolVersion": "2025-06-18"})
    list_body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "error": {"code": -32000, "message": "bad bearer sekret-123"},
        }
    ).encode()
    transport, sent = _selftest_make_transport(
        {
            "initialize": (200, {"Content-Type": "application/json"}, init_body),
            "notifications/initialized": (200, {}, b""),
            "tools/list": (200, {"Content-Type": "application/json"}, list_body),
        }
    )
    env = {"CONNECT_MCP_TOKEN_JIRA": "sekret-123"}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = main(["verify", "--server", "jira"], env, transport)
    out = buf.getvalue()
    _expect(rc, 1)
    _expect("sekret-123" in out, False)
    _expect(
        out.splitlines()[0],
        "jira  broken  path: env-token  tools/list returned an error: bad bearer [redacted]",
    )
    _expect(sent[0][1].get("Authorization"), "Bearer sekret-123")


def _selftest_verify_cli_needs_auth_note() -> None:
    transport, _sent = _selftest_make_transport({"initialize": (401, {}, b"")})
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = main(["verify"], {}, transport)
    lines = buf.getvalue().splitlines()
    _expect(rc, 1)
    _expect(len(lines), 12)
    for line in lines[:11]:
        parts = line.split("  ", 2)
        _expect(parts[1], "needs-auth")
    _expect(lines[-1], _NEEDS_AUTH_NOTE)


def _selftest_verify_no_writes() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    init_body = _selftest_json_rpc_result({"protocolVersion": "2025-06-18"})
    list_body = json.dumps(
        {"jsonrpc": "2.0", "id": 2, "result": {"tools": []}}
    ).encode()
    ok_script = {
        "initialize": (200, {"Content-Type": "application/json"}, init_body),
        "notifications/initialized": (200, {}, b""),
        "tools/list": (200, {"Content-Type": "application/json"}, list_body),
    }

    def fake_ok(
        script: dict[str, tuple[int, dict[str, str], bytes] | BaseException],
    ) -> Transport:
        transport, _ = _selftest_make_transport(script)
        return transport

    skill_dir = _CONNECT_PATH.parent.parent
    old_cwd = Path.cwd()
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        os.chdir(home)
        try:
            before_home = _selftest_snapshot(home)
            before_skill = _selftest_snapshot(skill_dir)
            transport = fake_ok(ok_script)
            with contextlib.redirect_stdout(io.StringIO()):
                main(["verify"], {"HOME": str(home)}, transport)
            _expect(_selftest_snapshot(home), before_home)
            _expect(_selftest_snapshot(skill_dir), before_skill)
        finally:
            os.chdir(old_cwd)


def _selftest_apply_symlink_kept() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        real = home / "dotfiles/claude.json"
        _selftest_write_json(real, {"mcpServers": {}})
        link = home / ".claude.json"
        link.symlink_to(real)
        env = _selftest_env(home / "bin")
        with contextlib.redirect_stdout(io.StringIO()):
            main(["apply", "--home", str(home)], env)
        _expect(link.is_symlink(), True)
        data = json.loads(real.read_text(encoding="utf-8"))
        _expect(len(data["mcpServers"]), 11)


def _selftest_apply_keeps_indent(indent: int | str, head: list[str], tail: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        claude = home / ".claude.json"
        claude.write_text(
            json.dumps({"numStartups": 3, "mcpServers": {}}, indent=indent) + "\n",
            encoding="utf-8",
        )
        env = _selftest_env(home / "bin")
        with contextlib.redirect_stdout(io.StringIO()):
            rc = main(["apply", "--home", str(home)], env)
        lines = claude.read_text(encoding="utf-8").splitlines()
        _expect((rc, lines[:4], lines[-2:]), (0, head, tail))


def _selftest_apply_newline(trailing: bool) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        claude = home / ".claude.json"
        text = json.dumps({"numStartups": 3, "mcpServers": {}}, indent=2)
        claude.write_text(text + ("\n" if trailing else ""), encoding="utf-8")
        env = _selftest_env(home / "bin")
        with contextlib.redirect_stdout(io.StringIO()):
            main(["apply", "--home", str(home)], env)
        out = claude.read_text(encoding="utf-8")
        if trailing:
            _expect(out[-2:], "}\n")
        else:
            _expect(out[-1:], "}")


def _selftest_apply_concurrent_writer_kept() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        claude = home / ".claude.json"
        _selftest_write_json(claude, {"numStartups": 3, "mcpServers": {}})
        env = _selftest_env(home / "bin")
        other = {"type": "http", "url": "https://example.com/other"}
        real_read = _owner("_read_config_object").__dict__["_read_config_object"]

        def racing_read(config: Path, label: str) -> Any:
            result = real_read(config, label)
            _selftest_write_json(config, {"numStartups": 4, "mcpServers": {"other": other}})
            _owner("_read_config_object").__dict__["_read_config_object"] = real_read
            return result

        _owner("_read_config_object").__dict__["_read_config_object"] = racing_read
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = main(["apply", "--home", str(home)], env)
        finally:
            _owner("_read_config_object").__dict__["_read_config_object"] = real_read
        _expect(rc, 2)
        _expect(
            json.loads(claude.read_text(encoding="utf-8")),
            {"numStartups": 4, "mcpServers": {"other": other}},
        )
        _expect(
            buf.getvalue().splitlines(),
            ["error: ~/.claude.json changed while apply was running; nothing written to it, run apply again"],
        )


def _selftest_apply_lock_held(fallback: bool) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        claude = home / ".claude.json"
        _selftest_write_json(claude, {"mcpServers": {}})
        original = claude.read_bytes()
        lock = home / ".claude.json.lock"
        env = _selftest_env(home / "bin")
        real_fcntl = _owner("fcntl").__dict__["fcntl"]
        real_timeout = _owner("_LOCK_TIMEOUT_S").__dict__["_LOCK_TIMEOUT_S"]
        if not fallback and real_fcntl is None:
            return
        holder = None
        _owner("_LOCK_TIMEOUT_S").__dict__["_LOCK_TIMEOUT_S"] = 0.2
        try:
            if fallback:
                _owner("fcntl").__dict__["fcntl"] = None
                os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            else:
                holder = open(lock, "a", encoding="utf-8")
                real_fcntl.flock(holder.fileno(), real_fcntl.LOCK_EX)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["apply", "--home", str(home)], env)
            _expect(
                (rc, buf.getvalue().splitlines(), claude.read_bytes() == original),
                (
                    2,
                    ["error: ~/.claude.json is locked by another apply (.claude.json.lock); nothing written, run apply again"],
                    True,
                ),
            )
            if holder is not None:
                holder.close()
                holder = None
            if fallback:
                lock.unlink()
            with contextlib.redirect_stdout(io.StringIO()):
                rc_after = main(["apply", "--home", str(home)], env)
            _expect((rc_after, lock.exists()), (0, False))
        finally:
            _owner("fcntl").__dict__["fcntl"] = real_fcntl
            _owner("_LOCK_TIMEOUT_S").__dict__["_LOCK_TIMEOUT_S"] = real_timeout
            if holder is not None:
                holder.close()


def _selftest_run(argv: list[str], env: dict[str, str] | None = None) -> tuple[int, str]:
    buf = io.StringIO()
    transport, _ = _selftest_make_transport({})
    with contextlib.redirect_stdout(buf):
        rc = main(argv, {} if env is None else env, transport)
    return rc, buf.getvalue()


def _selftest_reconcile_drift(mutate: Callable[[dict[str, Any]], Any]) -> list[Any]:
    rc, out = _selftest_run(["snapshot"])
    _expect(rc, 0)
    state = json.loads(out)
    mutate(state["servers"])
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "snapshot.json"
        path.write_text(json.dumps(state), encoding="utf-8")
        rc, out = _selftest_run(["reconcile", "--snapshot", str(path)])
    _expect(rc, 1)
    return json.loads(out)["drift"]


def _selftest_reconcile_no_drift() -> None:
    rc, out = _selftest_run(["snapshot"])
    _expect(rc, 0)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "snapshot.json"
        path.write_text(out, encoding="utf-8")
        rc, report = _selftest_run(["reconcile", "--snapshot", str(path)])
    _expect((rc, json.loads(report)), (0, {"schema": 1, "drift": []}))


def _selftest_reconcile_added() -> None:
    drift = _selftest_reconcile_drift(lambda s: s.pop("amplitude"))
    _expect(drift, [{
        "server": "amplitude",
        "kind": "added",
        "expected": None,
        "actual": {
            "route": "amplitude",
            "url": "https://mcp.amplitude.com/mcp",
            "attestation": {"tool": None, "arguments": {}, "readonly": None, "source": None, "why": None},
        },
    }])


def _selftest_reconcile_removed() -> None:
    def add_old(servers: dict[str, Any]) -> None:
        servers["old-thing"] = {"route": "amplitude", "url": "https://mcp.amplitude.com/old", "attestation": None}

    drift = _selftest_reconcile_drift(add_old)
    _expect(drift, [{
        "server": "old-thing",
        "kind": "removed",
        "expected": {"route": "amplitude", "url": "https://mcp.amplitude.com/old", "attestation": None},
        "actual": None,
    }])


def _selftest_reconcile_route_changed() -> None:
    drift = _selftest_reconcile_drift(lambda s: s["amplitude"].update(route="google"))
    _expect(drift, [{"server": "amplitude", "kind": "route-changed", "expected": "google", "actual": "amplitude"}])


def _selftest_reconcile_url_changed() -> None:
    drift = _selftest_reconcile_drift(lambda s: s["amplitude"].update(url="https://example.com/mcp"))
    _expect(drift, [{
        "server": "amplitude",
        "kind": "url-changed",
        "expected": "https://example.com/mcp",
        "actual": "https://mcp.amplitude.com/mcp",
    }])


def _selftest_reconcile_attestation_changed() -> None:
    drift = _selftest_reconcile_drift(lambda s: s["amplitude"]["attestation"].update(readonly=True))
    _expect(drift, [{
        "server": "amplitude",
        "kind": "attestation-changed",
        "expected": {"tool": None, "arguments": {}, "readonly": True, "source": None, "why": None},
        "actual": {"tool": None, "arguments": {}, "readonly": None, "source": None, "why": None},
    }])


def _selftest_reconcile_write_tool_refused() -> None:
    base = json.loads(_ALLOWLIST.read_text(encoding="utf-8"))
    servers = {**base["servers"], "gmail": {**base["servers"]["gmail"], "tool": "modify_labels"}}
    refusal = "error: allowlist gmail: modify_labels looks like a write tool and cannot be allowlisted\n"
    with tempfile.TemporaryDirectory() as tmp:
        allowlist = Path(tmp) / "allowlist.json"
        allowlist.write_text(json.dumps({**base, "servers": servers}), encoding="utf-8")
        rc, out = _selftest_run(["reconcile", "--allowlist", str(allowlist)])
        snap_rc, snap_out = _selftest_run(["snapshot", "--allowlist", str(allowlist)])
    _expect((rc, out), (2, refusal))
    _expect((snap_rc, snap_out), (2, refusal))


def _selftest_reconcile_new_entry_fails() -> None:
    shipped = json.loads(_SHIPPED.read_text(encoding="utf-8"))
    allow = json.loads(_ALLOWLIST.read_text(encoding="utf-8"))
    new_server = {"name": "wk-new", "kind": "hosted", "url": "https://app.wdesk.com/s/mcp-proxy/wk-new/mcp"}
    new_entry = {"tool": "list_things", "arguments": {}, "todo": "wk-new: confirm list_things reads."}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        servers_path = root / "servers.json"
        servers_path.write_text(
            json.dumps({**shipped, "servers": [*shipped["servers"], new_server]}), encoding="utf-8"
        )
        allowlist_path = root / "allowlist.json"
        allowlist_path.write_text(
            json.dumps({**allow, "servers": {**allow["servers"], "wk-new": new_entry}}), encoding="utf-8"
        )
        snapshot_path = root / "snapshot.json"
        _, snap = _selftest_run(["snapshot"])
        snapshot_path.write_text(snap, encoding="utf-8")
        rc, out = _selftest_run([
            "reconcile",
            "--file", str(servers_path),
            "--allowlist", str(allowlist_path),
            "--snapshot", str(snapshot_path),
        ])
    _expect((rc, out.splitlines()), (2, [
        "error: allowlist wk-new: list_things needs readonly: true",
        "error: allowlist wk-new: list_things needs a source",
        "error: allowlist wk-new: list_things needs a why",
    ]))


def _selftest_reconcile_no_writes() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        home = root / "home"
        _selftest_write_json(home / ".cursor/mcp.json", {"mcpServers": {}})
        _selftest_write_json(home / ".claude.json", {"mcpServers": {}})
        repo = root / "repo"
        _selftest_write_json(repo / "servers.json", json.loads(_SHIPPED.read_text(encoding="utf-8")))
        (repo / "allowlist.json").write_bytes(_ALLOWLIST.read_bytes())
        _, out = _selftest_run(["snapshot"])
        clean = repo / "snapshot.json"
        clean.write_text(out, encoding="utf-8")
        drifted_state = json.loads(out)
        drifted_state["servers"]["amplitude"]["route"] = "google"
        drifted = repo / "drifted.json"
        drifted.write_text(json.dumps(drifted_state), encoding="utf-8")
        before_home = _selftest_snapshot(home)
        before_repo = _selftest_snapshot(repo)
        env = {"HOME": str(home)}
        args = ["--file", str(repo / "servers.json"), "--allowlist", str(repo / "allowlist.json")]
        rc_clean, _ = _selftest_run(["reconcile", *args, "--snapshot", str(clean)], env)
        rc_drift, _ = _selftest_run(["reconcile", *args, "--snapshot", str(drifted)], env)
        _expect((rc_clean, rc_drift), (0, 1))
        _expect(_selftest_snapshot(home), before_home)
        _expect(_selftest_snapshot(repo), before_repo)


def _selftest_reconcile_bad_record(mutate: Callable[[dict[str, Any]], Any]) -> tuple[int, list[str]]:
    rc, out = _selftest_run(["snapshot"])
    _expect(rc, 0)
    state = json.loads(out)
    mutate(state["servers"]["amplitude"])
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "snapshot.json"
        path.write_text(json.dumps(state), encoding="utf-8")
        rc, out = _selftest_run(["reconcile", "--snapshot", str(path)])
    return rc, out.splitlines()


def _selftest_reconcile_empty_record_refused() -> None:
    rc, lines = _selftest_reconcile_bad_record(lambda r: r.clear())
    _expect((rc, lines), (2, [
        "error: snapshot server amplitude: missing route",
        "error: snapshot server amplitude: missing url",
        "error: snapshot server amplitude: missing attestation",
    ]))


def _selftest_reconcile_missing_field_refused() -> None:
    rc, lines = _selftest_reconcile_bad_record(lambda r: r.pop("attestation"))
    _expect((rc, lines), (2, ["error: snapshot server amplitude: missing attestation"]))


def _selftest_reconcile_wrong_type_refused() -> None:
    rc, lines = _selftest_reconcile_bad_record(lambda r: r["attestation"].update(readonly="yes"))
    _expect((rc, lines), (2, ["error: snapshot server amplitude: attestation readonly must be true, false, or null"]))


_HARNESS_TOOLLESS = (
    "tools/list answered (0 tools) but sign-in could not be confirmed; "
    "no allowlisted read tool yet"
)
_HARNESS_UNREAD = "claude-code plugins unread; cannot rule out plugin-supplied server"
_HARNESS_NO_CLIENT_MSG = (
    "no supported client found; claude.ai, Claude Desktop and Cloud Agents "
    "take the steps in SKILL.md"
)
_HARNESS_TOOLS = {
    "confluence": "confluence_list_all_spaces",
    "datadog": "search_datadog_dashboards",
    "gmail": "list_labels",
    "google-calendar": "list_calendars",
    "google-drive": "list_recent_files",
    "jira": "jira_get_current_user",
}
# The real HOME is large and live clients write to it, so the guard covers the paths these
# fixtures could reach. --home is what keeps the harness out of the real HOME.
_HARNESS_GUARDED = (
    ".claude.json",
    ".claude",
    ".claude/plugins",
    ".config/Cursor",
    ".cursor",
    ".cursor/mcp.json",
    ".cursor/plugins/cache",
)
_HARNESS_SIGNED_IN = [
    f"amplitude  needs-auth  path: none  {_HARNESS_TOOLLESS}",
    "confluence  ok  path: none  confluence_list_all_spaces answered",
    "datadog  ok  path: none  search_datadog_dashboards answered",
    f"datadog-gov  needs-auth  path: none  {_HARNESS_TOOLLESS}",
    "gmail  ok  path: none  list_labels answered",
    "google-calendar  ok  path: none  list_calendars answered",
    f"google-docs  needs-auth  path: none  {_HARNESS_TOOLLESS}",
    "google-drive  ok  path: none  list_recent_files answered",
    f"google-sheets  needs-auth  path: none  {_HARNESS_TOOLLESS}",
    f"google-slides  needs-auth  path: none  {_HARNESS_TOOLLESS}",
    "jira  ok  path: none  jira_get_current_user answered",
]
_HARNESS_SIGNED_OUT = [
    "amplitude  needs-auth  path: none  401 from initialize: not signed in yet",
    "confluence  needs-auth  path: none  401 from initialize: not signed in yet",
    "datadog  needs-auth  path: none  401 from initialize: not signed in yet",
    "datadog-gov  needs-auth  path: none  401 from initialize: not signed in yet",
    "gmail  needs-auth  path: none  401 from initialize: not signed in yet",
    "google-calendar  needs-auth  path: none  401 from initialize: not signed in yet",
    "google-docs  needs-auth  path: none  401 from initialize: not signed in yet",
    "google-drive  needs-auth  path: none  401 from initialize: not signed in yet",
    "google-sheets  needs-auth  path: none  401 from initialize: not signed in yet",
    "google-slides  needs-auth  path: none  401 from initialize: not signed in yet",
    "jira  needs-auth  path: none  401 from initialize: not signed in yet",
]

_HARNESS_CURSOR_ONLY_JSON = """{
  "mcpServers": {
    "amplitude": {
      "type": "http",
      "url": "https://mcp.amplitude.com/mcp"
    },
    "confluence": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/confluence/mcp"
    },
    "datadog": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog/mcp"
    },
    "datadog-gov": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog-gov/mcp"
    },
    "gmail": {
      "type": "http",
      "url": "https://gmailmcp.googleapis.com/mcp/v1"
    },
    "google-calendar": {
      "type": "http",
      "url": "https://calendarmcp.googleapis.com/mcp/v1"
    },
    "google-docs": {
      "type": "http",
      "url": "https://docsmcp.googleapis.com/mcp/v1"
    },
    "google-drive": {
      "type": "http",
      "url": "https://drivemcp.googleapis.com/mcp/v1"
    },
    "google-sheets": {
      "type": "http",
      "url": "https://sheetsmcp.googleapis.com/mcp/v1"
    },
    "google-slides": {
      "type": "http",
      "url": "https://slidesmcp.googleapis.com/mcp/v1"
    },
    "jira": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"
    }
  }
}
"""

_HARNESS_CLAUDE_ONLY_JSON = """{
  "numStartups": 3,
  "mcpServers": {
    "amplitude": {
      "type": "http",
      "url": "https://mcp.amplitude.com/mcp"
    },
    "confluence": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/confluence/mcp"
    },
    "datadog": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog/mcp"
    },
    "datadog-gov": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog-gov/mcp"
    },
    "gmail": {
      "type": "http",
      "url": "https://gmailmcp.googleapis.com/mcp/v1"
    },
    "google-calendar": {
      "type": "http",
      "url": "https://calendarmcp.googleapis.com/mcp/v1"
    },
    "google-docs": {
      "type": "http",
      "url": "https://docsmcp.googleapis.com/mcp/v1"
    },
    "google-drive": {
      "type": "http",
      "url": "https://drivemcp.googleapis.com/mcp/v1"
    },
    "google-sheets": {
      "type": "http",
      "url": "https://sheetsmcp.googleapis.com/mcp/v1"
    },
    "google-slides": {
      "type": "http",
      "url": "https://slidesmcp.googleapis.com/mcp/v1"
    },
    "jira": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"
    }
  }
}"""

_HARNESS_BOTH_CONFLICT_CURSOR_JSON = """{
  "mcpServers": {
    "datadog": {
      "url": "https://example.com/dd"
    },
    "amplitude": {
      "type": "http",
      "url": "https://mcp.amplitude.com/mcp"
    },
    "confluence": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/confluence/mcp"
    },
    "datadog-gov": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog-gov/mcp"
    },
    "gmail": {
      "type": "http",
      "url": "https://gmailmcp.googleapis.com/mcp/v1"
    },
    "google-calendar": {
      "type": "http",
      "url": "https://calendarmcp.googleapis.com/mcp/v1"
    },
    "google-docs": {
      "type": "http",
      "url": "https://docsmcp.googleapis.com/mcp/v1"
    },
    "google-drive": {
      "type": "http",
      "url": "https://drivemcp.googleapis.com/mcp/v1"
    },
    "google-sheets": {
      "type": "http",
      "url": "https://sheetsmcp.googleapis.com/mcp/v1"
    },
    "google-slides": {
      "type": "http",
      "url": "https://slidesmcp.googleapis.com/mcp/v1"
    },
    "jira": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"
    }
  }
}"""

_HARNESS_BOTH_CONFLICT_CLAUDE_JSON = """{
  "numStartups": 3,
  "mcpServers": {
    "datadog": {
      "type": "http",
      "url": "https://example.com/dd"
    },
    "amplitude": {
      "type": "http",
      "url": "https://mcp.amplitude.com/mcp"
    },
    "confluence": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/confluence/mcp"
    },
    "datadog-gov": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog-gov/mcp"
    },
    "gmail": {
      "type": "http",
      "url": "https://gmailmcp.googleapis.com/mcp/v1"
    },
    "google-calendar": {
      "type": "http",
      "url": "https://calendarmcp.googleapis.com/mcp/v1"
    },
    "google-docs": {
      "type": "http",
      "url": "https://docsmcp.googleapis.com/mcp/v1"
    },
    "google-drive": {
      "type": "http",
      "url": "https://drivemcp.googleapis.com/mcp/v1"
    },
    "google-sheets": {
      "type": "http",
      "url": "https://sheetsmcp.googleapis.com/mcp/v1"
    },
    "google-slides": {
      "type": "http",
      "url": "https://slidesmcp.googleapis.com/mcp/v1"
    },
    "jira": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"
    }
  }
}"""

_HARNESS_BOTH_IDENTICAL_CURSOR_JSON = """{
  "mcpServers": {
    "jira": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"
    },
    "amplitude": {
      "type": "http",
      "url": "https://mcp.amplitude.com/mcp"
    },
    "confluence": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/confluence/mcp"
    },
    "datadog": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog/mcp"
    },
    "datadog-gov": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog-gov/mcp"
    },
    "gmail": {
      "type": "http",
      "url": "https://gmailmcp.googleapis.com/mcp/v1"
    },
    "google-calendar": {
      "type": "http",
      "url": "https://calendarmcp.googleapis.com/mcp/v1"
    },
    "google-docs": {
      "type": "http",
      "url": "https://docsmcp.googleapis.com/mcp/v1"
    },
    "google-drive": {
      "type": "http",
      "url": "https://drivemcp.googleapis.com/mcp/v1"
    },
    "google-sheets": {
      "type": "http",
      "url": "https://sheetsmcp.googleapis.com/mcp/v1"
    },
    "google-slides": {
      "type": "http",
      "url": "https://slidesmcp.googleapis.com/mcp/v1"
    }
  }
}"""

_HARNESS_BOTH_IDENTICAL_CLAUDE_JSON = """{
  "numStartups": 3,
  "mcpServers": {
    "jira": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"
    },
    "amplitude": {
      "type": "http",
      "url": "https://mcp.amplitude.com/mcp"
    },
    "confluence": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/confluence/mcp"
    },
    "datadog": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog/mcp"
    },
    "datadog-gov": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog-gov/mcp"
    },
    "gmail": {
      "type": "http",
      "url": "https://gmailmcp.googleapis.com/mcp/v1"
    },
    "google-calendar": {
      "type": "http",
      "url": "https://calendarmcp.googleapis.com/mcp/v1"
    },
    "google-docs": {
      "type": "http",
      "url": "https://docsmcp.googleapis.com/mcp/v1"
    },
    "google-drive": {
      "type": "http",
      "url": "https://drivemcp.googleapis.com/mcp/v1"
    },
    "google-sheets": {
      "type": "http",
      "url": "https://sheetsmcp.googleapis.com/mcp/v1"
    },
    "google-slides": {
      "type": "http",
      "url": "https://slidesmcp.googleapis.com/mcp/v1"
    }
  }
}"""

_HARNESS_PLUGIN_CURSOR_JSON = """{
  "mcpServers": {
    "amplitude": {
      "type": "http",
      "url": "https://mcp.amplitude.com/mcp"
    },
    "confluence": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/confluence/mcp"
    },
    "datadog": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog/mcp"
    },
    "datadog-gov": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog-gov/mcp"
    },
    "gmail": {
      "type": "http",
      "url": "https://gmailmcp.googleapis.com/mcp/v1"
    },
    "google-calendar": {
      "type": "http",
      "url": "https://calendarmcp.googleapis.com/mcp/v1"
    },
    "google-docs": {
      "type": "http",
      "url": "https://docsmcp.googleapis.com/mcp/v1"
    },
    "google-drive": {
      "type": "http",
      "url": "https://drivemcp.googleapis.com/mcp/v1"
    },
    "google-sheets": {
      "type": "http",
      "url": "https://sheetsmcp.googleapis.com/mcp/v1"
    },
    "google-slides": {
      "type": "http",
      "url": "https://slidesmcp.googleapis.com/mcp/v1"
    }
  }
}
"""

_HARNESS_NO_CLIENT = {
    "dirs": (),
    "files": {},
    "outcomes": {"*": "signed-out"},
    "detect": ["Cursor desktop: not found", "Claude Code: not found"],
    "plan": [_HARNESS_NO_CLIENT_MSG],
    "apply": [_HARNESS_NO_CLIENT_MSG],
    "tree": [],
    "configs": {},
    "verify": (1, _HARNESS_SIGNED_OUT),
}

_HARNESS_CURSOR_ONLY = {
    "dirs": (".config/Cursor",),
    "files": {},
    "outcomes": {"*": "signed-in"},
    "detect": ["Cursor desktop: found (~/.config/Cursor)", "Claude Code: not found"],
    "plan": [
        "Cursor desktop: found (~/.config/Cursor)",
        "Claude Code: not found",
        "cursor  amplitude  add",
        "cursor  confluence  add",
        "cursor  datadog  add",
        "cursor  datadog-gov  add",
        "cursor  gmail  add",
        "cursor  google-calendar  add",
        "cursor  google-docs  add",
        "cursor  google-drive  add",
        "cursor  google-sheets  add",
        "cursor  google-slides  add",
        "cursor  jira  add",
    ],
    "apply": [
        "cursor  amplitude  configured",
        "cursor  confluence  configured",
        "cursor  datadog  configured",
        "cursor  datadog-gov  configured",
        "cursor  gmail  configured",
        "cursor  google-calendar  configured",
        "cursor  google-docs  configured",
        "cursor  google-drive  configured",
        "cursor  google-sheets  configured",
        "cursor  google-slides  configured",
        "cursor  jira  configured",
    ],
    "tree": [".cursor/mcp.json"],
    "configs": {".cursor/mcp.json": _HARNESS_CURSOR_ONLY_JSON},
    "verify": (1, _HARNESS_SIGNED_IN),
}

_HARNESS_CLAUDE_CODE_ONLY = {
    "dirs": (),
    "files": {".claude.json": '{"numStartups": 3}'},
    "outcomes": {"*": "signed-in"},
    "detect": ["Cursor desktop: not found", "Claude Code: found (~/.claude.json)"],
    "plan": [
        "Cursor desktop: not found",
        "Claude Code: found (~/.claude.json)",
        "claude-code  amplitude  add",
        "claude-code  confluence  add",
        "claude-code  datadog  add",
        "claude-code  datadog-gov  add",
        "claude-code  gmail  add",
        "claude-code  google-calendar  add",
        "claude-code  google-docs  add",
        "claude-code  google-drive  add",
        "claude-code  google-sheets  add",
        "claude-code  google-slides  add",
        "claude-code  jira  add",
    ],
    "apply": [
        "claude-code  amplitude  configured",
        "claude-code  confluence  configured",
        "claude-code  datadog  configured",
        "claude-code  datadog-gov  configured",
        "claude-code  gmail  configured",
        "claude-code  google-calendar  configured",
        "claude-code  google-docs  configured",
        "claude-code  google-drive  configured",
        "claude-code  google-sheets  configured",
        "claude-code  google-slides  configured",
        "claude-code  jira  configured",
    ],
    "tree": [".claude.json"],
    "configs": {".claude.json": _HARNESS_CLAUDE_ONLY_JSON},
    "verify": (1, _HARNESS_SIGNED_IN),
}

_HARNESS_BOTH_CONFLICT = {
    "dirs": (".config/Cursor",),
    "files": {
        ".cursor/mcp.json": '{"mcpServers": {"datadog": {"url": "https://example.com/dd"}}}',
        ".claude.json": (
            '{"numStartups": 3, "mcpServers": '
            '{"datadog": {"type": "http", "url": "https://example.com/dd"}}}'
        ),
    },
    "outcomes": {"*": "signed-in", "datadog": "server-error", "gmail": "unreachable"},
    "detect": [
        "Cursor desktop: found (~/.config/Cursor)",
        "Claude Code: found (~/.claude.json)",
    ],
    "plan": [
        "Cursor desktop: found (~/.config/Cursor)",
        "Claude Code: found (~/.claude.json)",
        "cursor  amplitude  add",
        "cursor  confluence  add",
        "cursor  datadog  conflict  ~/.cursor/mcp.json has datadog pointing at https://example.com/dd",
        "cursor  datadog-gov  add",
        "cursor  gmail  add",
        "cursor  google-calendar  add",
        "cursor  google-docs  add",
        "cursor  google-drive  add",
        "cursor  google-sheets  add",
        "cursor  google-slides  add",
        "cursor  jira  add",
        "claude-code  amplitude  add",
        "claude-code  confluence  add",
        "claude-code  datadog  conflict  ~/.claude.json has datadog pointing at https://example.com/dd",
        "claude-code  datadog-gov  add",
        "claude-code  gmail  add",
        "claude-code  google-calendar  add",
        "claude-code  google-docs  add",
        "claude-code  google-drive  add",
        "claude-code  google-sheets  add",
        "claude-code  google-slides  add",
        "claude-code  jira  add",
    ],
    "apply": [
        "cursor  amplitude  configured",
        "cursor  confluence  configured",
        "cursor  datadog  skipped (conflict)  ~/.cursor/mcp.json has datadog pointing at https://example.com/dd",
        "cursor  datadog-gov  configured",
        "cursor  gmail  configured",
        "cursor  google-calendar  configured",
        "cursor  google-docs  configured",
        "cursor  google-drive  configured",
        "cursor  google-sheets  configured",
        "cursor  google-slides  configured",
        "cursor  jira  configured",
        "claude-code  amplitude  configured",
        "claude-code  confluence  configured",
        "claude-code  datadog  skipped (conflict)  ~/.claude.json has datadog pointing at https://example.com/dd",
        "claude-code  datadog-gov  configured",
        "claude-code  gmail  configured",
        "claude-code  google-calendar  configured",
        "claude-code  google-docs  configured",
        "claude-code  google-drive  configured",
        "claude-code  google-sheets  configured",
        "claude-code  google-slides  configured",
        "claude-code  jira  configured",
    ],
    "tree": [".claude.json", ".cursor/mcp.json"],
    "configs": {
        ".cursor/mcp.json": _HARNESS_BOTH_CONFLICT_CURSOR_JSON,
        ".claude.json": _HARNESS_BOTH_CONFLICT_CLAUDE_JSON,
    },
    "verify": (1, [
        f"amplitude  needs-auth  path: none  {_HARNESS_TOOLLESS}",
        "confluence  ok  path: none  confluence_list_all_spaces answered",
        "datadog  broken  path: none  500 from initialize",
        f"datadog-gov  needs-auth  path: none  {_HARNESS_TOOLLESS}",
        "gmail  unreachable  path: none  initialize: connection refused",
        "google-calendar  ok  path: none  list_calendars answered",
        f"google-docs  needs-auth  path: none  {_HARNESS_TOOLLESS}",
        "google-drive  ok  path: none  list_recent_files answered",
        f"google-sheets  needs-auth  path: none  {_HARNESS_TOOLLESS}",
        f"google-slides  needs-auth  path: none  {_HARNESS_TOOLLESS}",
        "jira  ok  path: none  jira_get_current_user answered",
    ]),
}

_HARNESS_BOTH_IDENTICAL = {
    "dirs": (".config/Cursor",),
    "files": {
        ".cursor/mcp.json": (
            '{"mcpServers": {"jira": '
            '{"type": "http", "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"}}}'
        ),
        ".claude.json": (
            '{"numStartups": 3, "mcpServers": {"jira": '
            '{"type": "http", "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"}}}'
        ),
    },
    "outcomes": {"*": "signed-in"},
    "detect": [
        "Cursor desktop: found (~/.config/Cursor)",
        "Claude Code: found (~/.claude.json)",
    ],
    "plan": [
        "Cursor desktop: found (~/.config/Cursor)",
        "Claude Code: found (~/.claude.json)",
        "cursor  amplitude  add",
        "cursor  confluence  add",
        "cursor  datadog  add",
        "cursor  datadog-gov  add",
        "cursor  gmail  add",
        "cursor  google-calendar  add",
        "cursor  google-docs  add",
        "cursor  google-drive  add",
        "cursor  google-sheets  add",
        "cursor  google-slides  add",
        "cursor  jira  present",
        "claude-code  amplitude  add",
        "claude-code  confluence  add",
        "claude-code  datadog  add",
        "claude-code  datadog-gov  add",
        "claude-code  gmail  add",
        "claude-code  google-calendar  add",
        "claude-code  google-docs  add",
        "claude-code  google-drive  add",
        "claude-code  google-sheets  add",
        "claude-code  google-slides  add",
        "claude-code  jira  present",
    ],
    "apply": [
        "cursor  amplitude  configured",
        "cursor  confluence  configured",
        "cursor  datadog  configured",
        "cursor  datadog-gov  configured",
        "cursor  gmail  configured",
        "cursor  google-calendar  configured",
        "cursor  google-docs  configured",
        "cursor  google-drive  configured",
        "cursor  google-sheets  configured",
        "cursor  google-slides  configured",
        "cursor  jira  present",
        "claude-code  amplitude  configured",
        "claude-code  confluence  configured",
        "claude-code  datadog  configured",
        "claude-code  datadog-gov  configured",
        "claude-code  gmail  configured",
        "claude-code  google-calendar  configured",
        "claude-code  google-docs  configured",
        "claude-code  google-drive  configured",
        "claude-code  google-sheets  configured",
        "claude-code  google-slides  configured",
        "claude-code  jira  present",
    ],
    "tree": [".claude.json", ".cursor/mcp.json"],
    "configs": {
        ".cursor/mcp.json": _HARNESS_BOTH_IDENTICAL_CURSOR_JSON,
        ".claude.json": _HARNESS_BOTH_IDENTICAL_CLAUDE_JSON,
    },
    "verify": (1, _HARNESS_SIGNED_IN),
}

_HARNESS_PLUGIN_SUPPLIED = {
    "dirs": (".config/Cursor", ".claude/plugins"),
    "files": {
        ".cursor/plugins/cache/mkt/p1/sha/mcp.json": (
            '{"mcpServers": {"jira": '
            '{"type": "http", "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"}}}'
        ),
        ".cursor/plugins/cache/mkt/p1/sha/.cursor-plugin/plugin.json": '{"name": "mcp-jira"}',
        ".claude.json": '{"numStartups": 3}',
    },
    "outcomes": {"*": "signed-in"},
    "detect": [
        "Cursor desktop: found (~/.config/Cursor)",
        "Claude Code: found (~/.claude.json)",
    ],
    "plan": [
        "Cursor desktop: found (~/.config/Cursor)",
        "Claude Code: found (~/.claude.json)",
        "cursor  amplitude  add",
        "cursor  confluence  add",
        "cursor  datadog  add",
        "cursor  datadog-gov  add",
        "cursor  gmail  add",
        "cursor  google-calendar  add",
        "cursor  google-docs  add",
        "cursor  google-drive  add",
        "cursor  google-sheets  add",
        "cursor  google-slides  add",
        "cursor  jira  via-plugin  plugin mcp-jira",
        f"claude-code  amplitude  blocked  {_HARNESS_UNREAD}",
        f"claude-code  confluence  blocked  {_HARNESS_UNREAD}",
        f"claude-code  datadog  blocked  {_HARNESS_UNREAD}",
        f"claude-code  datadog-gov  blocked  {_HARNESS_UNREAD}",
        f"claude-code  gmail  blocked  {_HARNESS_UNREAD}",
        f"claude-code  google-calendar  blocked  {_HARNESS_UNREAD}",
        f"claude-code  google-docs  blocked  {_HARNESS_UNREAD}",
        f"claude-code  google-drive  blocked  {_HARNESS_UNREAD}",
        f"claude-code  google-sheets  blocked  {_HARNESS_UNREAD}",
        f"claude-code  google-slides  blocked  {_HARNESS_UNREAD}",
        f"claude-code  jira  blocked  {_HARNESS_UNREAD}",
    ],
    "apply": [
        "cursor  amplitude  configured",
        "cursor  confluence  configured",
        "cursor  datadog  configured",
        "cursor  datadog-gov  configured",
        "cursor  gmail  configured",
        "cursor  google-calendar  configured",
        "cursor  google-docs  configured",
        "cursor  google-drive  configured",
        "cursor  google-sheets  configured",
        "cursor  google-slides  configured",
        "cursor  jira  skipped (via-plugin)  plugin mcp-jira",
        f"claude-code  amplitude  skipped (blocked)  {_HARNESS_UNREAD}",
        f"claude-code  confluence  skipped (blocked)  {_HARNESS_UNREAD}",
        f"claude-code  datadog  skipped (blocked)  {_HARNESS_UNREAD}",
        f"claude-code  datadog-gov  skipped (blocked)  {_HARNESS_UNREAD}",
        f"claude-code  gmail  skipped (blocked)  {_HARNESS_UNREAD}",
        f"claude-code  google-calendar  skipped (blocked)  {_HARNESS_UNREAD}",
        f"claude-code  google-docs  skipped (blocked)  {_HARNESS_UNREAD}",
        f"claude-code  google-drive  skipped (blocked)  {_HARNESS_UNREAD}",
        f"claude-code  google-sheets  skipped (blocked)  {_HARNESS_UNREAD}",
        f"claude-code  google-slides  skipped (blocked)  {_HARNESS_UNREAD}",
        f"claude-code  jira  skipped (blocked)  {_HARNESS_UNREAD}",
    ],
    "tree": [
        ".claude.json",
        ".cursor/mcp.json",
        ".cursor/plugins/cache/mkt/p1/sha/.cursor-plugin/plugin.json",
        ".cursor/plugins/cache/mkt/p1/sha/mcp.json",
    ],
    "configs": {
        ".cursor/mcp.json": _HARNESS_PLUGIN_CURSOR_JSON,
        ".claude.json": '{"numStartups": 3}',
    },
    "verify": (1, _HARNESS_SIGNED_IN),
}


def _harness_transport(outcomes: dict[str, str]) -> Transport:
    names = {s.url: s.name for s in load(_SHIPPED).servers if isinstance(s, Hosted)}
    json_headers = {"Content-Type": "application/json"}

    def transport(url: str, _headers: dict[str, str], body: bytes) -> tuple[int, dict[str, str], bytes]:
        name = names[url]
        outcome = outcomes.get(name, outcomes["*"])
        if outcome == "unreachable":
            raise OSError("connection refused")
        if outcome == "signed-out":
            return 401, {}, b""
        if outcome == "server-error":
            return 500, {}, b"oops"
        method = json.loads(body.decode("utf-8"))["method"]
        if method == "notifications/initialized":
            return 202, {}, b""
        if method == "initialize":
            result = {"protocolVersion": "2025-06-18", "capabilities": {}}
            return 200, json_headers, json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}).encode()
        if method == "tools/list":
            tool = _HARNESS_TOOLS.get(name)
            result = {"tools": [{"name": tool}] if tool else []}
            return 200, json_headers, json.dumps({"jsonrpc": "2.0", "id": 2, "result": result}).encode()
        result = {"content": [], "isError": False}
        return 200, json_headers, json.dumps({"jsonrpc": "2.0", "id": 3, "result": result}).encode()

    return transport


def _harness_home_state(home: Path) -> tuple[Any, ...]:
    if not home.is_dir():
        return (False,)
    guarded = [
        (rel, (home / rel).read_bytes() if (home / rel).is_file() else (home / rel).is_dir())
        for rel in _HARNESS_GUARDED
    ]
    return (True, sorted(p.name for p in home.iterdir()), guarded)


def _harness_cli(
    argv: list[str], env: dict[str, str], transport: Transport | None = None
) -> tuple[int, list[str]]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = main(argv, env, transport)
    return rc, buf.getvalue().splitlines()


def _harness_expect(stage: str, actual: Any, expected: Any) -> None:
    if actual != expected:
        raise AssertionError(f"{stage}: got {actual!r}, want {expected!r}")


def _harness_case(fixture: dict[str, Any]) -> None:
    real_home = Path.home()
    real_before = _harness_home_state(real_home)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        home = root / "home"
        bin_dir = root / "bin"
        bin_dir.mkdir()
        home.mkdir()
        env = _selftest_env(bin_dir)
        for rel in fixture["dirs"]:
            (home / rel).mkdir(parents=True)
        for rel, text in fixture["files"].items():
            (home / rel).parent.mkdir(parents=True, exist_ok=True)
            (home / rel).write_text(text, encoding="utf-8")
        where = ["--home", str(home)]
        transport = _harness_transport(fixture["outcomes"])

        _harness_expect("detect", _harness_cli(["detect", *where], env), (0, fixture["detect"]))
        _harness_expect("plan", _harness_cli(["plan", *where], env), (0, fixture["plan"]))
        _harness_expect("apply", _harness_cli(["apply", *where], env), (0, fixture["apply"]))
        tree = sorted(
            p.relative_to(home).as_posix()
            for p in home.rglob("*")
            if p.is_file()
        )
        _harness_expect("files after apply", tree, sorted(fixture["tree"]))
        for rel, text in fixture["configs"].items():
            _harness_expect(f"bytes of {rel}", (home / rel).read_bytes(), text.encode("utf-8"))

        calls, restore = _selftest_trap_writes()
        try:
            again = _harness_cli(["apply", *where], env)
        finally:
            restore()
        _harness_expect("second apply writes", calls, [])
        _harness_expect("second apply", again, (0, _second_apply(fixture["apply"])))

        calls, restore = _selftest_trap_writes()
        try:
            verified = _harness_cli(["verify"], env, transport)
        finally:
            restore()
        _harness_expect("verify writes", calls, [])
        _harness_expect("verify", (verified[0], verified[1][:11]), fixture["verify"])
    _harness_expect("real home", _harness_home_state(real_home), real_before)


def _selftest_apply_stale_plan_conflict() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".config", "Cursor")
        config = home / ".cursor/mcp.json"
        _selftest_write_json(config, {"keep": 1, "mcpServers": {}})
        env = _selftest_env(home / "bin")
        real_lock = _owner("_config_lock").__dict__["_config_lock"]

        def racing_lock(path: Path, label: str) -> Any:
            _selftest_write_json(
                config,
                {
                    "keep": 1,
                    "mcpServers": {
                        "amplitude": {"type": "http", "url": "https://elsewhere.example/mcp"}
                    },
                },
            )
            return real_lock(path, label)

        _owner("_config_lock").__dict__["_config_lock"] = racing_lock
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = main(["apply", "--home", str(home)], env)
        finally:
            _owner("_config_lock").__dict__["_config_lock"] = real_lock
        out = buf.getvalue().splitlines()
        _expect(rc, 0)
        _expect(
            "cursor  amplitude  skipped (conflict)  ~/.cursor/mcp.json has amplitude pointing at https://elsewhere.example/mcp" in out,
            True,
        )
        _expect("cursor  amplitude  configured" in out, False)
        data = json.loads(config.read_text(encoding="utf-8"))
        _expect(data["mcpServers"]["amplitude"]["url"], "https://elsewhere.example/mcp")


def _selftest_verify_unknown_server_fails() -> None:
    transport, sent = _selftest_make_transport({})
    for name in ("does-not-exist", ""):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["verify", "--server", name], {}, transport)
        _expect(rc, 1)
        _expect(buf.getvalue(), f'error: no hosted server named "{name}" in servers.json\n')
    _expect(sent, [])


def _selftest_verify_no_hosted_servers_fails() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        servers = home / "servers.json"
        servers.write_text(json.dumps({"schema": 1, "todo": [], "routes": [], "servers": []}), encoding="utf-8")
        allowlist = home / "allowlist.json"
        allowlist.write_text(json.dumps({"schema": 1, "status": "draft", "servers": {}}), encoding="utf-8")
        transport, sent = _selftest_make_transport({})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["verify", "--file", str(servers), "--allowlist", str(allowlist)], {}, transport)
        _expect(rc, 1)
        _expect(buf.getvalue(), "error: no hosted servers in servers.json to verify\n")
        _expect(sent, [])


def _second_apply(lines: list[str]) -> list[str]:
    return [line.replace("  configured", "  present") for line in lines]


def _file_state(home: Path) -> dict[str, tuple[bytes, int]]:
    return {
        p.relative_to(home).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in home.rglob("*")
        if p.is_file()
    }


def _selftest_apply_present_prints_present() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".config", "Cursor")
        _selftest_write_json(home / ".cursor/mcp.json", {"mcpServers": {
            "jira": {"type": "http", "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"},
        }})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["apply", "--home", str(home)], _selftest_env(home / "bin"))
        lines = buf.getvalue().splitlines()
        _expect((rc, lines[0], lines[-1], "cursor  jira  configured" in lines),
                (0, "cursor  amplitude  configured", "cursor  jira  present", False))


def _selftest_apply_second_run_silent() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".config", "Cursor")
        env = _selftest_env(home / "bin")
        with contextlib.redirect_stdout(io.StringIO()):
            main(["apply", "--home", str(home)], env)
        before = _file_state(home)
        calls, restore = _selftest_trap_writes()
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = main(["apply", "--home", str(home)], env)
        finally:
            restore()
        lines = buf.getvalue().splitlines()
        _expect((rc, calls, _file_state(home) == before), (0, [], True))
        _expect(lines[0], "cursor  amplitude  present")
        _expect(lines[-1], "cursor  jira  present")
        _expect([line for line in lines if line.endswith("  configured")], [])
        _expect(len(lines), 11)


def _selftest_apply_leaves_no_lock_file() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_write_json(home / ".claude.json", {"numStartups": 3, "mcpServers": {}})
        env = _selftest_env(home / "bin")
        leftovers = []
        for _ in range(2):
            with contextlib.redirect_stdout(io.StringIO()):
                main(["apply", "--home", str(home)], env)
            leftovers.append(sorted(p.name for p in home.rglob("*.lock")))
        _expect(leftovers, [[], []])


def _run_cases(cases: list[tuple[str, Callable[[], None]]]) -> list[tuple[str, str]]:
    failures: list[tuple[str, str]] = []
    for name, fn in cases:
        try:
            fn()
        except Exception as exc:
            failures.append((name, str(exc) or type(exc).__name__))
    return failures


def _selftest_lock_serializes() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / ".claude.json"
        config.write_text("{}", encoding="utf-8")
        label = "~/.claude.json"
        real_lock = _owner("_config_lock").__dict__["_config_lock"]
        real_wait = _owner("_wait_or_refuse").__dict__["_wait_or_refuse"]
        guard = threading.Lock()
        state: dict[str, Any] = {"holders": 0, "peak": 0, "errors": []}
        waiting = threading.Event()

        def hold() -> None:
            try:
                with real_lock(config, label):
                    with guard:
                        state["holders"] += 1
                        state["peak"] = max(state["peak"], state["holders"])
                    time.sleep(0.3)
                    with guard:
                        state["holders"] -= 1
            except Exception as exc:
                state["errors"].append(str(exc))

        def signalled_wait(deadline: float, refusal: str) -> None:
            waiting.set()
            real_wait(deadline, refusal)

        _owner("_wait_or_refuse").__dict__["_wait_or_refuse"] = signalled_wait
        try:
            first_holder = real_lock(config, label)
            first_holder.__enter__()
            blocked = threading.Thread(target=hold)
            blocked.start()
            if not waiting.wait(5):
                raise AssertionError("a second apply never waited for the lock")
            first_holder.__exit__(None, None, None)
            late = threading.Thread(target=hold)
            late.start()
            blocked.join()
            late.join()
        finally:
            _owner("_wait_or_refuse").__dict__["_wait_or_refuse"] = real_wait
        _expect((state["peak"], state["errors"]), (1, []))


def _selftest_lock_race_bite() -> None:
    real_current = _owner("_lock_is_current").__dict__["_lock_is_current"]
    _owner("_lock_is_current").__dict__["_lock_is_current"] = lambda *_: True
    try:
        failures = _run_cases([("apply-lock-serializes-concurrent-applies", _selftest_lock_serializes)])
    finally:
        _owner("_lock_is_current").__dict__["_lock_is_current"] = real_current
    _expect([name for name, _ in failures], ["apply-lock-serializes-concurrent-applies"])
    print(f"bite caught: apply-lock-serializes-concurrent-applies fails without the inode check ({failures[0][1]})")


_CLAUDE_JIRA_URL = "https://app.wdesk.com/s/mcp-proxy/jira/mcp"
_CLAUDE_JIRA_TOOL = "mcp__jira__jira_get_current_user"


def _selftest_claude_events(tool_name: str, tool_input: dict, is_error: bool, text: str) -> list[dict]:
    return [
        {"type": "system", "subtype": "init"},
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "tu_1", "name": tool_name, "input": tool_input},
        ]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "tu_1", "is_error": is_error,
             "content": [{"type": "text", "text": text}]},
        ]}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "done"},
    ]


def _selftest_fake_claude(events: list[dict], returncode: int = 0) -> tuple[Any, list[tuple[list[str], Any]]]:
    calls: list[tuple[list[str], Any]] = []

    def run(argv: list[str], env: Any) -> tuple[int, str]:
        calls.append((list(argv), dict(env)))
        return returncode, "".join(json.dumps(event) + "\n" for event in events)

    return run, calls


def _selftest_native(events: list[dict], returncode: int = 0) -> tuple[Verdict, list[Any], list[Any]]:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    jira = next(s for s in catalog.servers if s.name == "jira")
    run, calls = _selftest_fake_claude(events, returncode)
    transport, sent = _selftest_make_transport({})
    claude = _CONNECT.ClaudeCode(run, {}, {"jira": _CLAUDE_JIRA_URL})
    return verify_server(transport, jira, allowlist, None, claude), calls, sent


def _selftest_signed_in_jira_transport() -> tuple[Transport, list[tuple[str, dict[str, str], dict]]]:
    json_h = {"Content-Type": "application/json"}
    init_body = _selftest_json_rpc_result({"protocolVersion": "2025-06-18"})
    list_body = json.dumps(
        {"jsonrpc": "2.0", "id": 2, "result": {"tools": [{"name": "jira_get_current_user"}]}}
    ).encode()
    call_body = json.dumps({"jsonrpc": "2.0", "id": 3, "result": {"content": [], "isError": False}}).encode()
    return _selftest_make_transport({
        "initialize": (200, {**json_h, "Mcp-Session-Id": "s-1"}, init_body),
        "notifications/initialized": (202, {}, b""),
        "tools/list": (200, json_h, list_body),
        "tools/call": (200, json_h, call_body),
    })


def _selftest_home_with_claude_jira(tmp: str, servers: dict[str, Any] | None = None) -> tuple[Path, dict[str, str]]:
    home = Path(tmp)
    mcp = {"jira": {"type": "http", "url": _CLAUDE_JIRA_URL}} if servers is None else servers
    _selftest_write_json(home / ".claude.json", {"numStartups": 3, "mcpServers": mcp})
    bin_dir = home / "bin"
    bin_dir.mkdir()
    _selftest_fake_exe(bin_dir, "claude")
    return home, {"PATH": str(bin_dir), "HOME": str(home)}


def _selftest_client_native_ok() -> None:
    v, calls, sent = _selftest_native(_selftest_claude_events(_CLAUDE_JIRA_TOOL, {}, False, "{}"))
    _expect(v, Verdict("jira", "ok", "client-native", "jira_get_current_user answered through Claude Code"))
    _expect(sent, [])
    argv = calls[0][0]
    _expect(
        (len(calls), argv[:2], argv[argv.index("--allowedTools") + 1],
         argv[argv.index("--tools") + 1], argv[argv.index("--permission-prompts") + 1]),
        (1, ["claude", "-p"], _CLAUDE_JIRA_TOOL, "", "none"),
    )


def _selftest_client_native_through_main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        _, env = _selftest_home_with_claude_jira(tmp)
        run, calls = _selftest_fake_claude(_selftest_claude_events(_CLAUDE_JIRA_TOOL, {}, False, "{}"))
        transport, sent = _selftest_make_transport({})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["verify", "--server", "jira"], env, transport, run)
        _expect((rc, buf.getvalue().splitlines(), sent, calls[0][1]),
                (0, ["jira  ok  path: client-native  jira_get_current_user answered through Claude Code"], [], env))


def _selftest_client_native_401_needs_auth() -> None:
    v, _, _ = _selftest_native(_selftest_claude_events(_CLAUDE_JIRA_TOOL, {}, True, "Error: 401 Unauthorized"))
    _expect(v, Verdict("jira", "needs-auth", "client-native",
                       "jira_get_current_user needs sign-in in Claude Code: Error: 401 Unauthorized"))


def _selftest_client_native_tool_error_broken() -> None:
    v, _, _ = _selftest_native(_selftest_claude_events(_CLAUDE_JIRA_TOOL, {}, True, "Tool exploded"))
    _expect(v, Verdict("jira", "broken", "client-native",
                       "jira_get_current_user returned an error through Claude Code: Tool exploded"))


def _selftest_client_native_not_logged_in_needs_auth() -> None:
    events = [{"type": "result", "subtype": "success", "is_error": True, "result": "Not logged in · Please run /login"}]
    v, _, _ = _selftest_native(events, returncode=1)
    _expect(v, Verdict("jira", "needs-auth", "client-native",
                       "Claude Code is not signed in: Not logged in · Please run /login"))


def _selftest_client_native_cli_failure_unreachable() -> None:
    events = [{"type": "result", "subtype": "success", "is_error": True, "result": "API Error: 500 upstream down"}]
    v, _, _ = _selftest_native(events, returncode=1)
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p did not finish: API Error: 500 upstream down; subtype success, is_error true, exit 1"))


def _selftest_client_native_no_call_needs_auth() -> None:
    events = [{"type": "result", "subtype": "success", "is_error": False, "result": "done"}]
    v, _, _ = _selftest_native(events)
    _expect(v, Verdict("jira", "needs-auth", "client-native",
                       "claude -p did not call jira_get_current_user (subtype success); check it is "
                       "listed and signed in under /mcp in Claude Code, then verify again"))


def _selftest_client_native_wrong_args_needs_auth() -> None:
    v, _, _ = _selftest_native(_selftest_claude_events(_CLAUDE_JIRA_TOOL, {"x": 1}, False, "{}"))
    _expect(v, Verdict("jira", "needs-auth", "client-native",
                       "claude -p did not make the allowlisted call to jira_get_current_user; "
                       "sign-in could not be confirmed"))


def _selftest_client_native_run_error_unreachable() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    jira = next(s for s in catalog.servers if s.name == "jira")

    def run(argv: list[str], env: Any) -> tuple[int, str]:
        raise OSError("claude: no such file")

    transport, _ = _selftest_make_transport({})
    claude = _CONNECT.ClaudeCode(run, {}, {"jira": _CLAUDE_JIRA_URL})
    _expect(verify_server(transport, jira, allowlist, None, claude),
            Verdict("jira", "unreachable", "client-native", "claude -p did not finish: claude: no such file"))


def _selftest_env_token_overrides_client() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        _, env = _selftest_home_with_claude_jira(tmp)
        env["CONNECT_MCP_TOKEN_JIRA"] = "sekret-123"
        run, calls = _selftest_fake_claude(_selftest_claude_events(_CLAUDE_JIRA_TOOL, {}, False, "{}"))
        transport, sent = _selftest_signed_in_jira_transport()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["verify", "--server", "jira"], env, transport, run)
        _expect((rc, buf.getvalue().splitlines(), calls, sent[0][1].get("Authorization")),
                (0, ["jira  ok  path: env-token  jira_get_current_user answered"], [], "Bearer sekret-123"))


def _selftest_no_client_on_path_is_none() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home, env = _selftest_home_with_claude_jira(tmp)
        env["PATH"] = str(home / "empty-bin")
        run, calls = _selftest_fake_claude(_selftest_claude_events(_CLAUDE_JIRA_TOOL, {}, False, "{}"))
        transport, _ = _selftest_make_transport({"initialize": (401, {}, b"")})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["verify", "--server", "jira"], env, transport, run)
        _expect((rc, buf.getvalue().splitlines()[:1], calls),
                (1, ["jira  needs-auth  path: none  401 from initialize: not signed in yet"], []))


def _selftest_no_client_flag_is_none() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        _, env = _selftest_home_with_claude_jira(tmp)
        run, calls = _selftest_fake_claude(_selftest_claude_events(_CLAUDE_JIRA_TOOL, {}, False, "{}"))
        transport, _ = _selftest_make_transport({"initialize": (401, {}, b"")})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["verify", "--server", "jira", "--no-client"], env, transport, run)
        _expect((rc, buf.getvalue().splitlines()[:1], calls),
                (1, ["jira  needs-auth  path: none  401 from initialize: not signed in yet"], []))


def _selftest_client_native_needs_config_entry() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        _, env = _selftest_home_with_claude_jira(tmp, servers={})
        run, calls = _selftest_fake_claude(_selftest_claude_events(_CLAUDE_JIRA_TOOL, {}, False, "{}"))
        transport, _ = _selftest_make_transport({"initialize": (401, {}, b"")})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["verify", "--server", "jira"], env, transport, run)
        _expect((rc, buf.getvalue().splitlines()[:1], calls),
                (1, ["jira  needs-auth  path: none  401 from initialize: not signed in yet"], []))


_RYAN_INIT = {"type": "system", "subtype": "init", "mcp_servers": [{"name": "jira", "status": "connected", "source": "user"}]}
_RYAN_TOOL_USE = {"type": "assistant", "message": {"role": "assistant", "content": [
    {"type": "tool_use", "id": "toolu_mock_1", "name": "mcp__jira__jira_get_current_user", "input": {}},
]}}
_RYAN_STREAM = [
    _RYAN_INIT,
    _RYAN_TOOL_USE,
    {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_mock_1", "content": [{"type": "text", "text": "{\"displayName\": \"Ryan Burgett\"}"}]},
    ]}},
    {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "text", "text": "You're signed in to Jira as Ryan Burgett"},
    ]}},
    {"type": "result", "subtype": "success", "is_error": False, "num_turns": 2, "permission_denials": [],
     "result": "You're signed in to Jira as Ryan Burgett"},
]
_RYAN_BUDGET_STREAM = [
    _RYAN_INIT,
    _RYAN_TOOL_USE,
    {"type": "result", "subtype": "error_max_budget_usd", "is_error": True, "num_turns": 1,
     "permission_denials": [], "result": None},
]
_RYAN_JSON = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 2,
              "permission_denials": [], "result": "You're signed in to Jira as Ryan Burgett"}


def _selftest_real_cli(first_turn_cost: float = 0.01) -> tuple[Any, list[list[str]]]:
    # Mirrors Claude Code 2.1.303: when the first turn costs more than --max-budget-usd, the run stops
    # after tool_use, before the tool result. Costs are the CLI's price table, about $4 per million input tokens.
    calls: list[list[str]] = []

    def run(argv: list[str], env: Any) -> tuple[int, str]:
        calls.append(list(argv))
        cap = float(argv[argv.index("--max-budget-usd") + 1]) if "--max-budget-usd" in argv else None
        if cap is not None and first_turn_cost > cap:
            return 1, "".join(json.dumps(e) + "\n" for e in _RYAN_BUDGET_STREAM)
        return 0, "".join(json.dumps(e) + "\n" for e in _RYAN_STREAM)

    return run, calls


def _selftest_signed_in_stream_ok() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        _, env = _selftest_home_with_claude_jira(tmp)
        run, calls = _selftest_real_cli()
        transport, sent = _selftest_make_transport({})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["verify", "--server", "jira"], env, transport, run)
        _expect(
            (rc, buf.getvalue().splitlines(), sent, [argv[argv.index("--max-budget-usd") + 1] for argv in calls]),
            (0, ["jira  ok  path: client-native  jira_get_current_user answered through Claude Code"], [], ["2"]),
        )


def _selftest_budget_hit_unreachable() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        _, env = _selftest_home_with_claude_jira(tmp)
        run, calls = _selftest_real_cli(first_turn_cost=2.5)
        transport, sent = _selftest_make_transport({})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["verify", "--server", "jira"], env, transport, run)
        _expect(
            (rc, buf.getvalue().splitlines(), sent, [argv[argv.index("--max-budget-usd") + 1] for argv in calls]),
            (1, ["jira  unreachable  path: client-native  claude -p ended before jira_get_current_user returned a result "
                 "(subtype error_max_budget_usd: budget cap reached, is_error true, exit 1, 0 permission denial(s))"],
             [], ["2"]),
        )


def _selftest_signed_in_json_not_proof() -> None:
    v, _, _ = _selftest_native([_RYAN_JSON])
    _expect(v, Verdict("jira", "needs-auth", "client-native",
                       "claude -p did not call jira_get_current_user (subtype success); check it is "
                       "listed and signed in under /mcp in Claude Code, then verify again"))


def _selftest_budget_stop_not_signin() -> None:
    v, _, _ = _selftest_native(_RYAN_BUDGET_STREAM, returncode=1)
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p ended before jira_get_current_user returned a result "
                       "(subtype error_max_budget_usd: budget cap reached, is_error true, exit 1, "
                       "0 permission denial(s))"))


def _selftest_signed_in_bite_budget_cap() -> None:
    real_argv = _owner("_claude_argv").__dict__["_claude_argv"]

    def capped_argv(tool_name: str, arguments: dict) -> list[str]:
        argv = real_argv(tool_name, arguments)
        argv[argv.index("--max-budget-usd") + 1] = "0.001"
        return argv

    _owner("_claude_argv").__dict__["_claude_argv"] = capped_argv
    try:
        failures = _run_cases([("verify-signed-in-stream-ok", _selftest_signed_in_stream_ok)])
    finally:
        _owner("_claude_argv").__dict__["_claude_argv"] = real_argv
    _expect([name for name, _ in failures], ["verify-signed-in-stream-ok"])
    print(f"bite caught: verify-signed-in-stream-ok fails with a cap below the first turn's cost ({failures[0][1]})")


def _selftest_needs_auth_exits_1() -> None:
    transport, _ = _selftest_make_transport({"initialize": (401, {}, b"")})
    with contextlib.redirect_stdout(io.StringIO()):
        rc = main(["verify", "--server", "jira"], {}, transport)
    _expect(rc, 1)


def _selftest_result_after_tool_use(result: dict | None, returncode: int = 0) -> Verdict:
    events = [_RYAN_INIT, _RYAN_TOOL_USE] + ([] if result is None else [result])
    v, _, _ = _selftest_native(events, returncode)
    return v


def _selftest_result_without_call(result: dict | None, returncode: int = 0) -> Verdict:
    events = [_RYAN_INIT] + ([] if result is None else [result])
    v, _, _ = _selftest_native(events, returncode)
    return v


def _selftest_result_success_needs_auth() -> None:
    v = _selftest_result_after_tool_use({"type": "result", "subtype": "success", "is_error": False,
                                         "num_turns": 2, "permission_denials": [], "result": "done"})
    _expect(v, Verdict("jira", "needs-auth", "client-native",
                       "claude -p gave no result for jira_get_current_user (subtype success, "
                       "0 permission denial(s)); sign-in could not be confirmed"))


def _selftest_result_success_no_is_error_needs_auth() -> None:
    v = _selftest_result_after_tool_use({"type": "result", "subtype": "success", "result": "done"})
    _expect(v, Verdict("jira", "needs-auth", "client-native",
                       "claude -p gave no result for jira_get_current_user (subtype success, "
                       "0 permission denial(s)); sign-in could not be confirmed"))


def _selftest_result_success_denials_counted() -> None:
    v = _selftest_result_after_tool_use({"type": "result", "subtype": "success", "is_error": False,
                                         "permission_denials": [{"tool_name": "x"}]})
    _expect(v, Verdict("jira", "needs-auth", "client-native",
                       "claude -p gave no result for jira_get_current_user (subtype success, "
                       "1 permission denial(s)); sign-in could not be confirmed"))


def _selftest_result_success_nonzero_exit_unreachable() -> None:
    v = _selftest_result_after_tool_use({"type": "result", "subtype": "success", "is_error": False}, returncode=1)
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p ended before jira_get_current_user returned a result "
                       "(subtype success, exit 1, 0 permission denial(s))"))


def _selftest_result_budget_stop_unreachable() -> None:
    v = _selftest_result_after_tool_use({"type": "result", "subtype": "error_max_budget_usd",
                                         "is_error": True, "result": None}, returncode=1)
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p ended before jira_get_current_user returned a result "
                       "(subtype error_max_budget_usd: budget cap reached, is_error true, exit 1, "
                       "0 permission denial(s))"))


def _selftest_result_error_subtype_is_error_unreachable() -> None:
    v = _selftest_result_after_tool_use({"type": "result", "subtype": "error_during_execution",
                                         "is_error": True}, returncode=1)
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p ended before jira_get_current_user returned a result "
                       "(subtype error_during_execution: run errored during execution, is_error true, "
                       "exit 1, 0 permission denial(s))"))


def _selftest_result_error_subtype_no_is_error_unreachable() -> None:
    v = _selftest_result_after_tool_use({"type": "result", "subtype": "error_during_execution"})
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p ended before jira_get_current_user returned a result "
                       "(subtype error_during_execution: run errored during execution, "
                       "0 permission denial(s))"))


def _selftest_result_missing_subtype_unreachable() -> None:
    v = _selftest_result_after_tool_use({"type": "result", "is_error": False, "result": "done"})
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p ended before jira_get_current_user returned a result "
                       "(subtype none: result has no subtype, 0 permission denial(s))"))


def _selftest_result_missing_subtype_no_is_error_unreachable() -> None:
    v = _selftest_result_after_tool_use({"type": "result", "result": "done"})
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p ended before jira_get_current_user returned a result "
                       "(subtype none: result has no subtype, 0 permission denial(s))"))


def _selftest_result_missing_subtype_is_error_unreachable() -> None:
    v = _selftest_result_after_tool_use({"type": "result", "is_error": True, "result": "boom"})
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p ended before jira_get_current_user returned a result "
                       "(subtype none: result has no subtype, is_error true, 0 permission denial(s))"))


def _selftest_result_unknown_subtype_unreachable() -> None:
    v = _selftest_result_after_tool_use({"type": "result", "subtype": "rate_limited_v9", "is_error": False})
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p ended before jira_get_current_user returned a result "
                       "(subtype rate_limited_v9: unknown subtype, 0 permission denial(s))"))


def _selftest_result_event_missing_unreachable() -> None:
    v = _selftest_result_after_tool_use(None)
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p ended before jira_get_current_user returned a result "
                       "(subtype none: no result event, 0 permission denial(s))"))


def _selftest_no_call_success_needs_auth() -> None:
    v = _selftest_result_without_call({"type": "result", "subtype": "success", "is_error": False, "result": "done"})
    _expect(v, Verdict("jira", "needs-auth", "client-native",
                       "claude -p did not call jira_get_current_user (subtype success); check it is "
                       "listed and signed in under /mcp in Claude Code, then verify again"))


def _selftest_no_call_missing_subtype_unreachable() -> None:
    v = _selftest_result_without_call({"type": "result", "is_error": False})
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p did not finish: subtype none: result has no subtype"))


def _selftest_no_call_unknown_subtype_unreachable() -> None:
    v = _selftest_result_without_call({"type": "result", "subtype": "rate_limited_v9", "is_error": False})
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p did not finish: subtype rate_limited_v9: unknown subtype"))


def _selftest_no_call_budget_stop_unreachable() -> None:
    v = _selftest_result_without_call({"type": "result", "subtype": "error_max_budget_usd",
                                       "is_error": True, "result": None}, returncode=1)
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p did not finish: subtype error_max_budget_usd: budget cap reached, "
                       "is_error true, exit 1"))


def _selftest_no_call_event_missing_unreachable() -> None:
    v = _selftest_result_without_call(None)
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p did not finish: subtype none: no result event"))


def _selftest_no_call_missing_subtype_auth_text_unreachable() -> None:
    v = _selftest_result_without_call({"type": "result", "is_error": True, "result": "Not logged in · Please run /login"}, returncode=1)
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p did not finish: Not logged in · Please run /login; "
                       "subtype none: result has no subtype, is_error true, exit 1"))


def _selftest_no_call_unknown_subtype_auth_text_unreachable() -> None:
    v = _selftest_result_without_call({"type": "result", "subtype": "rate_limited_v9", "is_error": True,
                                       "result": "Please sign in to continue"}, returncode=1)
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p did not finish: Please sign in to continue; "
                       "subtype rate_limited_v9: unknown subtype, is_error true, exit 1"))


def _selftest_no_call_missing_subtype_no_error_auth_text_unreachable() -> None:
    v = _selftest_result_without_call({"type": "result", "result": "You're not logged in"})
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p did not finish: You're not logged in; subtype none: result has no subtype"))


def _selftest_result_missing_subtype_auth_text_unreachable() -> None:
    v = _selftest_result_after_tool_use({"type": "result", "is_error": True, "result": "Not logged in"}, returncode=1)
    _expect(v, Verdict("jira", "unreachable", "client-native",
                       "claude -p ended before jira_get_current_user returned a result "
                       "(subtype none: result has no subtype, is_error true, exit 1, 0 permission denial(s))"))


def _selftest_entrypoints_run_directly() -> None:
    scripts = _CONNECT_PATH.parent
    executables = sorted(p.name for p in scripts.iterdir() if p.is_file() and p.stat().st_mode & 0o111)
    _expect(executables, ["connect.py"])
    for name in executables:
        path = scripts / name
        try:
            done = subprocess.run([str(path), "validate"], capture_output=True, text=True, timeout=60, check=False)
            outcome = (done.returncode, done.stdout.split("\n", 1)[0][:3])
        except OSError as exc:
            outcome = ("oserror", str(exc))
        _expect(outcome, (0, "ok:"))
        _expect(path.read_bytes().split(b"\n", 1)[0], b"#!/usr/bin/env python3")


_SELFTEST_CASES = [
    ("shipped-inventory", _selftest_shipped_inventory),
    ("local-with-url-rejected", _selftest_local_with_url_rejected),
    ("local-loads", _selftest_local_loads),
    ("no-route", _selftest_no_route),
    ("not-https", _selftest_not_https),
    ("url-not-string", _selftest_url_not_string),
    ("duplicate", _selftest_duplicate),
    ("env-value", _selftest_env_value),
    ("classify", _selftest_classify),
    ("detect-empty-home", _selftest_detect_empty_home),
    ("detect-installer-dirs-only", _selftest_detect_installer_dirs_only),
    ("cursor-app-dir-fresh", _selftest_cursor_app_dir_fresh),
    ("cursor-on-path", _selftest_cursor_on_path),
    ("cursor-plugin-cache", _selftest_cursor_plugin_cache),
    ("cursor-existing-config", _selftest_cursor_existing_config),
    ("cursor-bad-json", _selftest_cursor_bad_json),
    ("claude-json-config", _selftest_claude_json_config),
    ("claude-on-path-only", _selftest_claude_on_path_only),
    ("claude-mcpservers-not-object", _selftest_claude_mcpservers_not_object),
    ("local-fixture", _selftest_local_fixture),
    ("claude-plugins-unread-blocked", _selftest_claude_plugins_unread_blocked),
    ("no-writes", _selftest_no_writes),
    ("apply-twice-identical", _selftest_apply_twice_identical),
    ("apply-present-only-no-write", _selftest_apply_present_only_no_write),
    ("apply-preserves-conflict", _selftest_apply_preserves_conflict),
    ("apply-keeps-unrelated-keys", _selftest_apply_keeps_unrelated_keys),
    ("apply-atomic", _selftest_apply_atomic),
    ("claude-plugin-cache", _selftest_claude_plugin_cache),
    ("apply-blocked-untouched", _selftest_apply_blocked_untouched),
    ("apply-unread-cache-blocked", _selftest_apply_unread_cache_blocked),
    ("apply-symlink-kept", _selftest_apply_symlink_kept),
    (
        "apply-keeps-indent-4",
        lambda: _selftest_apply_keeps_indent(
            4,
            ["{", '    "numStartups": 3,', '    "mcpServers": {', '        "amplitude": {'],
            ["    }", "}"],
        ),
    ),
    (
        "apply-keeps-indent-tab",
        lambda: _selftest_apply_keeps_indent(
            "\t",
            ["{", '\t"numStartups": 3,', '\t"mcpServers": {', '\t\t"amplitude": {'],
            ["\t}", "}"],
        ),
    ),
    (
        "apply-keeps-indent-2",
        lambda: _selftest_apply_keeps_indent(
            2,
            ["{", '  "numStartups": 3,', '  "mcpServers": {', '    "amplitude": {'],
            ["  }", "}"],
        ),
    ),
    ("apply-keeps-trailing-newline", lambda: _selftest_apply_newline(True)),
    ("apply-keeps-absent-newline", lambda: _selftest_apply_newline(False)),
    ("apply-concurrent-writer-kept", _selftest_apply_concurrent_writer_kept),
    ("apply-lock-held-refused", lambda: _selftest_apply_lock_held(False)),
    ("apply-lock-held-refused-fallback", lambda: _selftest_apply_lock_held(True)),
    ("apply-stale-plan-conflict", _selftest_apply_stale_plan_conflict),
    ("allowlist-shipped", _selftest_allowlist_shipped),
    ("allowlist-refuses-write-tools", _selftest_allowlist_refuses_write_tools),
    ("allowlist-requires-attestation", _selftest_allowlist_requires_attestation),
    ("allowlist-rejects", _selftest_allowlist_rejects),
    ("verify-200-ok", _selftest_verify_200_ok),
    ("verify-401-needs-auth", _selftest_verify_401_needs_auth),
    ("verify-403-needs-auth", _selftest_verify_403_needs_auth),
    ("verify-500-broken", _selftest_verify_500_broken),
    ("skill-statuses", _selftest_skill_statuses),
    ("verify-200-no-message", _selftest_verify_200_no_message),
    ("verify-unreachable", _selftest_verify_unreachable),
    ("verify-sse", _selftest_verify_sse),
    ("verify-no-tool-needs-auth", _selftest_verify_no_tool_yet),
    ("verify-tool-missing", _selftest_verify_tool_missing),
    ("allowlist-refuses-unlisted", _selftest_allowlist_refuses_unlisted),
    ("verify-token-redacted", _selftest_verify_token_redacted),
    ("verify-cli-needs-auth-note", _selftest_verify_cli_needs_auth_note),
    ("verify-no-writes", _selftest_verify_no_writes),
    ("verify-unknown-server-fails", _selftest_verify_unknown_server_fails),
    ("verify-no-hosted-servers-fails", _selftest_verify_no_hosted_servers_fails),
    ("reconcile-no-drift", _selftest_reconcile_no_drift),
    ("reconcile-added", _selftest_reconcile_added),
    ("reconcile-removed", _selftest_reconcile_removed),
    ("reconcile-route-changed", _selftest_reconcile_route_changed),
    ("reconcile-url-changed", _selftest_reconcile_url_changed),
    ("reconcile-attestation-changed", _selftest_reconcile_attestation_changed),
    ("reconcile-write-tool-refused", _selftest_reconcile_write_tool_refused),
    ("reconcile-new-entry-fails", _selftest_reconcile_new_entry_fails),
    ("reconcile-no-writes", _selftest_reconcile_no_writes),
    ("reconcile-empty-record-refused", _selftest_reconcile_empty_record_refused),
    ("reconcile-missing-field-refused", _selftest_reconcile_missing_field_refused),
    ("reconcile-wrong-type-refused", _selftest_reconcile_wrong_type_refused),
    ("harness-no-client", lambda: _harness_case(_HARNESS_NO_CLIENT)),
    ("harness-cursor-only", lambda: _harness_case(_HARNESS_CURSOR_ONLY)),
    ("harness-claude-code-only", lambda: _harness_case(_HARNESS_CLAUDE_CODE_ONLY)),
    ("harness-both-conflict", lambda: _harness_case(_HARNESS_BOTH_CONFLICT)),
    ("harness-both-identical", lambda: _harness_case(_HARNESS_BOTH_IDENTICAL)),
    ("harness-plugin-supplied", lambda: _harness_case(_HARNESS_PLUGIN_SUPPLIED)),
    ("apply-present-prints-present", _selftest_apply_present_prints_present),
    ("apply-second-run-silent", _selftest_apply_second_run_silent),
    ("apply-leaves-no-lock-file", _selftest_apply_leaves_no_lock_file),
    ("apply-lock-serializes-concurrent-applies", _selftest_lock_serializes),
    ("apply-lock-race-bite", _selftest_lock_race_bite),
    ("verify-client-native-ok", _selftest_client_native_ok),
    ("verify-client-native-through-main", _selftest_client_native_through_main),
    ("verify-client-native-401-needs-auth", _selftest_client_native_401_needs_auth),
    ("verify-client-native-tool-error-broken", _selftest_client_native_tool_error_broken),
    ("verify-client-native-not-logged-in-needs-auth", _selftest_client_native_not_logged_in_needs_auth),
    ("verify-client-native-cli-failure-unreachable", _selftest_client_native_cli_failure_unreachable),
    ("verify-client-native-no-call-needs-auth", _selftest_client_native_no_call_needs_auth),
    ("verify-client-native-wrong-args-needs-auth", _selftest_client_native_wrong_args_needs_auth),
    ("verify-client-native-run-error-unreachable", _selftest_client_native_run_error_unreachable),
    ("verify-env-token-overrides-client", _selftest_env_token_overrides_client),
    ("verify-no-client-on-path-is-none", _selftest_no_client_on_path_is_none),
    ("verify-no-client-flag-is-none", _selftest_no_client_flag_is_none),
    ("verify-client-native-needs-config-entry", _selftest_client_native_needs_config_entry),
    ("verify-signed-in-stream-ok", _selftest_signed_in_stream_ok),
    ("verify-budget-hit-unreachable", _selftest_budget_hit_unreachable),
    ("verify-signed-in-json-not-proof", _selftest_signed_in_json_not_proof),
    ("verify-budget-stop-not-signin", _selftest_budget_stop_not_signin),
    ("verify-signed-in-bite-budget-cap", _selftest_signed_in_bite_budget_cap),
    ("verify-needs-auth-exits-1", _selftest_needs_auth_exits_1),
    ("verify-result-success-needs-auth", _selftest_result_success_needs_auth),
    ("verify-result-success-no-is-error-needs-auth", _selftest_result_success_no_is_error_needs_auth),
    ("verify-result-success-denials-counted", _selftest_result_success_denials_counted),
    ("verify-result-success-nonzero-exit-unreachable", _selftest_result_success_nonzero_exit_unreachable),
    ("verify-result-budget-stop-unreachable", _selftest_result_budget_stop_unreachable),
    ("verify-result-error-subtype-is-error-unreachable", _selftest_result_error_subtype_is_error_unreachable),
    ("verify-result-error-subtype-no-is-error-unreachable", _selftest_result_error_subtype_no_is_error_unreachable),
    ("verify-result-missing-subtype-unreachable", _selftest_result_missing_subtype_unreachable),
    ("verify-result-missing-subtype-no-is-error-unreachable", _selftest_result_missing_subtype_no_is_error_unreachable),
    ("verify-result-missing-subtype-is-error-unreachable", _selftest_result_missing_subtype_is_error_unreachable),
    ("verify-result-unknown-subtype-unreachable", _selftest_result_unknown_subtype_unreachable),
    ("verify-result-event-missing-unreachable", _selftest_result_event_missing_unreachable),
    ("verify-no-call-success-needs-auth", _selftest_no_call_success_needs_auth),
    ("verify-no-call-missing-subtype-unreachable", _selftest_no_call_missing_subtype_unreachable),
    ("verify-no-call-unknown-subtype-unreachable", _selftest_no_call_unknown_subtype_unreachable),
    ("verify-no-call-budget-stop-unreachable", _selftest_no_call_budget_stop_unreachable),
    ("verify-no-call-event-missing-unreachable", _selftest_no_call_event_missing_unreachable),
    ("entrypoint-runs-directly", _selftest_entrypoints_run_directly),
    ("verify-no-call-missing-subtype-auth-text-unreachable", _selftest_no_call_missing_subtype_auth_text_unreachable),
    ("verify-no-call-unknown-subtype-auth-text-unreachable", _selftest_no_call_unknown_subtype_auth_text_unreachable),
    ("verify-no-call-missing-subtype-no-error-auth-text-unreachable",
     _selftest_no_call_missing_subtype_no_error_auth_text_unreachable),
    ("verify-result-missing-subtype-auth-text-unreachable", _selftest_result_missing_subtype_auth_text_unreachable),
]


def run() -> int:
    failures: list[tuple[str, str]] = []
    for name, fn in _SELFTEST_CASES:
        try:
            fn()
        except Exception as exc:
            failures.append((name, str(exc) or type(exc).__name__))
    for name, detail in failures:
        print(f"FAIL {name}: {detail}")
    if failures:
        return 1
    print(f"selftest: ok ({len(_SELFTEST_CASES)} cases)")
    return 0

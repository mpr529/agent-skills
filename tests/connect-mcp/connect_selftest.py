"""Fixture cases for the connect-mcp script. Run them with connect.py selftest from a repo checkout."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

_CONNECT_PATH = Path(__file__).resolve().parents[2] / "skills/engineering/agent-tooling/connect-mcp/scripts/connect.py"
_spec = importlib.util.spec_from_file_location("connect", _CONNECT_PATH)
_CONNECT = importlib.util.module_from_spec(_spec)
sys.modules["connect"] = _CONNECT
_spec.loader.exec_module(_CONNECT)

Hosted = _CONNECT.Hosted
Local = _CONNECT.Local
Step = _CONNECT.Step
_SHIPPED = _CONNECT._SHIPPED
_expect = _CONNECT._expect
_expect_errors = _CONNECT._expect_errors
_shipped_routes = _CONNECT._shipped_routes
apply = _CONNECT.apply
classify = _CONNECT.classify
detect = _CONNECT.detect
load = _CONNECT.load
main = _CONNECT.main
parse = _CONNECT.parse
plan = _CONNECT.plan
route_of = _CONNECT.route_of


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
        _expect(out2, out1)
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
    real = (_CONNECT.__dict__["_write_atomic"], os.replace)
    _CONNECT.__dict__["_write_atomic"] = lambda *a, **k: calls.append(("_write_atomic", a))
    os.replace = lambda *a, **k: calls.append(("os.replace", a))

    def restore() -> None:
        _CONNECT.__dict__["_write_atomic"], os.replace = real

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
        real_read = _CONNECT.__dict__["_read_config_object"]

        def racing_read(config: Path, label: str) -> Any:
            result = real_read(config, label)
            _selftest_write_json(config, {"numStartups": 4, "mcpServers": {"other": other}})
            _CONNECT.__dict__["_read_config_object"] = real_read
            return result

        _CONNECT.__dict__["_read_config_object"] = racing_read
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = main(["apply", "--home", str(home)], env)
        finally:
            _CONNECT.__dict__["_read_config_object"] = real_read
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
        real_fcntl = _CONNECT.__dict__["fcntl"]
        real_timeout = _CONNECT.__dict__["_LOCK_TIMEOUT_S"]
        if not fallback and real_fcntl is None:
            return
        holder = None
        _CONNECT.__dict__["_LOCK_TIMEOUT_S"] = 0.2
        try:
            if fallback:
                _CONNECT.__dict__["fcntl"] = None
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
            _expect((rc_after, lock.exists()), (0, not fallback))
        finally:
            _CONNECT.__dict__["fcntl"] = real_fcntl
            _CONNECT.__dict__["_LOCK_TIMEOUT_S"] = real_timeout
            if holder is not None:
                holder.close()


def _selftest_apply_stale_plan_conflict() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        _selftest_mkdir(home, ".config", "Cursor")
        config = home / ".cursor/mcp.json"
        _selftest_write_json(config, {"keep": 1, "mcpServers": {}})
        env = _selftest_env(home / "bin")
        real_lock = _CONNECT.__dict__["_config_lock"]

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

        _CONNECT.__dict__["_config_lock"] = racing_lock
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = main(["apply", "--home", str(home)], env)
        finally:
            _CONNECT.__dict__["_config_lock"] = real_lock
        out = buf.getvalue().splitlines()
        _expect(rc, 0)
        _expect(
            "cursor  amplitude  skipped (conflict)  ~/.cursor/mcp.json has amplitude pointing at https://elsewhere.example/mcp" in out,
            True,
        )
        _expect("cursor  amplitude  configured" in out, False)
        data = json.loads(config.read_text(encoding="utf-8"))
        _expect(data["mcpServers"]["amplitude"]["url"], "https://elsewhere.example/mcp")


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

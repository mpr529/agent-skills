"""Fixture cases for the connect-mcp script. Run them with connect.py selftest from a repo checkout."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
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

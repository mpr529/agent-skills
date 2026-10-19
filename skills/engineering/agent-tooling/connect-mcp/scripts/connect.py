#!/usr/bin/env python3
"""Validate and classify MCP server entries in servers.json.

  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py validate
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py selftest
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py detect [--home DIR]
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py plan [--home DIR] [--file PATH] [--json]
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

try:
    import fcntl
except ImportError:
    fcntl = None

_KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")
_TOP_KEYS = frozenset({"schema", "todo", "routes", "servers"})
_ROUTE_KEYS = frozenset({"id", "operator", "match"})
_MATCH_KEYS = frozenset({"host", "host_suffix", "path_prefix"})
_HOSTED_KEYS = frozenset({"name", "kind", "url", "plugin"})
_LOCAL_KEYS = frozenset({"name", "kind", "command", "args", "env"})
_LOCAL_URL_ERROR = (
    "local server carries a url; a local server is launched by command, "
    "so make it hosted or drop the url"
)
_SHIPPED = Path(__file__).resolve().parent.parent / "references" / "servers.json"
_LOCK_TIMEOUT_S = 5.0


@dataclass(frozen=True)
class Route:
    id: str
    operator: str
    host: str | None
    host_suffix: str | None
    path_prefix: str | None


@dataclass(frozen=True)
class Hosted:
    name: str
    url: str
    plugin: str | None


@dataclass(frozen=True)
class Local:
    name: str
    command: str
    args: tuple[str, ...]
    env: tuple[str, ...]


@dataclass(frozen=True)
class Catalog:
    routes: tuple[Route, ...]
    servers: tuple[Hosted | Local, ...]
    todo: tuple[str, ...]


class CatalogError(Exception):
    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("\n".join(errors))


class Refused(Exception):
    pass


@dataclass(frozen=True)
class Client:
    id: str
    label: str
    config_rel: str
    app_dirs: tuple[str, ...]
    executable: str
    plugin_cache: str
    plugin_manifest: str


@dataclass(frozen=True)
class Detected:
    client: Client
    found: bool
    evidence: tuple[str, ...]
    config: Path
    entries: dict[str, Any] | None
    error: str | None
    plugin_urls: tuple[tuple[str, str], ...] | None


Action = Literal["add", "present", "conflict", "via-plugin", "blocked"]


@dataclass(frozen=True)
class Step:
    client: str
    server: str
    route: str | None
    action: Action
    detail: str


# ~/.cursor and ~/.claude exist on any machine that ran the plugin installer, so neither is
# evidence that the client is installed.
CLIENTS = (
    Client(
        "cursor",
        "Cursor desktop",
        ".cursor/mcp.json",
        (
            "Library/Application Support/Cursor",
            ".config/Cursor",
            "AppData/Roaming/Cursor",
        ),
        "cursor",
        ".cursor/plugins/cache",
        ".cursor-plugin/plugin.json",
    ),
    Client(
        "claude-code",
        "Claude Code",
        ".claude.json",
        (".claude.json",),
        "claude",
        ".claude/plugins/cache",
        ".claude-plugin/plugin.json",
    ),
)


def _tilde(home: Path, path: Path) -> str:
    try:
        rel = path.relative_to(home)
    except ValueError:
        return str(path)
    return "~/" + rel.as_posix()


def _config_label(client: Client) -> str:
    return f"~/{client.config_rel}"


def _read_mcp_servers(
    home: Path, client: Client
) -> tuple[dict[str, Any] | None, str | None]:
    config_path = home / client.config_rel
    label = _config_label(client)
    if not config_path.is_file():
        return {}, None
    try:
        raw = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        return None, f"cannot read {label}: {exc}"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None, f"cannot read {label}: invalid JSON"
    if not isinstance(data, dict):
        return None, f"cannot read {label}: top level is not an object"
    mcp = data.get("mcpServers")
    if mcp is None:
        return {}, None
    if not isinstance(mcp, dict):
        return None, f"cannot read {label}: mcpServers is not an object"
    return dict(mcp), None


def _json_object(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _scan_plugin_urls(home: Path, client: Client) -> tuple[tuple[str, str], ...] | None:
    cache = home / client.plugin_cache
    # A plugins directory without the cache layout this reads means plugins may be installed
    # where nothing here looks, so the caller treats them as unread and blocks every add.
    if cache.parent.exists() and not cache.is_dir():
        return None
    found: set[tuple[str, str]] = set()
    for plugin_dir in cache.glob("*/*/*/"):
        manifest = _json_object(plugin_dir / client.plugin_manifest)
        name = manifest.get("name")
        plugin = name if isinstance(name, str) and name else plugin_dir.name
        # A broken plugin file delivers nothing, so it contributes no URLs rather than an error.
        for servers in (
            _json_object(plugin_dir / "mcp.json").get("mcpServers"),
            _json_object(plugin_dir / ".mcp.json").get("mcpServers"),
            manifest.get("mcpServers"),
        ):
            if not isinstance(servers, dict):
                continue
            for entry in servers.values():
                if isinstance(entry, dict) and isinstance(entry.get("url"), str):
                    found.add((entry["url"], plugin))
    return tuple(sorted(found))


def detect(home: Path, env: Mapping[str, str]) -> tuple[Detected, ...]:
    path_env = env.get("PATH", "")
    out: list[Detected] = []
    for client in CLIENTS:
        evidence: list[str] = []
        for rel in client.app_dirs:
            target = home / rel
            if target.exists():
                evidence.append(_tilde(home, target))
        if shutil.which(client.executable, path=path_env) is not None:
            evidence.append(f"{client.executable} on PATH")
        found = bool(evidence)
        config = home / client.config_rel
        entries: dict[str, Any] | None = None
        error: str | None = None
        plugin_urls: tuple[tuple[str, str], ...] | None = None
        if found:
            entries, error = _read_mcp_servers(home, client)
            plugin_urls = _scan_plugin_urls(home, client)
        out.append(
            Detected(
                client=client,
                found=found,
                evidence=tuple(evidence),
                config=config,
                entries=entries,
                error=error,
                plugin_urls=plugin_urls,
            )
        )
    return tuple(out)


def _points_at(entry: Any) -> str:
    if isinstance(entry, dict):
        for key in ("url", "command"):
            if isinstance(entry.get(key), str) and entry[key]:
                return entry[key]
    return "an entry with no url"


def _hosted_action(
    server: Hosted, entries: dict[str, Any], plugins: dict[str, str], label: str
) -> tuple[Action, str]:
    if server.name in entries:
        entry = entries[server.name]
        if isinstance(entry, dict) and entry.get("url") == server.url:
            return "present", ""
        return "conflict", f"{label} has {server.name} pointing at {_points_at(entry)}"
    for other, entry in entries.items():
        if isinstance(entry, dict) and entry.get("url") == server.url:
            return "present", f"as {other}"
    if server.url in plugins:
        return "via-plugin", f"plugin {plugins[server.url]}"
    return "add", ""


def _local_action(
    server: Local, entries: dict[str, Any], path_env: str, label: str
) -> tuple[Action, str]:
    if server.name in entries:
        entry = entries[server.name]
        if (
            isinstance(entry, dict)
            and entry.get("command") == server.command
            and entry.get("args", []) == list(server.args)
        ):
            return "present", ""
        return "conflict", f"{label} has {server.name} pointing at {_points_at(entry)}"
    if shutil.which(server.command, path=path_env) is None:
        return "blocked", f"{server.command} is not on PATH"
    return "add", "needs env " + ", ".join(server.env) if server.env else ""


def plan(
    catalog: Catalog, detected: tuple[Detected, ...], env: Mapping[str, str]
) -> tuple[Step, ...]:
    steps: list[Step] = []
    for det in detected:
        if not det.found:
            continue
        label = _config_label(det.client)
        plugins = dict(det.plugin_urls or ())
        for server in catalog.servers:
            hosted = isinstance(server, Hosted)
            route = route_of(catalog, server) if hosted else None
            if det.entries is None:
                action, detail = "blocked", det.error or ""
            elif hosted:
                action, detail = _hosted_action(server, det.entries, plugins, label)
            else:
                action, detail = _local_action(server, det.entries, env.get("PATH", ""), label)
            if action == "add" and det.plugin_urls is None:
                action = "blocked"
                detail = f"{det.client.id} plugins unread; cannot rule out plugin-supplied server"
            steps.append(Step(det.client.id, server.name, route, action, detail))
    return tuple(steps)


def _entry(server: Hosted | Local) -> dict[str, Any]:
    if isinstance(server, Hosted):
        return {"type": "http", "url": server.url}
    return {
        "type": "stdio",
        "command": server.command,
        "args": list(server.args),
    }


def _target(path: Path) -> Path:
    return path.resolve() if path.is_symlink() else path


def _current_text(config: Path) -> str | None:
    return config.read_text(encoding="utf-8") if config.is_file() else None


def _indent_unit(raw: str | None) -> int | str:
    for line in (raw or "").splitlines():
        body = line.lstrip(" \t")
        if body and body != line:
            lead = line[: len(line) - len(body)]
            return "\t" if lead.startswith("\t") else len(lead)
    return 2


def _render(data: dict, raw: str | None) -> str:
    text = json.dumps(data, indent=_indent_unit(raw))
    return text + "\n" if raw is None or raw.endswith("\n") else text


def _write_atomic(path: Path, text: str, expect: str | None, label: str) -> None:
    target = _target(path)
    tmp: str | None = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=target.parent,
            prefix="." + target.name + ".",
            suffix=".tmp",
        )
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        if target.exists():
            os.chmod(tmp, stat.S_IMODE(target.stat().st_mode))
        # Claude Code writes this file without our lock, so the target can change
        # while we merge.
        if _current_text(target) != expect:
            raise Refused(
                f"{label} changed while apply was running; nothing written to it, run apply again"
            )
        # os.replace is atomic on one filesystem; a crash leaves the old or new file intact.
        os.replace(tmp, target)
        tmp = None
    except Exception:
        if tmp is not None and os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _wait_or_refuse(deadline: float, refusal: str) -> None:
    if time.monotonic() >= deadline:
        raise Refused(refusal)
    time.sleep(0.05)


@contextlib.contextmanager
def _config_lock(config: Path, label: str) -> Iterator[None]:
    target = _target(config)
    target.parent.mkdir(parents=True, exist_ok=True)
    # A sibling, not the target: os.replace swaps the target's inode, so a lock
    # held on the target would stop guarding it after the first write.
    lock = target.with_name(target.name + ".lock")
    refusal = f"{label} is locked by another apply ({lock.name}); nothing written, run apply again"
    deadline = time.monotonic() + _LOCK_TIMEOUT_S
    if fcntl is None:
        while True:
            try:
                os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                break
            except FileExistsError:
                _wait_or_refuse(deadline, refusal)
        try:
            yield
        finally:
            lock.unlink()
        return
    with open(lock, "a", encoding="utf-8") as handle:
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                _wait_or_refuse(deadline, refusal)
        yield


def _read_config_object(config: Path, label: str) -> tuple[dict[str, Any], str | None]:
    if not config.is_file():
        return {}, None
    try:
        raw = config.read_text(encoding="utf-8")
    except OSError as exc:
        raise CatalogError([f"cannot read {label}"]) from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CatalogError([f"cannot read {label}"]) from exc
    if not isinstance(data, dict):
        raise CatalogError([f"cannot read {label}"])
    return data, raw


def apply(
    catalog: Catalog, home: Path, env: Mapping[str, str]
) -> tuple[Step, ...]:
    detected = detect(home, env)
    by_name = {s.name: s for s in catalog.servers}
    steps: list[Step] = []
    for det in detected:
        if not det.found:
            continue
        if det.entries is None:
            steps.extend(plan(catalog, (det,), env))
            continue
        label = _config_label(det.client)
        if not det.config.is_file() and not any(
            s.action == "add" for s in plan(catalog, (det,), env)
        ):
            steps.extend(plan(catalog, (det,), env))
            continue
        with _config_lock(det.config, label):
            data, raw = _read_config_object(det.config, label)
            mcp = data.setdefault("mcpServers", {})
            if not isinstance(mcp, dict):
                raise CatalogError([f"cannot read {label}"])
            fresh = replace(det, entries=dict(mcp), error=None)
            client_steps = plan(catalog, (fresh,), env)
            adds = [s for s in client_steps if s.action == "add"]
            if adds:
                for step in adds:
                    mcp.setdefault(step.server, _entry(by_name[step.server]))
                try:
                    _write_atomic(det.config, _render(data, raw), raw, label)
                except OSError as exc:
                    raise OSError(f"cannot write {_target(det.config)}: {exc}") from exc
        steps.extend(client_steps)
    return tuple(steps)


def _apply_line(step: Step) -> str:
    if step.action in ("add", "present"):
        return f"{step.client}  {step.server}  configured"
    detail = step.detail.rstrip()
    if detail:
        return f"{step.client}  {step.server}  skipped ({step.action})  {detail}"
    return f"{step.client}  {step.server}  skipped ({step.action})"


def load(path: Path) -> Catalog:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise CatalogError([str(exc)]) from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CatalogError([str(exc)]) from exc
    if not isinstance(data, dict):
        raise CatalogError(["top level must be a JSON object"])
    return parse(data)


def classify(routes: tuple[Route, ...], url: str) -> list[str]:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    path = parsed.path or ""
    matched: list[str] = []
    for route in routes:
        if route.host is not None:
            if host != route.host:
                continue
        elif route.host_suffix is not None:
            if not host.endswith(route.host_suffix):
                continue
        if route.path_prefix is not None and not path.startswith(route.path_prefix):
            continue
        matched.append(route.id)
    return matched


def route_of(catalog: Catalog, hosted: Hosted) -> str:
    return classify(catalog.routes, hosted.url)[0]


def _hosted_url_errors(name: str, url: str) -> list[str]:
    parsed = urlparse(url)
    bad = (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.query
        or parsed.fragment
        or parsed.username is not None
        or parsed.password is not None
    )
    if bad:
        return [
            f"server {name}: url must be https with no query, fragment, or credentials"
        ]
    return []


def _parse_routes(raw_routes: Any, errors: list[str]) -> tuple[Route, ...]:
    if not isinstance(raw_routes, list):
        return ()
    seen_ids: set[str] = set()
    routes: list[Route] = []
    for entry in raw_routes:
        if not isinstance(entry, dict):
            errors.append("route entry must be an object")
            continue
        rid = entry.get("id", "")
        rid_s = rid if isinstance(rid, str) else ""
        for key in entry:
            if key not in _ROUTE_KEYS:
                errors.append(f"route {rid_s}: unknown key {key}")
        for key in _ROUTE_KEYS:
            if key not in entry:
                errors.append(f"route {rid_s}: missing {key}")
        if not isinstance(rid, str) or not rid:
            continue
        if rid in seen_ids:
            errors.append(f"duplicate route {rid}")
            continue
        seen_ids.add(rid)
        operator = entry.get("operator")
        match = entry.get("match")
        if "operator" in entry and not isinstance(operator, str):
            errors.append(f"route {rid}: operator must be a string")
        if "match" in entry and not isinstance(match, dict):
            errors.append(f"route {rid}: match must be an object")
        if not isinstance(operator, str) or not isinstance(match, dict):
            continue
        for key in match:
            if key not in _MATCH_KEYS:
                errors.append(f"route {rid}: unknown key {key}")
        host_val = match.get("host")
        suffix_val = match.get("host_suffix")
        has_host = host_val is not None
        has_suffix = suffix_val is not None
        if has_host == has_suffix:
            errors.append(f"route {rid}: match needs exactly one of host, host_suffix")
            continue
        host: str | None = None
        host_suffix: str | None = None
        if has_host:
            if not isinstance(host_val, str):
                errors.append(f"route {rid}: host must be a string")
                continue
            host = host_val
        else:
            if not isinstance(suffix_val, str) or not suffix_val.startswith("."):
                errors.append(f"route {rid}: host_suffix must start with '.'")
                continue
            host_suffix = suffix_val
        path_prefix: str | None = None
        if "path_prefix" in match:
            pp = match["path_prefix"]
            if not isinstance(pp, str):
                errors.append(f"route {rid}: path_prefix must start and end with '/'")
                continue
            path_prefix = pp
            if not (path_prefix.startswith("/") and path_prefix.endswith("/")):
                errors.append(
                    f"route {rid}: path_prefix must start and end with '/'"
                )
                continue
        routes.append(
            Route(
                id=rid,
                operator=operator,
                host=host,
                host_suffix=host_suffix,
                path_prefix=path_prefix,
            )
        )
    return tuple(routes)


def _parse_servers(
    raw_servers: Any, routes: tuple[Route, ...], errors: list[str]
) -> tuple[Hosted | Local, ...]:
    if not isinstance(raw_servers, list):
        return ()
    name_counts: dict[str, int] = {}
    for entry in raw_servers:
        if isinstance(entry, dict):
            n = entry.get("name")
            if isinstance(n, str):
                name_counts[n] = name_counts.get(n, 0) + 1
    duplicate_names = {n for n, c in name_counts.items() if c > 1}
    reported_duplicate: set[str] = set()
    servers: list[Hosted | Local] = []
    for entry in raw_servers:
        if not isinstance(entry, dict):
            errors.append("server entry must be an object")
            continue
        name_raw = entry.get("name")
        name = name_raw if isinstance(name_raw, str) else ""
        if not name:
            errors.append("server : name must be lowercase kebab-case")
            continue
        if not _KEBAB.match(name):
            errors.append(f"server {name}: name must be lowercase kebab-case")
            continue
        if name in duplicate_names:
            if name not in reported_duplicate:
                errors.append(f"duplicate server {name}")
                reported_duplicate.add(name)
            continue
        kind = entry.get("kind")
        if kind not in ("hosted", "local"):
            errors.append(f"server {name}: kind must be hosted or local")
            continue
        if kind == "hosted":
            for key in entry:
                if key not in _HOSTED_KEYS:
                    errors.append(f"server {name}: unknown key {key}")
            url = entry.get("url")
            if url is None:
                errors.append(f"server {name}: hosted server needs a url")
                continue
            if not isinstance(url, str):
                errors.append(
                    f"server {name}: url must be https with no query, fragment, or credentials"
                )
                continue
            plugin = entry.get("plugin")
            if plugin is not None and not isinstance(plugin, str):
                errors.append(f"server {name}: plugin must be a string")
                continue
            url_errs = _hosted_url_errors(name, url)
            if url_errs:
                errors.extend(url_errs)
                continue
            matched = classify(routes, url)
            if len(matched) == 0:
                errors.append(f"server {name}: url matches no route")
            elif len(matched) > 1:
                joined = ", ".join(sorted(matched))
                errors.append(f"server {name}: url matches routes {joined}")
            else:
                servers.append(Hosted(name=name, url=url, plugin=plugin))
        else:
            if "url" in entry:
                errors.append(f"server {name}: {_LOCAL_URL_ERROR}")
                continue
            for key in entry:
                if key not in _LOCAL_KEYS:
                    errors.append(f"server {name}: unknown key {key}")
            command = entry.get("command")
            if not isinstance(command, str) or not command:
                errors.append(f"server {name}: local server needs a command")
                continue
            args_raw = entry.get("args", [])
            if not isinstance(args_raw, list) or not all(isinstance(a, str) for a in args_raw):
                errors.append(f"server {name}: args must be a list of strings")
                continue
            env_raw = entry.get("env", [])
            if not isinstance(env_raw, list):
                errors.append(f"server {name}: env must be a list of variable names")
                continue
            env_bad = False
            for item in env_raw:
                if not isinstance(item, str) or not _ENV_NAME.match(item):
                    errors.append(
                        f"server {name}: env holds variable names, not {item!r}"
                    )
                    env_bad = True
            if env_bad:
                continue
            servers.append(
                Local(
                    name=name,
                    command=command,
                    args=tuple(args_raw),
                    env=tuple(env_raw),
                )
            )
    return tuple(servers)


def parse(data: dict) -> Catalog:
    errors: list[str] = []
    for key in data:
        if key not in _TOP_KEYS:
            errors.append(f"unknown top-level key {key}")
    schema = data.get("schema")
    if schema != 1:
        errors.append("schema must be 1")
    raw_routes = data.get("routes")
    if raw_routes is not None and not isinstance(raw_routes, list):
        errors.append("routes must be a list")
        raw_routes = None
    raw_servers = data.get("servers")
    if raw_servers is not None and not isinstance(raw_servers, list):
        errors.append("servers must be a list")
        raw_servers = None
    todo_raw = data.get("todo")
    todo: tuple[str, ...] = ()
    if todo_raw is not None:
        if not isinstance(todo_raw, list):
            errors.append("todo must be a list")
        else:
            for item in todo_raw:
                if not isinstance(item, str):
                    errors.append("todo must be a list of strings")
                    break
            else:
                todo = tuple(todo_raw)
    routes = _parse_routes(raw_routes if isinstance(raw_routes, list) else [], errors)
    servers = _parse_servers(
        raw_servers if isinstance(raw_servers, list) else [], routes, errors
    )
    if errors:
        raise CatalogError(errors)
    return Catalog(routes=routes, servers=servers, todo=todo)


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
    hosted = sum(1 for s in catalog.servers if isinstance(s, Hosted))
    local = len(catalog.servers) - hosted
    print(
        f"ok: {len(catalog.servers)} servers ({hosted} hosted, {local} local), "
        f"{len(catalog.routes)} routes"
    )
    return 0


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
) -> int:
    parser = argparse.ArgumentParser(description="Check the connect-mcp server list.")
    sub = parser.add_subparsers(dest="command", required=True)
    val = sub.add_parser("validate", help="validate servers.json")
    val.add_argument("--file", default=str(_SHIPPED))
    sub.add_parser("selftest", help="run the fixture cases")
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
    if args.command == "validate":
        return _cmd_validate(args)
    if args.command == "detect":
        return _cmd_detect(args)
    if args.command == "plan":
        return _cmd_plan(args)
    if args.command == "apply":
        return _cmd_apply(args)
    return _cmd_selftest(args)


if __name__ == "__main__":
    sys.exit(main())


if __name__ == "__main__":
    sys.exit(main())

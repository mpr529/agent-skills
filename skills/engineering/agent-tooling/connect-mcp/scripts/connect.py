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
import contextlib
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Literal, TextIO
from urllib import error as urllib_error
from urllib import request as urllib_request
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
_ALLOWLIST = Path(__file__).resolve().parent.parent / "references" / "read-only-allowlist.json"
_SKILL = Path(__file__).resolve().parent.parent / "SKILL.md"
_SNAPSHOT = Path(__file__).resolve().parent.parent / "references" / "reconcile-snapshot.json"
_ALLOWLIST_TOP_KEYS = frozenset({"schema", "status", "servers"})
_ALLOWLIST_ENTRY_KEYS = frozenset({"tool", "arguments", "todo", "readonly", "source", "why"})
_LOCK_TIMEOUT_S = 5.0
_NEEDS_AUTH_NOTE = (
    "needs-auth means sign in or re-authorize in your client, then run verify again. A 401 or "
    "403 before sign-in is expected, not broken. So is a server that answers tools/list with no "
    "allowlisted read tool, because sign-in could not be confirmed there."
)

Status = Literal["ok", "needs-auth", "broken", "unreachable"]
Transport = Callable[[str, dict[str, str], bytes], tuple[int, dict[str, str], bytes]]
ClientRun = Callable[[list[str], Mapping[str, str]], tuple[int, str]]
PATH_ENV_TOKEN = "env-token"
PATH_CLIENT = "client-native"
PATH_NONE = "none"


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
class ReadTool:
    server: str
    tool: str | None
    arguments: dict
    todo: str | None


@dataclass(frozen=True)
class Verdict:
    server: str
    status: Status
    path: str
    detail: str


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
    handle = _acquire_flock(lock, deadline, refusal)
    try:
        yield
    finally:
        if _lock_is_current(lock, handle):
            lock.unlink()
        handle.close()


def _acquire_flock(lock: Path, deadline: float, refusal: str) -> TextIO:
    while True:
        handle = open(lock, "a", encoding="utf-8")
        try:
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    _wait_or_refuse(deadline, refusal)
        except BaseException:
            handle.close()
            raise
        if _lock_is_current(lock, handle):
            return handle
        handle.close()
        _wait_or_refuse(deadline, refusal)


def _lock_is_current(lock: Path, handle: TextIO) -> bool:
    try:
        return os.path.samestat(os.stat(lock), os.fstat(handle.fileno()))
    except FileNotFoundError:
        return False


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
    if step.action == "add":
        return f"{step.client}  {step.server}  configured"
    if step.action == "present":
        detail = step.detail.rstrip()
        return f"{step.client}  {step.server}  present  {detail}".rstrip()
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


# A backstop, not the guarantee. The guarantee is the attestation load_allowlist requires on every
# entry that names a tool: readonly true plus a source and a why that a person wrote. A verb list
# can never name every mutator, so this only catches an attested entry whose name still reads as a
# write. It matches whole words, split on underscores, hyphens and camelCase, so jira_add_comment and
# jira_transition_issue are caught by add and transition.
_WRITE_WORDS_BACKSTOP = frozenset({
    "reply", "forward", "send", "add", "create", "update", "delete", "remove", "set", "patch",
    "put", "write", "assign", "transition", "move", "archive", "trash", "label", "share", "grant",
    "revoke", "enable", "disable", "cancel", "merge", "close", "approve", "modify", "post",
    "untrash", "unlabel", "mark", "unmark", "apply", "insert", "copy", "respond",
})


def _looks_like_write(tool: str) -> bool:
    words = re.findall(r"[a-z]+", re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", tool).lower())
    return bool(_WRITE_WORDS_BACKSTOP & set(words))


def load_allowlist(path: Path, catalog: Catalog) -> dict[str, ReadTool]:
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
    errors: list[str] = []
    for key in data:
        if key not in _ALLOWLIST_TOP_KEYS:
            errors.append(f"allowlist: unknown key {key}")
    for key in _ALLOWLIST_TOP_KEYS:
        if key not in data:
            errors.append(f"allowlist: missing {key}")
    if data.get("schema") != 1:
        errors.append("allowlist: schema must be 1")
    raw_servers = data.get("servers")
    if raw_servers is not None and not isinstance(raw_servers, dict):
        errors.append("allowlist: servers must be an object")
    hosted = {s.name for s in catalog.servers if isinstance(s, Hosted)}
    entries: dict[str, ReadTool] = {}
    if isinstance(raw_servers, dict):
        for name in sorted(raw_servers.keys()):
            if name not in hosted:
                continue
            entry = raw_servers[name]
            if not isinstance(entry, dict):
                errors.append(f"allowlist {name}: arguments must be an object")
                continue
            for key in entry:
                if key not in _ALLOWLIST_ENTRY_KEYS:
                    errors.append(f"allowlist {name}: unknown key {key}")
            tool_raw = entry.get("tool")
            if tool_raw is not None and (not isinstance(tool_raw, str) or not tool_raw):
                errors.append(f"allowlist {name}: tool must be a string or null")
            tool = tool_raw if isinstance(tool_raw, str) else None
            if tool:
                if entry.get("readonly") is not True:
                    errors.append(f"allowlist {name}: {tool} needs readonly: true")
                for note in ("source", "why"):
                    value = entry.get(note)
                    if not isinstance(value, str) or not value.strip():
                        errors.append(f"allowlist {name}: {tool} needs a {note}")
                if _looks_like_write(tool):
                    errors.append(f"allowlist {name}: {tool} looks like a write tool and cannot be allowlisted")
            args_raw = entry.get("arguments", {})
            if not isinstance(args_raw, dict):
                errors.append(f"allowlist {name}: arguments must be an object")
                args_raw = {}
            todo_raw = entry.get("todo")
            todo: str | None = None
            if "todo" in entry:
                if not isinstance(todo_raw, str):
                    errors.append(f"allowlist {name}: todo must start with '{name}: '")
                elif not todo_raw.startswith(f"{name}: "):
                    errors.append(f"allowlist {name}: todo must start with '{name}: '")
                else:
                    todo = todo_raw
            if tool is None and todo is None:
                errors.append(f"allowlist {name}: a server with no tool needs a todo")
            entries[name] = ReadTool(
                server=name, tool=tool, arguments=dict(args_raw), todo=todo
            )
        for name in sorted(hosted - raw_servers.keys()):
            errors.append(f"allowlist: no entry for {name}")
        for name in sorted(raw_servers.keys()):
            if name not in hosted:
                errors.append(f"allowlist: {name} is not a hosted server")
    elif hosted:
        for name in sorted(hosted):
            errors.append(f"allowlist: no entry for {name}")
    if errors:
        raise CatalogError(errors)
    return entries


def _header(headers: dict[str, str], name: str) -> str | None:
    lower = name.lower()
    for key, value in headers.items():
        if key.lower() == lower:
            return value
    return None


def _http_transport(url: str, headers: dict[str, str], body: bytes) -> tuple[int, dict[str, str], bytes]:
    req = urllib_request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib_request.urlopen(req, timeout=15) as resp:
            rh = dict(resp.headers.items())
            return resp.status, rh, resp.read()
    except urllib_error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read() or b""
    except (urllib_error.URLError, TimeoutError) as exc:
        raise OSError(str(exc)) from exc


def _parse_rpc_body(
    status: int, headers: dict[str, str], body: bytes, msg_id: int | None
) -> dict | None:
    if status < 200 or status >= 300:
        return None
    ctype = _header(headers, "Content-Type") or ""
    if "text/event-stream" in ctype.lower():
        for line in body.decode("utf-8", errors="replace").splitlines():
            if not line.startswith("data:"):
                continue
            payload = line[5:].lstrip()
            if not payload:
                continue
            try:
                msg = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if isinstance(msg, dict) and msg.get("id") == msg_id:
                return msg
        return None
    try:
        msg = json.loads(body)
    except json.JSONDecodeError:
        return None
    return msg if isinstance(msg, dict) else None


def _rpc(
    transport: Transport,
    url: str,
    headers: dict[str, str],
    method: str,
    params: dict,
    msg_id: int | None,
) -> tuple[int, dict[str, str], dict | None]:
    body_obj: dict[str, Any] = {"jsonrpc": "2.0", "method": method, "params": params}
    if msg_id is not None:
        body_obj["id"] = msg_id
    body = json.dumps(body_obj).encode("utf-8")
    status, resp_headers, resp_body = transport(url, dict(headers), body)
    if msg_id is None:
        return status, resp_headers, None
    return status, resp_headers, _parse_rpc_body(status, resp_headers, resp_body, msg_id)


def _http_status(code: int, step: str) -> tuple[Status, str]:
    # verify runs after sign-in; an unauthenticated probe gets 401 from every hosted server,
    # so 401 means not signed in yet, never broken. 403 means the sign-in lacks access, which
    # re-authorizing fixes, so it is needs-auth too.
    if code == 401:
        return "needs-auth", f"401 from {step}: not signed in yet"
    if code == 403:
        return "needs-auth", f"403 from {step}: sign-in lacks access, re-authorize"
    return "broken", f"{code} from {step}"


def _redact_detail(detail: str, token: str | None) -> str:
    if token:
        return detail.replace(token, "[redacted]")
    return detail


def _rpc_error_message(msg: dict | None) -> str:
    if not isinstance(msg, dict):
        return "unknown error"
    err = msg.get("error")
    if isinstance(err, dict) and isinstance(err.get("message"), str):
        return err["message"]
    return "unknown error"


def call_read_tool(
    transport: Transport,
    url: str,
    headers: dict[str, str],
    allowlist: dict[str, ReadTool],
    server: str,
    tool: str,
    arguments: dict,
    msg_id: int,
) -> tuple[int, dict[str, str], dict | None]:
    entry = allowlist.get(server)
    if (
        entry is None
        or entry.tool is None
        or entry.tool != tool
        or arguments != entry.arguments
    ):
        raise Refused(f"{tool} is not on the read-only allowlist for {server}")
    return _rpc(
        transport,
        url,
        headers,
        "tools/call",
        {"name": tool, "arguments": arguments},
        msg_id,
    )


def token_env(server_name: str) -> str:
    return "CONNECT_MCP_TOKEN_" + server_name.upper().replace("-", "_")


class _Stop(Exception):
    def __init__(self, status: Status, detail: str) -> None:
        self.status = status
        self.detail = detail


def _checked(step: str, send: Callable[[], tuple[int, dict[str, str], dict | None]], want_message: bool) -> tuple[dict[str, str], dict]:
    try:
        status, headers, msg = send()
    except OSError as exc:
        raise _Stop("unreachable", f"{step}: {exc}") from exc
    if not 200 <= status < 300:
        raise _Stop(*_http_status(status, step))
    if not want_message:
        return headers, {}
    if msg is None:
        raise _Stop("broken", f"{step} answered with no JSON-RPC message")
    if "error" in msg:
        raise _Stop("broken", f"{step} returned an error: {_rpc_error_message(msg)}")
    result = msg.get("result")
    return headers, result if isinstance(result, dict) else {}


def _verify_steps(
    transport: Transport, server: Hosted, entry: ReadTool, allowlist: dict[str, ReadTool], headers: dict[str, str]
) -> tuple[Status, str]:
    init = {
        "protocolVersion": "2025-06-18",
        "clientInfo": {"name": "connect-mcp", "version": "0"},
        "capabilities": {},
    }
    resp_headers, _ = _checked(
        "initialize", lambda: _rpc(transport, server.url, headers, "initialize", init, 1), True
    )
    session = _header(resp_headers, "Mcp-Session-Id")
    if session:
        headers["Mcp-Session-Id"] = session
    _checked(
        "notifications/initialized",
        lambda: _rpc(transport, server.url, headers, "notifications/initialized", {}, None),
        False,
    )
    _, listed = _checked(
        "tools/list", lambda: _rpc(transport, server.url, headers, "tools/list", {}, 2), True
    )
    tools = listed.get("tools") if isinstance(listed.get("tools"), list) else []
    # Some hosted servers answer tools/list without sign-in, so only an allowlisted read tool
    # can prove sign-in. A server with none is needs-auth, never ok.
    if entry.tool is None:
        return (
            "needs-auth",
            f"tools/list answered ({len(tools)} tools) but sign-in could not be confirmed; "
            "no allowlisted read tool yet",
        )
    names = {t.get("name") for t in tools if isinstance(t, dict)}
    if entry.tool not in names:
        return "broken", f"allowlisted {entry.tool} is not in tools/list"
    _, called = _checked(
        entry.tool,
        lambda: call_read_tool(
            transport, server.url, headers, allowlist, server.name, entry.tool, entry.arguments, 3
        ),
        True,
    )
    if called.get("isError"):
        return "broken", f"{entry.tool} returned an error: isError"
    return "ok", f"{entry.tool} answered"


@dataclass(frozen=True)
class ClaudeCode:
    run: ClientRun
    env: Mapping[str, str]
    configured: Mapping[str, str]


_CLAUDE_TIMEOUT_S = 180
_AUTH_WORDS = re.compile(
    r"\b(?:401|403|unauthori[sz]ed|forbidden|expired|sign[ -]?in|log[ -]?in|logged[ -]?in|"
    r"authenticat\w*|authori[sz]ation|re-?authori[sz]e)\b|/login\b",
    re.IGNORECASE,
)


def _run_claude(argv: list[str], env: Mapping[str, str]) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as cwd:
        done = subprocess.run(
            argv,
            cwd=cwd,
            env=dict(env),
            capture_output=True,
            text=True,
            timeout=_CLAUDE_TIMEOUT_S,
            check=False,
        )
    return done.returncode, done.stdout


def _claude_argv(tool_name: str, arguments: dict) -> list[str]:
    prompt = (
        f"Call the tool {tool_name} once with exactly this JSON as its arguments: "
        f"{json.dumps(arguments, sort_keys=True)}. Call no other tool, then reply with the word done."
    )
    return [
        "claude", "-p", prompt,
        "--output-format", "stream-json", "--verbose",
        "--tools", "",
        "--allowedTools", tool_name,
        "--permission-prompts", "none",
        "--no-session-persistence",
    ]


def _claude_events(stdout: str) -> list[dict]:
    events: list[dict] = []
    for line in stdout.split("\n"):
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(msg, dict):
            events.append(msg)
    return events


def _message_blocks(event: dict) -> list[dict]:
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    return [block for block in content if isinstance(block, dict)]


def _result_text(block: dict) -> str:
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            str(part.get("text", "")) for part in content if isinstance(part, dict)
        )
    return ""


def _short(text: str) -> str:
    line = next((part.strip() for part in text.splitlines() if part.strip()), "")
    return line[:160]


_SUBTYPE_REASONS = {
    "error_max_budget_usd": "budget cap reached",
    "error_during_execution": "run errored during execution",
    "error_max_turns": "turn limit reached",
}


def _terminal_label(result: dict | None, returncode: int) -> str:
    if result is None:
        label = "subtype none: no result event"
    else:
        subtype = result.get("subtype")
        if subtype is None or subtype == "":
            label = "subtype none: result has no subtype"
        elif subtype == "success":
            label = "subtype success"
        else:
            label = f"subtype {subtype}: {_SUBTYPE_REASONS.get(str(subtype), 'unknown subtype')}"
    if result is not None and result.get("is_error") is True:
        label += ", is_error true"
    if returncode != 0:
        label += f", exit {returncode}"
    return label


def _denied_count(result: dict | None) -> int:
    denials = result.get("permission_denials") if result else None
    return len(denials) if isinstance(denials, list) else 0


def _claude_outcome(
    events: list[dict], returncode: int, server: str, tool: str, arguments: dict
) -> tuple[Status, str]:
    result = next((e for e in events if e.get("type") == "result"), None)
    clean = (
        result is not None
        and result.get("subtype") == "success"
        and result.get("is_error") is not True
        and returncode == 0
    )
    full_name = f"mcp__{server}__{tool}"
    calls = [
        b
        for e in events
        if e.get("type") == "assistant"
        for b in _message_blocks(e)
        if b.get("type") == "tool_use" and b.get("name") == full_name
    ]
    if not calls:
        if clean:
            return "needs-auth", (
                f"claude -p did not call {tool} ({_terminal_label(result, returncode)}); check it is "
                "listed and signed in under /mcp in Claude Code, then verify again"
            )
        text = _short(str(result.get("result") or "")) if result else ""
        if text and _AUTH_WORDS.search(text):
            return "needs-auth", f"Claude Code is not signed in: {text}"
        label = _terminal_label(result, returncode)
        return "unreachable", f"claude -p did not finish: {text + '; ' if text else ''}{label}"
    call = calls[0]
    if call.get("input") != arguments:
        return "needs-auth", f"claude -p did not make the allowlisted call to {tool}; sign-in could not be confirmed"
    results = [
        b
        for e in events
        if e.get("type") == "user"
        for b in _message_blocks(e)
        if b.get("type") == "tool_result" and b.get("tool_use_id") == call.get("id")
    ]
    if not results:
        denied = _denied_count(result)
        if clean:
            return "needs-auth", (
                f"claude -p gave no result for {tool} ({_terminal_label(result, returncode)}, "
                f"{denied} permission denial(s)); sign-in could not be confirmed"
            )
        return "unreachable", (
            f"claude -p ended before {tool} returned a result "
            f"({_terminal_label(result, returncode)}, {denied} permission denial(s))"
        )
    answer = results[0]
    text = _result_text(answer)
    if answer.get("is_error"):
        if _AUTH_WORDS.search(text):
            return "needs-auth", f"{tool} needs sign-in in Claude Code: {_short(text)}"
        return "broken", f"{tool} returned an error through Claude Code: {_short(text)}"
    return "ok", f"{tool} answered through Claude Code"


def _claude_verdict(server: Hosted, entry: ReadTool, claude: ClaudeCode) -> Verdict:
    tool = entry.tool or ""
    argv = _claude_argv(f"mcp__{server.name}__{tool}", entry.arguments)
    try:
        returncode, stdout = claude.run(argv, claude.env)
    except (OSError, subprocess.SubprocessError) as exc:
        return Verdict(server.name, "unreachable", PATH_CLIENT, f"claude -p did not finish: {exc}")
    status, detail = _claude_outcome(
        _claude_events(stdout), returncode, server.name, tool, entry.arguments
    )
    return Verdict(server.name, status, PATH_CLIENT, detail)


def _http_verdict(
    transport: Transport,
    server: Hosted,
    allowlist: dict[str, ReadTool],
    token: str | None,
    path: str,
) -> Verdict:
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        status, detail = _verify_steps(transport, server, allowlist[server.name], allowlist, headers)
    except _Stop as stop:
        status, detail = stop.status, stop.detail
    return Verdict(server.name, status, path, _redact_detail(detail, token))


def verify_server(
    transport: Transport,
    server: Hosted,
    allowlist: dict[str, ReadTool],
    token: str | None,
    claude: ClaudeCode | None = None,
) -> Verdict:
    entry = allowlist[server.name]
    if token:
        return _http_verdict(transport, server, allowlist, token, PATH_ENV_TOKEN)
    if claude is not None and entry.tool is not None and claude.configured.get(server.name) == server.url:
        return _claude_verdict(server, entry, claude)
    return _http_verdict(transport, server, allowlist, None, PATH_NONE)


def _claude_code(env: Mapping[str, str], run: ClientRun | None) -> ClaudeCode | None:
    path_env = env.get("PATH", "")
    if run is None or not path_env or shutil.which("claude", path=path_env) is None:
        return None
    home = env.get("HOME")
    if not home:
        return None
    client = next(c for c in CLIENTS if c.id == "claude-code")
    entries, error = _read_mcp_servers(Path(home), client)
    if error is not None or entries is None:
        return None
    configured = {
        name: entry["url"]
        for name, entry in entries.items()
        if isinstance(entry, dict) and isinstance(entry.get("url"), str)
    }
    return ClaudeCode(run=run, env=env, configured=configured)


def verify(
    catalog: Catalog,
    allowlist: dict[str, ReadTool],
    transport: Transport,
    env: Mapping[str, str],
    only: tuple[str, ...] = (),
    client: ClientRun | None = None,
) -> tuple[Verdict, ...]:
    claude = _claude_code(env, client)
    out: list[Verdict] = []
    for server in catalog.servers:
        if not isinstance(server, Hosted):
            continue
        if only and server.name not in only:
            continue
        token = env.get(token_env(server.name)) or None
        out.append(verify_server(transport, server, allowlist, token, claude))
    return tuple(out)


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


# The snapshot is a committed copy of the expected state, not a live probe, so reconcile needs no
# network and no token and a scheduled Automation can run it anywhere. Only `snapshot` writes this
# shape, and a reviewed redirect into references/reconcile-snapshot.json is the one way it changes.
def _state_of(catalog: Catalog, allowlist_path: Path) -> dict[str, Any]:
    allowlist = load_allowlist(allowlist_path, catalog)
    raw = json.loads(allowlist_path.read_text(encoding="utf-8"))["servers"]
    servers: dict[str, Any] = {}
    for server in catalog.servers:
        if isinstance(server, Hosted):
            tool = allowlist[server.name]
            entry = raw[server.name]
            servers[server.name] = {
                "route": route_of(catalog, server),
                "url": server.url,
                "attestation": {
                    "tool": tool.tool,
                    "arguments": tool.arguments,
                    "readonly": entry.get("readonly"),
                    "source": entry.get("source"),
                    "why": entry.get("why"),
                },
            }
        else:
            servers[server.name] = {"route": None, "url": None, "attestation": None}
    return {"schema": 1, "servers": servers}


_SNAPSHOT_RECORD_KEYS = ("route", "url", "attestation")
_ATTESTATION_KEYS = _ALLOWLIST_ENTRY_KEYS - {"todo"}


def _nullable(value: Any, kind: type) -> bool:
    return value is None or isinstance(value, kind)


def _snapshot_record_errors(name: str, record: Any) -> list[str]:
    where = f"snapshot server {name}"
    if not isinstance(record, dict):
        return [f"{where}: record must be an object"]
    errors = [f"{where}: unknown key {key}" for key in record if key not in _SNAPSHOT_RECORD_KEYS]
    errors += [f"{where}: missing {key}" for key in _SNAPSHOT_RECORD_KEYS if key not in record]
    if "route" in record and not _nullable(record["route"], str):
        errors.append(f"{where}: route must be a string or null")
    if "url" in record and not _nullable(record["url"], str):
        errors.append(f"{where}: url must be a string or null")
    if "attestation" not in record or record["attestation"] is None:
        return errors
    att = record["attestation"]
    if not isinstance(att, dict):
        errors.append(f"{where}: attestation must be an object or null")
        return errors
    errors += [f"{where}: attestation unknown key {key}" for key in att if key not in _ATTESTATION_KEYS]
    errors += [f"{where}: attestation missing {key}" for key in sorted(_ATTESTATION_KEYS) if key not in att]
    checks = (
        ("tool", "tool must be a string or null", lambda v: _nullable(v, str)),
        ("arguments", "arguments must be an object", lambda v: isinstance(v, dict)),
        ("readonly", "readonly must be true, false, or null", lambda v: _nullable(v, bool)),
        ("source", "source must be a string or null", lambda v: _nullable(v, str)),
        ("why", "why must be a string or null", lambda v: _nullable(v, str)),
    )
    for key, message, ok in checks:
        if key in att and not ok(att[key]):
            errors.append(f"{where}: attestation {message}")
    return errors


def _read_snapshot(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CatalogError([f"cannot read snapshot: {exc}"]) from exc
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("servers"), dict):
        raise CatalogError(["snapshot must be a schema 1 object with a servers object"])
    errors: list[str] = []
    for name, record in data["servers"].items():
        errors.extend(_snapshot_record_errors(name, record))
    if errors:
        raise CatalogError(errors)
    return data


_DRIFT_FIELDS = (
    ("route", "route-changed"),
    ("url", "url-changed"),
    ("attestation", "attestation-changed"),
)


def _drift(expected: dict[str, Any], actual: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for name in sorted(expected.keys() | actual.keys()):
        old = expected.get(name)
        new = actual.get(name)
        if old is None:
            out.append({"server": name, "kind": "added", "expected": None, "actual": new})
        elif new is None:
            out.append({"server": name, "kind": "removed", "expected": old, "actual": None})
        else:
            for field, kind in _DRIFT_FIELDS:
                if old.get(field) != new.get(field):
                    out.append({
                        "server": name,
                        "kind": kind,
                        "expected": old.get(field),
                        "actual": new.get(field),
                    })
    return out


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

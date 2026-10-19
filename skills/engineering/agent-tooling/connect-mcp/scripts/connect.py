#!/usr/bin/env python3
"""Validate and classify MCP server entries in servers.json.

  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py validate
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py selftest
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py detect [--home DIR]
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py plan [--home DIR] [--file PATH] [--json]
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py apply [--home DIR] [--file PATH]
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py verify [--file PATH] [--allowlist PATH] [--server NAME]
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py snapshot [--file PATH] [--allowlist PATH]
  python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py reconcile [--file PATH] [--allowlist PATH] [--snapshot PATH]
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal, get_args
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
    steps = plan(catalog, detected, env)
    by_name = {s.name: s for s in catalog.servers}
    for det in detected:
        if not det.found or det.entries is None:
            continue
        adds = [s for s in steps if s.client == det.client.id and s.action == "add"]
        if not adds:
            continue
        label = _config_label(det.client)
        with _config_lock(det.config, label):
            data, raw = _read_config_object(det.config, label)
            mcp = data.setdefault("mcpServers", {})
            if not isinstance(mcp, dict):
                raise CatalogError([f"cannot read {label}"])
            for step in adds:
                mcp.setdefault(step.server, _entry(by_name[step.server]))
            try:
                _write_atomic(det.config, _render(data, raw), raw, label)
            except OSError as exc:
                raise OSError(f"cannot write {_target(det.config)}: {exc}") from exc
    return steps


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


def verify_server(
    transport: Transport,
    server: Hosted,
    allowlist: dict[str, ReadTool],
    token: str | None,
) -> Verdict:
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        status, detail = _verify_steps(transport, server, allowlist[server.name], allowlist, headers)
    except _Stop as stop:
        status, detail = stop.status, stop.detail
    return Verdict(server.name, status, _redact_detail(detail, token))


def verify(
    catalog: Catalog,
    allowlist: dict[str, ReadTool],
    transport: Transport,
    env: Mapping[str, str],
    only: tuple[str, ...] = (),
) -> tuple[Verdict, ...]:
    out: list[Verdict] = []
    for server in catalog.servers:
        if not isinstance(server, Hosted):
            continue
        if only and server.name not in only:
            continue
        token = env.get(token_env(server.name)) or None
        out.append(verify_server(transport, server, allowlist, token))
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
    only = tuple(args.server)
    verdicts = verify(catalog, allowlist, args.transport, args.env, only)
    rc = 0
    for v in verdicts:
        print(f"{v.server}  {v.status}  {v.detail}")
        if v.status in ("broken", "unreachable"):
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
    real = (globals()["_write_atomic"], os.replace)
    globals()["_write_atomic"] = lambda *a, **k: calls.append(("_write_atomic", a))
    os.replace = lambda *a, **k: calls.append(("os.replace", a))

    def restore() -> None:
        globals()["_write_atomic"], os.replace = real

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
    _expect(v, Verdict("jira", "ok", "jira_get_current_user answered"))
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
    _expect(v, Verdict("gmail", "needs-auth", "401 from initialize: not signed in yet"))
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
        Verdict("gmail", "needs-auth", "403 from list_labels: sign-in lacks access, re-authorize"),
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
    _expect(v, Verdict("gmail", "broken", "500 from initialize"))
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
        Verdict("google-docs", "broken", "tools/list answered with no JSON-RPC message"),
    )


def _selftest_verify_unreachable() -> None:
    catalog = load(_SHIPPED)
    allowlist = load_allowlist(_ALLOWLIST, catalog)
    gmail = next(s for s in catalog.servers if s.name == "gmail")
    transport, sent = _selftest_make_transport(
        {"initialize": OSError("connection refused")}
    )
    v = verify_server(transport, gmail, allowlist, None)
    _expect(v, Verdict("gmail", "unreachable", "initialize: connection refused"))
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
    _expect(v, Verdict("datadog", "ok", "search_datadog_dashboards answered"))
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
        Verdict("jira", "broken", "allowlisted jira_get_current_user is not in tools/list"),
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
        "jira  broken  tools/list returned an error: bad bearer [redacted]",
    )
    _expect(sent[0][1].get("Authorization"), "Bearer sekret-123")


def _selftest_verify_cli_needs_auth_note() -> None:
    transport, _sent = _selftest_make_transport({"initialize": (401, {}, b"")})
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = main(["verify"], {}, transport)
    lines = buf.getvalue().splitlines()
    _expect(rc, 0)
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

    skill_dir = Path(__file__).resolve().parent.parent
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
        real_read = globals()["_read_config_object"]

        def racing_read(config: Path, label: str) -> Any:
            result = real_read(config, label)
            _selftest_write_json(config, {"numStartups": 4, "mcpServers": {"other": other}})
            globals()["_read_config_object"] = real_read
            return result

        globals()["_read_config_object"] = racing_read
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = main(["apply", "--home", str(home)], env)
        finally:
            globals()["_read_config_object"] = real_read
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
        real_fcntl = globals()["fcntl"]
        real_timeout = globals()["_LOCK_TIMEOUT_S"]
        if not fallback and real_fcntl is None:
            return
        holder = None
        globals()["_LOCK_TIMEOUT_S"] = 0.2
        try:
            if fallback:
                globals()["fcntl"] = None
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
            globals()["fcntl"] = real_fcntl
            globals()["_LOCK_TIMEOUT_S"] = real_timeout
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
    f"amplitude  needs-auth  {_HARNESS_TOOLLESS}",
    "confluence  ok  confluence_list_all_spaces answered",
    "datadog  ok  search_datadog_dashboards answered",
    f"datadog-gov  needs-auth  {_HARNESS_TOOLLESS}",
    "gmail  ok  list_labels answered",
    "google-calendar  ok  list_calendars answered",
    f"google-docs  needs-auth  {_HARNESS_TOOLLESS}",
    "google-drive  ok  list_recent_files answered",
    f"google-sheets  needs-auth  {_HARNESS_TOOLLESS}",
    f"google-slides  needs-auth  {_HARNESS_TOOLLESS}",
    "jira  ok  jira_get_current_user answered",
]
_HARNESS_SIGNED_OUT = [
    "amplitude  needs-auth  401 from initialize: not signed in yet",
    "confluence  needs-auth  401 from initialize: not signed in yet",
    "datadog  needs-auth  401 from initialize: not signed in yet",
    "datadog-gov  needs-auth  401 from initialize: not signed in yet",
    "gmail  needs-auth  401 from initialize: not signed in yet",
    "google-calendar  needs-auth  401 from initialize: not signed in yet",
    "google-docs  needs-auth  401 from initialize: not signed in yet",
    "google-drive  needs-auth  401 from initialize: not signed in yet",
    "google-sheets  needs-auth  401 from initialize: not signed in yet",
    "google-slides  needs-auth  401 from initialize: not signed in yet",
    "jira  needs-auth  401 from initialize: not signed in yet",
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
    "verify": (0, _HARNESS_SIGNED_OUT),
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
    "verify": (0, _HARNESS_SIGNED_IN),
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
    "verify": (0, _HARNESS_SIGNED_IN),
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
        f"amplitude  needs-auth  {_HARNESS_TOOLLESS}",
        "confluence  ok  confluence_list_all_spaces answered",
        "datadog  broken  500 from initialize",
        f"datadog-gov  needs-auth  {_HARNESS_TOOLLESS}",
        "gmail  unreachable  initialize: connection refused",
        "google-calendar  ok  list_calendars answered",
        f"google-docs  needs-auth  {_HARNESS_TOOLLESS}",
        "google-drive  ok  list_recent_files answered",
        f"google-sheets  needs-auth  {_HARNESS_TOOLLESS}",
        f"google-slides  needs-auth  {_HARNESS_TOOLLESS}",
        "jira  ok  jira_get_current_user answered",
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
        "cursor  jira  configured",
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
    "tree": [".claude.json", ".cursor/mcp.json"],
    "configs": {
        ".cursor/mcp.json": _HARNESS_BOTH_IDENTICAL_CURSOR_JSON,
        ".claude.json": _HARNESS_BOTH_IDENTICAL_CLAUDE_JSON,
    },
    "verify": (0, _HARNESS_SIGNED_IN),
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
    "verify": (0, _HARNESS_SIGNED_IN),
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
        # apply leaves its sibling lock file in place by design; it is not a config artifact.
        tree = sorted(
            p.relative_to(home).as_posix()
            for p in home.rglob("*")
            if p.is_file() and not p.name.endswith(".lock")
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
        _harness_expect("second apply", again, (0, fixture["apply"]))

        calls, restore = _selftest_trap_writes()
        try:
            verified = _harness_cli(["verify"], env, transport)
        finally:
            restore()
        _harness_expect("verify writes", calls, [])
        _harness_expect("verify", (verified[0], verified[1][:11]), fixture["verify"])
    _harness_expect("real home", _harness_home_state(real_home), real_before)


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
]


def _cmd_selftest(_args: argparse.Namespace) -> int:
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


def main(
    argv: list[str] | None = None,
    env: Mapping[str, str] | None = None,
    transport: Transport | None = None,
) -> int:
    parser = argparse.ArgumentParser(description="Check the connect-mcp server list.")
    sub = parser.add_subparsers(dest="command", required=True)
    val = sub.add_parser("validate", help="validate servers.json")
    val.add_argument("--file", default=str(_SHIPPED))
    val.add_argument("--allowlist", default=str(_ALLOWLIST))
    sub.add_parser("selftest", help="run the fixture cases")
    vrf = sub.add_parser("verify", help="verify hosted MCP servers over HTTP")
    vrf.add_argument("--file", default=str(_SHIPPED))
    vrf.add_argument("--allowlist", default=str(_ALLOWLIST))
    vrf.add_argument("--server", action="append", default=[])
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

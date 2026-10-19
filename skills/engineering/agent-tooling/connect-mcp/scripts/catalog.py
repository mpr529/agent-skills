"""Loads and validates servers.json and the read-only allowlist."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from models import CatalogError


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


_ALLOWLIST_TOP_KEYS = frozenset({"schema", "status", "servers"})


_ALLOWLIST_ENTRY_KEYS = frozenset({"tool", "arguments", "todo", "readonly", "source", "why"})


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


@dataclass(frozen=True)
class ReadTool:
    server: str
    tool: str | None
    arguments: dict
    todo: str | None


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

"""Detects MCP-capable clients, plans each server entry for each client, and applies the additions."""

from __future__ import annotations

import json
import shutil
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

import config_file
from models import CatalogError
from catalog import Catalog, Hosted, Local, route_of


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
        with config_file._config_lock(det.config, label):
            data, raw = config_file._read_config_object(det.config, label)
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
                    config_file._write_atomic(det.config, config_file._render(data, raw), raw, label)
                except OSError as exc:
                    raise OSError(f"cannot write {config_file._target(det.config)}: {exc}") from exc
        steps.extend(client_steps)
    return tuple(steps)

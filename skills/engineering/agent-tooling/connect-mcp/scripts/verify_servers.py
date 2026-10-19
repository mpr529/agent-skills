"""Verifies each hosted server by the path it can use: an env token, Claude Code, or no sign-in path."""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from pathlib import Path

from models import ClientRun, PATH_ENV_TOKEN, PATH_NONE, Transport, Verdict
from clients import CLIENTS, _read_mcp_servers
from catalog import Catalog, Hosted, ReadTool
from mcp_http import _Stop, _redact_detail, _verify_steps, token_env
from claude_client import ClaudeCode, _claude_verdict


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

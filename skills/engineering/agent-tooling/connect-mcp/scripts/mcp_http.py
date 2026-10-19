"""Speaks the MCP streamable-HTTP handshake and calls the one allowlisted read tool."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from urllib import error as urllib_error
from urllib import request as urllib_request

from models import Refused, Status, Transport
from catalog import Hosted, ReadTool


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

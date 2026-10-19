"""Runs the one allowlisted read tool through Claude Code and classifies its stream-json result."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass

from models import ClientRun, PATH_CLIENT, Status, Verdict
from catalog import Hosted, ReadTool


@dataclass(frozen=True)
class ClaudeCode:
    run: ClientRun
    env: Mapping[str, str]
    configured: Mapping[str, str]


_CLAUDE_TIMEOUT_S = 180
_CLAUDE_BUDGET_USD = "2"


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
        "--max-budget-usd", _CLAUDE_BUDGET_USD,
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


@dataclass(frozen=True)
class TerminalResult:
    present: bool
    subtype: str | None
    is_error: bool
    text: str
    denials: int
    returncode: int

    @classmethod
    def of(cls, result: dict | None, returncode: int) -> TerminalResult:
        if result is None:
            return cls(False, None, False, "", 0, returncode)
        raw = result.get("subtype")
        denials = result.get("permission_denials")
        return cls(
            present=True,
            subtype=None if raw is None or raw == "" else str(raw),
            is_error=result.get("is_error") is True,
            text=_short(str(result.get("result") or "")),
            denials=len(denials) if isinstance(denials, list) else 0,
            returncode=returncode,
        )

    @property
    def known_success(self) -> bool:
        return self.subtype == "success"

    @property
    def clean(self) -> bool:
        return self.known_success and not self.is_error and self.returncode == 0

    @property
    def sign_in_text(self) -> bool:
        return self.known_success and bool(self.text) and _AUTH_WORDS.search(self.text) is not None

    def label(self) -> str:
        if not self.present:
            base = "subtype none: no result event"
        elif self.subtype is None:
            base = "subtype none: result has no subtype"
        elif self.subtype == "success":
            base = "subtype success"
        else:
            base = f"subtype {self.subtype}: {_SUBTYPE_REASONS.get(self.subtype, 'unknown subtype')}"
        if self.is_error:
            base += ", is_error true"
        if self.returncode != 0:
            base += f", exit {self.returncode}"
        return base


def _unfinished(terminal: TerminalResult) -> str:
    text = terminal.text
    return f"claude -p did not finish: {text + '; ' if text else ''}{terminal.label()}"


def _claude_outcome(
    events: list[dict], returncode: int, server: str, tool: str, arguments: dict
) -> tuple[Status, str]:
    terminal = TerminalResult.of(next((e for e in events if e.get("type") == "result"), None), returncode)
    full_name = f"mcp__{server}__{tool}"
    calls = [
        b
        for e in events
        if e.get("type") == "assistant"
        for b in _message_blocks(e)
        if b.get("type") == "tool_use" and b.get("name") == full_name
    ]
    if not calls:
        if not terminal.known_success:
            return "unreachable", _unfinished(terminal)
        if terminal.clean:
            return "needs-auth", (
                f"claude -p did not call {tool} ({terminal.label()}); check it is "
                "listed and signed in under /mcp in Claude Code, then verify again"
            )
        if terminal.sign_in_text:
            return "needs-auth", f"Claude Code is not signed in: {terminal.text}"
        return "unreachable", _unfinished(terminal)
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
        if terminal.clean:
            return "needs-auth", (
                f"claude -p gave no result for {tool} ({terminal.label()}, "
                f"{terminal.denials} permission denial(s)); sign-in could not be confirmed"
            )
        return "unreachable", (
            f"claude -p ended before {tool} returned a result "
            f"({terminal.label()}, {terminal.denials} permission denial(s))"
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

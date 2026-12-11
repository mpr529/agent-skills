"""Read a `claude -p --output-format stream-json --verbose` transcript."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

DISPATCH_TOOLS = {"Agent", "Task"}  # Claude Code names it Agent; older builds called it Task


@dataclass
class ToolUse:
    index: int
    id: str
    name: str
    input: dict
    parent: str | None
    result: str = ""
    is_error: bool = False

    @property
    def command(self) -> str:
        return str(self.input.get("command", "")) if self.name == "Bash" else ""


def load(path: Path) -> list[dict]:
    events = []
    if not path.exists():
        return events
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
    return ""


def _blocks(ev):
    message = ev.get("message")
    content = message.get("content") if isinstance(message, dict) else None  # a string message carries no blocks
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def tool_uses(events) -> list[ToolUse]:
    uses, by_id = [], {}
    for ev in events:
        for block in _blocks(ev):
            if ev.get("type") == "assistant" and block.get("type") == "tool_use":
                use = ToolUse(len(uses), block.get("id", ""), block.get("name", ""),
                              block.get("input") or {}, ev.get("parent_tool_use_id"))
                uses.append(use)
                by_id[use.id] = use
            elif ev.get("type") == "user" and block.get("type") == "tool_result":
                use = by_id.get(block.get("tool_use_id"))
                if use:
                    use.result, use.is_error = _text(block.get("content")), bool(block.get("is_error"))
    return uses


def init_event(events) -> dict:
    return next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})


def result_event(events) -> dict:
    return next((e for e in reversed(events) if e.get("type") == "result"), {})


def final_text(events) -> str:
    res = result_event(events).get("result")
    if isinstance(res, str) and res.strip():
        return res
    for ev in reversed(events):
        if ev.get("type") == "assistant" and not ev.get("parent_tool_use_id"):
            text = "\n".join(b.get("text", "") for b in _blocks(ev) if b.get("type") == "text")
            if text.strip():
                return text
    return ""


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + f"\n… [{len(text) - limit} more chars]"


def render(events, limit: int = 4000) -> str:
    out = []
    for ev in events:
        who = " (subagent)" if ev.get("parent_tool_use_id") else ""
        for block in _blocks(ev):
            kind = block.get("type")
            if ev.get("type") == "user" and kind == "text":
                out.append(f"### User{who}\n\n{block.get('text', '')}\n")
            elif kind == "text":
                out.append(f"### Assistant{who}\n\n{block.get('text', '')}\n")
            elif kind == "tool_use":
                inp = block.get("input") or {}
                if block.get("name") in DISPATCH_TOOLS:
                    # The judge reads the brief a subagent was given, so it is shown whole: its
                    # prompt as text (not JSON-escaped), in a fence the prompt cannot close.
                    prompt = str(inp.get("prompt", ""))
                    head = "\n".join(f"{k}: {v}" for k, v in inp.items() if k != "prompt")
                    fence = "`" * max(4, max((len(m) for m in re.findall(r"`+", prompt)), default=0) + 1)
                    out.append(f"#### {block.get('name')}{who}\n\n{fence}\n{head}\n\n{prompt}\n{fence}\n")
                    continue
                body = inp.get("command") if block.get("name") == "Bash" else json.dumps(inp, indent=2)
                out.append(f"#### {block.get('name')}{who}\n\n```\n{_clip(str(body), limit)}\n```\n")
            elif kind == "tool_result":
                flag = " (error)" if block.get("is_error") else ""
                out.append(f"Result{flag}{who}:\n\n```\n{_clip(_text(block.get('content')), limit)}\n```\n")
    return "\n".join(out)

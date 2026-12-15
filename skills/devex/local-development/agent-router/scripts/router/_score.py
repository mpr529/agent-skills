"""Score one eval stream into one TSV row: the class and model the router printed.

A run is observed through its completed shell tool calls. The first call whose command
runs `python3 -m router route` and whose stdout ends in a JSON object with `work_class`
and `model` is the observation. A run with no such call is observed as `none`. A run
whose stream is empty or errored before any observation is unobserved.

RunMeta.extra supplies arm, run_index, effort, ptai_sha, started_utc, expected_class,
expected_model, retries, and notes. RunMeta rejects prompt keys, so prompt_id comes back
empty and the harness fills it before writing the row.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from .decision import RunMeta

COLUMNS = (
    "run_id",
    "prompt_id",
    "tool",
    "arm",
    "run_index",
    "model_id",
    "effort",
    "ptai_sha",
    "table_sha",
    "router_sha",
    "started_utc",
    "observed_class",
    "observed_model",
    "channel",
    "first_act_summary",
    "expected_class",
    "expected_model",
    "correct",
    "unobserved",
    "retries",
    "notes",
)

TURN_CAP = 6
SUMMARY_MAX = 120

_META_COLUMNS = ("arm", "run_index", "effort", "ptai_sha", "started_utc", "expected_class", "expected_model", "retries")
_IGNORED_EVENTS = frozenset({"thinking", "stream_event"})
_ROUTE_CALL = re.compile(r"-m\s+router\s+route(?:\s|$)")
_SECRET = re.compile(
    r"(?i)(bearer\s+\S+|\b(?:token|key|secret|password|passwd|auth)\w*\s*[=:]\s*\S+|\bgh[pousr]_\w+|\bsk-\w+)"
)


@dataclass(frozen=True)
class _Stream:
    acts: list[str]
    route_outputs: list[tuple[str, str]]
    events: int
    errored: bool
    model: str


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _find_stdout(value: object) -> str:
    if isinstance(value, Mapping):
        stdout = value.get("stdout")
        if isinstance(stdout, str):
            return stdout
        for nested in value.values():
            found = _find_stdout(nested)
            if found:
                return found
    return ""


def _route_output(stdout: str) -> tuple[str, str] | None:
    for line in reversed(stdout.splitlines()):
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and isinstance(data.get("work_class"), str) and isinstance(data.get("model"), str):
            return data["work_class"], data["model"]
    return None


def _tool_calls(event: Mapping[str, Any]) -> Iterable[tuple[str, Mapping[str, Any]]]:
    calls = event.get("tool_call")
    for key, value in (calls.items() if isinstance(calls, Mapping) else ()):
        if key.endswith("ToolCall") and isinstance(value, Mapping):
            yield key[: -len("ToolCall")], value


def _read(events: Iterable[Mapping[str, Any]]) -> _Stream:
    acts: list[str] = []
    outputs: list[tuple[str, str]] = []
    seen = 0
    errored = False
    model = ""
    for event in events:
        kind = event.get("type")
        if kind in _IGNORED_EVENTS:
            continue
        seen += 1
        if kind == "system" and not model:
            model = _text(event.get("model"))
        if kind == "error" or (kind == "result" and event.get("is_error")):
            errored = True
        if kind != "tool_call":
            continue
        completed = event.get("subtype") == "completed"
        for name, payload in _tool_calls(event):
            acts.append(name)
            args = payload.get("args") if isinstance(payload.get("args"), Mapping) else {}
            command = _text(args.get("command"))
            if completed and name.casefold() == "shell" and _ROUTE_CALL.search(command):
                found = _route_output(_find_stdout(payload.get("result")))
                if found is not None:
                    outputs.append(found)
    return _Stream(acts=acts, route_outputs=outputs, events=seen, errored=errored, model=model)


def _summary(acts: list[str]) -> str:
    raw = f"tool: {acts[0]}" if acts else "no tool call"
    clean = _SECRET.sub("[redacted]", " ".join(raw.split()))
    return clean if len(clean) <= SUMMARY_MAX else clean[: SUMMARY_MAX - 3] + "..."


def score_stream(events: Iterable[Mapping[str, Any]], meta: RunMeta) -> dict[str, str]:
    stream = _read(event for event in events if isinstance(event, Mapping))
    extra = dict(meta.extra)
    observed = stream.route_outputs[0] if stream.route_outputs else None
    unobserved = observed is None and (stream.events == 0 or stream.errored)

    notes = [extra["notes"]] if extra.get("notes") else []
    if not extra.get("expected_class") or not extra.get("expected_model"):
        notes.append("no expected class or model")
    if unobserved:
        notes.append("errored stream" if stream.errored else "empty stream")
    elif observed is None:
        notes.append("no router route output in the stream")

    observed_class, observed_model = observed if observed else ("", "")
    expected_ok = bool(extra.get("expected_class") and extra.get("expected_model"))
    correct = expected_ok and not unobserved and observed == (extra.get("expected_class"), extra.get("expected_model"))
    row = {
        "run_id": meta.run_id,
        "prompt_id": "",
        "tool": meta.tool,
        "model_id": meta.model_id or stream.model,
        "table_sha": meta.table_sha or "",
        "router_sha": meta.router_sha or "",
        "observed_class": observed_class,
        "observed_model": observed_model,
        "channel": "route" if observed else "none",
        "first_act_summary": _summary(stream.acts),
        "correct": "1" if correct else "0",
        "unobserved": "1" if unobserved else "0",
        "notes": "; ".join(notes),
        **{column: extra.get(column, "") for column in _META_COLUMNS},
    }
    return {column: _clean(row[column]) for column in COLUMNS}


def _clean(value: object) -> str:
    return re.sub(r"[\t\r\n]+", " ", str(value)).strip()


def to_tsv(row: Mapping[str, str], header: bool = False) -> str:
    return "\t".join(COLUMNS if header else (row[column] for column in COLUMNS))

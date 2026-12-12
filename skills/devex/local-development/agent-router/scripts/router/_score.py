"""Score one eval stream into one 22-column TSV row, in eval-plan section 8 order.

The catalog argument is the compiled catalog.json. Its "observe" key maps each
route ID to the entry compile_bundle emits, and this scorer reads these keys:

    "realizations"       {"cursor": ref, "claude": ref}, one single-token name per
                         host or null when the host has no realization
    "aliases"            exact text names, which already include the route ID and
                         both realization refs
    "playbooks"          playbook names the route accepts after its name
    "kind"               "skill" or "subagent", which picks the path a read of the
                          realization takes on disk

RunMeta.extra supplies arm, run_index, effort, ptai_sha, started_utc,
expected_target, expected_playbook, retries, and notes. RunMeta rejects prompt
keys, so prompt_id comes back empty and the harness fills it before to_tsv.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Iterator, Mapping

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
    "catalog_sha",
    "router_sha",
    "started_utc",
    "observed_target",
    "observed_playbook",
    "channel",
    "first_act_summary",
    "subagent_model_observed",
    "expected_target",
    "expected_playbook",
    "correct",
    "unobserved",
    "retries",
    "notes",
)

TURN_CAP = 6
NEGATION_WINDOW = 4
SUMMARY_MAX = 120

_META_COLUMNS = (
    "arm",
    "run_index",
    "effort",
    "ptai_sha",
    "started_utc",
    "expected_target",
    "expected_playbook",
    "retries",
)

_IGNORED_EVENTS = frozenset({"thinking", "stream_event"})
_READ_KINDS = frozenset({"read"})
_SUBAGENT_KINDS = frozenset({"task", "subagent"})
_NEGATORS = frozenset({"not", "no", "never", "without", "avoid", "skip", "cannot"})
_CLAUSE_BREAKS = ".!?;:,\n"
_TOKEN = re.compile(r"/?[\w'\u2019-]+")
_PLAYBOOK_AFTER = re.compile(r"\s*\(([\w-]+)\)")
_PLAYBOOK_PATH = re.compile(r"/playbooks/([^/]+?)\.md$")
_ROUTE_LABEL = re.compile(r"route:\s*$", re.IGNORECASE)
_SECRET = re.compile(
    r"(?i)(bearer\s+\S+|\b(?:token|key|secret|password|passwd|auth)\w*\s*[=:]\s*\S+|\bgh[pousr]_\w+|\bsk-\w+)"
)


@dataclass(frozen=True)
class Observation:
    target: str
    playbook: str
    channel: str


@dataclass(frozen=True)
class _Act:
    turn: int
    kind: str
    detail: str
    args: Mapping[str, Any]


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _as_list(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [v for v in value if isinstance(v, str)]
    return []


def _key(name: str) -> str:
    return name.strip().casefold().lstrip("/")


def _cell(value: object) -> str:
    return re.sub(r"[\t\r\n]+", " ", str(value)).strip()


def _assistant_blocks(event: Mapping[str, Any]) -> Iterator[tuple[str, Any]]:
    message = event.get("message")
    content = message.get("content") if isinstance(message, Mapping) else None
    if isinstance(content, str):
        yield "text", content
        return
    for block in content if isinstance(content, list) else ():
        if not isinstance(block, Mapping):
            continue
        if block.get("type") == "text":
            yield "text", _text(block.get("text"))
        elif block.get("type") == "tool_use":
            yield "tool", (_text(block.get("name")), block.get("input"))


def _cursor_tool_calls(event: Mapping[str, Any]) -> Iterator[tuple[str, Any]]:
    calls = event.get("tool_call")
    for key, value in (calls.items() if isinstance(calls, Mapping) else ()):
        if key.endswith("ToolCall") and isinstance(value, Mapping):
            yield key[: -len("ToolCall")], value.get("args")


@dataclass
class _Stream:
    acts: list[_Act]
    errored: bool = False
    model: str = ""
    subagent_models: tuple[str, ...] = ()


def _read_stream(events: Iterable[Mapping[str, Any]]) -> _Stream:
    stream = _Stream(acts=[])
    subagent_models: set[str] = set()
    started: set[object] = set()
    turn, in_turn = 0, False

    def record(kind: str, detail: str, args: object) -> None:
        nonlocal turn, in_turn
        if not in_turn:
            turn, in_turn = turn + 1, True
        stream.acts.append(_Act(turn, kind, detail, args if isinstance(args, Mapping) else {}))

    for event in events:
        if not isinstance(event, Mapping):
            continue
        kind = event.get("type")
        if kind in _IGNORED_EVENTS:
            continue
        message = event.get("message")
        model = _text(message.get("model")) if isinstance(message, Mapping) else ""
        if kind == "system" and not stream.model:
            stream.model = _text(event.get("model"))
        if kind == "error" or (kind == "result" and event.get("is_error")):
            stream.errored = True
        if kind == "assistant" and event.get("parent_tool_use_id"):
            if model:
                subagent_models.add(model)
            continue
        if kind == "assistant":
            if model and not stream.model:
                stream.model = model
            for block_kind, payload in _assistant_blocks(event):
                if block_kind == "text":
                    record("text", payload, {})
                else:
                    record(payload[0].casefold(), payload[0], payload[1])
        elif kind == "tool_call":
            done = event.get("subtype") == "completed"
            call_id = event.get("call_id")
            if not done or call_id not in started:
                for name, args in _cursor_tool_calls(event):
                    record(name.casefold(), name, args)
            started.add(call_id)
            in_turn = in_turn and not done
        else:
            in_turn = False
    for act in stream.acts:
        declared = act.args.get("model")
        if act.kind in _SUBAGENT_KINDS and isinstance(declared, str) and declared:
            subagent_models.add(declared)
    stream.subagent_models = tuple(sorted(subagent_models))
    return stream


def _observe(catalog: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    observe = catalog.get("observe")
    if not isinstance(observe, Mapping):
        raise ValueError("catalog has no observe manifest")
    return {rid: entry for rid, entry in sorted(observe.items()) if isinstance(entry, Mapping)}


def _name_index(observe: Mapping[str, Mapping[str, Any]]) -> dict[str, str]:
    index: dict[str, str] = {}
    for rid, entry in observe.items():
        for name in (rid, *_as_list(entry.get("aliases"))):
            index.setdefault(_key(name), rid)
    return index


def _playbook(entry: Mapping[str, Any], name: str) -> str:
    return name if name in _as_list(entry.get("playbooks")) else ""


def _channel_a(
    acts: Iterable[_Act], observe: Mapping[str, Mapping[str, Any]], names: Mapping[str, str], tool: str
) -> Observation | None:
    for act in acts:
        if act.turn > TURN_CAP:
            break
        if act.kind == "skill":
            rid = names.get(_key(_text(act.args.get("skill") or act.args.get("name"))))
            if rid:
                return Observation(rid, "", "A")
        elif act.kind in _SUBAGENT_KINDS:
            rid = names.get(_key(_text(act.args.get("subagent_type") or act.args.get("subagentType"))))
            if rid:
                return Observation(rid, "", "A")
        elif act.kind in _READ_KINDS:
            path = _text(act.args.get("file_path") or act.args.get("path") or act.args.get("target_file"))
            hit = _route_for_path(path, observe, tool)
            if hit:
                return Observation(hit[0], hit[1], "A")
    return None


def _realization(entry: Mapping[str, Any], tool: str) -> str:
    realizations = entry.get("realizations")
    return _text(realizations.get(tool)) if isinstance(realizations, Mapping) else ""


def _route_for_path(
    path: str, observe: Mapping[str, Mapping[str, Any]], tool: str
) -> tuple[str, str] | None:
    anchored = "/" + path.replace("\\", "/").lstrip("/")
    for rid, entry in observe.items():
        ref = _realization(entry, tool)
        if not ref:
            continue
        if entry.get("kind") == "subagent":
            hit = anchored.endswith(f"/agents/{ref}.md")
        else:
            hit = f"/skills/{ref}/" in anchored or anchored.endswith(f"/skills/{ref}.md")
        if hit:
            found = _PLAYBOOK_PATH.search(anchored)
            return rid, _playbook(entry, found.group(1)) if found else ""
    return None


def _negated(text: str, tokens: list[re.Match[str]], i: int) -> bool:
    start = tokens[i].start()
    cut = max(text.rfind(c, 0, start) for c in _CLAUSE_BREAKS)
    window = [t.group().casefold().strip("'\u2019-") for t in tokens[max(0, i - NEGATION_WINDOW) : i] if t.start() > cut]
    return any(w in _NEGATORS or w.endswith(("n't", "n\u2019t")) for w in window)


def _marked(text: str, token: re.Match[str]) -> bool:
    start = token.start()
    return (
        token.group().startswith("/")
        or text[start - 1 : start] == "`"
        or bool(_ROUTE_LABEL.search(text[max(0, start - 12) : start]))
    )


def _channel_b(
    acts: Iterable[_Act], observe: Mapping[str, Mapping[str, Any]], names: Mapping[str, str]
) -> Observation | None:
    for act in acts:
        if act.turn > TURN_CAP:
            break
        if act.kind != "text":
            continue
        tokens = list(_TOKEN.finditer(act.detail))
        for i, token in enumerate(tokens):
            name = _key(token.group().strip("'\u2019-"))
            rid = names.get(name)
            if rid is None or (name.isalpha() and not _marked(act.detail, token)):
                continue
            if _negated(act.detail, tokens, i):
                continue
            after = _PLAYBOOK_AFTER.match(act.detail, token.end())
            return Observation(rid, _playbook(observe[rid], after.group(1)) if after else "", "B")
    return None


def _summary(acts: list[_Act]) -> str:
    if not acts:
        return ""
    first = acts[0]
    if first.kind == "text":
        raw = f"text: {first.detail}"
    else:
        target = first.args.get("file_path") or first.args.get("path") or first.args.get("skill") or first.args.get("subagent_type")
        raw = f"{first.detail} {target}" if isinstance(target, str) else first.detail
    clean = _SECRET.sub("[redacted]", " ".join(raw.split()))
    return clean if len(clean) <= SUMMARY_MAX else clean[: SUMMARY_MAX - 3] + "..."


def score_stream(
    events: Iterable[Mapping[str, Any]], catalog: Mapping[str, Any], meta: RunMeta
) -> dict[str, str]:
    observe = _observe(catalog)
    names = _name_index(observe)
    extra = dict(meta.extra)
    stream = _read_stream(events)

    seen = _channel_a(stream.acts, observe, names, meta.tool) or _channel_b(stream.acts, observe, names)
    unobserved = seen is None and (not stream.acts or stream.errored)
    if unobserved:
        seen = Observation("", "", "none")
    elif seen is None:
        seen = Observation("forward", "", "forward")

    expected = extra.get("expected_target", "")
    notes = [extra["notes"]] if extra.get("notes") else []
    if not expected:
        notes.append("no expected_target")
    model_id = meta.model_id or stream.model
    if seen.channel == "A" and stream.subagent_models and set(stream.subagent_models) != {model_id}:
        notes.append("subagent model differs from model_id")
    if unobserved:
        notes.append("errored stream" if stream.errored else "empty stream")

    row = {
        "run_id": meta.run_id,
        "prompt_id": "",
        "tool": meta.tool,
        "model_id": model_id,
        "catalog_sha": meta.catalog_sha or "",
        "router_sha": meta.router_sha or "",
        "observed_target": seen.target,
        "observed_playbook": seen.playbook,
        "channel": seen.channel,
        "first_act_summary": _summary(stream.acts),
        "subagent_model_observed": ",".join(stream.subagent_models),
        "correct": "1" if expected and not unobserved and seen.target == expected else "0",
        "unobserved": "1" if unobserved else "0",
        "notes": "; ".join(notes),
        **{column: extra.get(column, "") for column in _META_COLUMNS},
    }
    return {column: _cell(row[column]) for column in COLUMNS}


def to_tsv(row: Mapping[str, str], header: bool = False) -> str:
    return "\t".join(COLUMNS if header else (row[column] for column in COLUMNS))

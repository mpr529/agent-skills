from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Mapping

from . import _guards
from .decision import Dispatch, Fallback, Layer, LayerLogEntry, Mode, ModeGrant, Proposal, RouteDecision, Tool, Turn

ACTION_BY_INVOCATION = {"model": "invoke", "user-only": "recommend"}

ROUTE_FREE_ASK_SAY = "I could not tell what you want done first. Can you say a bit more about the outcome you are after?"


@dataclass(frozen=True)
class _Route:
    id: str
    action: str
    names: frozenset[str]
    playbooks: frozenset[str]
    realizations: Mapping[str, str | None]


def _index(catalog: Mapping[str, Any]) -> dict[str, _Route]:
    routes = {}
    for row in catalog["routes"]:
        names = {row["id"], *row["aliases"]}
        routes[row["id"]] = _Route(
            id=row["id"],
            action=ACTION_BY_INVOCATION[row["invocation"]],
            names=frozenset(name.lstrip("/").casefold() for name in names),
            playbooks=frozenset(row["playbooks"]),
            realizations=row["realizations"],
        )
    return routes


def _slash_guard(turn: Turn, routes: Mapping[str, _Route]) -> RouteDecision | None:
    words = turn.text.split(maxsplit=1)
    if not words or not words[0].startswith("/"):
        return None
    name = words[0][1:].casefold()
    for route in routes.values():
        if name in route.names:
            return RouteDecision(layer="guard", action=route.action, target=route.id, rule_id=f"G-slash-{route.id}")
    return None


def _evaluate_guards(turn: Turn, catalog: Mapping[str, Any], routes: Mapping[str, _Route]) -> tuple[RouteDecision | None, ModeGrant | None]:
    if not catalog.get("guards"):
        return _slash_guard(turn, routes), None
    try:
        return _guards.evaluate_guards(turn, catalog)
    except NotImplementedError:
        return _slash_guard(turn, routes), None


def _abstain(action: str, layer: Layer, rule_id: str | None, fallback: Fallback, suggestion: Mode) -> Dispatch:
    decision = RouteDecision(
        layer=layer, action=action, rule_id=rule_id, fallback=fallback, mode_suggestion=suggestion
    )
    return Dispatch(decision, say=ROUTE_FREE_ASK_SAY if action == "ask" else None)


def decide(
    turn: Turn,
    proposal: Proposal,
    catalog: Mapping[str, Any],
    host: Tool,
    *,
    guard_result: tuple[RouteDecision | None, ModeGrant | None] | None = None,
) -> Dispatch:
    routes = _index(catalog)
    guard, grant = guard_result if guard_result is not None else _evaluate_guards(turn, catalog, routes)
    suggestion = proposal.mode_suggestion

    if guard is not None and guard.target is None:
        return Dispatch(replace(guard, playbook=None, mode="off", mode_suggestion=suggestion), say=ROUTE_FREE_ASK_SAY if guard.action == "ask" else None)
    if guard is not None:
        layer, rule_id, target, playbook = "guard", guard.rule_id, guard.target, guard.playbook
    elif proposal.route_id in ("none", "ask"):
        action = "forward" if proposal.route_id == "none" else "ask"
        return _abstain(action, "classifier", None, "none", suggestion)
    else:
        layer, rule_id, target, playbook = "classifier", None, proposal.route_id, proposal.playbook

    route = routes.get(target)
    if route is None:
        return _abstain("ask", layer, rule_id, "unknown_id", suggestion)
    if playbook is not None and playbook not in route.playbooks:
        return _abstain("ask", layer, rule_id, "invalid_playbook", suggestion)
    realization = route.realizations.get(host)
    if not realization:
        return _abstain("forward", layer, rule_id, "host_miss", suggestion)

    granted = grant.rule_id if grant is not None and route.id in grant.allowed_routes else None
    if granted is None and guard is not None and guard.mode == "unattended":
        granted = guard.rule_id
    action = "recommend" if (guard is not None and guard.action == "recommend") else route.action
    decision = RouteDecision(
        layer="guard" if granted else layer,
        action=action,
        target=route.id,
        playbook=playbook,
        mode="unattended" if granted else "off",
        rule_id=granted or rule_id,
        fallback="mode_stripped" if suggestion == "unattended" and not granted else "none",
        mode_suggestion=suggestion,
    )
    say = None
    if action == "recommend":
        say = f"Route: {route.id}" + (f" ({playbook})" if playbook else "")
    return Dispatch(decision, realization=realization, say=say)


def _sha256(payload: object) -> str:
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def layer_log_entry(
    turn: Turn,
    proposal: Proposal,
    host: Tool,
    catalog: Mapping[str, Any],
    dispatch: Dispatch,
    latency_ms: float,
    model_used: str | None = None,
) -> LayerLogEntry:
    decision = dispatch.decision
    return LayerLogEntry(
        input_hash=_sha256([turn.text, asdict(proposal), host]),
        catalog_sha=_sha256(catalog),
        layer=decision.layer,
        rule_or_route_id=decision.rule_id or decision.target or decision.action,
        model_used=model_used,
        fallback=decision.fallback,
        mode_suggestion=decision.mode_suggestion,
        latency_ms=round(latency_ms, 3),
    )


def _replay_key(row: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in row.items() if key != "latency_ms"}


def append_unless_replayed(path: Path, entry: LayerLogEntry) -> bool:
    row = asdict(entry)
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    key = _replay_key(row)
    if any(_replay_key(json.loads(line)) == key for line in existing.splitlines() if line.strip()):
        return False
    if existing and not existing.endswith("\n"):
        existing += "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(existing + json.dumps(row, sort_keys=True) + "\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return True

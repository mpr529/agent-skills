from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Iterable, Literal, Mapping, get_args

Layer = Literal["guard", "classifier"]
Action = Literal["invoke", "recommend", "ask", "forward"]
Mode = Literal["off", "unattended"]
Tool = Literal["cursor", "claude"]
Fallback = Literal["none", "unknown_id", "invalid_playbook", "mode_stripped", "host_miss"]

PROMPT_BEARING_KEYS = frozenset(
    {"prompt", "prompts", "usertext", "userprompt", "usermessage", "message", "messages"}
)

_SHA256_HEX = re.compile(r"[0-9a-f]{64}")
_KEY_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")


def _require_member(name: str, value: object, allowed: object) -> None:
    options = get_args(allowed)
    if value not in options:
        raise ValueError(f"{name} must be one of {options}, got {value!r}")


def _require_optional_str(name: str, value: object) -> None:
    if value is not None and not isinstance(value, str):
        raise TypeError(f"{name} must be a string or None")


def _is_filled(value: str | None) -> bool:
    return isinstance(value, str) and any(c.isprintable() and not c.isspace() for c in value)


def _plain_str(name: str, value: object) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string, got {type(value).__name__}")
    return str.__str__(value)


def _is_prompt_bearing(key: str) -> bool:
    if not key.isascii():
        return True
    words = [w.casefold() for w in _KEY_WORD.findall(key)]
    names = {"".join(words), *words, *(a + b for a, b in zip(words, words[1:]))}
    return not PROMPT_BEARING_KEYS.isdisjoint(names)


def _string_pairs(extra: Mapping[str, str] | Iterable[tuple[str, str]]) -> tuple[tuple[str, str], ...]:
    if isinstance(extra, (str, bytes)):
        raise TypeError("RunMeta extra must be a mapping or (key, value) pairs, not a bare string")
    items = list(extra.items()) if isinstance(extra, Mapping) else list(extra)
    pairs = []
    for item in items:
        if not isinstance(item, tuple) or len(item) != 2:
            raise TypeError("RunMeta extra entries must be (key, value) pairs")
        pairs.append((_plain_str("RunMeta extra key", item[0]), _plain_str("RunMeta extra value", item[1])))
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("RunMeta extra keys must be unique")
    return tuple(sorted(pairs))


@dataclass(frozen=True)
class Turn:
    """The user's current turn, verbatim."""

    text: str

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise TypeError("Turn text must be a string")


@dataclass(frozen=True)
class Proposal:
    """The classifier's pick: a catalog route ID or "none"."""

    route_id: str
    reason: str
    playbook: str | None = None
    mode_suggestion: Mode = "off"

    def __post_init__(self) -> None:
        if not _is_filled(self.route_id):
            raise ValueError("route_id must be a non-empty string")
        _require_member("mode_suggestion", self.mode_suggestion, Mode)


@dataclass(frozen=True)
class ModeGrant:
    rule_id: str
    allowed_routes: tuple[str, ...]

    def __post_init__(self) -> None:
        if not _is_filled(self.rule_id):
            raise ValueError("a mode grant needs the guard rule_id that granted it")
        if isinstance(self.allowed_routes, (str, bytes)):
            raise TypeError("allowed_routes must be a collection of route IDs, not a bare string")
        routes = tuple(_plain_str("allowed_routes entry", r) for r in self.allowed_routes)
        if not routes:
            raise ValueError("a mode grant must name at least one allowed route")
        if not all(_is_filled(r) for r in routes):
            raise ValueError("allowed_routes entries must be non-empty route IDs")
        object.__setattr__(self, "allowed_routes", tuple(sorted(set(routes))))


@dataclass(frozen=True)
class RouteDecision:
    layer: Layer
    action: Action = "forward"
    target: str | None = None
    playbook: str | None = None
    mode: Mode = "off"
    rule_id: str | None = None
    fallback: Fallback = "none"
    mode_suggestion: Mode = "off"

    def __post_init__(self) -> None:
        _require_member("layer", self.layer, Layer)
        _require_member("action", self.action, Action)
        _require_member("mode", self.mode, Mode)
        _require_member("fallback", self.fallback, Fallback)
        _require_member("mode_suggestion", self.mode_suggestion, Mode)
        if self.layer == "guard" and not _is_filled(self.rule_id):
            raise ValueError("a guard decision must name the rule_id that fired")
        if self.mode == "unattended" and self.layer != "guard":
            raise ValueError("only a guard with a rule_id can set unattended mode")
        if self.layer == "classifier" and self.rule_id is not None:
            raise ValueError("a classifier decision has no rule_id")
        if self.action in ("invoke", "recommend") and not _is_filled(self.target):
            raise ValueError(f"{self.action} needs a target")
        if self.action in ("ask", "forward") and self.target is not None:
            raise ValueError(f"{self.action} has no target")


@dataclass(frozen=True)
class Dispatch:
    decision: RouteDecision
    realization: str | None = None
    say: str | None = None

    def __post_init__(self) -> None:
        if self.decision.action == "invoke" and not _is_filled(self.realization):
            raise ValueError("invoke needs a host realization")
        if self.decision.action == "recommend" and not re.match(
            rf"Route: {re.escape(self.decision.target or '')}(\s|$)", self.say or ""
        ):
            raise ValueError("recommend must say 'Route: <target>' first")


@dataclass(frozen=True)
class LayerLogEntry:
    input_hash: str
    catalog_sha: str
    layer: Layer
    rule_or_route_id: str
    fallback: Fallback = "none"
    mode_suggestion: Mode = "off"
    model_used: str | None = None
    latency_ms: float = 0.0

    def __post_init__(self) -> None:
        if not _SHA256_HEX.fullmatch(self.input_hash):
            raise ValueError("input_hash must be a lowercase SHA-256 hex digest")
        _require_member("layer", self.layer, Layer)
        _require_member("fallback", self.fallback, Fallback)
        _require_member("mode_suggestion", self.mode_suggestion, Mode)
        if isinstance(self.latency_ms, bool) or not isinstance(self.latency_ms, (int, float)):
            raise TypeError("latency_ms must be a number")
        if not math.isfinite(self.latency_ms) or self.latency_ms < 0:
            raise ValueError("latency_ms must be a finite non-negative number")


@dataclass(frozen=True)
class RunMeta:
    run_id: str
    tool: Tool
    model_id: str | None = None
    catalog_sha: str | None = None
    router_sha: str | None = None
    extra: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not _is_filled(self.run_id):
            raise ValueError("run_id must be a non-empty string")
        _require_member("tool", self.tool, Tool)
        for name in ("model_id", "catalog_sha", "router_sha"):
            _require_optional_str(name, getattr(self, name))
        pairs = _string_pairs(self.extra)
        banned = [key for key, _ in pairs if _is_prompt_bearing(key)]
        if banned:
            raise ValueError(f"RunMeta cannot carry user text, rejected keys: {banned}")
        object.__setattr__(self, "extra", pairs)

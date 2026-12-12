from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Collection, Iterable, Mapping

from .decision import Action, ModeGrant, RouteDecision, Turn

MIN_PHRASE_CHARS = 12

_RULE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_SLASH = re.compile(r"/[a-z0-9][a-z0-9-]*")
_FORMAT_CHARS = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
_FENCE = re.compile(
    r"^[ \t]{0,3}(?P<fence>`{3,}(?=[^`\n]*$)|~{3,}).*?(?:\n[ \t]{0,3}(?P=fence)[`~]*[ \t]*(?=\n|\Z)|\Z)",
    re.M | re.S,
)
_BLOCKQUOTE = re.compile(r"^[ \t]*>.*$", re.M)
_INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`)[^\n]*?(?<!`)\1(?!`)")
_QUOTE_CLOSERS = {'"': '"', "\u201c": "\u201d"}
_QUOTE_OPENERS = {
    '"\u201c': re.compile('["\u201c]'),
    '"': re.compile('"'),
    "\u201c": re.compile("\u201c"),
}
_SPACES = re.compile(r"[ \t\r\f\v]+")
_NEWLINE_RUN = re.compile(r"\n\s*")


def _open_pr() -> bool:
    return os.environ.get("AGENT_ROUTER_OPEN_PR") == "1"


FACTS = {"open_pr": _open_pr}


@dataclass(frozen=True)
class _KindSpec:
    tier: int
    anchor: str | None
    min_chars: int
    required: frozenset[str]
    optional: frozenset[str] = frozenset()


_KINDS: dict[str, _KindSpec] = {
    "opt_out": _KindSpec(0, "clause", 0, frozenset({"match"})),
    "slash": _KindSpec(1, "turn", 0, frozenset({"match", "target"}), frozenset({"playbook"})),
    "phrase": _KindSpec(1, "clause", MIN_PHRASE_CHARS, frozenset({"match", "target"}), frozenset({"playbook"})),
    "fact": _KindSpec(
        1, "clause", MIN_PHRASE_CHARS, frozenset({"match", "target", "fact", "action"}), frozenset({"playbook"})
    ),
    "mode_deny": _KindSpec(2, None, 0, frozenset({"pattern", "examples"})),
    "mode_grant": _KindSpec(3, None, 0, frozenset({"pattern", "examples", "allowed_routes"})),
}
_COMMON = frozenset({"id", "kind", "priority"})
_FACT_ACTIONS = ("invoke", "recommend")


@dataclass(frozen=True)
class _Rule:
    id: str
    kind: str
    priority: int
    matcher: re.Pattern[str]
    witnesses: tuple[str, ...]
    target: str | None = None
    playbook: str | None = None
    action: Action = "forward"
    fact: str | None = None
    allowed_routes: tuple[str, ...] = ()

    @property
    def tier(self) -> int:
        return _KINDS[self.kind].tier

    def first_hit(self, text: str) -> int | None:
        if _KINDS[self.kind].anchor and not any(lit in text for lit in self.witnesses):
            return None
        match = self.matcher.search(text)
        if match is None:
            return None
        return match.start(1) if _KINDS[self.kind].anchor else match.start()

    def canonical(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "kind": self.kind, "priority": self.priority}
        if _KINDS[self.kind].anchor:
            out["match"] = list(self.witnesses)
        else:
            out["pattern"] = self.matcher.pattern
            out["examples"] = list(self.witnesses)
        if self.target is not None:
            out["target"] = self.target
        if self.playbook is not None:
            out["playbook"] = self.playbook
        if self.kind == "fact":
            out["fact"] = self.fact
            out["action"] = self.action
        if self.allowed_routes:
            out["allowed_routes"] = list(self.allowed_routes)
        return out


def _strip_quoted_line(line: str) -> str:
    # An opener with no closer on its line means no later opener of that kind has one
    # either, so each kind is given up once per line and every character is read a
    # constant number of times.
    live = '"\u201c'
    out: list[str] = []
    copied = pos = 0
    while live and (opener := _QUOTE_OPENERS[live].search(line, pos)):
        start = opener.start()
        close = line.find(_QUOTE_CLOSERS[line[start]], start + 1)
        if close < 0:
            live = live.replace(line[start], "")
            pos = start + 1
        else:
            out += (line[copied:start], " ")
            copied = pos = close + 1
    out.append(line[copied:])
    return "".join(out)


def strip_quoted(text: str) -> str:
    text = _FENCE.sub("\n", text)
    text = _BLOCKQUOTE.sub("\n", text)
    text = _INLINE_CODE.sub(" ", text)
    return "\n".join(map(_strip_quoted_line, text.split("\n")))


def _normalize(text: str) -> str:
    text = text.casefold().replace("\u2019", "'").replace("\u2018", "'")
    return _NEWLINE_RUN.sub("\n", _SPACES.sub(" ", text)).strip()


def _prepare(text: str) -> str:
    text = _FORMAT_CHARS.sub("", unicodedata.normalize("NFKC", text))
    return _normalize(strip_quoted(text))


def _literal_matcher(anchor: str, literals: Iterable[str]) -> re.Pattern[str]:
    alternatives = "|".join(re.escape(lit) for lit in sorted(literals, key=lambda s: (-len(s), s)))
    if anchor == "turn":
        return re.compile(rf"\A\s*({alternatives})(?![\w/-])")
    return re.compile(rf"(?:\A|[.!?;,:\n])\s*(?:please\s+)?({alternatives})(?![\w-])")


def _strings(value: object) -> list[str] | None:
    if isinstance(value, (str, bytes)) or not isinstance(value, list):
        return None
    if not value or not all(isinstance(v, str) and v.strip() for v in value):
        return None
    return value


def _parse_rule(raw: object, index: int, route_ids: Collection[str] | None, errors: list[str]) -> _Rule | None:
    if not isinstance(raw, Mapping):
        errors.append(f"rule {index}: must be a mapping")
        return None
    rule_id = raw.get("id")
    if not isinstance(rule_id, str) or not _RULE_ID.fullmatch(rule_id):
        errors.append(f"rule {index}: id must match {_RULE_ID.pattern}, got {rule_id!r}")
        return None
    kind = raw.get("kind")
    spec = _KINDS.get(kind) if isinstance(kind, str) else None
    if spec is None:
        errors.append(f"{rule_id}: kind must be one of {sorted(_KINDS)}, got {kind!r}")
        return None
    before = len(errors)
    keys = set(raw)
    if missing := sorted((spec.required | _COMMON) - keys):
        errors.append(f"{rule_id}: missing {missing}")
    if unknown := sorted(keys - spec.required - spec.optional - _COMMON):
        errors.append(f"{rule_id}: unknown fields {unknown}")
    priority = raw.get("priority")
    if isinstance(priority, bool) or not isinstance(priority, int):
        errors.append(f"{rule_id}: priority must be an integer")
    for name in ("target", "playbook", "fact"):
        if name in raw and not (isinstance(raw[name], str) and raw[name].strip()):
            errors.append(f"{rule_id}: {name} must be a non-empty string")
    if len(errors) > before:
        return None

    target, fact = raw.get("target"), raw.get("fact")
    if route_ids is not None and target is not None and target not in route_ids:
        errors.append(f"{rule_id}: target {target!r} is not a catalog route")
    if fact is not None and fact not in FACTS:
        errors.append(f"{rule_id}: fact must be one of {sorted(FACTS)}, got {fact!r}")
    action: Action = "forward" if kind == "opt_out" else "invoke"
    if kind == "fact":
        action = raw["action"]
        if action not in _FACT_ACTIONS:
            errors.append(f"{rule_id}: action must be one of {_FACT_ACTIONS}, got {action!r}")

    allowed: tuple[str, ...] = ()
    if kind == "mode_grant":
        routes = _strings(raw["allowed_routes"])
        if routes is None:
            errors.append(f"{rule_id}: allowed_routes must be a non-empty list of route IDs")
        else:
            allowed = tuple(sorted(set(routes)))
            if route_ids is not None and (unknown_routes := [r for r in allowed if r not in route_ids]):
                errors.append(f"{rule_id}: allowed_routes names unknown routes {unknown_routes}")

    if spec.anchor:
        literals = _strings(raw["match"])
        if literals is None:
            errors.append(f"{rule_id}: match must be a non-empty list of strings")
            return None
        witnesses = tuple(dict.fromkeys(_normalize(lit) for lit in literals))
        if len(witnesses) != len(literals):
            errors.append(f"{rule_id}: match has duplicate entries")
        for lit in witnesses:
            if kind == "slash" and not _SLASH.fullmatch(lit):
                errors.append(f"{rule_id}: slash command {lit!r} must look like /name")
            if len(lit) < spec.min_chars:
                errors.append(f"{rule_id}: phrase {lit!r} is {len(lit)} characters, minimum is {spec.min_chars}")
        matcher = _literal_matcher(spec.anchor, witnesses)
    else:
        pattern, examples = raw["pattern"], _strings(raw["examples"])
        if not isinstance(pattern, str) or not pattern.strip():
            errors.append(f"{rule_id}: pattern must be a non-empty string")
            return None
        try:
            matcher = re.compile(pattern)
        except re.error as exc:
            errors.append(f"{rule_id}: pattern does not compile ({exc})")
            return None
        if examples is None:
            errors.append(f"{rule_id}: examples must be a non-empty list of strings")
            return None
        witnesses = tuple(examples)
        for example in witnesses:
            if matcher.search(_prepare(example)) is None:
                errors.append(f"{rule_id}: example {example!r} does not match its own pattern")

    return _Rule(
        id=rule_id,
        kind=kind,
        priority=priority,
        matcher=matcher,
        witnesses=witnesses,
        target=target,
        playbook=raw.get("playbook"),
        action=action,
        fact=fact,
        allowed_routes=allowed,
    )


def _overlaps(rules: list[_Rule]) -> list[str]:
    errors = []
    for i, a in enumerate(rules):
        for b in rules[i + 1 :]:
            if (a.tier, a.priority) != (b.tier, b.priority):
                continue
            shared = [w for w in a.witnesses if b.first_hit(_prepare(w)) is not None]
            shared += [w for w in b.witnesses if a.first_hit(_prepare(w)) is not None]
            if shared:
                first, second = sorted((a.id, b.id))
                errors.append(f"{first} and {second} share priority {a.priority} and both match {shared[0]!r}")
    return errors


def _parse(data: object, route_ids: Collection[str] | None) -> tuple[_Rule, ...]:
    if not isinstance(data, Mapping):
        raise ValueError("guards must be a mapping with version and rules")
    errors: list[str] = []
    if unknown := sorted(set(data) - {"version", "rules"}):
        errors.append(f"guards: unknown top-level keys {unknown}")
    if data.get("version") != 1:
        errors.append(f"guards: version must be 1, got {data.get('version')!r}")
    raw_rules = data.get("rules")
    if not isinstance(raw_rules, list) or not raw_rules:
        raise ValueError("\n".join([*errors, "guards: rules must be a non-empty list"]))
    rules = [r for i, raw in enumerate(raw_rules) if (r := _parse_rule(raw, i, route_ids, errors))]
    ids = [r.id for r in rules]
    if duplicates := sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"guards: duplicate rule IDs {duplicates}")
    errors += _overlaps(rules)
    if errors:
        raise ValueError("\n".join(errors))
    return tuple(sorted(rules, key=lambda r: (r.tier, -r.priority, r.id)))


def validate_guards(data: object, route_ids: Collection[str] | None = None) -> dict[str, Any]:
    return {"version": 1, "rules": [rule.canonical() for rule in _parse(data, route_ids)]}


def load_guards_yaml(path: Path, route_ids: Collection[str] | None = None) -> dict[str, Any]:
    try:
        import yaml
    except ImportError as exc:
        raise RuntimeError("reading guards.yaml needs PyYAML; evaluate_guards needs only the compiled catalog") from exc
    return validate_guards(yaml.safe_load(Path(path).read_text(encoding="utf-8")), route_ids)


@lru_cache(maxsize=8)
def _compiled(canonical_json: str) -> tuple[_Rule, ...]:
    return _parse(json.loads(canonical_json), None)


def _best(hits: list[tuple[_Rule, int]], tier: int) -> _Rule | None:
    candidates = [(-rule.priority, pos, rule.id, rule) for rule, pos in hits if rule.tier == tier]
    return min(candidates)[3] if candidates else None


def evaluate_guards(
    turn: Turn, catalog: Mapping[str, Any]
) -> tuple[RouteDecision | None, ModeGrant | None]:
    if "guards" not in catalog:
        raise ValueError("catalog has no compiled guards table")
    rules = _compiled(json.dumps(catalog["guards"], sort_keys=True))
    text = _prepare(turn.text)
    hits = []
    for rule in rules:
        pos = rule.first_hit(text)
        if pos is not None and (rule.fact is None or FACTS[rule.fact]()):
            hits.append((rule, pos))

    if opt_out := _best(hits, 0):
        return RouteDecision(layer="guard", action="forward", rule_id=opt_out.id), None
    route = _best(hits, 1)
    decision = (
        RouteDecision(layer="guard", action=route.action, target=route.target, playbook=route.playbook, rule_id=route.id)
        if route
        else None
    )
    if _best(hits, 2):
        return decision, None
    grant = _best(hits, 3)
    return decision, ModeGrant(rule_id=grant.id, allowed_routes=grant.allowed_routes) if grant else None

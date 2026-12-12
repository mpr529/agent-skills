from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from typing import Any, Literal, Mapping, Sequence

FAIL_BAND = Fraction(1, 4)
WARN_BAND = Fraction(2, 25)

_WORD = re.compile(r"[^\W_]+")

STOP_WORDS = frozenset(
    """
    a about above after again all also am an and any are as at be because been before being below between both
    but by can cannot could did do does doing dont down during each few for from further had has have having he
    her here hers him his how i if in instead into is it its itself just me more most my no nor not of off on
    once only or other our out over own rather same she should so some such than that the their them then there
    these they this those through to too under until up us very was we were what when where which while who
    whom why will with would you your
    """.split()
)


@dataclass(frozen=True, slots=True)
class CollisionFinding:
    route_a: str
    route_b: str
    score: float
    severity: Literal["fail", "warn"]


def content_words(text: str) -> frozenset[str]:
    folded = text.casefold().replace("'", "").replace("\u2019", "")
    return frozenset(_WORD.findall(folded)) - STOP_WORDS


def _not_for_text(value: Any, route_id: str) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, Sequence) and all(isinstance(item, str) for item in value):
        return " ".join(value)
    raise TypeError(f"route {route_id!r}: not_for must be text or a list of text")


def _route_words(route: Mapping[str, Any]) -> tuple[str, frozenset[str]]:
    route_id = route.get("id")
    if not isinstance(route_id, str) or not route_id.strip():
        raise ValueError("every route needs a non-empty text id")
    intent = route.get("intent")
    if not isinstance(intent, str):
        raise TypeError(f"route {route_id!r}: intent must be text")
    return route_id, content_words(f"{intent} {_not_for_text(route.get('not_for'), route_id)}")


def check_collisions(routes: Sequence[Mapping[str, Any]]) -> list[CollisionFinding]:
    words: dict[str, frozenset[str]] = {}
    for route in routes:
        route_id, tokens = _route_words(route)
        if route_id in words:
            raise ValueError(f"duplicate route id {route_id!r}")
        words[route_id] = tokens

    findings = []
    for id_a, id_b in combinations(sorted(words), 2):
        shared = len(words[id_a] & words[id_b])
        if not shared:
            continue
        ratio = Fraction(shared, len(words[id_a] | words[id_b]))
        if ratio >= FAIL_BAND:
            severity = "fail"
        elif ratio >= WARN_BAND:
            severity = "warn"
        else:
            continue
        findings.append(CollisionFinding(id_a, id_b, float(ratio), severity))
    return sorted(findings, key=lambda f: (-f.score, f.route_a, f.route_b))

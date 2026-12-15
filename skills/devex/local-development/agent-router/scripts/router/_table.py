from __future__ import annotations

import datetime
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

SCHEMA = "model-table/1"
TOOL = "cursor"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
FALLBACK_CLASS = "unclassified"
FALLBACK_MODEL = "inherit"
CLEARED = "cleared"

_TOP_KEYS = frozenset({"schema", "tool", "source", "approved_families", "clearance_source", "classes", "fallback"})
_CLASS_KEYS = frozenset({"id", "use_for", "not_for", "candidates"})
_CANDIDATE_KEYS = frozenset({"model", "effort", "family", "clearance", "snapshot"})
_FALLBACK_KEYS = frozenset({"class", "model", "use_for"})
_CLASS_ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
_MODEL = re.compile(r"[a-z0-9][a-z0-9.-]*")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_BANNED_MODELS = frozenset({"auto", FALLBACK_MODEL, "default"})


class TableError(Exception):
    pass


@dataclass(frozen=True)
class Candidate:
    model: str
    effort: str
    family: str
    snapshot: str


@dataclass(frozen=True)
class WorkClass:
    id: str
    use_for: str
    not_for: str
    candidates: tuple[Candidate, ...]


@dataclass(frozen=True)
class ModelTable:
    classes: Mapping[str, WorkClass]
    fallback_class: str
    sha256: str

    def first_candidate(self, class_id: str) -> Candidate | None:
        work_class = self.classes.get(class_id)
        return work_class.candidates[0] if work_class else None


def _is_mapping(value: object) -> bool:
    return isinstance(value, Mapping)


def _filled(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _candidate_problems(where: str, candidate: object, families: frozenset[str]) -> list[str]:
    if not _is_mapping(candidate) or set(candidate) != _CANDIDATE_KEYS:
        return [f"{where}: a candidate needs exactly the keys {sorted(_CANDIDATE_KEYS)}"]
    problems = []
    model, effort = candidate["model"], candidate["effort"]
    if not isinstance(model, str) or not _MODEL.fullmatch(model):
        problems.append(f"{where}: model {model!r} must be a lowercase slug such as gemini-4-neon-medium")
    elif model.casefold() in _BANNED_MODELS:
        problems.append(f"{where}: model {model!r} is not a pinnable model slug, and the table never holds one")
    if effort not in EFFORTS:
        problems.append(f"{where}: effort {effort!r} must be one of {EFFORTS}")
    elif isinstance(model, str) and not model.endswith(f"-{effort}"):
        problems.append(f"{where}: model {model!r} must end in -{effort}, because cursor-agent takes the effort tier from the slug")
    if candidate["family"] not in families:
        problems.append(f"{where}: family {candidate['family']!r} is not on approved_families")
    if not _filled(candidate["clearance"]):
        problems.append(f"{where}: clearance must be a non-empty string")
    snapshot = candidate["snapshot"]
    if not isinstance(snapshot, str) or not _DATE.fullmatch(snapshot):
        problems.append(f"{where}: snapshot {snapshot!r} must be a YYYY-MM-DD date")
    else:
        try:
            datetime.date.fromisoformat(snapshot)
        except ValueError:
            problems.append(f"{where}: snapshot {snapshot!r} is not a real date")
    return problems


def validate(data: object) -> list[str]:
    if not _is_mapping(data):
        return ["the table must be a JSON object"]
    problems = []
    if set(data) != _TOP_KEYS:
        problems.append(f"the table keys must be exactly {sorted(_TOP_KEYS)}, got {sorted(map(str, data))}")
    if data.get("schema") != SCHEMA:
        problems.append(f"schema must be {SCHEMA!r}, got {data.get('schema')!r}")
    if data.get("tool") != TOOL:
        problems.append(f"tool must be {TOOL!r}, got {data.get('tool')!r}")
    families = data.get("approved_families")
    if not isinstance(families, list) or not families or not all(_filled(f) for f in families):
        problems.append("approved_families must be a non-empty list of family names")
        families = []
    approved = frozenset(f for f in families if _filled(f))
    classes = data.get("classes")
    if not isinstance(classes, list) or not classes:
        problems.append("classes must be a non-empty list")
        classes = []
    seen: set[str] = set()
    for index, entry in enumerate(classes):
        if not _is_mapping(entry) or set(entry) != _CLASS_KEYS:
            problems.append(f"classes[{index}] needs exactly the keys {sorted(_CLASS_KEYS)}")
            continue
        class_id = entry["id"]
        where = f"class {class_id!r}"
        if not isinstance(class_id, str) or not _CLASS_ID.fullmatch(class_id):
            problems.append(f"classes[{index}]: id {class_id!r} must be lowercase words joined by hyphens")
            continue
        if class_id == FALLBACK_CLASS:
            problems.append(f"{where}: {FALLBACK_CLASS} is the fallback and cannot be a class row")
        if class_id in seen:
            problems.append(f"{where}: appears twice")
        seen.add(class_id)
        if not _filled(entry["use_for"]) or not _filled(entry["not_for"]):
            problems.append(f"{where}: use_for and not_for need text")
        candidates = entry["candidates"]
        if not isinstance(candidates, list) or not candidates:
            problems.append(f"{where}: needs at least one candidate")
            continue
        for number, candidate in enumerate(candidates, start=1):
            problems.extend(_candidate_problems(f"{where} candidate {number}", candidate, approved))
        if not any(_is_mapping(c) and c.get("clearance") == CLEARED for c in candidates):
            problems.append(f"{where}: needs at least one {CLEARED!r} candidate")
    fallback = data.get("fallback")
    if not _is_mapping(fallback) or set(fallback) != _FALLBACK_KEYS:
        problems.append(f"fallback needs exactly the keys {sorted(_FALLBACK_KEYS)}")
    elif fallback["class"] != FALLBACK_CLASS or fallback["model"] != FALLBACK_MODEL or not _filled(fallback["use_for"]):
        problems.append(f"fallback must name class {FALLBACK_CLASS!r} with model {FALLBACK_MODEL!r} and a use_for line")
    for key in ("source", "clearance_source"):
        if not _filled(data.get(key)):
            problems.append(f"{key} must name where the picks came from")
    return problems


def _table(data: Mapping[str, Any], sha256: str) -> ModelTable:
    classes = {
        entry["id"]: WorkClass(
            id=entry["id"],
            use_for=entry["use_for"],
            not_for=entry["not_for"],
            candidates=tuple(
                Candidate(c["model"], c["effort"], c["family"], c["snapshot"])
                for c in entry["candidates"]
                if c["clearance"] == CLEARED
            ),
        )
        for entry in data["classes"]
    }
    return ModelTable(classes=classes, fallback_class=data["fallback"]["class"], sha256=sha256)


def load_table(path: Path) -> ModelTable:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise TableError(f"{path}: cannot read the model table: {exc.strerror}") from exc
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TableError(f"{path}: not valid JSON: {exc}") from exc
    problems = validate(data)
    if problems:
        raise TableError("; ".join(problems))
    return _table(data, hashlib.sha256(raw).hexdigest())


def check_table(path: Path) -> list[str]:
    try:
        load_table(path)
    except TableError as exc:
        return [str(exc)]
    return []

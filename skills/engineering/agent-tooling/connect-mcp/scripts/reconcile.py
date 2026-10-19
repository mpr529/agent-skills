"""Compares the shipped catalog with the committed snapshot and reports drift."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from models import CatalogError
from catalog import Catalog, Hosted, _ALLOWLIST_ENTRY_KEYS, load_allowlist, route_of


_SNAPSHOT = Path(__file__).resolve().parent.parent / "references" / "reconcile-snapshot.json"


# The snapshot is a committed copy of the expected state, not a live probe, so reconcile needs no
# network and no token and a scheduled Automation can run it anywhere. Only `snapshot` writes this
# shape, and a reviewed redirect into references/reconcile-snapshot.json is the one way it changes.
def _state_of(catalog: Catalog, allowlist_path: Path) -> dict[str, Any]:
    allowlist = load_allowlist(allowlist_path, catalog)
    raw = json.loads(allowlist_path.read_text(encoding="utf-8"))["servers"]
    servers: dict[str, Any] = {}
    for server in catalog.servers:
        if isinstance(server, Hosted):
            tool = allowlist[server.name]
            entry = raw[server.name]
            servers[server.name] = {
                "route": route_of(catalog, server),
                "url": server.url,
                "attestation": {
                    "tool": tool.tool,
                    "arguments": tool.arguments,
                    "readonly": entry.get("readonly"),
                    "source": entry.get("source"),
                    "why": entry.get("why"),
                },
            }
        else:
            servers[server.name] = {"route": None, "url": None, "attestation": None}
    return {"schema": 1, "servers": servers}


_SNAPSHOT_RECORD_KEYS = ("route", "url", "attestation")


_ATTESTATION_KEYS = _ALLOWLIST_ENTRY_KEYS - {"todo"}


def _nullable(value: Any, kind: type) -> bool:
    return value is None or isinstance(value, kind)


def _snapshot_record_errors(name: str, record: Any) -> list[str]:
    where = f"snapshot server {name}"
    if not isinstance(record, dict):
        return [f"{where}: record must be an object"]
    errors = [f"{where}: unknown key {key}" for key in record if key not in _SNAPSHOT_RECORD_KEYS]
    errors += [f"{where}: missing {key}" for key in _SNAPSHOT_RECORD_KEYS if key not in record]
    if "route" in record and not _nullable(record["route"], str):
        errors.append(f"{where}: route must be a string or null")
    if "url" in record and not _nullable(record["url"], str):
        errors.append(f"{where}: url must be a string or null")
    if "attestation" not in record or record["attestation"] is None:
        return errors
    att = record["attestation"]
    if not isinstance(att, dict):
        errors.append(f"{where}: attestation must be an object or null")
        return errors
    errors += [f"{where}: attestation unknown key {key}" for key in att if key not in _ATTESTATION_KEYS]
    errors += [f"{where}: attestation missing {key}" for key in sorted(_ATTESTATION_KEYS) if key not in att]
    checks = (
        ("tool", "tool must be a string or null", lambda v: _nullable(v, str)),
        ("arguments", "arguments must be an object", lambda v: isinstance(v, dict)),
        ("readonly", "readonly must be true, false, or null", lambda v: _nullable(v, bool)),
        ("source", "source must be a string or null", lambda v: _nullable(v, str)),
        ("why", "why must be a string or null", lambda v: _nullable(v, str)),
    )
    for key, message, ok in checks:
        if key in att and not ok(att[key]):
            errors.append(f"{where}: attestation {message}")
    return errors


def _read_snapshot(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CatalogError([f"cannot read snapshot: {exc}"]) from exc
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("servers"), dict):
        raise CatalogError(["snapshot must be a schema 1 object with a servers object"])
    errors: list[str] = []
    for name, record in data["servers"].items():
        errors.extend(_snapshot_record_errors(name, record))
    if errors:
        raise CatalogError(errors)
    return data


_DRIFT_FIELDS = (
    ("route", "route-changed"),
    ("url", "url-changed"),
    ("attestation", "attestation-changed"),
)


def _drift(expected: dict[str, Any], actual: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for name in sorted(expected.keys() | actual.keys()):
        old = expected.get(name)
        new = actual.get(name)
        if old is None:
            out.append({"server": name, "kind": "added", "expected": None, "actual": new})
        elif new is None:
            out.append({"server": name, "kind": "removed", "expected": old, "actual": None})
        else:
            for field, kind in _DRIFT_FIELDS:
                if old.get(field) != new.get(field):
                    out.append({
                        "server": name,
                        "kind": kind,
                        "expected": old.get(field),
                        "actual": new.get(field),
                    })
    return out

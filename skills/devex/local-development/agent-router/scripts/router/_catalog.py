from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

SCHEMA_VERSION = 1
ROUTES_MD_LIMIT = 12_000
SENTINELS = frozenset({"forward", "ask", "none"})
KINDS = ("skill", "subagent")
INVOCATIONS = ("model", "user-only")
HOSTS = ("cursor", "claude")
ROUTE_KEYS = frozenset(
    {"id", "kind", "invocation", "intent", "not_for", "aliases", "playbooks", "realizations", "command"}
)
REQUIRED_KEYS = ROUTE_KEYS - {"command"}
BUNDLE_KEYS = frozenset({"schema_version", "catalog_sha", "routes", "guards", "observe"})

_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

class CatalogError(ValueError):
    pass


def compile_bundle(catalog_yaml: Path, guards_yaml: Path | None = None) -> tuple[str, str]:
    """Return the text of catalog.json and routes.md."""
    routes = _parse_catalog(_load_yaml(Path(catalog_yaml)))
    guards = {} if guards_yaml is None else _parse_guards(_load_yaml(Path(guards_yaml)))
    bundle = {
        "schema_version": SCHEMA_VERSION,
        "catalog_sha": _catalog_sha(routes, guards),
        "routes": routes,
        "guards": guards,
        "observe": _observe(routes),
    }
    routes_md = _render_routes(bundle)
    if len(routes_md) > ROUTES_MD_LIMIT:
        raise CatalogError(f"routes.md is {len(routes_md)} characters, over the {ROUTES_MD_LIMIT} limit")
    return json.dumps(bundle, sort_keys=True, indent=2, allow_nan=False) + "\n", routes_md


def load_compiled_catalog(json_path: Path) -> Mapping[str, Any]:
    try:
        with open(json_path, encoding="utf-8") as f:
            bundle = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise CatalogError(f"{json_path}: not readable JSON ({exc})") from exc
    if not isinstance(bundle, dict) or set(bundle) != BUNDLE_KEYS:
        raise CatalogError(f"{json_path}: not a compiled catalog, want keys {sorted(BUNDLE_KEYS)}")
    version = bundle["schema_version"]
    if type(version) is not int or version != SCHEMA_VERSION:
        raise CatalogError(f"{json_path}: schema_version {version!r}, want {SCHEMA_VERSION}")
    try:
        _parse_catalog({"routes": bundle["routes"]})
    except CatalogError as exc:
        raise CatalogError(f"{json_path}: invalid routes: {exc}") from exc
    try:
        sha_matches = bundle["catalog_sha"] == _catalog_sha(bundle["routes"], bundle["guards"])
        observe_matches = bundle["observe"] == _observe(bundle["routes"])
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise CatalogError(f"{json_path}: malformed routes ({exc!r})") from exc
    if not sha_matches:
        raise CatalogError(f"{json_path}: catalog_sha does not match its routes and guards")
    if not observe_matches:
        raise CatalogError(f"{json_path}: observe does not match its routes")
    return bundle


def check_bundle_drift(root: Path) -> list[str]:
    """Return one problem per committed file that differs from a fresh build."""
    refs = Path(root) / "references"
    guards = refs / "guards.yaml"
    try:
        fresh = compile_bundle(refs / "catalog.yaml", guards if guards.exists() else None)
    except (CatalogError, OSError) as exc:
        return [f"{refs}: cannot build the bundle: {exc}"]
    problems = []
    for name, text in zip(("catalog.json", "routes.md"), fresh):
        path = refs / name
        if not path.exists():
            problems.append(f"{path}: missing, run `python3 -m router build`")
        elif path.read_bytes() != text.encode("utf-8"):
            problems.append(f"{path}: differs from a fresh build, run `python3 -m router build`")
    return problems


def _load_yaml(path: Path) -> Any:
    try:
        import yaml
    except ImportError as exc:
        raise CatalogError("PyYAML is needed to compile the catalog, install it or use the committed catalog.json") from exc

    class UniqueKeyLoader(yaml.SafeLoader):
        pass

    def construct_mapping(loader: Any, node: Any, deep: bool = False) -> dict:
        seen: set[Any] = set()
        for key_node, _ in node.value:
            key = loader.construct_object(key_node, deep=True)
            if not isinstance(key, str):
                raise CatalogError(f"{path}: line {key_node.start_mark.line + 1}: key {key!r} must be a string")
            if key in seen:
                raise CatalogError(f"{path}: line {key_node.start_mark.line + 1}: duplicate key {key!r}")
            seen.add(key)
        return yaml.SafeLoader.construct_mapping(loader, node, deep)

    UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, construct_mapping)
    with open(path, encoding="utf-8") as f:
        try:
            return yaml.load(f, Loader=UniqueKeyLoader)
        except yaml.YAMLError as exc:
            raise CatalogError(f"{path}: {exc}") from exc
        except UnicodeDecodeError as exc:
            raise CatalogError(f"{path}: not valid UTF-8 ({exc})") from exc


def _parse_guards(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise CatalogError("guards.yaml must be a mapping at the top level")
    try:
        return json.loads(_canonical(raw))
    except (TypeError, ValueError) as exc:
        raise CatalogError(f"guards.yaml holds a value JSON cannot carry: {exc}") from exc


def _parse_catalog(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, dict) or set(raw) != {"routes"}:
        raise CatalogError("catalog.yaml must be a mapping with exactly one key, routes")
    if not isinstance(raw["routes"], list) or not raw["routes"]:
        raise CatalogError("catalog.yaml routes must be a non-empty list")
    routes = [_parse_route(entry, i) for i, entry in enumerate(raw["routes"], start=1)]
    _check_unique(routes)
    return sorted(routes, key=lambda r: r["id"])


def _parse_route(entry: Any, position: int) -> dict[str, Any]:
    if not isinstance(entry, dict):
        raise CatalogError(f"route #{position} must be a mapping")
    route_id = entry.get("id")
    where = f"route {route_id!r}" if isinstance(route_id, str) else f"route #{position}"
    if unknown := sorted(set(entry) - ROUTE_KEYS):
        raise CatalogError(f"{where}: unknown keys {unknown}")
    if missing := sorted(REQUIRED_KEYS - set(entry)):
        raise CatalogError(f"{where}: missing keys {missing}")

    if not isinstance(route_id, str) or not _TOKEN.fullmatch(route_id):
        raise CatalogError(f"{where}: id must be a lowercase kebab-case token")
    if route_id in SENTINELS:
        raise CatalogError(f"{where}: {route_id!r} is a built-in sentinel, not a catalog route")

    kind = _member(where, "kind", entry["kind"], KINDS)
    invocation = _member(where, "invocation", entry["invocation"], INVOCATIONS)
    realizations = _parse_realizations(where, entry["realizations"])
    playbooks = _token_list(where, "playbooks", entry["playbooks"])
    if playbooks and kind != "skill":
        raise CatalogError(f"{where}: only a skill can carry playbooks")
    aliases = _token_list(where, "aliases", entry["aliases"])
    if route_id in aliases:
        raise CatalogError(f"{where}: alias repeats the route id")

    command = entry.get("command")
    if invocation == "user-only":
        command = _parse_command(where, command, realizations)
    elif command is not None:
        raise CatalogError(f"{where}: only a user-only route takes a command")

    return {
        "id": route_id,
        "kind": kind,
        "invocation": invocation,
        "intent": _sentence(where, "intent", entry["intent"]),
        "not_for": _sentence(where, "not_for", entry["not_for"]),
        "aliases": aliases,
        "playbooks": playbooks,
        "command": command,
        "realizations": realizations,
    }


def _member(where: str, field: str, value: Any, allowed: tuple[str, ...]) -> str:
    if value not in allowed:
        raise CatalogError(f"{where}: {field} must be one of {allowed}, got {value!r}")
    return value


def _sentence(where: str, field: str, value: Any) -> str:
    text = " ".join(value.split()) if isinstance(value, str) else ""
    if not text or not text.isprintable():
        raise CatalogError(f"{where}: {field} must be non-empty printable text")
    return text


def _token_list(where: str, field: str, value: Any) -> list[str]:
    if not isinstance(value, list):
        raise CatalogError(f"{where}: {field} must be a list")
    for item in value:
        if not isinstance(item, str) or not _TOKEN.fullmatch(item):
            raise CatalogError(f"{where}: {field} entry {item!r} must be a lowercase kebab-case token")
    if len(set(value)) != len(value):
        raise CatalogError(f"{where}: {field} lists an entry twice")
    for item in value:
        _reject_sentinel(where, field, item)
    return sorted(value)


def _reject_sentinel(where: str, field: str, value: str) -> None:
    if value.casefold() in SENTINELS:
        raise CatalogError(f"{where}: {field} entry {value!r} is a built-in sentinel, not a catalog name")


def _parse_realizations(where: str, value: Any) -> dict[str, str | None]:
    if not isinstance(value, dict) or set(value) != set(HOSTS):
        raise CatalogError(f"{where}: realizations must name exactly {list(HOSTS)}")
    for host, ref in value.items():
        if ref is not None and (not isinstance(ref, str) or not _REF.fullmatch(ref)):
            raise CatalogError(f"{where}: {host} realization {ref!r} must be a single token or null")
        if ref is not None:
            _reject_sentinel(where, f"{host} realization", ref)
    if all(ref is None for ref in value.values()):
        raise CatalogError(f"{where}: realizations name no host")
    return {host: value[host] for host in HOSTS}


def _parse_command(where: str, command: Any, realizations: Mapping[str, str | None]) -> str:
    text = " ".join(command.split()) if isinstance(command, str) else ""
    if not text or not text.isprintable() or "{" in text or "}" in text:
        raise CatalogError(f"{where}: a user-only route needs a literal command such as '/name'")
    refs = {f"/{ref}" for ref in realizations.values() if ref is not None}
    if text.split(" ")[0] not in refs:
        raise CatalogError(f"{where}: command {text!r} must start with one of {sorted(refs)}")
    return text


def _names(route: Mapping[str, Any]) -> set[str]:
    refs = {ref for ref in route["realizations"].values() if ref is not None}
    return {route["id"], *route["aliases"], *refs}


def _check_unique(routes: list[dict[str, Any]]) -> None:
    ids = Counter(route["id"] for route in routes)
    if dupes := sorted(i for i, n in ids.items() if n > 1):
        raise CatalogError(f"duplicate route id {dupes[0]!r}")
    owners: dict[str, str] = {}
    for route in routes:
        for name in sorted(_names(route)):
            other = owners.setdefault(name.casefold(), route["id"])
            if other != route["id"]:
                raise CatalogError(f"{name!r} names both route {other!r} and route {route['id']!r}")
    for route in routes:
        for playbook in route["playbooks"]:
            other = owners.get(playbook.casefold())
            if other is not None:
                raise CatalogError(f"playbook {playbook!r} of route {route['id']!r} is also a name of route {other!r}")

def _observe(routes: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        route["id"]: {
            "aliases": sorted(_names(route)),
            "realizations": route["realizations"],
            "playbooks": route["playbooks"],
            "kind": route["kind"],
            "invocation": route["invocation"],
        }
        for route in routes
    }


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _catalog_sha(routes: list[dict[str, Any]], guards: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical({"guards": guards, "routes": routes}).encode("utf-8")).hexdigest()


def _render_routes(bundle: Mapping[str, Any]) -> str:
    lines = [
        "# Agent router routes",
        "",
        f"Catalog SHA-256: `{bundle['catalog_sha']}`",
        "",
        "Closed list of routes. Propose one route ID from this list, or `none` when no route fits.",
    ]
    for route in bundle["routes"]:
        realized = ", ".join(f"{host} `{ref}`" if ref else f"{host} none" for host, ref in route["realizations"].items())
        lines += ["", f"## {route['id']}", ""]
        lines += [
            f"- kind: {route['kind']}",
            f"- invocation: {route['invocation']}",
            f"- intent: {route['intent']}",
            f"- not for: {route['not_for']}",
        ]
        if route["aliases"]:
            lines.append("- aliases: " + ", ".join(f"`{a}`" for a in route["aliases"]))
        if route["playbooks"]:
            lines.append("- playbooks: " + ", ".join(f"`{p}`" for p in route["playbooks"]))
        if route["command"]:
            lines.append(f"- command: `{route['command']}`")
        lines.append(f"- realizations: {realized}")
    return "\n".join(lines) + "\n"

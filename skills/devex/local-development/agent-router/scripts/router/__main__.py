from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping, get_args

from . import build, check, route, score
from ._catalog import load_compiled_catalog
from ._route import append_unless_replayed, layer_log_entry
from .decision import Mode, Proposal, RunMeta, Tool, Turn

SKILL_ROOT = Path(__file__).resolve().parents[2]
COMPILED_CATALOG = SKILL_ROOT / "references" / "catalog.json"


def _load_catalog(path: Path) -> Mapping[str, Any]:
    try:
        return load_compiled_catalog(path)
    except NotImplementedError:
        return json.loads(path.read_text(encoding="utf-8"))


def _route(args: argparse.Namespace) -> int:
    turn = Turn(args.turn if args.turn is not None else sys.stdin.read().removesuffix("\n"))
    proposal = Proposal(
        route_id=args.proposal, reason=args.reason, playbook=args.playbook, mode_suggestion=args.mode_suggestion
    )
    catalog = _load_catalog(args.catalog)
    start = time.perf_counter()
    dispatch = route(turn, proposal, catalog, args.tool)
    latency_ms = (time.perf_counter() - start) * 1000
    if args.log is not None:
        append_unless_replayed(args.log, layer_log_entry(turn, proposal, args.tool, catalog, dispatch, latency_ms))
    print(json.dumps({**asdict(dispatch.decision), "realization": dispatch.realization, "say": dispatch.say}, sort_keys=True))
    return 0


def _build(args: argparse.Namespace) -> int:
    refs = args.root / "references"
    guards = refs / "guards.yaml"
    catalog_json, routes_md = build(refs / "catalog.yaml", guards if guards.exists() else None)
    (refs / "catalog.json").write_text(catalog_json, encoding="utf-8")
    (refs / "routes.md").write_text(routes_md, encoding="utf-8")
    return 0


def _check(args: argparse.Namespace) -> int:
    problems = check(args.root)
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


def _score(args: argparse.Namespace) -> int:
    with args.stream.open(encoding="utf-8") as stream:
        events = [json.loads(line) for line in stream if line.strip()]
    meta = RunMeta(run_id=args.run_id, tool=args.tool, model_id=args.model_id)
    row = score(events, load_compiled_catalog(args.catalog), meta)
    print("\t".join(row.values()))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python3 -m router")
    commands = parser.add_subparsers(dest="command", required=True, metavar="{route,build,check,score}")
    tools = get_args(Tool)

    p = commands.add_parser("route", help="route one user turn given the classifier's proposal")
    p.add_argument("--tool", required=True, choices=tools)
    p.add_argument("--proposal", required=True, help='catalog route ID, or "none"')
    p.add_argument("--reason", required=True)
    p.add_argument("--playbook")
    p.add_argument("--mode-suggestion", choices=get_args(Mode), default="off")
    p.add_argument("--turn", help="the user's turn, verbatim; read from stdin when absent")
    p.add_argument("--catalog", type=Path, default=COMPILED_CATALOG)
    p.add_argument("--log", type=Path, help="per-run JSONL layer log; an identical replay adds no line")
    p.set_defaults(run=_route)

    p = commands.add_parser("build", help="compile catalog.yaml and guards.yaml into catalog.json and routes.md")
    p.add_argument("--root", type=Path, default=SKILL_ROOT)
    p.set_defaults(run=_build)

    p = commands.add_parser("check", help="fail when the committed bundle drifts from a fresh build")
    p.add_argument("--root", type=Path, default=SKILL_ROOT)
    p.set_defaults(run=_check)

    p = commands.add_parser("score", help="score one eval run's JSONL stream into a results row")
    p.add_argument("--stream", required=True, type=Path)
    p.add_argument("--run-id", required=True)
    p.add_argument("--tool", required=True, choices=tools)
    p.add_argument("--model-id")
    p.add_argument("--catalog", type=Path, default=COMPILED_CATALOG)
    p.set_defaults(run=_score)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.run(args)
    except NotImplementedError as exc:
        print(f"router {args.command}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

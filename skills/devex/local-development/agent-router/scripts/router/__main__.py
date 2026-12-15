from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import check, load_table, route, score
from ._table import TableError, _CLASS_ID
from ._score import to_tsv
from .decision import Dispatch, Proposal, RunMeta, Turn

SKILL_ROOT = Path(__file__).resolve().parents[2]
TABLE = SKILL_ROOT / "references" / "model-table.json"


def _dispatch_line(dispatch: Dispatch) -> str:
    choice = asdict(dispatch.choice)
    payload = {
        "work_class": choice["work_class"],
        "model": choice["model"],
        "effort": choice["effort"],
        "fallback": choice["fallback"],
        "reason": dispatch.reason,
        "prompt": dispatch.prompt,
    }
    return json.dumps(payload, sort_keys=True)


def _read_utf8_file(path: Path, label: str) -> str:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ValueError(f"cannot read {label} {path}: {exc.strerror}") from exc
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label} {path} is not UTF-8: {exc.reason}") from exc


def _route(args: argparse.Namespace) -> int:
    if not _CLASS_ID.fullmatch(args.work_class):
        print(
            f"router route: --class {args.work_class!r} must be lowercase words joined by hyphens",
            file=sys.stderr,
        )
        return 1
    try:
        if args.turn_file is not None:
            text = _read_utf8_file(args.turn_file, "--turn-file")
        else:
            try:
                text = sys.stdin.buffer.read().decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError(f"the turn on stdin is not UTF-8: {exc.reason}") from exc
        if args.reason_file is not None:
            reason = _read_utf8_file(args.reason_file, "--reason-file").rstrip("\r\n")
        else:
            reason = args.reason
        dispatch = route(Turn(text), Proposal(args.work_class, reason), load_table(args.table))
    except (TableError, ValueError) as exc:
        print(f"router route: {exc}", file=sys.stderr)
        return 1
    print(_dispatch_line(dispatch))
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
    print(to_tsv(score(events, meta)))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python3 -m router", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True, metavar="{route,check,score}")

    p = commands.add_parser("route", help="pick the model for one first prompt and forward the prompt unchanged", allow_abbrev=False)
    p.add_argument("--class", dest="work_class", required=True, help="a class ID from the model table, or unclassified")
    reason_group = p.add_mutually_exclusive_group(required=True)
    reason_group.add_argument("--reason", help="one sentence on why the class fits")
    reason_group.add_argument("--reason-file", type=Path, help="file holding one sentence on why the class fits")
    p.add_argument("--turn-file", type=Path, help="file holding the user's turn verbatim (defaults to stdin)")
    p.add_argument("--table", type=Path, default=TABLE, help="model table to read")
    p.set_defaults(run=_route)

    p = commands.add_parser("check", help="fail when the committed model table breaks its schema or clearance rules")
    p.add_argument("--root", type=Path, default=SKILL_ROOT)
    p.set_defaults(run=_check)

    p = commands.add_parser("score", help="score one eval run's JSONL stream into a TSV row")
    p.add_argument("--stream", required=True, type=Path)
    p.add_argument("--run-id", required=True)
    p.add_argument("--tool", default="cursor", choices=("cursor",))
    p.add_argument("--model-id")
    p.set_defaults(run=_score)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())

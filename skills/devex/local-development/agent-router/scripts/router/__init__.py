"""Agent router public surface. Domain types live in router.decision."""

from pathlib import Path

from ._score import score_stream as score
from ._table import FALLBACK_MODEL, ModelTable, check_table, load_table
from .decision import Dispatch, ModelChoice, Proposal, RunMeta, Turn

__all__ = ["check", "load_table", "route", "score"]


def route(turn: Turn, proposal: Proposal, table: ModelTable) -> Dispatch:
    candidate = table.first_candidate(proposal.work_class)
    if candidate is not None:
        choice = ModelChoice(proposal.work_class, candidate.model, candidate.effort)
    elif proposal.work_class == table.fallback_class:
        choice = ModelChoice(table.fallback_class, FALLBACK_MODEL, "")
    else:
        choice = ModelChoice(table.fallback_class, FALLBACK_MODEL, "", fallback="unknown_class")
    return Dispatch(choice=choice, prompt=turn.text, reason=proposal.reason)


def check(root: Path) -> list[str]:
    """Return one problem per way the committed model table fails its schema and clearance rules."""
    return check_table(Path(root) / "references" / "model-table.json")

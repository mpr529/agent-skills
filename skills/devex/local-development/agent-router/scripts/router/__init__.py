"""Agent router public surface. Domain types live in router.decision."""

from pathlib import Path

from ._catalog import check_bundle_drift, load_compiled_catalog
from ._catalog import compile_bundle as build
from ._lint import check_collisions
from ._route import decide as route
from ._score import score_stream as score

__all__ = ["build", "check", "route", "score"]


def check(root: Path) -> list[str]:
    """Return one problem per committed file that drifts from a fresh build, then one per route pair in the collision fail band."""
    problems = check_bundle_drift(root)
    if problems:
        return problems
    catalog = Path(root) / "references" / "catalog.json"
    routes = load_compiled_catalog(catalog)["routes"]
    return [
        f"{catalog}: routes {f.route_a} and {f.route_b} share {f.score:.2f} of their intent and not_for words, at or over the fail band"
        for f in check_collisions(routes)
        if f.severity == "fail"
    ]

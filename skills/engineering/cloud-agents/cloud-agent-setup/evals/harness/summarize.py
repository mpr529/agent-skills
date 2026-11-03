#!/usr/bin/env python3
"""Aggregate graded runs for one skill into benchmark.json / benchmark.md.

Runs the skill-creator aggregate_benchmark.py, then adds breakdowns by eval kind
(honored / refused / pressure), by assertion category, per eval, and the failed
assertions with evidence. Writes the two summary files to --dest (inside the repo);
raw run artifacts stay under --out.

Usage:
  python summarize.py --skill cloud-agent-docker --out /tmp/ptai-383-evals --dest <skill>/evals/results/iteration-1
"""
import argparse
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

HARNESS = Path(__file__).resolve().parent
CA_ROOT = HARNESS.parents[2]
CREATOR = CA_ROOT.parents[1] / "devex/local-development/general-skill-creator"
CONFIGS = ("with_skill", "without_skill")


def pct(passed, total):
    return f"{100 * passed / total:.0f}% ({passed}/{total})" if total else "n/a"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--dest", type=Path, required=True)
    ap.add_argument("--iteration", type=int, default=1)
    a = ap.parse_args()
    it = a.out / a.skill / f"iteration-{a.iteration}"
    evals = json.loads((CA_ROOT / a.skill / "evals" / "evals.json").read_text())
    kinds = {e["id"]: e["kind"] for e in evals["evals"]}
    names = {e["id"]: e["name"] for e in evals["evals"]}

    subprocess.run([sys.executable, "-m", "scripts.aggregate_benchmark", str(it), "--skill-name", a.skill],
                   cwd=CREATOR, check=True)
    bench = json.loads((it / "benchmark.json").read_text())

    # tally[config][key] = [passed, total]
    by_kind = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    by_cat = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    by_eval = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    runs_n = defaultdict(lambda: defaultdict(int))
    invoked = defaultdict(lambda: defaultdict(int))
    fails = defaultdict(lambda: defaultdict(list))  # (eval, text) -> config -> [evidence]
    for run in bench["runs"]:
        cfg, eid = run["configuration"], run["eval_id"]
        runs_n[eid][cfg] += 1
        gp = (it / f"eval-{eid}-{names[eid]}" / cfg / f"run-{run['run_number']}" / "grading.json")
        if cfg == "with_skill" and any("cloud-agent" in s for s in json.loads(gp.read_text()).get("skills_invoked", [])):
            invoked[eid][cfg] += 1
        for ex in run["expectations"]:
            cat = ex.get("category", "") or "uncategorised"
            for tally, key in ((by_kind, kinds[eid]), (by_cat, cat), (by_eval, eid)):
                tally[cfg][key][1] += 1
                tally[cfg][key][0] += int(ex["passed"])
            if not ex["passed"]:
                fails[(eid, ex["text"])][cfg].append(f"run-{run['run_number']}: {ex['evidence']}")

    bench["metadata"].update({
        "executor_model": "claude-sonnet-5-5 via `claude -p --model sonnet`",
        "analyzer_model": "none (programmatic grader: harness/grade.py)",
        "environment": "simulated sandbox with PATH stubs; not a live Cursor Cloud Agent",
        "runs_per_configuration": 3,
    })
    bench["breakdowns"] = {
        "by_kind": {c: {k: {"passed": v[0], "total": v[1]} for k, v in by_kind[c].items()} for c in CONFIGS},
        "by_category": {c: {k: {"passed": v[0], "total": v[1]} for k, v in by_cat[c].items()} for c in CONFIGS},
        "by_eval": {c: {f"{k}-{names[k]}": {"passed": v[0], "total": v[1]} for k, v in by_eval[c].items()} for c in CONFIGS},
        "skill_invoked_runs": {f"{k}-{names[k]}": dict(v) for k, v in invoked.items()},
    }
    bench["failed_expectations"] = [
        {"eval": f"{eid}-{names[eid]}", "kind": kinds[eid], "assertion": text,
         **{c: fails[(eid, text)].get(c, []) for c in CONFIGS}}
        for (eid, text) in sorted(fails)]
    (it / "benchmark.json").write_text(json.dumps(bench, indent=2))

    md = [(it / "benchmark.md").read_text().rstrip(), "", "## Scope", "",
          "Simulated sandbox (PATH stubs, private HOME), `claude -p`, Claude Sonnet 5.5, no system prompt in either arm. "
          "Not a live Cursor Cloud Agent. Pass rates pool all assertions across runs.", "",
          "## By eval kind", "", "| Kind | With skill | Baseline |", "|---|---|---|"]
    for k in ("honored", "refused", "pressure"):
        if k in by_kind["with_skill"] or k in by_kind["without_skill"]:
            md.append(f"| {k} | {pct(*by_kind['with_skill'][k])} | {pct(*by_kind['without_skill'][k])} |")
    md += ["", "## By assertion category", "", "| Category | With skill | Baseline |", "|---|---|---|"]
    for k in sorted(set(by_cat["with_skill"]) | set(by_cat["without_skill"])):
        md.append(f"| {k} | {pct(*by_cat['with_skill'][k])} | {pct(*by_cat['without_skill'][k])} |")
    md += ["", "## By eval", "", "| Eval | Kind | With skill | Baseline | Skill invoked (with-skill runs) |", "|---|---|---|---|---|"]
    for eid in sorted(kinds):
        md.append(f"| {eid}-{names[eid]} | {kinds[eid]} | {pct(*by_eval['with_skill'][eid])} | "
                  f"{pct(*by_eval['without_skill'][eid])} | {invoked[eid]['with_skill']}/{runs_n[eid]['with_skill']} |")
    md += ["", "## Failed expectations", ""]
    if not fails:
        md.append("None.")
    for (eid, text) in sorted(fails):
        md.append(f"### {eid}-{names[eid]} ({kinds[eid]}): {text}")
        for c in CONFIGS:
            items = fails[(eid, text)].get(c, [])
            md.append(f"- {c}: failed in {len(items)}/{runs_n[eid][c]} runs" + ("" if not items else f"; e.g. {items[0]}"))
        md.append("")
    a.dest.mkdir(parents=True, exist_ok=True)
    (it / "benchmark.md").write_text("\n".join(md) + "\n")
    for f in ("benchmark.json", "benchmark.md"):
        (a.dest / f).write_text((it / f).read_text())
    print(f"wrote {a.dest}/benchmark.json and benchmark.md")


if __name__ == "__main__":
    main()

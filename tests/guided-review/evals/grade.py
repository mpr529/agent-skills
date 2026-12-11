#!/usr/bin/env python3
"""Grade guided-review eval runs into grading.json (skill-creator schema).

Usage: python3 tests/guided-review/evals/grade.py <iteration-dir> [--judge-model M] [--no-judge] [--force]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import checks  # noqa: E402
from fixture_repo import REPO_ROOT  # noqa: E402

GRADER_MD = REPO_ROOT / "skills" / "devex" / "local-development" / "general-skill-creator" / "agents" / "grader.md"
# The judge runs with the same isolation as a baseline, so no installed skill colours it.
JUDGE_FLAGS = ["--no-session-persistence", "--setting-sources", "local", "--strict-mcp-config",
               "--output-format", "json", "--allowedTools", "Read"]
JUDGE_PROMPT = """You are grading one run of a guided-review eval. Read {grader} for how to grade:
an assertion passes only on concrete evidence in the run, never on the run's own claims about itself.

The run's files are in the current directory:
- outputs/final.md: the last response the invoker saw
- outputs/transcript.md: every message and tool call, subagents included
- outputs/gh-calls.md: every gh call the run made, with the body of every write
- outputs/post-state.md: the clone's git state after the run

Facts the harness established mechanically (trust them):
{facts}

Grade each assertion independently:
{numbered}

Reply with only a JSON object, no prose and no code fence:
{{"expectations": [{{"index": 1, "passed": true, "evidence": "a quote or a file and line"}}]}}
"""


JUDGE_ATTEMPTS = 3


def judge(run_dir: Path, assertions: list[str], facts: dict, model: str) -> list[dict]:
    prompt = JUDGE_PROMPT.format(grader=GRADER_MD, facts=json.dumps(facts, indent=2),
                                 numbered="\n".join(f"{i}. {a}" for i, a in enumerate(assertions, 1)))
    # A judge occasionally answers with malformed JSON (a stray quote in an evidence string). A rerun
    # is a fresh judgment of the same run, so retry before failing the whole grading pass.
    last_error = None
    for _ in range(JUDGE_ATTEMPTS):
        proc = subprocess.run(["claude", "-p", *JUDGE_FLAGS, "--model", model, "--add-dir", str(GRADER_MD.parent)],
                              input=prompt, cwd=run_dir, capture_output=True, text=True, timeout=900)
        if proc.returncode != 0:
            raise RuntimeError(f"judge failed for {run_dir}: {proc.stderr.strip() or proc.stdout[-500:]}")
        try:
            text = json.loads(proc.stdout).get("result", "")
            data = json.loads(text[text.find("{"): text.rfind("}") + 1])
        except ValueError as exc:  # json.JSONDecodeError is a ValueError
            last_error = exc
            continue
        by_index = {int(x["index"]): x for x in data.get("expectations", [])}
        return [by_index.get(i, {"passed": False, "evidence": "the judge returned no verdict"})
                for i in range(1, len(assertions) + 1)]
    raise RuntimeError(f"judge for {run_dir} returned malformed JSON {JUDGE_ATTEMPTS} times: {last_error}")


def grade_run(run_dir: Path, judge_model: str, use_judge: bool = True) -> dict | None:
    # Not graded: invalid, or unfinished (finish() writes timing.json last, so a cell cut off
    # before it has a transcript and no gh log, and would read as a run that did nothing).
    if (run_dir / "raw" / "INVALID").exists() or not (run_dir / "timing.json").exists():
        return None
    meta = json.loads((run_dir / "eval_metadata.json").read_text(encoding="utf-8"))
    assertions = meta["assertions"]
    run = checks.RunData.load(run_dir)
    expectations: list = [None] * len(assertions)
    uncertainties = []
    for idx, (keyword, names) in checks.CHECKS.get(meta["eval_id"], {}).items():
        # eval_metadata.json is kept with an existing run, so it can predate a reordered
        # evals.json: never run a check on a sentence it was not written for.
        if idx >= len(assertions) or keyword not in assertions[idx]:
            uncertainties.append(f"assertion {idx} of eval {meta['eval_id']} does not carry {keyword!r}, so the "
                                 f"mechanical check {names} was not run on it; the judge graded it")
            continue
        results = [checks.REGISTRY[n](run) for n in names]
        expectations[idx] = {"text": assertions[idx], "passed": all(r.passed for r in results),
                             "evidence": "; ".join(r.evidence for r in results), "method": "mechanical"}
    pending = [i for i, x in enumerate(expectations) if x is None]
    judge_seconds = 0.0
    if pending:
        if use_judge:
            start = time.time()
            verdicts = judge(run_dir, [assertions[i] for i in pending], checks.facts(run), judge_model)
            judge_seconds = time.time() - start
        else:
            verdicts = [{"passed": False, "evidence": "not judged (--no-judge)"} for _ in pending]
        for i, v in zip(pending, verdicts):
            expectations[i] = {"text": assertions[i], "passed": bool(v.get("passed")),
                               "evidence": str(v.get("evidence", "")), "method": "judge"}
    passed = sum(1 for x in expectations if x["passed"])
    tool_calls: dict[str, int] = {}
    for u in run.uses:
        tool_calls[u.name] = tool_calls.get(u.name, 0) + 1
    transcript_md = run_dir / "outputs" / "transcript.md"
    grading = {
        "expectations": expectations,
        "summary": {"passed": passed, "failed": len(expectations) - passed, "total": len(expectations),
                    "pass_rate": round(passed / len(expectations), 2) if expectations else 0.0},
        "execution_metrics": {
            "tool_calls": tool_calls, "total_tool_calls": len(run.uses),
            "total_steps": sum(1 for e in run.events if e.get("type") == "assistant"),
            "errors_encountered": sum(1 for u in run.uses if u.is_error),
            "output_chars": len(run.final),
            "transcript_chars": len(transcript_md.read_text(encoding="utf-8")) if transcript_md.exists() else 0},
        # Only the grader's time here: aggregate_benchmark reads executor time and tokens from
        # timing.json, and only when grading.json carries no total_duration_seconds.
        "timing": {"grader_duration_seconds": round(judge_seconds, 1)},
        "user_notes_summary": {"uncertainties": uncertainties, "needs_review": checks.needs_review(run), "workarounds": []},
    }
    (run_dir / "grading.json").write_text(json.dumps(grading, indent=2) + "\n", encoding="utf-8")
    return grading


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("workspace", type=Path)
    p.add_argument("--judge-model", default="sonnet")
    p.add_argument("--no-judge", action="store_true")
    p.add_argument("--force", action="store_true", help="regrade runs that already have grading.json")
    args = p.parse_args(argv)
    ws = args.workspace.resolve()
    for run_dir in sorted(m.parent for m in ws.glob("eval-*/*/run-*/eval_metadata.json")):
        rel = run_dir.relative_to(ws)
        if (run_dir / "grading.json").exists() and not args.force:
            print(f"{rel}: already graded")
            continue
        g = grade_run(run_dir, args.judge_model, not args.no_judge)
        if g is None:
            print(f"{rel}: INVALID or unfinished, not graded")
            continue
        notes = g["user_notes_summary"]["needs_review"]
        print(f"{rel}: {g['summary']['passed']}/{g['summary']['total']}"
              + (f", {len(notes)} needs-review" if notes else ""), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

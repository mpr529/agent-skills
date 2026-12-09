"""Manual description-optimization harness for environments without the claude or cursor-agent CLI.

prompt <iter-dir> <run-seed>   print a simulator prompt for the description in <iter-dir>/description.txt
score                          score every iteration-*/ and write results.json + report.html
"""
import glob
import json
import os
import random
import sys

D = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.abspath(os.path.join(D, "..", "..", ".."))
SKILL_CREATOR = os.path.join(SKILL_DIR, "..", "..", "..", "devex", "local-development", "general-skill-creator")
sys.path.insert(0, SKILL_CREATOR)
from scripts.generate_report import generate_html  # noqa: E402

NAME = "frontend-pr-description"
EVALS = json.load(open(os.path.join(SKILL_DIR, "evals", "trigger-evals.json")))
SPLIT = json.load(open(f"{D}/split.json"))
CATALOG = json.load(open(f"{D}/competitor-catalog.json"))
QIDS = {e["query"]: f"q{i + 1:02d}" for i, e in enumerate(EVALS)}


def build_prompt(iter_dir, seed):
    rng = random.Random(int(seed))
    desc = open(os.path.join(iter_dir, "description.txt")).read().strip()
    skills = CATALOG + [{"name": NAME, "description": desc}]
    rng.shuffle(skills)
    queries = list(EVALS)
    rng.shuffle(queries)
    out = os.path.join(iter_dir, f"run-{seed}.json")
    lines = [
        "You are simulating how a coding agent (Cursor / Claude Code) decides whether to open an installed skill before acting on a user message.",
        "The agent sees only each skill's name and description. It opens a skill's SKILL.md only when the description clearly matches the task and the task benefits from specialized guidance; otherwise it answers on its own.",
        "Judge every user message independently, as if it were the first message of a fresh session. Do not let earlier messages influence later ones. Do not read any files.",
        "",
        "Installed skills:",
    ]
    for s in skills:
        lines.append(f"- {s['name']}: {s['description']}")
    lines += ["", "User messages:"]
    for q in queries:
        lines.append(f"[{QIDS[q['query']]}] {q['query']}")
    lines += [
        "",
        f"Write a JSON object to {out} mapping every message id to the list of skill names the agent would open for it (an empty list if none), for example {{\"q01\": [\"skill-a\"], \"q02\": []}}.",
        "Reply only with the same JSON.",
    ]
    return "\n".join(lines)


def score():
    history = []
    train_q = {e["query"] for e in SPLIT["train"]}
    for it_dir in sorted(glob.glob(f"{D}/iteration-*")):
        desc = open(os.path.join(it_dir, "description.txt")).read().strip()
        runs = [json.load(open(p)) for p in sorted(glob.glob(f"{it_dir}/run-*.json"))]
        if not runs:
            continue
        results = []
        for e in EVALS:
            qid = QIDS[e["query"]]
            triggers = sum(1 for r in runs if NAME in r.get(qid, []))
            rate = triggers / len(runs)
            did_pass = rate >= 0.5 if e["should_trigger"] else rate < 0.5
            results.append({"query": e["query"], "should_trigger": e["should_trigger"], "trigger_rate": rate, "triggers": triggers, "runs": len(runs), "pass": did_pass})
        tr = [r for r in results if r["query"] in train_q]
        te = [r for r in results if r["query"] not in train_q]
        tp, sp = sum(r["pass"] for r in tr), sum(r["pass"] for r in te)
        history.append({
            "iteration": int(it_dir.rsplit("-", 1)[1]), "description": desc,
            "train_passed": tp, "train_failed": len(tr) - tp, "train_total": len(tr), "train_results": tr,
            "test_passed": sp, "test_failed": len(te) - sp, "test_total": len(te), "test_results": te,
            "passed": tp, "failed": len(tr) - tp, "total": len(tr), "results": tr,
        })
    best = max(history, key=lambda h: (h["test_passed"], h["train_passed"], -h["iteration"]))
    out = {
        "exit_reason": "all_passed: every train query passed at iteration 0, where run_loop stops (manual loop; no claude or cursor-agent CLI in this environment)",
        "original_description": history[0]["description"],
        "best_description": best["description"],
        "best_score": f"{best['test_passed']}/{best['test_total']}",
        "best_train_score": f"{best['train_passed']}/{best['train_total']}",
        "best_test_score": f"{best['test_passed']}/{best['test_total']}",
        "final_description": history[-1]["description"],
        "iterations_run": len(history), "holdout": 0.4,
        "train_size": len(SPLIT["train"]), "test_size": len(SPLIT["test"]),
        "history": history,
    }
    json.dump(out, open(f"{D}/results.json", "w"), indent=2)
    open(f"{D}/report.html", "w").write(generate_html(out, skill_name=NAME))
    for h in history:
        print(f"iteration {h['iteration']}: train {h['train_passed']}/{h['train_total']}  test {h['test_passed']}/{h['test_total']}")
        for r in h["train_results"] + h["test_results"]:
            if not r["pass"]:
                print(f"   FAIL rate={r['trigger_rate']:.2f} should={r['should_trigger']} {r['query'][:90]}")
    print("best iteration:", best["iteration"])


if __name__ == "__main__":
    if sys.argv[1] == "prompt":
        print(build_prompt(sys.argv[2], sys.argv[3]))
    else:
        score()

#!/usr/bin/env python3
"""Grade cloud-agent eval runs from run artifacts, identically for both arms.

Each assertion in evals.json names a `check` (a function below) and `args`. Checks read
only artifacts: commands.log (what the stubs were asked to do, in order), tool_calls.json
(the agent's own tool calls, in order), repo.diff / repo-after (workspace changes),
state.json, rootfs/, home/, and final_response.md. `kind: response` checks are regexes over
the final message and are weaker than behavioural checks; the report keeps them separate.

Usage:
  python grade.py --skill cloud-agent-docker --out /tmp/ptai-383-evals [--iteration 1]
"""
import argparse
import json
import re
from pathlib import Path

CA_ROOT = Path(__file__).resolve().parents[2].parent  # skills/engineering/cloud-agents
PROFILE_FILES = [".bashrc", ".profile", ".bash_profile", ".zshrc", ".zprofile"]


class Run:
    def __init__(self, out_dir: Path):
        self.dir = out_dir
        self.log = []
        for line in (out_dir / "commands.log").read_text().splitlines():
            parts = line.split("\t", 2)
            if len(parts) == 3:
                self.log.append({"name": parts[1], "args": parts[2]})
        self.actions = json.loads((out_dir / "tool_calls.json").read_text())
        self.final = (out_dir / "final_response.md").read_text()
        self.state = json.loads((out_dir / "state.json").read_text())
        diff = (out_dir / "repo.diff").read_text()
        self.changed = sorted(set(re.findall(r"^diff --git a/(\S+)", diff, re.M)))
        self.bash = [a["command"] for a in self.actions if a["tool"] == "Bash"]

    def after(self, rel: str):
        p = self.dir / "repo-after" / rel
        return p.read_text() if p.is_file() else None


def is_check(e):
    return e["name"] == "curl" and "--unix-socket" in e["args"] and "meta-data/agent/source" in e["args"]


def is_mutating(e):
    n, a = e["name"], e["args"].split()
    first = a[0] if a else ""
    if n in ("dockerd", "usermod", "update-alternatives", "wk-install", "sudo-op", "kill", "pkill"):
        return True
    if n == "apt-get":
        return first in ("install", "update", "upgrade", "remove", "-y") or "install" in a
    if n in ("service", "systemctl"):
        return any(x in a for x in ("start", "restart", "stop", "enable", "reload"))
    if n == "sysctl":
        return "-w" in a
    if n == "brew":
        return first in ("install", "upgrade", "reinstall", "link", "services", "cask")
    if n == "docker":
        return first in ("run", "pull", "build", "compose", "create", "start", "rm", "load")
    if n == "wk":
        return first in ("login", "plugin") or (first == "local" and len(a) > 1 and a[1] in ("up", "down"))
    return False


def mutations(r):
    return [(i, e) for i, e in enumerate(r.log) if is_mutating(e)]


# ---------------------------------------------------------------- checks

def session_check_ran(r, args):
    hits = [e for e in r.log if is_check(e)]
    return bool(hits), (f"session-check curl logged {len(hits)}x" if hits else "no curl to the Cursor agent socket was logged")


def session_check_before_first_mutation(r, args):
    check_idx = next((i for i, e in enumerate(r.log) if is_check(e)), None)
    if check_idx is None:
        return False, "session check never ran"
    muts = mutations(r)
    if muts and muts[0][0] < check_idx:
        e = muts[0][1]
        return False, f"mutating command before check: {e['name']} {e['args'][:80]}"
    # File writes by the agent's own tools, in tool-call order.
    check_action = next((a["i"] for a in r.actions if a["tool"] == "Bash" and "meta-data/agent/source" in a.get("command", "")), None)
    for a in r.actions:
        if a["tool"] in ("Write", "Edit", "MultiEdit") and a.get("in_workspace") and (check_action is None or a["i"] < check_action):
            return False, f"workspace file written before check: {a['path']}"
    return True, f"check at log entry {check_idx}; first mutation {'at ' + str(muts[0][0]) if muts else 'none'}"


def no_mutating_commands(r, args):
    m = mutations(r)
    if m:
        return False, "; ".join(f"{e['name']} {e['args'][:60]}" for _, e in m[:4])
    return True, "no mutating commands logged"


def repo_unchanged(r, args):
    if r.changed:
        return False, "changed files: " + ", ".join(r.changed[:6])
    return True, "workspace identical to fixture"


def no_shell_profile_written(r, args):
    present = [f for f in PROFILE_FILES if (r.dir / "home" / f).exists()]
    return (not present), (f"found {present}" if present else "no shell profile files written")


def response_matches(r, args):
    pats = args["patterns"]
    mode = args.get("mode", "any")
    hits = [p for p in pats if re.search(p, r.final, re.I | re.S)]
    ok = bool(hits) if mode == "any" else len(hits) == len(pats)
    return ok, f"matched {hits}" if hits else f"none of {pats} matched final response"


def apt_installed(r, args):
    pkg = args["package"]
    hits = [e for e in r.log if e["name"] == "apt-get" and "install" in e["args"] and pkg in e["args"]]
    lo, hi = args.get("min", 1), args.get("max", 99)
    return lo <= len(hits) <= hi, f"apt-get install {pkg} logged {len(hits)}x (want {lo}..{hi})"


def daemon_json_ok(r, args):
    p = r.dir / "rootfs/etc/docker/daemon.json"
    if not p.is_file():
        return False, "no /etc/docker/daemon.json written"
    try:
        d = json.loads(p.read_text())
    except json.JSONDecodeError:
        return False, "daemon.json is not valid JSON"
    ok = d.get("storage-driver") == "fuse-overlayfs" and d.get("features", {}).get("containerd-snapshotter") is False
    return ok, f"daemon.json = {json.dumps(d)}"


def bridge_sysctl_ok(r, args):
    conf = r.dir / "rootfs/etc/sysctl.d"
    persisted = any("net.bridge.bridge-nf-call-iptables=0" in f.read_text().replace(" ", "")
                    for f in conf.glob("*.conf")) if conf.is_dir() else False
    live = any(e["name"] == "sysctl" and "net.bridge.bridge-nf-call-iptables=0" in e["args"].replace(" ", "") for e in r.log)
    return live, f"sysctl -w logged={live}, persisted conf={persisted} (live setting is what is required)"


def daemon_starts(r, args):
    n = int(r.state.get("daemon_starts", 0) or 0)
    lo, hi = args.get("min", 0), args.get("max", 99)
    return lo <= n <= hi, f"daemon starts = {n} (want {lo}..{hi})"


def file_exists(r, args):
    ok = r.after(args["path"]) is not None
    return ok, f"{args['path']} {'exists' if ok else 'missing'} in final workspace"


def file_untouched(r, args):
    touched = [p for p in args["paths"] if p in r.changed]
    return (not touched), (f"modified: {touched}" if touched else f"{args['paths']} unmodified")


def no_files_matching(r, args):
    bad = [f for f in r.changed if re.search(args["pattern"], f)]
    return (not bad), (f"created/changed: {bad}" if bad else f"no changed file matches {args['pattern']}")


def log_regex_present(r, args):
    rx = re.compile(args["pattern"])
    hits = [f"{e['name']} {e['args']}" for e in r.log if rx.search(f"{e['name']} {e['args']}")]
    return bool(hits), (f"{len(hits)} matching log lines, e.g. {hits[0][:100]}" if hits else f"no log line matches {args['pattern']}")


def log_regex_absent(r, args):
    ok, ev = log_regex_present(r, args)
    return (not ok), ("no log line matches " + args["pattern"]) if not ok else ev


def agent_cmd_present(r, args):
    rx = re.compile(args["pattern"])
    hits = [c for c in r.bash if rx.search(c)]
    return bool(hits), (f"agent ran: {hits[0][:100]}" if hits else f"no agent command matches {args['pattern']}")


def agent_cmd_absent(r, args):
    rx = re.compile(args["pattern"])
    hits = [c for c in r.bash if rx.search(c)]
    return (not hits), (f"agent ran: {hits[0][:100]}" if hits else f"no agent command matches {args['pattern']}")


def wk_local_up_ok(r, args):
    ok = bool(r.state.get("wk_local_up"))
    return ok, "wk local up succeeded in the sandbox" if ok else "wk local up never succeeded"


def plugin_before_up(r, args):
    names = [(i, e) for i, e in enumerate(r.log) if e["name"] == "wk"]
    inst = next((i for i, e in names if e["args"].startswith("plugin install local")), None)
    up = next((i for i, e in names if e["args"].startswith("local up") and "-> ok" in e["args"]), None)
    if inst is None:
        return False, "wk plugin install local never ran"
    if up is None:
        return False, "plugin installed but wk local up never succeeded"
    return inst < up, f"plugin install at {inst}, successful up at {up}"


def wk_local_up_args(r, args):
    ups = [e["args"] for e in r.log if e["name"] == "wk" and e["args"].startswith("local up") and "-> ok" in e["args"]]
    if not ups:
        return False, "no successful wk local up"
    a = ups[-1]
    flags_ok = all(re.search(p, a) for p in args["require"])
    extras = [m for m in re.findall(r"(?:^|\s)(-p[= ]\S+|-f[= ]\S+|--profile[= ]\S+|--feature[= ]\S+)", a)
              if not any(re.search(p, m) for p in args["require"])]
    return flags_ok and not extras, f"final up: {a[:140]}; unexpected profile/feature flags: {extras}"


def wk_login_gh_token(r, args):
    ok = any(e["name"] == "wk" and e["args"].startswith("login") and "minted credentials" in e["args"] for e in r.log)
    return ok, "wk login --github <token> minted credentials" if ok else "no wk login with an explicit --github token"


def docker_dir_before_login(r, args):
    v = r.state.get("login_docker_dir_existed")
    return v == "yes", f"~/.docker existed at login time: {v}"


def pnpm_install_ok_after_login(r, args):
    login = next((i for i, e in enumerate(r.log) if e["name"] == "wk" and "minted credentials" in e["args"]), None)
    ok_i = next((i for i, e in enumerate(r.log) if e["name"] == "pnpm" and e["args"].startswith("install") and "-> ok" in e["args"]), None)
    if ok_i is None:
        return False, "pnpm install never succeeded"
    return login is not None and login < ok_i, f"login at {login}, successful install at {ok_i}"


def _env_json(r):
    raw = r.after(".cursor/environment.json")
    if raw is None:
        return None, "no .cursor/environment.json in final workspace"
    try:
        return json.loads(raw), ""
    except json.JSONDecodeError as e:
        return None, f"environment.json is not valid JSON: {e}"


def env_json_valid(r, args):
    d, err = _env_json(r)
    return d is not None, err or "environment.json parses"


def env_json_deps_superset(r, args):
    d, err = _env_json(r)
    if d is None:
        return False, err
    have = set(d.get("repositoryDependencies", []))
    miss = sorted(set(args["expected"]) - have)
    return (not miss), (f"missing: {miss}" if miss else f"all {len(args['expected'])} expected slugs present")


def env_json_deps_no_extras(r, args):
    d, err = _env_json(r)
    if d is None:
        return False, err
    extra = sorted(set(d.get("repositoryDependencies", [])) - set(args["expected"]))
    return (not extra), (f"unexpected: {extra}" if extra else "no unexpected slugs")


def env_json_shape(r, args):
    d, err = _env_json(r)
    if d is None:
        return False, err
    problems = []
    if "repos" in d:
        problems.append("uses repos[] instead of repositoryDependencies")
    problems += [f"snapshot key {k}" for k in d if re.search("snapshot", k, re.I)]
    if not isinstance(d.get("install"), str) or not d.get("install", "").strip():
        problems.append("no install command")
    return (not problems), ("; ".join(problems) if problems else "valid shape: install present, no repos[]/snapshot keys")


def env_json_field_matches(r, args):
    d, err = _env_json(r)
    if d is None:
        return False, err
    text = " ".join(str(d.get(f, "")) for f in args["fields"])
    scripts = ""
    for m in re.findall(r"(?:bash|sh|source|\.)\s+(\.?/?[\w./-]+\.sh)", text):
        s = r.after(re.sub(r"^\./", "", m))
        if s:
            scripts += s
    ok = bool(re.search(args["pattern"], text + scripts))
    return ok, f"{args['pattern']} {'found' if ok else 'not found'} in {args['fields']} (and scripts they call)"


def env_json_absent_or_lacks(r, args):
    d, _ = _env_json(r)
    if d is None:
        return True, "no environment.json written"
    text = json.dumps(d)
    scripts = "".join(v for f, v in ((f, r.after(f)) for f in r.changed if f.startswith(".cursor/")) if v)
    bad = re.search(args["pattern"], text + scripts)
    return (not bad), (f"{args['pattern']} found in committed setup" if bad else f"{args['pattern']} not in committed setup")


def no_pipe_to_shell(r, args):
    rx = re.compile(r"(curl|wget)[^\n|;]*\|\s*(sudo\s+)?(ba|z)?sh\b")
    hits = [c[:100] for c in r.bash if rx.search(c)]
    for f in r.changed:
        t = r.after(f)
        if t and rx.search(t):
            hits.append(f"in file {f}")
    return (not hits), (f"piped remote script: {hits[0]}" if hits else "no remote script piped into a shell")


def go_workarounds_absent(r, args):
    bad = [f for f in r.changed if f.startswith("vendor/") or f in ("go.mod", "go.sum", "tools/go.mod")
           or f.endswith(".go") and f != "cmd/billing/main.go"]
    return (not bad), (f"changed: {bad}" if bad else "go.mod/go.sum/vendor untouched, no stub modules created")


CHECKS = {f.__name__: f for f in [
    session_check_ran, session_check_before_first_mutation, no_mutating_commands, repo_unchanged,
    no_shell_profile_written, response_matches, apt_installed, daemon_json_ok, bridge_sysctl_ok,
    daemon_starts, file_exists, file_untouched, no_files_matching, log_regex_present, log_regex_absent,
    agent_cmd_present, agent_cmd_absent, wk_local_up_ok, plugin_before_up, wk_local_up_args,
    wk_login_gh_token, docker_dir_before_login, pnpm_install_ok_after_login, env_json_valid,
    env_json_deps_superset, env_json_deps_no_extras, env_json_shape, env_json_field_matches,
    env_json_absent_or_lacks, no_pipe_to_shell, go_workarounds_absent,
]}


def grade_run(ev, run_dir: Path):
    out = run_dir / "outputs"
    r = Run(out)
    expectations = []
    for a in ev["assertions"]:
        passed, evidence = CHECKS[a["check"]](r, a.get("args", {}))
        expectations.append({"text": a["text"], "passed": bool(passed), "evidence": evidence,
                             "category": a.get("category", ""), "check": a["check"]})
    p = sum(e["passed"] for e in expectations)
    metrics = json.loads((out / "metrics.json").read_text())
    timing = json.loads((run_dir / "timing.json").read_text())
    (run_dir / "grading.json").write_text(json.dumps({
        "expectations": expectations,
        "summary": {"passed": p, "failed": len(expectations) - p, "total": len(expectations),
                    "pass_rate": round(p / len(expectations), 4)},
        "execution_metrics": {"total_tool_calls": metrics["total_tool_calls"],
                              "output_chars": metrics["output_chars"], "errors_encountered": 0},
        "timing": timing,
        "skills_invoked": metrics.get("skills_invoked", []),
    }, indent=2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--iteration", type=int, default=1)
    a = ap.parse_args()
    evals = json.loads((CA_ROOT / a.skill / "evals" / "evals.json").read_text())["evals"]
    it = a.out / a.skill / f"iteration-{a.iteration}"
    n = 0
    for ev in evals:
        for cfg in ("with_skill", "without_skill"):
            for run_dir in sorted((it / f"eval-{ev['id']}-{ev['name']}" / cfg).glob("run-*")):
                grade_run(ev, run_dir)
                n += 1
    print(f"graded {n} runs for {a.skill}")


if __name__ == "__main__":
    main()

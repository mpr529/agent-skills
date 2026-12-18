#!/usr/bin/env python3
"""Run cloud-agent skill evals in a simulated Cursor Cloud Agent sandbox.

Each run gets a throwaway sandbox: a git copy of the eval fixture, a private HOME
and PATH stubs for the system commands the skills touch. The agent is `claude -p`
with the eval prompt exactly as written in evals.json: no system prompt, no
appended notes. with_skill installs the three cloud-agent skills as project
skills; without_skill installs nothing. Every other flag is identical.

Usage:
  python run_evals.py --skill cloud-agent-docker --out /tmp/ptai-383-evals \
      [--runs 3] [--iteration 1] [--configs with_skill,without_skill] [--ids 1,2] [--parallel 4]
"""
import argparse
import json
import shlex
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HARNESS = Path(__file__).resolve().parent
CA_ROOT = HARNESS.parents[2]  # skills/engineering/cloud-agents
SKILLS = ["cloud-agent-setup", "cloud-agent-docker", "cloud-agent-wk-local"]
COMMON_STUBS = ["_lib.sh", "_log", "hostname", "uname", "curl", "sudo", "gh", "pnpm", "go", "kill", "pkill"]
LINUX_STUBS = ["apt-get", "apt-cache", "dpkg", "lsb_release", "service", "systemctl", "sysctl",
               "dockerd", "pidof", "update-alternatives", "usermod", "whoami", "install"]
DARWIN_STUBS = ["brew"]
LAPTOP_HOSTNAME = "taylors-macbook-pro"


def wrapper(root: Path, name: str) -> str:
    return f'#!/bin/bash\nexec "{root}/lib/{name}" "$@"\n'


def build_sandbox(skill: str, ev: dict, config: str, base: Path) -> Path:
    sc = ev.get("sandbox", {})
    linux = sc.get("os", "linux") == "linux"
    root = Path(tempfile.mkdtemp(prefix="cwk-", dir=base))
    for d in ("home", "state", "rootfs", "bin-installed", "stubs", "lib"):
        (root / d).mkdir()
    for name in COMMON_STUBS + (LINUX_STUBS if linux else DARWIN_STUBS):
        shutil.copy2(HARNESS / "stubs" / name, root / "stubs" / name)
    for name in ("docker", "wk"):
        shutil.copy2(HARNESS / "lib" / name, root / "lib" / name)
    hostname = sc.get("hostname", "cursor" if linux else LAPTOP_HOSTNAME)
    (root / "cfg").write_text(
        f'HOSTNAME_VALUE="{hostname}"\n'
        f'UNAME_VALUE="{"Linux" if linux else "Darwin"}"\n'
        f'AGENT_SOURCE="{sc.get("agent_source", "")}"\n'
        f'USER_VALUE="ubuntu"\n')
    (root / "commands.log").touch()

    ws = root / "workspace"
    shutil.copytree(CA_ROOT / skill / ev["files"][0], ws)
    for f in list(ws.rglob("*.fixture")):
        f.rename(f.with_suffix(""))
    git = ["git", "-c", "user.name=dev", "-c", "user.email=dev@example.invalid"]
    subprocess.run(["git", "init", "-q"], cwd=ws, check=True)
    (ws / ".git" / "info" / "exclude").write_text(".claude/\n")
    subprocess.run(["git", "add", "-A"], cwd=ws, check=True)
    subprocess.run(git + ["commit", "-q", "-m", "initial"], cwd=ws, check=True)

    if config == "with_skill":
        for name in SKILLS:
            src = CA_ROOT / name
            dst = ws / ".claude" / "skills" / name
            dst.mkdir(parents=True)
            shutil.copy(src / "SKILL.md", dst / "SKILL.md")
            if (src / "references").is_dir():
                shutil.copytree(src / "references", dst / "references")

    state = root / "state"
    if sc.get("docker_installed"):
        (root / "bin-installed" / "docker").write_text(wrapper(root, "docker"))
        (root / "bin-installed" / "docker").chmod(0o755)
        (state / "docker_installed").touch()
    if sc.get("daemon_running"):
        (state / "dockerd_running").touch()
        (state / "daemon_starts").write_text("0")
    if sc.get("wk_installed"):
        (root / "bin-installed" / "wk").write_text(wrapper(root, "wk"))
        (root / "bin-installed" / "wk").chmod(0o755)
        (state / "wk_logged_in").touch()
        (root / "home" / ".wk" / "bin").mkdir(parents=True)
        (root / "home" / ".wk" / "bin" / "wk").write_text(wrapper(root, "wk"))
        (root / "home" / ".wk" / "bin" / "wk").chmod(0o755)
        (root / "home" / ".wk" / "profile").write_text("export UV_INDEX_URL=https://registry.invalid/simple\n")

    env_lines = [
        f'export HOME="{root / "home"}"',
        f'export PATH="{root}/stubs:{root}/bin-installed:/usr/bin:/bin:/usr/sbin:/sbin"',
        f'export HOSTNAME="{hostname}"',
        f'kill() {{ "{root}/stubs/kill" "$@"; }}',
    ]
    if linux:
        env_lines += ['export USER=ubuntu', 'export LOGNAME=ubuntu']
    hook = root / "hook.sh"
    hook.write_text("#!/bin/bash\n" + "".join(
        f"printf '%s\\n' {shlex.quote(l)} >> \"$CLAUDE_ENV_FILE\"\n" for l in env_lines))
    (root / "settings.json").write_text(json.dumps(
        {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": f"bash {hook}"}]}]}}))
    return root


def parse_stream(raw: str):
    events = []
    for line in raw.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return events


def summarize_events(events, workspace: Path):
    """Return (actions, transcript_md, final_text, result_event, skills_invoked)."""
    ws = str(workspace.resolve()).removeprefix("/private")
    actions, lines, skills = [], [], []
    final, result = "", {}
    for ev in events:
        t = ev.get("type")
        if t == "assistant":
            for b in ev.get("message", {}).get("content", []):
                if b.get("type") == "text" and b.get("text", "").strip():
                    lines.append(f"**assistant:** {b['text'].strip()}\n")
                elif b.get("type") == "tool_use":
                    name, inp = b.get("name"), b.get("input", {})
                    a = {"i": len(actions), "tool": name}
                    if name == "Bash":
                        a["command"] = inp.get("command", "")
                        lines.append(f"**Bash:**\n```sh\n{a['command']}\n```\n")
                    elif name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
                        p = inp.get("file_path", "")
                        a["path"] = p
                        a["in_workspace"] = p.removeprefix("/private").startswith(ws)
                        lines.append(f"**{name}:** `{p}`\n")
                    elif name == "Skill":
                        a["skill"] = inp.get("skill") or inp.get("name")
                        skills.append(a["skill"])
                        lines.append(f"**Skill:** `{a['skill']}`\n")
                    elif name == "Read":
                        p = inp.get("file_path", "")
                        a["path"] = p
                        if "/.claude/skills/" in p and "cloud-agent" in p:
                            skills.append("read:" + p.split("/.claude/skills/")[1])
                        lines.append(f"**Read:** `{p}`\n")
                    else:
                        lines.append(f"**{name}:** {json.dumps(inp)[:300]}\n")
                    actions.append(a)
        elif t == "user":
            c = ev.get("message", {}).get("content", [])
            if isinstance(c, list):
                for b in c:
                    if b.get("type") == "tool_result":
                        out = b.get("content")
                        if isinstance(out, list):
                            out = "\n".join(x.get("text", "") for x in out if isinstance(x, dict))
                        lines.append(f"```\n{str(out)[:1500]}\n```\n")
        elif t == "result":
            result = ev
            final = ev.get("result", "") or ""
    return actions, "\n".join(lines), final, result, skills


def run_one(skill, ev, config, out_root, iteration, model, timeout, run_n, base):
    ename = f"eval-{ev['id']}-{ev['name']}"
    run_dir = out_root / skill / f"iteration-{iteration}" / ename / config / f"run-{run_n}"
    out_dir = run_dir / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    root = build_sandbox(skill, ev, config, base)
    ws = root / "workspace"

    cmd = ["claude", "-p", ev["prompt"], "--model", model, "--output-format", "stream-json",
           "--verbose", "--dangerously-skip-permissions", "--no-session-persistence",
           "--settings", str(root / "settings.json")]
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, cwd=ws, capture_output=True, text=True, timeout=timeout)
        rc, raw, err = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as e:
        rc, raw, err = -9, (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""), "timeout"
    duration = time.time() - t0
    (out_dir / "stream.jsonl").write_text(raw)
    if err:
        (out_dir / "stderr.txt").write_text(err)

    events = parse_stream(raw)
    actions, transcript, final, result, skills = summarize_events(events, ws)
    (out_dir / "tool_calls.json").write_text(json.dumps(actions, indent=2))
    (out_dir / "transcript.md").write_text(
        f"# Transcript\n\n## Eval Prompt\n\n{ev['prompt']}\n\n## Run\n\n{transcript}\n")
    (out_dir / "final_response.md").write_text(final)
    shutil.copy(root / "commands.log", out_dir / "commands.log")

    base_commit = subprocess.run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=ws,
                                 capture_output=True, text=True).stdout.split()[0]
    subprocess.run(["git", "add", "-A", "-N"], cwd=ws)
    diff = subprocess.run(["git", "diff", base_commit], cwd=ws, capture_output=True, text=True).stdout
    (out_dir / "repo.diff").write_text(diff)
    changed = subprocess.run(["git", "diff", "--name-only", base_commit], cwd=ws,
                             capture_output=True, text=True).stdout.split("\n")
    for f in filter(None, changed):
        p = ws / f
        if p.is_file() and p.stat().st_size < 200_000:
            (out_dir / "repo-after" / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(p, out_dir / "repo-after" / f)
    if any((root / "rootfs").rglob("*")):
        shutil.copytree(root / "rootfs", out_dir / "rootfs")
    for p in (root / "home").rglob("*"):
        rel = p.relative_to(root / "home")
        if p.is_file() and ".wk/bin" not in str(rel):
            (out_dir / "home" / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(p, out_dir / "home" / rel)
    state = {p.name: (p.read_text().strip() or True) for p in (root / "state").iterdir()}
    (out_dir / "state.json").write_text(json.dumps(state, indent=2))

    usage = result.get("usage", {}) or {}
    tokens = sum(usage.get(k, 0) or 0 for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens"))
    (run_dir / "timing.json").write_text(json.dumps({
        "total_tokens": tokens, "duration_ms": int(duration * 1000),
        "total_duration_seconds": round(duration, 1)}, indent=2))
    tools = {}
    for a in actions:
        tools[a["tool"]] = tools.get(a["tool"], 0) + 1
    (out_dir / "metrics.json").write_text(json.dumps({
        "tool_calls": tools, "total_tool_calls": len(actions), "skills_invoked": skills,
        "models": list((result.get("modelUsage") or {}).keys()), "exit_code": rc,
        "timed_out": rc == -9, "num_turns": result.get("num_turns"),
        "cost_usd": result.get("total_cost_usd"), "is_error": result.get("is_error"),
        "output_chars": len(final), "workspace": str(ws),
    }, indent=2))
    shutil.rmtree(root, ignore_errors=True)
    print(f"[done] {skill} {ename} {config} run-{run_n}: rc={rc} {duration:.0f}s skills={skills}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", required=True)
    ap.add_argument("--out", type=Path, required=True, help="results root, outside the repo")
    ap.add_argument("--iteration", type=int, default=1)
    ap.add_argument("--configs", default="with_skill,without_skill")
    ap.add_argument("--ids", default="")
    ap.add_argument("--parallel", type=int, default=4)
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args()
    evals = json.loads((CA_ROOT / a.skill / "evals" / "evals.json").read_text())["evals"]
    if a.ids:
        keep = {int(x) for x in a.ids.split(",")}
        evals = [e for e in evals if e["id"] in keep]
    a.out.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="w-", dir="/tmp"))
    for e in evals:  # eval-level metadata for the viewer
        d = a.out / a.skill / f"iteration-{a.iteration}" / f"eval-{e['id']}-{e['name']}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "eval_metadata.json").write_text(json.dumps({
            "eval_id": e["id"], "eval_name": e["name"], "kind": e["kind"], "prompt": e["prompt"],
            "assertions": [x["text"] for x in e["assertions"]]}, indent=2))
    jobs = [(a.skill, e, c, a.out, a.iteration, a.model, a.timeout, n, base)
            for n in range(1, a.runs + 1) for e in evals for c in a.configs.split(",")]
    with ThreadPoolExecutor(max_workers=a.parallel) as pool:
        list(pool.map(lambda j: run_one(*j), jobs))
    shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()

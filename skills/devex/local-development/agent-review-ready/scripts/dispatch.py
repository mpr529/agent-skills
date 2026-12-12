#!/usr/bin/env python3
"""agent-review-ready dispatcher: runs `watch.py --loop` and opens a new iTerm pane (or tab) with a fresh Claude
session for each new job, so the pane that watches the channel never blocks on a review. Stdlib only, macOS only.

Run it in a plain terminal pane, not inside Claude: it calls osascript, which the review session's deny rules
block, and it never reads PR content, so it needs no model. Each worker session runs
`watch.py next-job --job <job_id>` itself and then follows the skill's "Handling a job" steps, gate included.

Usage:   dispatch.py [--config PATH] [--workdir DIR] [--layout pane|tab] [--claude CMD] [--stdin] [--dry-run]

--stdin reads job lines from stdin instead of starting the watcher (for `watch.py --loop | dispatch.py --stdin`).
--dry-run (needs --stdin) prints the shell command for each worker instead of opening a pane, and records nothing.
Without --stdin a dry run would start the real watcher, which claims PRs in the channel, so it is refused.
--config must be the default path: workers run every watch.py command with the default config.
Exit codes: 0 the watcher ended, 1 config or usage, otherwise the watcher's own exit code.
"""
import argparse
import importlib.util
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WATCH = os.path.join(HERE, "watch.py")
SCHEMA = "agent-review-ready/job/v1"
JOB_ID_RE = re.compile(r"[A-Za-z0-9._-]+(#2)?")  # used with fullmatch: `$` would allow a trailing newline
SEEN_FILE = "dispatched.txt"
DEFAULT_CONFIG = "~/.agent-review-ready/config.json"  # what workers' watch.py calls use; same as watch.py's default
# The post and ack permission prompts are the human gate (SKILL.md 5b). Many flags can pre-approve them or change the
# permission mode (--allowedTools, --settings, --permission-mode, --dangerously-skip-permissions), so --claude is an
# allowlist: the claude binary plus these flags only. The value says whether the flag takes an argument.
SAFE_CLAUDE_FLAGS = {"--model": True, "--verbose": False}
SETTINGS_FILES = ("settings.json", "settings.local.json")
SAFE_MODES = (None, "default", "manual")  # manual is the newer name for default
# From Claude Code 2.1.283 a session with no mode set starts in auto, where a classifier can approve post and ack.
# The CLI flag outranks defaultMode in every settings file, so each worker is started in manual mode explicitly.
WORKER_MODE = ["--permission-mode", "manual"]
OSASCRIPT_TIMEOUT = 60  # a hung iTerm or a pending automation dialog must not stop the dispatcher reading job lines

ITERM_SCRIPT = """on run argv
  set cmd to item 1 of argv
  set layout to item 2 of argv
  tell application "iTerm"
    activate
    if (count of windows) = 0 then
      create window with default profile
      tell current session of current window to write text cmd
    else if layout is "tab" then
      tell current window
        set t to (create tab with default profile)
        tell current session of t to write text cmd
      end tell
    else
      tell current session of current window
        set s to (split vertically with default profile)
      end tell
      tell s to write text cmd
    end if
  end tell
end run"""


def log(msg):
    sys.stderr.write("dispatch: %s\n" % msg)
    sys.stderr.flush()


def load_watch():
    spec = importlib.util.spec_from_file_location("agent_review_ready_watch", WATCH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def worker_prompt(job_id):
    return ("Handle agent-review-ready job %s with the agent-review-ready skill. Start with "
            "`python3 %s next-job --job %s`. If it exits 4 (a Baymax or network error), wait a minute and run it "
            "again, up to 5 times; stop on any other non-zero exit. Then follow the skill's "
            "\"Handling a job\" steps for that job only, including its gate, and do not take any other job."
            % (job_id, shlex.quote(WATCH), shlex.quote(job_id)))


def worker_command(job_id, workdir, claude):
    return "cd %s && %s %s" % (shlex.quote(workdir), " ".join(shlex.quote(a) for a in claude + WORKER_MODE),
                               shlex.quote(worker_prompt(job_id)))


def claude_problem(claude):
    """Returns why --claude is refused, or None. Only `claude` (or a path to it) plus SAFE_CLAUDE_FLAGS."""
    if not claude:
        return "--claude must not be empty"
    if os.path.basename(claude[0]) != "claude":
        return "--claude must start with the claude command, not %r" % claude[0]
    rest = claude[1:]
    i = 0
    while i < len(rest):
        flag, sep, value = rest[i].partition("=")
        if flag not in SAFE_CLAUDE_FLAGS:
            return ("--claude may only add %s, not %r: other flags can turn off the post and ack prompts, which are "
                    "the human gate" % (", ".join(sorted(SAFE_CLAUDE_FLAGS)), rest[i]))
        if not SAFE_CLAUDE_FLAGS[flag]:
            if sep:
                return "--claude: %s takes no value" % flag
        else:
            if not sep:
                i += 1
                value = rest[i] if i < len(rest) else ""
            if not value or value.startswith("-"):  # a flag here would reach claude's argv unchecked
                return "--claude: %s needs a value" % flag
        i += 1
    return None


def resolve_claude(claude):
    """The claude command with its executable as an absolute path, or None if it can't be found. The pane's interactive
    shell would expand an alias or function named claude (which could add permission flags); a path is never expanded."""
    exe = shutil.which(os.path.expanduser(claude[0]))
    return [os.path.abspath(exe)] + claude[1:] if exe else None


def manual_mode_problem(claude):
    """Returns why this claude can't start workers in manual mode, or None. An older Claude Code rejects
    `--permission-mode manual` and exits at once, which would leave each claimed job without a reviewer."""
    try:
        proc = subprocess.run(claude[:1] + ["--help"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "could not run %s --help (%s)" % (claude[0], exc)
    if '"manual"' not in (proc.stdout or ""):
        return ("%s does not accept --permission-mode manual; workers need Claude Code 2.1.283 or later"
                % claude[0])
    return None


def stop_on_sigterm(signum, frame):
    raise SystemExit(143)  # unwinds through main's finally, so the watcher is stopped too


def workdir_settings_problem(workdir):
    """Returns why the workdir's project settings are refused, or None. A defaultMode other than `default`
    (acceptEdits, auto, bypassPermissions, ...) changes or removes the post and ack prompts."""
    for name in SETTINGS_FILES:
        path = os.path.join(workdir, ".claude", name)
        if not os.path.exists(path):
            continue
        try:
            with open(path) as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            return "could not read %s (%s); fix it so its permission mode can be checked" % (path, exc)
        perms = data.get("permissions") if isinstance(data, dict) else None
        mode = perms.get("defaultMode") if isinstance(perms, dict) else None
        if mode not in SAFE_MODES:
            return ("%s sets permissions.defaultMode to %r; workers need manual (default) mode so post and ack prompt "
                    "(the human gate)" % (path, mode))
    return None


def open_pane(cmd, layout):
    """The command goes in as an argv item, never spliced into the AppleScript text."""
    try:
        proc = subprocess.run(["osascript", "-e", ITERM_SCRIPT, cmd, layout], capture_output=True, text=True,
                              timeout=OSASCRIPT_TIMEOUT)
    except subprocess.TimeoutExpired:
        log("osascript did not finish in %ss (is iTerm or an automation prompt waiting?)" % OSASCRIPT_TIMEOUT)
        return False
    if proc.returncode != 0:
        log("could not open an iTerm %s: %s" % (layout, (proc.stderr or "").strip()[:200]))
        return False
    return True


class Dispatcher:
    def __init__(self, seen_path, workdir, layout, claude, dry_run=False, out=None):
        self.seen_path = seen_path
        self.workdir = workdir
        self.layout = layout
        self.claude = claude
        self.dry_run = dry_run
        self.out = out
        self.seen = set()
        if seen_path and os.path.exists(seen_path):
            with open(seen_path) as fh:
                self.seen = {line.strip() for line in fh if line.strip()}

    def remember(self, job_id):
        self.seen.add(job_id)
        if self.seen_path and not self.dry_run:  # a dry run opens nothing, so it must not mark the job as handled
            os.makedirs(os.path.dirname(self.seen_path), exist_ok=True)
            with open(self.seen_path, "a") as fh:
                fh.write(job_id + "\n")

    def handle_line(self, line):
        """Returns the job id it dispatched, or None. `watch.py --loop` re-prints an un-acked job every cycle,
        so a job id is dispatched once; a stalled job comes back as `<job_id>#2` and gets one new worker."""
        line = line.strip()
        if not line:
            return None
        try:
            job = json.loads(line)
        except ValueError:
            log("ignoring a line that is not JSON")
            return None
        if not isinstance(job, dict) or job.get("schema") != SCHEMA:
            log("ignoring a line that is not an agent-review-ready job")
            return None
        job_id = job.get("job_id")
        if not isinstance(job_id, str) or not JOB_ID_RE.fullmatch(job_id):
            log("ignoring a job with an unexpected job_id %r" % (job_id,))
            return None
        if job_id in self.seen:
            return None
        cmd = worker_command(job_id, self.workdir, self.claude)
        if self.dry_run:
            print(cmd, file=self.out or sys.stdout, flush=True)
        elif not open_pane(cmd, self.layout):
            return None  # not remembered: the next cycle's re-print tries again
        self.remember(job_id)
        log("%s a worker for %s (%r)" % ("would open" if self.dry_run else "opened", job_id, job.get("pr_url")))
        return job_id

    def run(self, stream):
        for line in stream:
            self.handle_line(line)


def build_parser():
    p = argparse.ArgumentParser(prog="dispatch.py", description=__doc__.split("\n")[0])
    p.add_argument("--config", default=None, help="watcher config (default ~/.agent-review-ready/config.json)")
    p.add_argument("--workdir", default=os.getcwd(), help="directory each worker session starts in (default: cwd)")
    p.add_argument("--layout", choices=["pane", "tab"], default="pane")
    p.add_argument("--claude", default="claude", help="command that starts Claude Code (default: claude)")
    p.add_argument("--stdin", action="store_true", help="read job lines from stdin instead of starting the watcher")
    p.add_argument("--dry-run", action="store_true", help="print each worker command instead of opening a pane")
    return p


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return 1 if exc.code else 0
    try:
        claude = shlex.split(args.claude)
    except ValueError as exc:
        log("--claude could not be parsed: %s" % exc)
        return 1
    problem = claude_problem(claude)
    if problem:
        log(problem)
        return 1
    if args.dry_run and not args.stdin:
        log("--dry-run needs --stdin: without it the real watcher runs and claims PRs in the channel")
        return 1
    if args.config and os.path.abspath(os.path.expanduser(args.config)) != \
            os.path.abspath(os.path.expanduser(DEFAULT_CONFIG)):
        log("--config must be %s: workers run every watch.py command with the default config, so a different "
            "file would leave each claimed job without a reviewer" % DEFAULT_CONFIG)
        return 1
    watch = load_watch()
    try:
        cfg = watch.load_config(args.config)
    except watch.Exit as exc:
        log(exc.msg or "config invalid")
        return 1
    if cfg.launch_mode != "iterm":
        log("launch_mode is %r; dispatch.py is for the iTerm pane mode (set launch_mode to iterm)" % cfg.launch_mode)
        return 1
    workdir = os.path.abspath(os.path.expanduser(args.workdir))
    if not os.path.isdir(workdir):
        log("--workdir %s is not a directory" % workdir)
        return 1
    problem = workdir_settings_problem(workdir)
    if problem:
        log(problem)
        return 1
    resolved = resolve_claude(claude)
    if not resolved:
        log("--claude: %s not found on PATH; workers could not start" % claude[0])
        return 1
    problem = manual_mode_problem(resolved)
    if problem:
        log(problem)
        return 1
    d = Dispatcher(os.path.join(cfg.state_dir, SEEN_FILE), workdir, args.layout, resolved, args.dry_run)
    if args.stdin:
        d.run(sys.stdin)
        return 0
    cmd = [sys.executable, WATCH, "--loop"] + (["--config", args.config] if args.config else [])
    signal.signal(signal.SIGTERM, stop_on_sigterm)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, bufsize=1)
    try:
        d.run(proc.stdout)
    except KeyboardInterrupt:
        return 130
    finally:
        if proc.poll() is None:  # whatever ended the loop, a watcher left running would keep claiming PRs
            proc.terminate()
            proc.wait()
    code = proc.wait()
    if code:
        log("watch.py exited %d%s" % (code, " (watch.lock is held: is another watch.py --loop running?)"
                                      if code == 3 else ""))
    return code


if __name__ == "__main__":
    sys.exit(main())

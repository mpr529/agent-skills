"""Tests for scripts/dispatch.py: one worker pane per new job, deduped across loop re-prints and restarts."""
import contextlib
import importlib.util
import io
import json
import os
import shlex

import pytest

from conftest import SKILL

DISPATCH = os.path.join(SKILL, "scripts", "dispatch.py")


def load_dispatch():
    spec = importlib.util.spec_from_file_location("dispatch", DISPATCH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def dispatch():
    return load_dispatch()


def loop_job_lines(env):
    """Run two loop cycles and return every job line they printed (the loop re-prints an un-acked job)."""
    env.link(1)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        env.watcher(mode="loop").run_cycle()
        env.watcher(mode="loop").run_cycle()
    return out.getvalue().splitlines()


def make(dispatch, env, **kw):
    seen = str(env.tmp / "state-rev" / dispatch.SEEN_FILE)
    return dispatch.Dispatcher(seen, kw.pop("workdir", str(env.tmp)), kw.pop("layout", "pane"),
                               kw.pop("claude", ["claude"]), **kw)


def test_one_pane_per_job_despite_reprints(env, dispatch):
    lines = loop_job_lines(env)
    assert len(lines) == 2 and json.loads(lines[0])["job_id"] == json.loads(lines[1])["job_id"]
    d = make(dispatch, env)
    d.run(lines)
    calls = env.osascript_calls()
    assert len(calls) == 1
    job_id = json.loads(lines[0])["job_id"]
    assert calls[0][0] == "-e" and "split vertically" in calls[0][1] and calls[0][3] == "pane"
    cmd = calls[0][2]
    assert job_id not in calls[0][1]  # the command is an argv item, never part of the AppleScript text
    argv = shlex.split(cmd.split(" && ", 1)[1])
    assert argv[0] == "claude" and "next-job --job %s" % job_id in argv[-1]
    assert argv[1:3] == ["--permission-mode", "manual"]  # an unset mode starts in auto from Claude Code 2.1.283


def test_worker_confirms_claim_with_next_job(env, dispatch):
    """The command the worker is told to run takes the job the loop queued (status won)."""
    job_id = json.loads(loop_job_lines(env)[0])["job_id"]
    code, out, _ = env.run_cli("next-job", "--job", job_id)
    assert code == 0 and json.loads(out)["job_id"] == job_id
    assert env.state()["claims"]["workiva/widgets#1"]["status"] == "reviewing"


def test_seen_ids_written_to_state_dir(env, dispatch):
    lines = loop_job_lines(env)
    make(dispatch, env).run(lines)
    assert (env.tmp / "state-rev" / dispatch.SEEN_FILE).read_text().strip() == json.loads(lines[0])["job_id"]


def test_seen_ids_survive_restart(env, dispatch):
    lines = loop_job_lines(env)
    make(dispatch, env).run(lines)
    make(dispatch, env).run(lines)
    assert len(env.osascript_calls()) == 1


def test_stalled_reemit_gets_a_new_worker(env, dispatch):
    job = json.loads(loop_job_lines(env)[0])
    d = make(dispatch, env)
    d.run([json.dumps(job), json.dumps(dict(job, job_id=job["job_id"] + "#2"))])
    assert len(env.osascript_calls()) == 2


@pytest.mark.parametrize("line", ["not json", json.dumps({"schema": "other"}), json.dumps([1]),
                                  json.dumps({"schema": "agent-review-ready/job/v1", "job_id": "a; rm -rf ~"}),
                                  json.dumps({"schema": "agent-review-ready/job/v1", "job_id": "x\"y"}),
                                  json.dumps({"schema": "agent-review-ready/job/v1"}),
                                  json.dumps({"schema": "agent-review-ready/job/v1", "job_id": "abc\n"})])
def test_rejects_bad_lines(env, dispatch, line):
    assert make(dispatch, env).handle_line(line) is None
    assert env.osascript_calls() == []


def test_failed_open_retries_on_next_reprint(env, dispatch, monkeypatch):
    lines = loop_job_lines(env)
    d = make(dispatch, env)
    monkeypatch.setattr(dispatch, "open_pane", lambda cmd, layout: False)
    assert d.handle_line(lines[0]) is None
    monkeypatch.setattr(dispatch, "open_pane", lambda cmd, layout: True)
    assert d.handle_line(lines[1]) == json.loads(lines[1])["job_id"]


def test_tab_layout(env, dispatch):
    make(dispatch, env, layout="tab").run(loop_job_lines(env)[:1])
    assert env.osascript_calls()[0][3] == "tab"


def test_workdir_with_spaces_is_quoted(env, dispatch):
    wd = env.tmp / "dir with space"
    wd.mkdir()
    out = io.StringIO()
    make(dispatch, env, workdir=str(wd), dry_run=True, out=out).run(loop_job_lines(env)[:1])
    cmd = out.getvalue().strip()
    assert shlex.split(cmd)[:2] == ["cd", str(wd)]
    assert env.osascript_calls() == []


def fake_claude(env, modes='"acceptEdits", "auto", "bypassPermissions", "manual"'):
    """A `claude` on PATH, so main can resolve it to an absolute path. Its --help lists the given permission modes."""
    bindir = env.tmp / "claude-bin"
    bindir.mkdir(exist_ok=True)
    exe = bindir / "claude"
    exe.write_text("#!/bin/sh\necho '  --permission-mode <mode>  (choices: %s)'\n" % modes)
    exe.chmod(0o755)
    env.mp.setenv("PATH", os.pathsep.join([str(bindir), os.environ["PATH"]]))
    return str(exe)


def watcher_popen(dispatch, monkeypatch, proc):
    """Replace only the watch.py --loop child; other subprocesses (claude --help) still run."""
    real = dispatch.subprocess.Popen
    monkeypatch.setattr(dispatch.subprocess, "Popen", lambda cmd, *a, **kw: proc if "--loop" in cmd else real(cmd, *a, **kw))


def run_main(dispatch, env, *args, stdin=""):
    import sys
    fake_claude(env)
    clean = env.tmp / "clean-workdir"  # never the repo cwd, whose own .claude settings would leak into the check
    clean.mkdir(exist_ok=True)
    out, err = io.StringIO(), io.StringIO()
    old = sys.stdin
    sys.stdin = io.StringIO(stdin)
    try:
        config = env.config()
        dispatch.DEFAULT_CONFIG = config  # workers use the default config, so main refuses any other path
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = dispatch.main(["--workdir", str(clean)] + list(args) + ["--config", config])
    finally:
        sys.stdin = old
    return code, out.getvalue(), err.getvalue()


@pytest.mark.parametrize("claude", ["claude --dangerously-skip-permissions", "claude --permission-mode bypassPermissions",
                                    "claude --permission-mode acceptEdits", "", "claude --permission-mode auto",
                                    "claude --allowedTools 'Bash(python3:*)'", "claude --settings x.json",
                                    "claude --model", "claude --verbose=1", "sh -c claude", "claude 'unterminated",
                                    "claude --model= --dangerously-skip-permissions", "claude --verbose=",
                                    "claude --model --dangerously-skip-permissions", "claude --model=-x"])
def test_refuses_claude_without_prompts(env, dispatch, claude):
    code, _, err = run_main(dispatch, env, "--stdin", "--claude", claude)
    assert code == 1 and "--claude" in err


@pytest.mark.parametrize("claude", ["claude", "claude --model opus --verbose", "claude --model=opus"])
def test_accepts_claude_allowlist(env, dispatch, claude):
    code, _, err = run_main(dispatch, env, "--stdin", "--claude", claude)
    assert code == 0, err


@pytest.mark.parametrize("name,body", [("settings.json", {"permissions": {"defaultMode": "acceptEdits"}}),
                                       ("settings.local.json", {"permissions": {"defaultMode": "bypassPermissions"}}),
                                       ("settings.json", "not json")])
def test_refuses_workdir_settings_without_prompts(env, dispatch, name, body):
    wd = env.tmp / "wd"
    (wd / ".claude").mkdir(parents=True)
    (wd / ".claude" / name).write_text(body if isinstance(body, str) else json.dumps(body))
    code, _, err = run_main(dispatch, env, "--stdin", "--workdir", str(wd))
    assert code == 1 and name in err


@pytest.mark.parametrize("mode", ["default", "manual"])
def test_accepts_workdir_settings_default_mode(env, dispatch, mode):
    wd = env.tmp / "wd"
    (wd / ".claude").mkdir(parents=True)
    (wd / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"defaultMode": mode}}))
    code, _, err = run_main(dispatch, env, "--stdin", "--workdir", str(wd))
    assert code == 0, err


def test_dry_run_needs_stdin(env, dispatch, monkeypatch):
    def no_watcher(*a, **kw):
        raise AssertionError("a dry run must not start the watcher")
    monkeypatch.setattr(dispatch.subprocess, "Popen", no_watcher)
    code, _, err = run_main(dispatch, env, "--dry-run")
    assert code == 1 and "--stdin" in err


def test_refuses_non_default_config(env, dispatch):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = dispatch.main(["--stdin", "--config", env.config()])
    assert code == 1 and "--config" in err.getvalue()


def test_refuses_zellij_launch_mode(env, dispatch):
    out, err = io.StringIO(), io.StringIO()
    config = env.config(launch_mode="zellij")
    dispatch.DEFAULT_CONFIG = config
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = dispatch.main(["--stdin", "--config", config])
    assert code == 1 and "launch_mode" in err.getvalue()


def test_main_stdin_dry_run(env, dispatch):
    lines = loop_job_lines(env)
    code, out, _ = run_main(dispatch, env, "--stdin", "--dry-run", "--workdir", str(env.tmp), stdin="\n".join(lines))
    assert code == 0 and len(out.strip().splitlines()) == 1
    assert not (env.tmp / "state-rev" / dispatch.SEEN_FILE).exists()  # a dry run marks nothing as handled


def test_prompt_quotes_watch_path_and_job_id(env, dispatch, monkeypatch):
    monkeypatch.setattr(dispatch, "WATCH", "/Users/x/my skills/watch.py")
    prompt = dispatch.worker_prompt("abc#2")
    assert "`python3 %s next-job --job %s`" % (shlex.quote("/Users/x/my skills/watch.py"), shlex.quote("abc#2")) in prompt
    assert shlex.split("python3 '/Users/x/my skills/watch.py' next-job --job 'abc#2'")[-1] == "abc#2"


def test_open_pane_timeout_is_a_failed_open(dispatch, monkeypatch):
    def hang(*a, **kw):
        assert kw.get("timeout")
        raise dispatch.subprocess.TimeoutExpired(a[0], kw["timeout"])
    monkeypatch.setattr(dispatch.subprocess, "run", hang)
    assert dispatch.open_pane("echo hi", "pane") is False


def test_watcher_stopped_when_dispatcher_crashes(env, dispatch, monkeypatch):
    class FakeProc:
        stdout = iter(["x"])
        terminated = False

        def poll(self):
            return None if not self.terminated else -15

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            return -15

    proc = FakeProc()
    watcher_popen(dispatch, monkeypatch, proc)

    def boom(self, stream):
        raise OSError("disk full")
    monkeypatch.setattr(dispatch.Dispatcher, "run", boom)
    fake_claude(env)
    config = env.config()
    dispatch.DEFAULT_CONFIG = config
    with pytest.raises(OSError):
        dispatch.main(["--config", config, "--workdir", str(env.tmp)])
    assert proc.terminated


def test_pr_url_logged_escaped(env, dispatch):
    job = json.loads(loop_job_lines(env)[0])
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        make(dispatch, env).handle_line(json.dumps(dict(job, pr_url="x\x1b[2Jfake\nline")))
    assert "\x1b" not in err.getvalue() and err.getvalue().count("\n") == 1


def test_worker_runs_claude_by_absolute_path(env, dispatch):
    """A shell alias or function named claude must not add flags, so the pane gets the resolved path."""
    lines = loop_job_lines(env)
    code, out, err = run_main(dispatch, env, "--stdin", "--dry-run", stdin="\n".join(lines))
    assert code == 0, err
    argv = shlex.split(out.strip().split(" && ", 1)[1])
    assert argv[0] == str(env.tmp / "claude-bin" / "claude")


def test_tilde_claude_path_is_expanded(env, dispatch):
    exe = fake_claude(env)
    env.mp.setenv("HOME", str(env.tmp))
    assert dispatch.resolve_claude(["~/claude-bin/claude", "--verbose"]) == [exe, "--verbose"]


def test_refuses_claude_that_does_not_resolve(env, dispatch):
    code, _, err = run_main(dispatch, env, "--stdin", "--claude", str(env.tmp / "nope" / "claude"))
    assert code == 1 and "not found" in err


def test_prompt_retries_transient_next_job_failure(dispatch):
    assert "exits 4" in dispatch.worker_prompt("abc")


def test_sigterm_stops_watcher(env, dispatch, monkeypatch):
    import signal
    class FakeProc:
        stdout = iter(["x"])
        terminated = False

        def poll(self):
            return -15 if self.terminated else None

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            return -15

    proc = FakeProc()
    watcher_popen(dispatch, monkeypatch, proc)
    monkeypatch.setattr(dispatch.Dispatcher, "run", lambda self, stream: os.kill(os.getpid(), signal.SIGTERM))
    old = signal.getsignal(signal.SIGTERM)
    fake_claude(env)
    config = env.config()
    dispatch.DEFAULT_CONFIG = config
    try:
        with pytest.raises(SystemExit) as exc:
            dispatch.main(["--config", config, "--workdir", str(env.tmp)])
    finally:
        signal.signal(signal.SIGTERM, old)
    assert exc.value.code == 143 and proc.terminated


def test_watcher_lock_exit_is_logged(env, dispatch, monkeypatch):
    class FakeProc:
        stdout = iter([])

        def poll(self):
            return 3

        def wait(self, timeout=None):
            return 3

    watcher_popen(dispatch, monkeypatch, FakeProc())
    fake_claude(env)
    config = env.config()
    dispatch.DEFAULT_CONFIG = config
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        assert dispatch.main(["--config", config, "--workdir", str(env.tmp)]) == 3
    assert "watch.lock" in err.getvalue()


def test_refuses_claude_without_manual_mode(env, dispatch):
    lines = loop_job_lines(env)
    fake_claude(env)
    import sys
    out, err = io.StringIO(), io.StringIO()
    config = env.config()
    dispatch.DEFAULT_CONFIG = config
    fake_claude(env, modes='"acceptEdits", "default", "plan"')
    old, sys.stdin = sys.stdin, io.StringIO("\n".join(lines))
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = dispatch.main(["--stdin", "--dry-run", "--workdir", str(env.tmp), "--config", config])
    finally:
        sys.stdin = old
    assert code == 1 and "manual" in err.getvalue() and out.getvalue() == ""

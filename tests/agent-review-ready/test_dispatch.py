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
    assert argv[0] == "claude" and "next-job --job %s" % job_id in argv[1]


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
                                  json.dumps({"schema": "agent-review-ready/job/v1"})])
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


def run_main(dispatch, env, *args, stdin=""):
    import sys
    out, err = io.StringIO(), io.StringIO()
    old = sys.stdin
    sys.stdin = io.StringIO(stdin)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = dispatch.main(list(args) + ["--config", env.config()])
    finally:
        sys.stdin = old
    return code, out.getvalue(), err.getvalue()


@pytest.mark.parametrize("claude", ["claude --dangerously-skip-permissions", "claude --permission-mode bypassPermissions",
                                    "claude --permission-mode acceptEdits", ""])
def test_refuses_claude_without_prompts(env, dispatch, claude):
    code, _, err = run_main(dispatch, env, "--stdin", "--claude", claude)
    assert code == 1 and "--claude" in err


def test_refuses_zellij_launch_mode(env, dispatch):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = dispatch.main(["--stdin", "--config", env.config(launch_mode="zellij")])
    assert code == 1 and "launch_mode" in err.getvalue()


def test_main_stdin_dry_run(env, dispatch):
    lines = loop_job_lines(env)
    code, out, _ = run_main(dispatch, env, "--stdin", "--dry-run", "--workdir", str(env.tmp), stdin="\n".join(lines))
    assert code == 0 and len(out.strip().splitlines()) == 1
    assert not (env.tmp / "state-rev" / dispatch.SEEN_FILE).exists()  # a dry run marks nothing as handled

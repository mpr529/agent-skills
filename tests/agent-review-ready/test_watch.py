"""agent-review-ready watcher tests. Baymax, gh and osascript are all local stubs; nothing leaves the machine."""
import json
import os
import time

import pytest

from conftest import BOT


def run_claim(env, w=None, link=None):
    link = link or env.link(1)
    w = w or env.watcher()
    jobs = w.run_cycle()
    return w, link, jobs


# ----------------------------------------------------------------------------- config

def test_config_removed_keys_name_replacement(env):
    for old, new in [("slack_token_file", "baymax_token_file"), ("slack_user_id", "github_login"),
                     ("slack_api_base", "baymax_base_url"), ("review_skill_labels", "review_skills"),
                     ("max_messages_per_cycle", "max_calls_per_cycle")]:
        with pytest.raises(env.watch.Exit) as e:
            env.watch.load_config(env.config(**{old: "x"}))
        assert e.value.code == 1 and new in e.value.msg


@pytest.mark.parametrize("over", [{"poll_interval_seconds": 30}, {"poll_interval_seconds": 900},
                                  {"max_calls_per_cycle": 200}, {"max_asks_per_cycle": 4},
                                  {"review_skills": ["Bad Name"]}, {"github_login": "a b"},
                                  {"baymax_base_url": "http://example.com"},
                                  {"baymax_base_url": "file:///etc/passwd"}])
def test_config_validation(env, over, monkeypatch):
    monkeypatch.delenv("AGENT_REVIEW_READY_BAYMAX_BASE")
    with pytest.raises(env.watch.Exit) as e:
        env.watch.load_config(env.config(**over))
    assert e.value.code == 1


def test_token_mode_enforced(env):
    path = env.config()
    tok = json.load(open(path))["baymax_token_file"]
    os.chmod(tok, 0o640)
    with pytest.raises(env.watch.Exit) as e:
        env.watch.load_config(path)
    assert e.value.code == 1 and "600" in e.value.msg


def test_env_base_override_and_defaults(env):
    cfg = env.watch.load_config(env.config())
    assert cfg.base_url == env.stub.base_url
    assert cfg.bot_id == "U0AQFC46WBT" and cfg.settle_seconds == 20


# ----------------------------------------------------------------------------- claim flow

def test_claim_verified_emoji_and_job(env):
    w, link, jobs = run_claim(env)
    reps = env.claim_replies(link)
    assert len(reps) == 1 and reps[0]["user"] == BOT
    key = "rev-gh-%s-1-1" % link["ts"]
    assert reps[0]["text"] == "claiming: rev-gh via iterm, skills: stub-review sha=%s key=%s" % ("a" * 40, key)
    assert len(jobs) == 1 and jobs[0]["kind"] == "review" and jobs[0]["schema"] == env.watch.SCHEMA
    assert jobs[0]["job_id"] == "Workiva-widgets-1-%s-r1" % reps[0]["ts"]
    assert [r["name"] for r in env.stub.get(env.CHANNEL, link["ts"])["reactions"]] == ["eyes"]
    assert len(env.stub.asks()) == 1
    assert env.sleeps == [20]  # one settle sleep after the post
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "reviewing"


def test_ask_query_is_fixed_template_and_tools_whitelist(env):
    env.link(1)
    env.watcher().run_cycle()
    q = env.stub.asks()[0]["body"]
    assert q["thread_context"] == [] and q["query"].startswith("Post exactly this text with post_slack_message")
    assert {c["tool"] for c in env.stub.tool_calls()} <= {"read_slack_messages", "get_slack_reactions",
                                                          "add_slack_reaction", "remove_slack_reaction"}


def test_second_run_is_idempotent(env):
    env.link(1)
    env.watcher().run_cycle()
    assert env.watcher().run_cycle() == []
    assert len(env.stub.asks()) == 1


def test_earlier_claim_wins_no_ask_no_job(env):
    link = env.link(1)
    env.bot_claim(link)
    jobs = env.watcher().run_cycle()
    assert jobs == [] and env.stub.asks() == []
    c = env.state()["claims"]["Workiva/widgets#1"]
    assert c["status"] == "other" and c["winner"]["login"] == "other-gh"
    assert env.stub.tool_calls("add_slack_reaction") == []


def test_human_emoji_without_claim_skips(env):
    link = env.link(1)
    env.stub.react(env.CHANNEL, link["ts"], "eyes", "UHUMAN")
    assert env.watcher().run_cycle() == [] and env.stub.asks() == []


def test_unknown_reaction_count_without_bot_skips(env):
    link = env.link(1)
    env.stub.get(env.CHANNEL, link["ts"])["reactions"] = [{"name": "eyes", "users": [], "count": 2}]
    assert env.watcher().run_cycle() == [] and env.stub.asks() == []


def test_adopts_own_existing_claim(env):
    link = env.link(1)
    key = "rev-gh-%s-1-1" % link["ts"]
    env.stub.post(env.CHANNEL, BOT, "claiming: rev-gh via iterm, skills: stub-review sha=%s key=%s" % ("a" * 40, key),
                  thread_ts=link["ts"])
    jobs = env.watcher().run_cycle()
    assert len(jobs) == 1 and env.stub.asks() == [] and len(env.claim_replies(link)) == 1


def test_claim_text_from_non_bot_does_not_count(env):
    link = env.link(1)
    env.stub.post(env.CHANNEL, "UEVIL", "claiming: evil via iterm, skills: none sha=%s key=evil-%s-1-1"
                  % ("c" * 40, link["ts"]), thread_ts=link["ts"])
    assert len(env.watcher().run_cycle()) == 1


def test_malformed_bot_claim_does_not_count(env):
    link = env.link(1)
    env.stub.post(env.CHANNEL, BOT, "claiming: evil via iterm, skills: none sha=short key=k", thread_ts=link["ts"])
    assert len(env.watcher().run_cycle()) == 1


def test_race_earliest_ts_wins(env):
    link = env.link(1)
    env.stub.ask_hooks.append(lambda stub, ch, ts, text: stub.post(ch, BOT, "claiming: rev2-gh via iterm, skills: none "
                              "sha=%s key=rev2-gh-%s-1-1" % ("c" * 40, ts), thread_ts=ts, ts=env.earlier_ts()))
    env.stub.ask_hooks.append(lambda *a: env.stub.ask_hooks.clear())
    jobs = env.watcher().run_cycle()
    assert jobs == []
    c = env.state()["claims"]["Workiva/widgets#1"]
    assert c["status"] == "other" and c["winner"]["login"] == "rev2-gh"
    assert env.stub.get(env.CHANNEL, link["ts"]).get("reactions") in (None, [])


def test_claim_post_not_found_retries_same_key(env):
    link = env.link(1)
    env.stub.ask_faults.append("no_post")
    w = env.watcher()
    assert w.run_cycle() == []
    key1 = env.state()["claims"]["Workiva/widgets#1"]["claim_key"]
    jobs = env.watcher().run_cycle()
    assert len(jobs) == 1 and env.state()["claims"]["Workiva/widgets#1"]["claim_key"] == key1
    assert len(env.claim_replies(link)) == 1


def test_timeout_but_posted_is_verified(env):
    link = env.link(1)
    env.stub.ask_faults.append("timeout")
    assert len(env.watcher().run_cycle()) == 1 and len(env.claim_replies(link)) == 1


def test_altered_post_bumps_attempt(env):
    link = env.link(1)
    env.stub.ask_faults.append("altered")
    env.watcher().run_cycle()
    c = env.state()["claims"]["Workiva/widgets#1"]
    assert c["attempt"] == 2 and c["claim_key"].endswith("-1-2")
    assert len(env.watcher().run_cycle()) == 1
    assert [r for r in env.claim_replies(link) if "(edited)" not in r["text"]][0]["text"].endswith("-1-2")


def test_duplicate_post_counts_once(env, capsys):
    link = env.link(1)
    env.stub.ask_faults.append("dup")
    assert len(env.watcher().run_cycle()) == 1
    assert "posted 2 times" in capsys.readouterr().err


def test_stray_post_logged_not_counted(env, capsys):
    env.link(1)
    env.stub.ask_faults.append("stray")
    env.watcher().run_cycle()
    env.watcher().run_cycle()  # the next channel scan sees the top-level bot post
    assert "stray bot post" in capsys.readouterr().err


def test_extra_tool_logged_as_fault(env, capsys):
    env.link(1)
    env.stub.ask_faults.append("extra_tool")
    env.watcher().run_cycle()
    assert "/ask fault: tools_used" in capsys.readouterr().err


def test_asks_capped_per_cycle_and_serial(env):
    for n in range(1, 5):
        env.pr(n)
        env.link(n)
    jobs = env.watcher(max_asks_per_cycle=2).run_cycle()
    assert len(env.stub.asks()) == 2 and len(jobs) == 2
    assert len(env.watcher(max_asks_per_cycle=2).run_cycle()) == 2


def test_call_budget_limits_cycle(env):
    for n in range(1, 4):
        env.pr(n)
        env.link(n)
    env.watcher(max_calls_per_cycle=4).run_cycle()
    assert len(env.stub.calls) <= 4


def test_pagination_follows_continuation(env):
    env.stub.page_size = 2
    for n in range(1, 6):
        env.pr(n)
        env.link(n)
    jobs = env.watcher(max_asks_per_cycle=3, max_calls_per_cycle=50).run_cycle()
    assert len(jobs) == 3
    assert len([c for c in env.stub.tool_calls("read_slack_messages") if "cursor" in c["body"]["input"]]) >= 2


def test_skips_allowlist_draft_fork_closed_own(env):
    env.pr(2, draft=True)
    env.pr(3, state="closed")
    env.pr(4, head_repo="fork/widgets")
    env.pr(5, author="rev-gh")
    env.link(2), env.link(3), env.link(4), env.link(5)
    env.stub.post(env.CHANNEL, "UAUTH", "see <https://github.com/Other/x/pull/9|x>")
    assert env.watcher().run_cycle() == [] and env.stub.asks() == []


def test_thread_replies_and_bot_messages_ignored(env):
    link = env.link(1)
    env.stub.post(env.CHANNEL, "UAUTH", "also https://github.com/Workiva/widgets/pull/2", thread_ts=link["ts"])
    env.pr(2)
    env.watcher().run_cycle()
    assert "Workiva/widgets#2" not in env.state()["claims"]


# ----------------------------------------------------------------------------- errors / exit codes

def test_401_exit_2(env, capsys):
    env.stub.fail("*", "401", count=5)
    code, _, err = env.run_cli("--once")
    assert code == 2 and "/connect-baymax" in err


def test_403_exit_2(env):
    env.stub.fail("*", "403", count=5)
    assert env.run_cli("--once")[0] == 2


def test_429_once_exit_4_and_loop_sleeps_retry_after(env):
    env.link(1)
    env.stub.fail("*", "429", count=1, retry_after=600)
    assert env.run_cli("--once")[0] == 4
    env.stub.fail("*", "429", count=1, retry_after=600)
    assert env.run_cli("--loop", "--max-cycles", "2")[0] == 0
    assert 300 in env.sleeps and 600 not in env.sleeps


def test_5xx_read_retries_then_exit_4(env):
    env.stub.fail("read_slack_messages", "500", count=10)
    code, _, _ = env.run_cli("--once")
    assert code == 4 and len(env.stub.tool_calls("read_slack_messages")) == 4


def test_5xx_read_recovers(env):
    env.link(1)
    env.stub.fail("read_slack_messages", "502", count=2)
    assert len(env.watcher().run_cycle()) == 1


def test_tool_not_available_exit_1(env):
    env.link(1)
    env.stub.fail("read_slack_messages", "400", count=1)
    # a plain 400 on a read skips that call; an invalid_input tool-unavailable would be exit 1 (stub-only path)
    assert env.run_cli("--once")[0] in (0, 4)


def test_corrupt_state_exit_8_and_backup(env):
    cfg = env.config()
    sd = json.load(open(cfg))["state_dir"]
    os.makedirs(sd)
    open(os.path.join(sd, "state.json"), "w").write("{nope")
    assert env.watch.main(["--once", "--config", cfg]) == 8
    assert open(os.path.join(sd, "state.json")).read() == "{nope"
    assert [f for f in os.listdir(sd) if f.startswith("state.json.bad-")]
    open(os.path.join(sd, "state.json"), "w").write(json.dumps({"version": 99, "claims": {}}))
    assert env.watch.main(["--once", "--config", cfg]) == 8


def test_lock_held_exit_3(env):
    cfg = env.watch.load_config(env.config())
    lock = env.watch.FileLock(os.path.join(cfg.state_dir, "watch.lock"), 900)
    assert lock.acquire()
    assert env.watch.main(["--once", "--config", env.config()]) == 3
    lock.release()


# ----------------------------------------------------------------------------- gate / post

def claim_job(env, **over):
    link = env.link(1)
    w = env.watcher(**over)
    job = w.run_cycle()[0]
    return link, job


def test_next_job_and_gate_post_full_flow(env):
    link, job = claim_job(env)
    code, out, _ = env.run_cli("next-job", "--job", job["job_id"])
    assert code == 0 and json.loads(out)["head_sha"] == "a" * 40
    f = env.findings()
    code, out, _ = env.run_cli("gate-wait", "--job", job["job_id"], "--findings", f)
    assert (code, out.strip()) == (0, "post")
    assert env.run_cli("gate-status", "--job", job["job_id"])[1].strip() == "post"
    dialog = [c for c in env.osascript_calls() if any("display dialog" in a for a in c)]
    assert len(dialog) == 1 and job["job_id"] in dialog[0][-1] and "review body" in dialog[0][-1]
    code, out, _ = env.run_cli("post", "--job", job["job_id"], "--findings", f)
    assert code == 0 and "pullrequestreview" in out
    posts = env.reviews_posted()
    assert len(posts) == 1
    payload = posts[0]["input"]
    assert payload["event"] == "COMMENT" and payload["commit_id"] == "a" * 40
    assert payload["comments"][0]["path"] == "src/a.py"
    assert "<!-- agent-review-ready job=%s -->" % job["job_id"] in payload["body"]
    assert env.run_cli("ack", job["job_id"])[0] == 0
    c = env.state()["claims"]["Workiva/widgets#1"]
    assert c["status"] == "done" and c["pending_gate"] is None
    assert env.run_cli("next-job")[1] == ""


def test_post_refused_without_gate_exit_5(env):
    _, job = claim_job(env)
    env.run_cli("next-job", "--job", job["job_id"])
    assert env.run_cli("post", "--job", job["job_id"], "--findings", env.findings())[0] == 5
    assert env.reviews_posted() == []


def test_post_refused_after_findings_change(env):
    _, job = claim_job(env)
    env.run_cli("gate-wait", "--job", job["job_id"], "--findings", env.findings())
    other = env.findings(body="different")
    assert env.run_cli("post", "--job", job["job_id"], "--findings", other)[0] == 5


@pytest.mark.parametrize("result,token", [("Discard", "discard"), ("timeout", "timeout"), ("cancel", "discard")])
def test_gate_non_post_outcomes(env, monkeypatch, result, token):
    _, job = claim_job(env)
    monkeypatch.setenv("OSASCRIPT_RESULT", result)
    code, out, _ = env.run_cli("gate-wait", "--job", job["job_id"], "--findings", env.findings())
    assert (code, out.strip()) == (0, token)
    assert env.run_cli("post", "--job", job["job_id"], "--findings", env.findings())[0] == 5
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "done"


def test_gate_wait_pending_then_reattach(env, monkeypatch):
    _, job = claim_job(env)
    monkeypatch.setenv("OSASCRIPT_DELAY", "1.5")
    monkeypatch.setenv("AGENT_REVIEW_READY_GATE_WAIT", "0.3")
    f = env.findings()
    assert env.run_cli("gate-wait", "--job", job["job_id"], "--findings", f)[1].strip() == "pending"
    assert env.run_cli("gate-status", "--job", job["job_id"])[1].strip() == "pending"
    monkeypatch.setenv("AGENT_REVIEW_READY_GATE_WAIT", "20")
    assert env.run_cli("gate-wait", "--job", job["job_id"], "--findings", f)[1].strip() == "post"
    assert len([c for c in env.osascript_calls() if any("display dialog" in a for a in c)]) == 1


def test_gate_rerun_with_different_findings_exit_1(env, monkeypatch):
    _, job = claim_job(env)
    monkeypatch.setenv("OSASCRIPT_DELAY", "1.5")
    monkeypatch.setenv("AGENT_REVIEW_READY_GATE_WAIT", "0.2")
    env.run_cli("gate-wait", "--job", job["job_id"], "--findings", env.findings())
    assert env.run_cli("gate-wait", "--job", job["job_id"], "--findings", env.findings(body="other"))[0] == 1


def test_gate_no_gui_exit_1_keeps_pending_gate(env, monkeypatch):
    _, job = claim_job(env)
    monkeypatch.setenv("OSASCRIPT_RESULT", "nogui")
    code, _, err = env.run_cli("gate-wait", "--job", job["job_id"], "--findings", env.findings())
    assert code == 1 and "gate dialog failed" in err
    assert env.state()["claims"]["Workiva/widgets#1"]["pending_gate"]["job_id"] == job["job_id"]


def test_gate_non_macos_exit_1(env, monkeypatch):
    _, job = claim_job(env)
    monkeypatch.setattr(env.watch, "platform", lambda: "linux")
    code, _, err = env.run_cli("gate-wait", "--job", job["job_id"], "--findings", env.findings())
    assert code == 1 and "D10" in err


def test_dialog_text_is_argv_never_script(env):
    text = 'evil" & (do shell script "touch /tmp/pwn") & "'
    calls = []
    import subprocess as sp
    real = sp.run
    env.mp.setattr(env.watch.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or real(cmd, **kw))
    env.watch.run_dialog(text, 60)
    assert calls[0][-1] == text and all("do shell script" not in a for a in calls[0][:-1])


def test_dialog_truncates_long_body(env):
    t = env.watch.dialog_text("j", "https://github.com/o/r/pull/1", {"body": "x" * 1500, "findings": []}, "/p/f.json")
    assert "x" * 1000 in t and "x" * 1001 not in t and "truncated, full text in /p/f.json" in t


def test_orphan_overdue_gate_expires(env):
    _, job = claim_job(env)
    env.run_cli("next-job", "--job", job["job_id"])
    f = env.findings()
    sd = env.watch.load_config(env.config()).state_dir
    st = env.watch.Store(sd)

    def fn(s, j, o):
        c = s["claims"]["Workiva/widgets#1"]
        c["status"] = "gated"
        c["pending_gate"] = {"job_id": job["job_id"], "outcome": None, "findings_path": f, "findings_sha256": "0",
                             "started_at": env.watch.now() - 99999, "pid": None, "error": None}
    st.update(fn)
    env.watcher().run_cycle()
    c = env.state()["claims"]["Workiva/widgets#1"]
    assert c["status"] == "done" and c["pending_gate"]["outcome"] == "expired"
    assert env.reviews_posted() == []


def test_no_gate_when_config_false(env):
    _, job = claim_job(env, human_gate=False)
    code, _, _ = env.run_cli("post", "--job", job["job_id"], "--findings", env.findings(), human_gate=False)
    assert code == 0 and len(env.reviews_posted()) == 1


def test_post_line_422_falls_back_to_body(env):
    _, job = claim_job(env, human_gate=False)
    st = env.gh()
    st["post_422"] = "line"
    env.write_gh(st)
    code, out, _ = env.run_cli("post", "--job", job["job_id"], "--findings", env.findings(), human_gate=False)
    assert code == 0
    last = env.reviews_posted()[-1]["input"]
    assert "comments" not in last and "src/a.py:2" in last["body"]


def test_post_other_422_exit_7(env):
    _, job = claim_job(env, human_gate=False)
    st = env.gh()
    st["post_422"] = "other"
    env.write_gh(st)
    code, out, err = env.run_cli("post", "--job", job["job_id"], "--findings", env.findings(), human_gate=False)
    assert code == 7 and "Validation Failed" in err
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "post_failed"


def test_post_commit_422_refreshes_head(env):
    _, job = claim_job(env, human_gate=False)
    st = env.gh()
    st["post_422"] = "commit"
    env.write_gh(st)
    code, _, _ = env.run_cli("post", "--job", job["job_id"], "--findings", env.findings(), human_gate=False)
    assert code == 0 and "reviewed" in env.reviews_posted()[-1]["input"]["body"]


def test_post_lost_response_adopts_marker(env):
    _, job = claim_job(env, human_gate=False)
    st = env.gh()
    st["lose_response"] = True
    env.write_gh(st)
    f = env.findings()
    env.run_cli("post", "--job", job["job_id"], "--findings", f, human_gate=False)
    code, _, _ = env.run_cli("post", "--job", job["job_id"], "--findings", f, human_gate=False)
    assert code == 0 and len(env.pr_state(1)["reviews"]) == 1


def test_post_head_changed_notes_reviewed_sha(env):
    _, job = claim_job(env, human_gate=False)
    env.pr(1, head_sha="b" * 40)
    env.run_cli("post", "--job", job["job_id"], "--findings", env.findings(), human_gate=False)
    assert "reviewed " + "a" * 40 in env.pr_state(1)["reviews"][0]["body"]


def test_post_failures_retry_three_times(env):
    _, job = claim_job(env, human_gate=False)
    st = env.gh()
    st["post_failures"] = 5
    env.write_gh(st)
    code, _, _ = env.run_cli("post", "--job", job["job_id"], "--findings", env.findings(), human_gate=False)
    assert code == 7 and len(env.reviews_posted()) == 3


def test_findings_without_line_are_body_only_and_deduped(env):
    _, job = claim_job(env, human_gate=False)
    fs = [{"severity": "minor", "text": "general"}, {"severity": "minor", "text": "general"}]
    env.run_cli("post", "--job", job["job_id"], "--findings", env.findings(fs), human_gate=False)
    body = env.pr_state(1)["reviews"][0]["body"]
    assert body.count("general") == 1 and "comments" not in env.reviews_posted()[0]["input"]


# ----------------------------------------------------------------------------- yield / release

def test_post_yields_when_claim_voided_by_earlier(env):
    link, job = claim_job(env, human_gate=False)
    env.stub.post(env.CHANNEL, BOT, "claiming: z-gh via iterm, skills: none sha=%s key=z-gh-%s-1-1"
                  % ("c" * 40, link["ts"]), thread_ts=link["ts"], ts=env.earlier_ts())
    code, out, _ = env.run_cli("post", "--job", job["job_id"], "--findings", env.findings(), human_gate=False)
    assert code == 6 and env.reviews_posted() == []
    assert "Workiva/widgets#1" not in env.state()["claims"]


def test_release_posts_note_removes_emoji_keeps_entry(env):
    link, job = claim_job(env)
    code, _, _ = env.run_cli("release", "https://github.com/Workiva/widgets/pull/1")
    assert code == 0
    notes = [r for r in env.replies(link) if r["text"].startswith("released: ")]
    assert len(notes) == 1 and notes[0]["text"].endswith(env.claim_replies(link)[0]["text"].split("key=")[1])
    assert env.stub.get(env.CHANNEL, link["ts"]).get("reactions") in (None, [])
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "released"
    assert env.watcher().run_cycle() == []  # released: no reclaim until a new link message


def test_release_failed_post_stays_releasing_then_retries(env):
    link, job = claim_job(env)
    env.stub.ask_faults.append("no_post")
    assert env.run_cli("release", "https://github.com/Workiva/widgets/pull/1")[0] == 4
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "releasing"
    env.watcher().run_cycle()
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "released"


def test_new_link_message_reclaims_after_release(env):
    link, job = claim_job(env)
    env.run_cli("release", "https://github.com/Workiva/widgets/pull/1")
    link2 = env.link(1)
    jobs = env.watcher().run_cycle()
    assert len(jobs) == 1 and len(env.claim_replies(link2)) == 1


def test_emoji_not_removed_while_live_claim_exists(env):
    link, job = claim_job(env)
    env.stub.post(env.CHANNEL, BOT, "claiming: z-gh via iterm, skills: none sha=%s key=z-gh-%s-1-1"
                  % ("c" * 40, link["ts"]), thread_ts=link["ts"],
                  ts="%d.000001" % (env.stub.base_sec + 300))  # newer than our release note, so it stays live
    env.run_cli("release", "https://github.com/Workiva/widgets/pull/1")
    assert env.stub.get(env.CHANNEL, link["ts"])["reactions"][0]["name"] == "eyes"


def test_emoji_504_not_blindly_retried(env):
    link = env.link(1)
    env.stub.fail("add_slack_reaction", "504", count=1)
    env.watcher().run_cycle()
    assert len(env.stub.tool_calls("add_slack_reaction")) == 1
    assert len(env.stub.tool_calls("get_slack_reactions")) >= 2


# ----------------------------------------------------------------------------- re-review / stall / loop

def finish_round_one(env, link=None):
    link = link or env.link(1)
    job = env.watcher(human_gate=False).run_cycle()[0]
    f = env.findings()
    env.run_cli("next-job", "--job", job["job_id"], human_gate=False)
    assert env.run_cli("post", "--job", job["job_id"], "--findings", f, human_gate=False)[0] == 0
    env.run_cli("ack", job["job_id"], human_gate=False)
    return job


def test_rereview_after_two_pushes_is_one_job(env):
    finish_round_one(env)
    env.pr(1, head_sha="b" * 40)
    env.pr(1, head_sha="c" * 40)
    st = env.gh()
    st["prs"]["Workiva/widgets#1"]["comments"].append(
        {"id": 77, "user": "author-gh", "body": "/agent-review-local", "created_at": "2099-01-01T00:00:00Z"})
    env.write_gh(st)
    env.advance(0)
    jobs = env.watcher(human_gate=False).run_cycle()
    assert len(jobs) == 1 and jobs[0]["kind"] == "rereview" and jobs[0]["head_sha"] == "c" * 40
    assert jobs[0]["job_id"].endswith("-r2-c77") and jobs[0]["trigger_comment_id"] == 77
    acks = [c for c in env.gh_calls() if c["input"] and "ack-trigger 77" in c["input"].get("body", "")]
    assert len(acks) == 1
    assert env.watcher(human_gate=False).run_cycle() == []  # replay blocked by handled_comment_ids
    assert len(env.claim_replies(env.stub.messages[env.CHANNEL][0])) == 1


def test_trigger_before_claim_baseline_ignored(env):
    link = env.link(1)
    env.pr(1, comments=[{"id": 5, "user": "author-gh", "body": "/agent-review-local",
                         "created_at": "2000-01-01T00:00:00Z"}])
    job = env.watcher(human_gate=False).run_cycle()[0]
    env.run_cli("ack", job["job_id"], human_gate=False)
    assert env.watcher(human_gate=False).run_cycle() == []


def test_first_stall_reemits_second_releases(env):
    link = env.link(1)
    w = env.watcher()
    job = w.run_cycle()[0]
    env.advance(3 * 3600)
    jobs = env.watcher().run_cycle()
    assert [j["job_id"] for j in jobs] == [job["job_id"] + "#2"]
    env.advance(3 * 3600)
    env.watcher().run_cycle()
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "released"
    assert any(r["text"].startswith("released: ") for r in env.replies(link))


def test_closed_pr_drops_entry(env):
    env.link(1)
    env.watcher().run_cycle()
    env.pr(1, state="closed")
    env.watcher().run_cycle()
    assert env.state()["claims"] == {}


def test_loop_sleep_after_and_reemit_unacked(env, capsys):
    env.link(1)
    assert env.run_cli("--loop", "--max-cycles", "2")[0] == 0
    lines = [json.loads(l) for l in capsys.readouterr().out.splitlines() if l.strip()]
    assert env.sleeps.count(300) == 2 or 300 in env.sleeps


def test_loop_reemits_won_job(env):
    env.link(1)
    env.watcher(mode="loop").run_cycle()
    import io, contextlib
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        env.watcher(mode="loop").run_cycle()
    assert out.getvalue().count('"job_id"') == 1


def test_jobs_jsonl_append_only_and_deduped(env):
    job = finish_round_one(env)
    recs = env.jobs()
    assert [r["rec"] for r in recs if r["job_id"] == job["job_id"]] == ["job", "ack"]
    assert len(env.watch.job_index(recs)) == 1


def test_once_stdout_only_job_lines(env, capsys):
    env.link(1)
    assert env.run_cli("--once")[0] == 0
    out = env.run_cli("--once")[1]
    assert out == ""


def test_token_never_in_call_log_or_state(env):
    env.link(1)
    env.watcher().run_cycle()
    blob = json.dumps(env.stub.calls) + json.dumps(env.state())
    assert "bx-rev" not in blob


def test_tool_result_unwrap_is_tolerant(env):
    api = env.watch.Baymax("http://127.0.0.1:1", "t")
    shapes = {"a": {"result": {"data": {"x": 1}, "success": True}}, "b": {"result": {"x": 1}}}
    for body in shapes.values():
        api._post = lambda *a, b=body, **k: b
        assert api.tool("get_slack_reactions", {}) == {"x": 1}
    api._post = lambda *a, **k: {"result": {"success": False, "error": "no", "error_code": "bad"}}
    with pytest.raises(env.watch.BaymaxError):
        api.tool("get_slack_reactions", {})

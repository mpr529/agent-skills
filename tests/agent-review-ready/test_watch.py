"""Offline tests for agent-review-ready's watch.py (local Slack stub, PATH stub for gh, no network).

Run: python3 -m pytest tests/agent-review-ready -q   (from the repo root)
"""
import json
import os
import subprocess
import sys
import time

import pytest

from conftest import FILES, SCRIPT, load_watch

W = load_watch()

GATE_POST = {"when_text": "^agent-review-ready gate:", "channel_prefix": "D", "user": "UREV", "reply": "post"}


def gate_rule(user, reply):
    return dict(GATE_POST, user=user, reply=reply)


def one_job(env, w=None, n=1, **linkkw):
    """Link PR n, run one cycle, return (watcher, message, job)."""
    w = w or env.watcher()
    msg = env.link(n, **linkkw)
    jobs = w.run_cycle()
    assert len(jobs) == 1, jobs
    return w, msg, jobs[0]


def main(env, *argv):
    return env.watch.main(list(argv))


def cmd(env, name, *argv, config=None):
    return main(env, *argv, "--config", config or env.config(name="rev"))


def posts(env, channel_prefix=None):
    return [c for c in env.stub.calls_to("chat.postMessage")
            if channel_prefix is None or c["params"]["channel"].startswith(channel_prefix)]


# ----------------------------------------------------------------------------- claim basics

def test_claim_emits_job_and_marks_everything(env, capsys):
    msg = env.link(1)
    w = env.watcher()
    w.run_cycle()
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    job = json.loads(lines[0])
    replies = env.claim_replies(msg)
    assert [r["text"] for r in replies] == ["claiming: <@UREV> via iterm, skills: stub-review"]
    assert [(r["name"], r["users"]) for r in env.stub.get("C1", msg["ts"])["reactions"]] == [("eyes", ["UREV"])]
    assert job["job_id"] == "Workiva-widgets-1-%s-r1" % replies[0]["ts"]
    assert job["kind"] == "review" and job["repo"] == "Workiva/widgets" and job["number"] == 1
    assert job["claim_ts"] == replies[0]["ts"] and job["thread_ts"] == msg["ts"]
    assert job["review_skills"] == ["stub-review"] and job["human_gate"] is True
    assert job["head_sha"] == "a" * 40 and job["reviewer_slack_id"] == "UREV"
    assert job["bundle_dir"].endswith(os.path.join("jobs", job["job_id"]))
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "reviewing"
    assert env.sleeps == [20]


def test_once_job_marked_reviewing_and_not_reemitted(env, capsys):
    w, _, job = one_job(env)
    capsys.readouterr()
    assert [e["status"] for e in env.jobs()] == ["reviewing"]
    assert w.run_cycle() == []
    assert capsys.readouterr().out == ""
    assert len(env.jobs()) == 1


def test_multi_link_one_settle_and_two_jobs(env):
    env.pr(2)
    msg = env.link(text="<https://github.com/Workiva/widgets/pull/1> and <https://github.com/Workiva/widgets/pull/2>")
    w = env.watcher()
    jobs = w.run_cycle()
    assert sorted(j["number"] for j in jobs) == [1, 2]
    assert len(env.claim_replies(msg)) == 2
    assert env.sleeps == [20]


def test_partial_closure_claims_only_open(env):
    env.pr(2, state="closed")
    msg = env.link(text="<https://github.com/Workiva/widgets/pull/1> <https://github.com/Workiva/widgets/pull/2>")
    jobs = env.watcher().run_cycle()
    assert [j["number"] for j in jobs] == [1]
    assert len(env.claim_replies(msg)) == 1


def test_partial_failure_other_prs_still_claim(env):
    env.pr(2, http_error=500)
    env.link(text="<https://github.com/Workiva/widgets/pull/2> <https://github.com/Workiva/widgets/pull/1>")
    jobs = env.watcher().run_cycle()
    assert [j["number"] for j in jobs] == [1]


def _skip_cases():
    def ghe(env):
        return env.link(text="https://ghe.corp.example/Workiva/widgets/pull/1")

    def other_repo(env):
        env.pr(3, repo="Other/thing")
        return env.link(3, repo="Other/thing")

    def not_pr(env):
        return env.link(text="https://github.com/Workiva/widgets/issues/1")

    def in_thread(env):
        parent = env.stub.post("C1", "UAUTH", "no link here")
        return env.stub.post("C1", "UAUTH", "see https://github.com/Workiva/widgets/pull/1", thread_ts=parent["ts"])

    def draft(env):
        env.pr(1, draft=True)
        return env.link(1)

    def fork(env):
        env.pr(1, head_repo="someone/widgets")
        return env.link(1)

    def closed(env):
        env.pr(1, state="closed")
        return env.link(1)

    def merged(env):
        env.pr(1, merged=True, state="closed")
        return env.link(1)

    def not_found(env):
        env.pr(1, http_error=404)
        return env.link(1)

    def forbidden(env):
        env.pr(1, http_error=403)
        return env.link(1)

    def own_message(env):
        return env.link(1, user="UREV")

    def own_pr(env):
        env.pr(1, author="rev-gh")
        return env.link(1)

    def edited(env):
        return env.link(1, edited={"user": "UAUTH", "ts": "1.0"})

    def emoji_only(env):
        msg = env.link(1)
        env.stub.react("C1", msg["ts"], "eyes", "UX")
        return msg

    def claimed_elsewhere(env):
        msg = env.link(1)
        env.stub.post("C1", "UREV2", "claiming: <@UREV2> via zellij, skills: none", thread_ts=msg["ts"])
        return msg
    return [ghe, other_repo, not_pr, in_thread, draft, fork, closed, merged, not_found, forbidden, own_message,
            own_pr, edited, emoji_only, claimed_elsewhere]


@pytest.mark.parametrize("setup", _skip_cases(), ids=lambda f: f.__name__)
def test_skipped_without_claim(env, setup):
    msg = setup(env)
    jobs = env.watcher().run_cycle()
    assert jobs == []
    assert posts(env) == []
    assert env.stub.calls_to("reactions.add") == []
    assert env.reviews_posted() == []
    assert [r for r in env.replies(msg) if r["user"] == "UREV"] == []


def test_edited_message_still_handled_when_pr_in_state(env):
    w, msg, job = one_job(env)
    env.stub.get("C1", msg["ts"])["edited"] = {"user": "UAUTH", "ts": "1.0"}
    assert w.run_cycle() == []
    assert len(env.claim_replies(msg)) == 1


def test_second_message_for_same_pr_skipped(env, capsys):
    w, msg, job = one_job(env)
    env.link(1)
    capsys.readouterr()
    assert w.run_cycle() == []
    assert len(posts(env)) == 1
    assert "already has a claim entry" in capsys.readouterr().err


# ----------------------------------------------------------------------------- claim grammar / spoofing

@pytest.mark.parametrize("text,ok", [
    ("claiming: <@UREV> via iterm, skills: a-b,c", True),
    ("claiming: <@UREV> via zellij, skills: none", True),
    ("claiming: <@UREV> via cursor, skills: a", False),
    ("claiming: <@UREV> via iterm, skills: A", False),
    ("claiming: <@urev> via iterm, skills: a", False),
    ("claiming: <@UREV> via iterm, skills: ", False),
    ("claiming: <@UREV> via iterm, skills: a,", False),
    ("claiming: <@UREV> via iterm, skills: a b", False),
    ("claiming: <@UREV> via iterm, skills: a extra", False),
    ("released", False),
])
def test_claim_grammar(env, text, ok):
    assert bool(env.watch.CLAIM_RE.match(text)) is ok


def test_empty_review_skills_writes_none(env):
    w = env.watcher(review_skills=[])
    assert w.cfg.claim_text() == "claiming: <@UREV> via iterm, skills: none"
    msg = env.link(1)
    w.run_cycle()
    assert env.claim_replies(msg)[0]["text"].endswith("skills: none")


def test_spoofed_and_nonmember_claims_ignored(env):
    msg = env.link(1)
    env.stub.post("C1", "UAUTH", "claiming: <@UREV2> via iterm, skills: none", thread_ts=msg["ts"])  # forged author
    env.stub.post("C1", "UX", "claiming: <@UX> via iterm, skills: none", thread_ts=msg["ts"])  # not a member
    jobs = env.watcher().run_cycle()
    assert len(jobs) == 1  # forged and non-member replies never block the claim


def test_earliest_claim_reply_wins_and_loser_yields(env):
    msg = env.link(1)
    w = env.watcher()
    w.reset_cycle()
    # an earlier valid claim by another member appears (ts before ours)
    env.stub.post("C1", "UREV2", "claiming: <@UREV2> via zellij, skills: none", thread_ts=msg["ts"],
                  ts=env.earlier_ts())
    # emoji by someone else does not matter once a claim reply exists; we see the claim and skip
    assert w.run_cycle() == []
    assert len(env.claim_replies(msg)) == 1


# ----------------------------------------------------------------------------- races

def test_interleaved_watchers_one_winner(env):
    msg = env.link(1)
    w1, w2 = env.watcher("rev"), env.watcher("rev2")
    for w in (w1, w2):
        w.reset_cycle()
    w1.scan()
    w2.thread = lambda *a, **k: []  # w2 read the thread before w1's reply landed
    w2.scan()
    del w2.thread
    assert len(env.claim_replies(msg)) == 2
    w1.resolve()
    w2.resolve()
    assert [j["job"]["reviewer_slack_id"] for j in env.jobs("rev")] == ["UREV"]
    assert env.jobs("rev2") == []
    assert "Workiva/widgets#1" not in env.state("rev2")["claims"]
    remaining = env.claim_replies(msg)
    assert [r["user"] for r in remaining] == ["UREV"]  # loser deleted its own reply
    emoji = env.stub.get("C1", msg["ts"])["reactions"]
    assert emoji == [{"name": "eyes", "users": ["UREV"], "count": 1}]
    assert env.stub.calls_to("reactions.remove") == []  # loser never added the emoji, so never removed it


def test_late_earlier_reply_makes_next_job_yield(env, capsys):
    msg = env.link(1)
    w = env.watcher(mode="loop")
    jobs = w.run_cycle()
    assert len(jobs) == 1
    capsys.readouterr()
    env.stub.post("C1", "UREV2", "claiming: <@UREV2> via zellij, skills: none", thread_ts=msg["ts"],
                  ts=env.earlier_ts())
    assert cmd(env, "rev", "next-job") == 6
    assert capsys.readouterr().out.strip() == "yielded"
    assert "Workiva/widgets#1" not in env.state()["claims"]
    assert env.jobs() == []
    assert [r["user"] for r in env.claim_replies(msg)] == ["UREV2"]
    assert env.stub.get("C1", msg["ts"]).get("reactions", []) == []  # we added the emoji, we removed it


def test_late_earlier_reply_makes_post_yield(env, capsys):
    w, msg, job = one_job(env, env.watcher(human_gate=False))
    env.stub.post("C1", "UREV2", "claiming: <@UREV2> via zellij, skills: none", thread_ts=msg["ts"],
                  ts=env.earlier_ts())
    capsys.readouterr()
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", env.findings(),
               config=env.config(human_gate=False)) == 6
    assert capsys.readouterr().out.strip() == "yielded"
    assert env.reviews_posted() == []


def test_both_dropped_race_reclaims_next_cycle(env):
    msg = env.link(1)
    w1, w2 = env.watcher("rev"), env.watcher("rev2")
    for w in (w1, w2):
        w.reset_cycle()
        w.scan()
    w2.resolve()  # sees rev's earlier reply, yields (deletes its own)
    first = [r for r in env.claim_replies(msg) if r["user"] == "UREV"][0]
    env.stub.messages["C1"].remove(first)  # earlier reply deleted before rev re-reads
    w1.resolve()
    assert "Workiva/widgets#1" not in env.state("rev")["claims"]
    assert len(w1.run_cycle()) == 1  # re-claimed on the next cycle


def test_crash_after_claim_reply_recovers(env):
    msg = env.link(1)
    w = env.watcher()
    w.reset_cycle()
    w.scan()  # reply posted, entry 'claiming', process "crashes" before resolve
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "claiming"
    jobs = env.watcher().run_cycle()
    assert len(jobs) == 1 and len(env.claim_replies(msg)) == 1


def test_rate_limit_mid_claims_leaves_claiming_and_recovers(env):
    env.pr(2)
    msg = env.link(text="<https://github.com/Workiva/widgets/pull/1> <https://github.com/Workiva/widgets/pull/2>")
    env.stub.fail("chat.postMessage", "429", skip=1)
    w = env.watcher()
    with pytest.raises(env.watch.RateLimited):
        w.run_cycle()
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "claiming"
    jobs = w.run_cycle()
    assert sorted(j["number"] for j in jobs) == [1, 2]
    assert len(env.claim_replies(msg)) == 2


def test_membership_read_once_across_pages(env):
    env.stub.page_size = 1
    env.pr(2)
    for n in (1, 2):
        m = env.link(n)
        env.stub.post("C1", "UREV2", "claiming: <@UREV2> via zellij, skills: none", thread_ts=m["ts"])
    env.watcher().run_cycle()
    assert len(env.stub.calls_to("conversations.members")) == 3  # one fetch of three one-item pages


def test_history_pagination_and_budget(env):
    env.stub.page_size = 1
    env.pr(2)
    env.pr(3)
    for n in (1, 2, 3):
        env.link(n)
    w = env.watcher(max_messages_per_cycle=1)
    assert [j["number"] for j in w.run_cycle()] == [3]  # newest first
    assert [j["number"] for j in w.run_cycle()] == [2]  # handled messages cost nothing; older ones are reached
    assert [j["number"] for j in w.run_cycle()] == [1]
    assert len(env.stub.calls_to("conversations.history")) >= 6  # multi-page every cycle


# ----------------------------------------------------------------------------- release / yield / deletion

def test_release_deletes_reply_removes_emoji_and_allows_other_claim(env):
    w, msg, job = one_job(env)
    assert cmd(env, "rev", "release", "https://github.com/Workiva/widgets/pull/1") == 0
    assert env.claim_replies(msg) == []
    assert env.stub.get("C1", msg["ts"])["reactions"] == []
    claim = env.state()["claims"]["Workiva/widgets#1"]
    assert claim["status"] == "released"
    assert env.jobs() == []
    assert len(env.watcher("rev2").run_cycle()) == 1  # another watcher can claim; no matching reply remained


def test_release_not_reclaimed_by_self_until_new_link(env):
    w, msg, job = one_job(env)
    cmd(env, "rev", "release", "https://github.com/Workiva/widgets/pull/1")
    assert w.run_cycle() == []
    assert posts(env)[-1]["params"]["text"].startswith("claiming:")  # no new claim reply since release
    n = len(posts(env))
    env.link(1)  # author reposts the link
    jobs = w.run_cycle()
    assert len(jobs) == 1 and len(posts(env)) == n + 1
    assert jobs[0]["job_id"].endswith("-r1")


def test_release_delete_failure_updates_to_released(env):
    w, msg, job = one_job(env)
    env.stub.fail("chat.delete", "cant_delete_message")
    cmd(env, "rev", "release", "https://github.com/Workiva/widgets/pull/1")
    assert [r["text"] for r in env.replies(msg) if r["user"] == "UREV"] == ["released"]
    assert env.claim_replies(msg) == []
    assert len(env.watcher("rev2").run_cycle()) == 1


def test_release_unknown_and_repeated(env):
    assert cmd(env, "rev", "release", "https://github.com/Workiva/widgets/pull/9") == 1
    one_job(env)
    assert cmd(env, "rev", "release", "https://github.com/Workiva/widgets/pull/1") == 0
    n = len(env.stub.calls)
    assert cmd(env, "rev", "release", "https://github.com/Workiva/widgets/pull/1") == 0
    assert len(env.stub.calls) == n


def test_only_recorded_own_reply_is_deleted_and_preexisting_emoji_untouched(env):
    w, msg, job = one_job(env)
    other = env.stub.post("C1", "UREV2", "hello", thread_ts=msg["ts"])
    st = env.state()
    st["claims"]["Workiva/widgets#1"]["emoji_added"] = False
    env.watch.Store(env.watcher().cfg.state_dir).update(lambda s, j: s.update(st))
    cmd(env, "rev", "release", "https://github.com/Workiva/widgets/pull/1")
    assert env.stub.get("C1", other["ts"]) is not None
    assert env.stub.get("C1", msg["ts"])["reactions"][0]["users"] == ["UREV"]  # emoji_added false: left alone
    assert env.stub.calls_to("reactions.remove") == []
    assert [c["params"]["ts"] for c in env.stub.calls_to("chat.delete")] == [job["claim_ts"]]


# ----------------------------------------------------------------------------- gate

def setup_gate(env, rules=None, **over):
    env.stub.auto_replies = rules if rules is not None else [GATE_POST]
    w, msg, job = one_job(env, env.watcher(**over))
    return w, msg, job, env.findings()


def test_gate_dm_post_outcome_and_notice(env, capsys):
    w, msg, job, f = setup_gate(env)
    assert cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == "post"
    dm = [c for c in posts(env, "D")][0]["params"]["text"]
    assert job["job_id"] in dm and "review body" in dm and "Handle errors" in dm and job["pr_url"] in dm
    notice = [r for r in env.replies(msg) if "gate pending" in r["text"]]
    assert len(notice) == 1 and "<@UREV>" in notice[0]["text"] and job["job_id"] in notice[0]["text"]
    pg = env.state()["claims"]["Workiva/widgets#1"]["pending_gate"]
    assert pg["outcome"] == "post" and env.state()["claims"]["Workiva/widgets#1"]["status"] == "gated"
    # rerun re-prints the recorded outcome, no second DM
    assert cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == "post"
    assert len(posts(env, "D")) == 1


def test_gate_ignores_other_users_and_typos_reasks(env, capsys):
    rules = [gate_rule("UAUTH", "post"), gate_rule("UREV", "ok go"), gate_rule("UREV", "discard")]
    w, msg, job, f = setup_gate(env, rules)
    assert cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == "discard"
    reasks = [c["params"]["text"] for c in posts(env, "D") if c["params"]["text"] == "Reply post or discard"]
    assert len(reasks) == 1  # typo re-asked once; author's `post` ignored; own re-ask never parsed
    state = env.state()["claims"]["Workiva/widgets#1"]
    assert state["status"] == "done" and state["rounds"][0]["outcome"] == "discard"
    assert [r for r in env.replies(msg) if "discard" in r["text"] and "nothing was posted" in r["text"]]


def test_gate_post_requires_exact_lowercase_trimmed(env, capsys):
    rules = [gate_rule("UREV", "Post"), gate_rule("UREV", "  post \n")]
    w, msg, job, f = setup_gate(env, rules)
    cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f)
    assert capsys.readouterr().out.strip().splitlines()[-1] == "post"
    assert len([c for c in posts(env, "D") if c["params"]["text"] == "Reply post or discard"]) == 1


def test_gate_timeout_prints_timeout(env, capsys, monkeypatch):
    monkeypatch.setattr(env.watch, "GATE_POLL_SECONDS", 1800)
    w, msg, job, f = setup_gate(env, [], gate_timeout_hours=1)
    assert cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f,
               config=env.config(gate_timeout_hours=1)) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == "timeout"
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "done"


def test_gate_transient_errors_keep_waiting(env, capsys):
    w, msg, job, f = setup_gate(env)
    env.stub.fail("conversations.replies", "429", count=2)
    env.stub.fail("conversations.replies", "500", count=4)
    assert cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == "post"


def test_gate_invalid_auth_exits_2_and_resumes_without_second_dm(env, capsys):
    w, msg, job, f = setup_gate(env)
    env.stub.fail("conversations.replies", "invalid_auth")
    assert cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f) == 2
    pg = env.state()["claims"]["Workiva/widgets#1"]["pending_gate"]
    assert pg and pg["outcome"] is None and pg["dm_ts"]
    assert cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f) == 0
    assert len(posts(env, "D")) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == "post"


def _crash_state(env, job, f, with_dm):
    import hashlib
    cfg = env.watcher().cfg
    digest = hashlib.sha512(open(f, "rb").read()).hexdigest()

    def fn(state, jobs):
        c = state["claims"]["Workiva/widgets#1"]
        c["status"] = "gated"
        c["pending_gate"] = {"job_id": job["job_id"], "dm_pending": True, "dm_ts": None, "dm_channel": None,
                             "outcome": None, "findings_path": os.path.realpath(f), "digest": digest,
                             "started_at": env.watch.now(), "own_ts": [], "seen_ts": [], "notice_ts": None}
    env.watch.Store(cfg.state_dir).update(fn)
    if with_dm:
        env.stub.post("DUREV", "UREV", "agent-review-ready gate: %s\nold" % job["job_id"])


def test_gate_crash_after_dm_finds_existing_dm(env, capsys):
    w, msg, job, f = setup_gate(env, [])
    _crash_state(env, job, f, True)
    env.stub.post("DUREV", "UREV", "post", thread_ts=env.stub.messages["DUREV"][0]["ts"])
    assert cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f) == 0
    assert posts(env, "D") == []  # adopted the existing DM, sent nothing
    assert capsys.readouterr().out.strip().splitlines()[-1] == "post"


def test_gate_dm_pending_without_dm_sends_new(env, capsys):
    w, msg, job, f = setup_gate(env)
    _crash_state(env, job, f, False)
    assert cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f) == 0
    assert len(posts(env, "D")) == 1


def test_gate_findings_mismatch_exits_1(env):
    w, msg, job, f = setup_gate(env)
    cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f)
    other = env.findings(body="different")
    assert cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", other) == 1


def test_gate_long_body_chunked_in_order(env, capsys):
    body = "\n".join("line %04d %s" % (i, "x" * 60) for i in range(200))
    env.stub.auto_replies = [GATE_POST]
    w, msg, job = one_job(env)
    f = env.findings(body=body)
    cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f)
    dm = [c["params"] for c in posts(env, "D")]
    parent = dm[0]["text"]
    chunks = [p["text"] for p in dm[1:] if p["text"].startswith("part ")]
    assert len(chunks) > 1 and all(len(c) <= env.watch.GATE_CHUNK for c in chunks)
    assert [c.split("\n", 1)[0] for c in chunks] == ["part %d/%d" % (i, len(chunks)) for i in range(1, len(chunks) + 1)]
    joined = "".join(c.split("\n", 1)[1] for c in chunks)
    data = json.load(open(f))
    assert joined == env.watch.render_gate_text(job["job_id"], job["pr_url"], data["body"], data["findings"])
    assert job["job_id"] in parent
    assert capsys.readouterr().out.strip().splitlines()[-1] == "post"


def test_split_chunks_concatenates_exactly(env):
    text = "".join("row %d\n" % i for i in range(300)) + "z" * 5000
    chunks = env.watch.split_chunks(text, 500)
    assert "".join(chunks) == text and all(len(c) <= 500 for c in chunks)


def test_orphan_expired_gate_posts_only_a_thread_note(env):
    w, msg, job, f = setup_gate(env, [])
    env.stub.auto_replies = []
    # DM the gate, then abandon it (agent gone): write pending_gate directly as gate-wait would
    _crash_state(env, job, f, False)
    env.watch.Store(w.cfg.state_dir).update(
        lambda s, j: s["claims"]["Workiva/widgets#1"]["pending_gate"].update(dm_pending=False))
    env.advance(25 * 3600)
    n_gh = len(env.reviews_posted())
    w.run_cycle()
    claim = env.state()["claims"]["Workiva/widgets#1"]
    assert claim["status"] == "done" and claim["rounds"][-1]["outcome"] == "timeout"
    assert [r for r in env.replies(msg) if "expired" in r["text"]]
    assert len(env.reviews_posted()) == n_gh == 0


def test_gate_claim_never_stall_released_before_gate_timeout(env):
    w, msg, job, f = setup_gate(env, [])
    _crash_state(env, job, f, False)
    env.watch.Store(w.cfg.state_dir).update(
        lambda s, j: s["claims"]["Workiva/widgets#1"]["pending_gate"].update(dm_pending=False))
    env.advance(3 * 3600)
    assert w.run_cycle() == []
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "gated"


# ----------------------------------------------------------------------------- post

def approve(env, job, f):
    env.watch.Store(env.watcher().cfg.state_dir)  # noqa
    assert cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f) == 0


def test_post_one_review_call_with_commit_and_inline_comments(env, capsys):
    w, msg, job, f = setup_gate(env)
    approve(env, job, f)
    capsys.readouterr()
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 0
    out = capsys.readouterr().out.strip()
    assert out == "https://github.com/Workiva/widgets/pull/1#pullrequestreview-1"
    calls = env.reviews_posted()
    assert len(calls) == 1 and "pr" not in calls[0]["args"][:2]
    payload = calls[0]["input"]
    assert payload["event"] == "COMMENT" and payload["commit_id"] == "a" * 40
    assert payload["comments"] == [{"path": "src/a.py", "line": 2, "side": "RIGHT", "body": "[minor] Handle errors"}]
    claim = env.state()["claims"]["Workiva/widgets#1"]
    assert claim["status"] == "done" and claim["rounds"][0]["outcome"] == "posted"
    assert [r for r in env.replies(msg) if "posted review" in r["text"]]


def test_post_refused_without_gate_pass(env):
    w, msg, job, f = setup_gate(env)
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 5
    assert env.reviews_posted() == []


def test_post_refused_after_discard_and_timeout_and_changed_findings(env):
    w, msg, job, f = setup_gate(env, [gate_rule("UREV", "discard")])
    approve(env, job, f)
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 5
    env.watch.Store(w.cfg.state_dir).update(
        lambda s, j: s["claims"]["Workiva/widgets#1"]["pending_gate"].update(outcome="timeout"))
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 5
    env.watch.Store(w.cfg.state_dir).update(
        lambda s, j: s["claims"]["Workiva/widgets#1"]["pending_gate"].update(outcome="post"))
    changed = env.findings(body="edited after approval")
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", changed) == 5
    assert env.reviews_posted() == []


def test_post_human_gate_false_posts_without_gate(env, capsys):
    w, msg, job = one_job(env, env.watcher(human_gate=False))
    f = env.findings()
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f, config=env.config(human_gate=False)) == 0
    assert len(env.reviews_posted()) == 1


def test_human_gate_comes_from_config_not_job_line(env, capsys):
    w, msg, job = one_job(env)  # config human_gate default true
    entries = env.jobs()
    entries[0]["job"]["human_gate"] = False
    path = os.path.join(w.cfg.state_dir, "jobs.jsonl")
    open(path, "w").write(json.dumps(entries[0]) + "\n")
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", env.findings()) == 5


def test_post_notes_stale_head(env):
    w, msg, job, f = setup_gate(env)
    approve(env, job, f)
    env.pr(1, head_sha="b" * 40)
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 0
    payload = env.reviews_posted()[0]["input"]
    assert "reviewed " + "a" * 40 in payload["body"] and payload["commit_id"] == "a" * 40


def test_post_422_falls_back_to_body_only(env, capsys):
    w, msg, job, f = setup_gate(env)
    approve(env, job, f)
    st = env.gh()
    st["post_422"] = True
    env.write_gh(st)
    capsys.readouterr()
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 0
    last = env.reviews_posted()[-1]["input"]
    assert "comments" not in last and "src/a.py:2" in last["body"]
    assert capsys.readouterr().out.strip().endswith("pullrequestreview-1")


def test_post_retries_exhausted_exit_7_even_with_slack_auth_error(env, capsys):
    w, msg, job, f = setup_gate(env)
    approve(env, job, f)
    st = env.gh()
    st["post_failures"] = 99
    env.write_gh(st)
    env.stub.fail("conversations.open", "invalid_auth")
    capsys.readouterr()
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 7
    assert capsys.readouterr().out.strip() == "post_failed"
    assert len(env.reviews_posted()) == 3
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "post_failed"


def test_post_slack_auth_error_after_success_exits_2_and_prints_url(env, capsys):
    w, msg, job, f = setup_gate(env)
    approve(env, job, f)
    capsys.readouterr()
    env.stub.fail("chat.postMessage", "invalid_auth")
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 2
    assert "pullrequestreview-1" in capsys.readouterr().out
    n = len(env.reviews_posted())
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 0  # safe to retry
    assert len(env.reviews_posted()) == n


def test_post_slack_transient_notice_failure_keeps_exit_0(env):
    w, msg, job, f = setup_gate(env)
    approve(env, job, f)
    env.stub.fail("chat.postMessage", "429")
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 0


def test_post_lost_response_adopts_existing_review(env, capsys):
    w, msg, job, f = setup_gate(env)
    approve(env, job, f)
    st = env.gh()
    st["lose_response"] = True
    env.write_gh(st)
    capsys.readouterr()
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 0
    assert len(env.pr_state(1)["reviews"]) == 1
    assert capsys.readouterr().out.strip().endswith("pullrequestreview-1")


def test_post_rerun_after_crash_posts_nothing(env, capsys):
    w, msg, job, f = setup_gate(env)
    approve(env, job, f)
    env.pr(1, reviews=[{"id": 9, "user": {"login": "rev-gh"}, "commit_id": "a" * 40, "state": "COMMENTED",
                        "body": "x\n" + W.review_marker(job["job_id"]),
                        "html_url": "https://github.com/Workiva/widgets/pull/1#pullrequestreview-9"}])
    capsys.readouterr()
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 0
    assert capsys.readouterr().out.strip().endswith("pullrequestreview-9")
    assert env.reviews_posted() == []


def test_post_ignores_manual_review_by_same_login(env, capsys):
    w, msg, job, f = setup_gate(env)
    approve(env, job, f)
    env.pr(1, reviews=[{"id": 9, "user": {"login": "rev-gh"}, "commit_id": "a" * 40, "state": "COMMENTED",
                        "body": "my own manual review",
                        "html_url": "https://github.com/Workiva/widgets/pull/1#pullrequestreview-9"}])
    capsys.readouterr()
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 0
    assert not capsys.readouterr().out.strip().endswith("pullrequestreview-9")
    body = env.pr_state(1)["reviews"][-1].get("body", "")
    assert "Agent-generated review" in body and W.review_marker(job["job_id"]) in body


def test_unknown_job_ids_exit_1(env):
    f = env.findings()
    for argv in (["heartbeat", "nope"], ["ack", "nope"], ["prepare-diff", "--job", "nope"],
                 ["gate-wait", "--job", "nope", "--findings", f], ["post", "--job", "nope", "--findings", f]):
        assert cmd(env, "rev", *argv) == 1


# ----------------------------------------------------------------------------- re-review triggers

def finish_round(env, w, job, name="rev", **over):
    f = env.findings()
    assert cmd(env, name, "post", "--job", job["job_id"], "--findings", f, config=env.config(name, human_gate=False,
                                                                                          **over)) == 0
    assert cmd(env, name, "ack", job["job_id"], config=env.config(name, human_gate=False, **over)) == 0


def comment(env, cid, body="/agent-review-local", user="author-gh", created="2099-01-01T00:00:00Z"):
    st = env.gh()
    st["prs"]["Workiva/widgets#1"]["comments"].append({"id": cid, "user": user, "body": body, "created_at": created})
    env.write_gh(st)


def rereview_setup(env, **over):
    w = env.watcher(human_gate=False, **over)
    w, msg, job = one_job(env, w)
    finish_round(env, w, job, **over)
    return w, msg, job


def test_trigger_creates_rereview_and_acks_once(env):
    w, msg, job = rereview_setup(env)
    comment(env, 77)
    jobs = w.run_cycle()
    assert len(jobs) == 1 and jobs[0]["kind"] == "rereview" and jobs[0]["trigger_comment_id"] == 77
    assert jobs[0]["job_id"] == "Workiva-widgets-1-%s-r2-c77" % job["claim_ts"]
    acks = [c["body"] for c in env.pr_state(1)["comments"] if c["body"].startswith("agent-review-local ack")]
    assert acks == ["agent-review-local ack-trigger 77"]
    assert w.run_cycle() == []  # deduped
    assert 77 in env.state()["claims"]["Workiva/widgets#1"]["handled_comment_ids"]


@pytest.mark.parametrize("body,user", [
    ("/agent-review-local please", "author-gh"), ("please /agent-review-local", "author-gh"),
    ("/AGENT-REVIEW-LOCAL", "author-gh"), ("/agent-review-local", "someone-else"),
    ("/agent-review-local", "rev-gh")])
def test_trigger_must_match_exactly_and_be_from_pr_author(env, body, user):
    w, msg, job = rereview_setup(env)
    comment(env, 78, body=body, user=user)
    assert w.run_cycle() == []


def test_trigger_first_line_trimmed_matches(env):
    w, msg, job = rereview_setup(env)
    comment(env, 79, body="  /agent-review-local  \nplease focus on tests")
    assert len(w.run_cycle()) == 1


def test_pushes_without_trigger_ignored(env):
    w, msg, job = rereview_setup(env)
    env.pr(1, head_sha="c" * 40)
    assert w.run_cycle() == []


def test_two_triggers_coalesce_into_one_job_and_two_acks(env):
    w, msg, job = rereview_setup(env)
    comment(env, 80)
    comment(env, 81)
    jobs = w.run_cycle()
    assert len(jobs) == 1 and jobs[0]["trigger_comment_id"] == 81 and jobs[0]["job_id"].endswith("-r2-c81")
    acks = sorted(c["body"] for c in env.pr_state(1)["comments"] if "ack-trigger" in c["body"])
    assert acks == ["agent-review-local ack-trigger 80", "agent-review-local ack-trigger 81"]
    assert env.state()["claims"]["Workiva/widgets#1"]["handled_comment_ids"] == [80, 81]


def test_trigger_during_review_queues_one_rereview_after(env):
    w, msg, job = one_job(env, env.watcher(human_gate=False))
    comment(env, 90)
    assert w.run_cycle() == []  # review still running
    finish_round(env, w, job)
    jobs = w.run_cycle()
    assert len(jobs) == 1 and jobs[0]["kind"] == "rereview"


def _age_claim(env, claim_age_h, finished_age_h):
    st = env.watch.Store(str(env.tmp / "state-rev"))
    key = "Workiva/widgets#1"

    def fn(s, j):
        s["claims"][key]["claim_ts"] = "%.6f" % (time.time() - claim_age_h * 3600)
        s["claims"][key]["updated_at"] = time.time() - finished_age_h * 3600
    st.update(fn)


def _iso_ago(hours):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - hours * 3600))


def test_old_trigger_that_arrived_while_busy_still_rereviews(env):
    w, msg, job = rereview_setup(env)
    _age_claim(env, claim_age_h=40, finished_age_h=1)
    comment(env, 95, created=_iso_ago(30))  # arrived mid-round, finished 1h ago
    jobs = w.run_cycle()
    assert len(jobs) == 1 and jobs[0]["kind"] == "rereview"
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] != "released"


def test_old_trigger_after_finish_still_gets_offline_notice(env):
    w, msg, job = rereview_setup(env)
    _age_claim(env, claim_age_h=60, finished_age_h=50)
    comment(env, 96, created=_iso_ago(30))  # arrived after finish, unseen for >24h
    assert w.run_cycle() == []
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "released"


def test_still_winner_fails_closed_on_slack_error(env):
    w, msg, job = one_job(env, env.watcher(human_gate=False))
    claim = env.state()["claims"]["Workiva/widgets#1"]
    env.stub.fail("conversations.replies", "channel_not_found")
    with pytest.raises(env.watch.SlackError):
        w.still_winner("Workiva/widgets#1", claim)


def test_trigger_before_claim_ignored(env):
    w, msg, job = rereview_setup(env)
    comment(env, 91, created="2000-01-01T00:00:00Z")
    assert w.run_cycle() == []


def test_trigger_on_second_page_detected(env):
    w, msg, job = rereview_setup(env)
    st = env.gh()
    st["page_size"] = 1
    env.write_gh(st)
    comment(env, 5, body="hi", user="someone")
    comment(env, 6, body="hello", user="someone")
    comment(env, 92)
    assert len(w.run_cycle()) == 1


def test_stale_trigger_posts_one_notice_releases_and_never_reviews(env):
    w, msg, job = rereview_setup(env)
    created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 60))
    comment(env, 93, created=created)
    env.advance(25 * 3600)
    assert w.run_cycle() == []
    notices = [r for r in env.replies(msg) if "trigger 93" in r["text"]]
    assert len(notices) == 1 and "<@UAUTH>" in notices[0]["text"] and "<@UREV>" in notices[0]["text"]
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "released"
    assert w.run_cycle() == []
    assert len([r for r in env.replies(msg) if "trigger 93" in r["text"]]) == 1


def test_non_claimer_never_scans_triggers_or_acks(env):
    w, msg, job = rereview_setup(env)
    comment(env, 94)
    other = env.watcher("rev2", human_gate=False)
    n = len(env.gh_calls())
    assert other.run_cycle() == []
    assert not [c for c in env.gh_calls()[n:] if any("issues" in a for a in c["args"])]
    assert env.pr_state(1)["comments"][-1]["id"] == 94


def test_rereview_never_adopts_earlier_round_review(env):
    w, msg, job = rereview_setup(env)
    comment(env, 95)
    jobs = w.run_cycle()
    finish_round(env, w, jobs[0])
    assert len(env.pr_state(1)["reviews"]) == 2  # same head sha, second round still posts a new review


# ----------------------------------------------------------------------------- queue, heartbeat, stall

def test_loop_reemits_unacked_won_jobs_and_appends_once(env, capsys):
    w = env.watcher(mode="loop")
    msg = env.link(1)
    assert len(w.run_cycle()) == 1
    assert len(w.run_cycle()) == 1  # re-emitted
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 2 and json.loads(lines[0]) == json.loads(lines[1])
    assert len(env.jobs()) == 1
    assert cmd(env, "rev", "next-job") == 0
    assert w.run_cycle() == []  # now reviewing; not re-emitted


def test_next_job_hands_out_oldest_once_and_refreshes_head(env, capsys):
    env.pr(2)
    w = env.watcher(mode="loop")
    env.link(1)
    env.link(2)
    w.run_cycle()
    env.pr(1, head_sha="d" * 40)
    capsys.readouterr()
    assert cmd(env, "rev", "next-job") == 0
    first = json.loads(capsys.readouterr().out)
    assert first["number"] in (1, 2)
    nums = [first["number"]]
    assert cmd(env, "rev", "next-job") == 0
    nums.append(json.loads(capsys.readouterr().out)["number"])
    assert sorted(nums) == [1, 2]
    assert cmd(env, "rev", "next-job") == 0
    assert capsys.readouterr().out == ""
    refreshed = [e["job"]["head_sha"] for e in env.jobs() if e["job"]["number"] == 1]
    assert refreshed == ["d" * 40]


def test_ack_removes_job_and_ends_round(env):
    w, msg, job = one_job(env)
    assert cmd(env, "rev", "ack", job["job_id"]) == 0
    assert env.jobs() == []
    claim = env.state()["claims"]["Workiva/widgets#1"]
    assert claim["status"] == "done" and claim["pending_gate"] is None


def test_ack_outcome_posts_thread_note(env):
    w, msg, job = one_job(env)
    assert cmd(env, "rev", "ack", job["job_id"], "--outcome", "all-skills-failed") == 0
    assert [r for r in env.replies(msg) if "every review skill failed" in r["text"]]
    assert env.reviews_posted() == []


def test_heartbeat_refreshes_and_prevents_stall(env, capsys):
    w, msg, job = one_job(env)
    env.advance(1.5 * 3600)
    assert cmd(env, "rev", "heartbeat", job["job_id"]) == 0
    env.advance(1.5 * 3600)
    assert w.run_cycle() == []  # 1.5 h since heartbeat, under the 2 h rule
    assert capsys.readouterr().out.count("\n") == 1  # only the original emit


def test_stall_reemits_once_with_suffix_then_releases(env, capsys):
    w, msg, job = one_job(env)
    capsys.readouterr()
    env.advance(3 * 3600)
    jobs = w.run_cycle()
    assert [j["job_id"] for j in jobs] == [job["job_id"] + "#2"]
    entries = {e["job_id"]: e["status"] for e in env.jobs()}
    assert entries == {job["job_id"]: "superseded", job["job_id"] + "#2": "reviewing"}
    assert "#" not in os.path.basename(jobs[0]["bundle_dir"])
    env.advance(3 * 3600)
    assert w.run_cycle() == []
    assert env.state()["claims"]["Workiva/widgets#1"]["status"] == "released"
    assert env.claim_replies(msg) == []


def test_stall_loop_next_job_never_hands_out_superseded(env, capsys):
    w = env.watcher(mode="loop")
    msg = env.link(1)
    w.run_cycle()
    cmd(env, "rev", "next-job")
    capsys.readouterr()
    env.advance(3 * 3600)
    w.run_cycle()
    capsys.readouterr()
    assert cmd(env, "rev", "next-job") == 0
    assert json.loads(capsys.readouterr().out)["job_id"].endswith("#2")
    assert cmd(env, "rev", "next-job") == 0
    assert capsys.readouterr().out == ""


def test_ack_hash2_clears_both_entries(env):
    w, msg, job = one_job(env)
    env.advance(3 * 3600)
    w.run_cycle()
    assert cmd(env, "rev", "ack", job["job_id"] + "#2") == 0
    assert env.jobs() == []


# ----------------------------------------------------------------------------- prepare-diff

def test_prepare_diff_writes_pinned_bundle(env, capsys):
    w, msg, job = one_job(env)
    env.pr(1, head_sha="b" * 40)  # head moves after the job was cut
    capsys.readouterr()
    assert cmd(env, "rev", "prepare-diff", "--job", job["job_id"]) == 0
    out = capsys.readouterr().out
    bundle = out.strip()
    assert out.count("\n") == 1 and bundle == job["bundle_dir"]
    assert sorted(os.listdir(bundle)) == ["meta.json", "pr.diff"]
    meta = json.load(open(os.path.join(bundle, "meta.json")))
    assert meta == {"pr_url": job["pr_url"], "owner": "Workiva", "repo": "widgets", "pr": 1, "title": "PR 1",
                    "base_ref": "main", "head_sha": "a" * 40, "author": "author-gh"}
    assert "TODO" in open(os.path.join(bundle, "pr.diff")).read()  # diff of the pinned sha, not the new head
    compare = [c for c in env.gh_calls() if any("compare/" in a for a in c["args"])]
    assert compare[-1]["args"][-1].endswith("main..." + "a" * 40)
    assert cmd(env, "rev", "prepare-diff", "--job", job["job_id"]) == 0  # rerun is fine


def test_prepare_diff_hash2_uses_safe_dir_name(env, capsys):
    w, msg, job = one_job(env)
    env.advance(3 * 3600)
    new = w.run_cycle()[0]
    capsys.readouterr()
    assert cmd(env, "rev", "prepare-diff", "--job", new["job_id"]) == 0
    out = capsys.readouterr().out.strip()
    assert out.endswith(job["job_id"] + "_2") and out.count("\n") == 0


def test_review_never_checks_out_code(env):
    src = open(SCRIPT).read()
    assert '"git"' not in src and "'git'" not in src and "worktree" not in src.replace("no worktree", "")


# ----------------------------------------------------------------------------- locks

def make_lock(env, path, pid, t=None, host=None):
    import socket
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump({"pid": pid, "host": host or socket.gethostname(), "time": t or env.watch.now()}, open(path, "w"))


def dead_pid():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def test_live_watch_lock_exits_3_quietly(env, capsys):
    cfg_path = env.config()
    cfg = env.watch.load_config(cfg_path)
    make_lock(env, os.path.join(cfg.state_dir, "watch.lock"), os.getpid())
    assert main(env, "--once", "--config", cfg_path) == 3
    assert capsys.readouterr().err == ""


def test_stale_pid_and_ttl_locks_are_reclaimed(env):
    cfg_path = env.config()
    cfg = env.watch.load_config(cfg_path)
    path = os.path.join(cfg.state_dir, "watch.lock")
    make_lock(env, path, dead_pid())
    assert main(env, "--once", "--config", cfg_path) == 0
    make_lock(env, path, os.getpid(), t=env.watch.now() - 16 * 60)
    assert main(env, "--once", "--config", cfg_path) == 0


def test_refreshed_lock_is_not_reclaimed_but_unrefreshed_is(env):
    cfg = env.watch.load_config(env.config())
    path = os.path.join(cfg.state_dir, "watch.lock")
    lock = env.watch.FileLock(path, env.watch.WATCH_LOCK_TTL)
    assert lock.acquire()
    env.advance(14 * 60)
    lock.refresh()
    env.advance(14 * 60)  # 28 minutes after acquire, 14 after refresh
    assert not env.watch.FileLock(path, env.watch.WATCH_LOCK_TTL).acquire()
    env.advance(2 * 60)
    other = env.watch.FileLock(path, env.watch.WATCH_LOCK_TTL)
    assert other.acquire()  # unrefreshed for >15 minutes: reclaimed


def test_watcher_refreshes_lock_before_slack_calls(env):
    cfg = env.watch.load_config(env.config())
    lock = env.watch.FileLock(os.path.join(cfg.state_dir, "watch.lock"), env.watch.WATCH_LOCK_TTL)
    lock.acquire()
    count = []
    real = lock.refresh
    lock.refresh = lambda: (count.append(1), real())
    w = env.watch.Watcher(cfg, mode="once", watch_lock=lock)
    env.link(1)
    w.run_cycle()
    assert len(count) == len(env.stub.calls)  # one refresh per Slack call
    env.advance(20 * 60)  # an overlapping cron run sees a lock refreshed during the long cycle only if we refresh
    lock.refresh()
    assert not env.watch.FileLock(lock.path, env.watch.WATCH_LOCK_TTL).acquire()


def test_overlapping_run_exits_3_while_cycle_in_progress(env):
    cfg_path = env.config()
    rc = []
    env.link(1)

    def hook(stub, method, params, user):
        if method == "conversations.history" and not rc:
            rc.append(main(env, "--once", "--config", cfg_path))
    env.stub.call_hooks.append(hook)
    assert main(env, "--once", "--config", cfg_path) == 0
    assert rc == [3]


def test_state_lock_two_writers_lose_no_update(env):
    w, msg, job = one_job(env)
    import threading
    errs = []

    def hb():
        try:
            for _ in range(15):
                assert cmd(env, "rev", "heartbeat", job["job_id"]) == 0
        except BaseException as exc:  # noqa
            errs.append(exc)
    t = threading.Thread(target=hb)
    t.start()
    for i in range(15):
        env.watch.Store(w.cfg.state_dir).update(lambda s, j, i=i: s["claims"]["Workiva/widgets#1"]["handled_comment_ids"].append(i))
    t.join()
    assert not errs
    assert env.state()["claims"]["Workiva/widgets#1"]["handled_comment_ids"] == list(range(15))


def test_stale_state_lock_reclaimed_and_live_lock_times_out(env, monkeypatch):
    cfg = env.watch.load_config(env.config())
    store = env.watch.Store(cfg.state_dir)
    make_lock(env, store.lock_path, dead_pid())
    store.update(lambda s, j: s.__setitem__("x", 1))
    assert store.state()["x"] == 1
    make_lock(env, store.lock_path, os.getpid())
    monkeypatch.setattr(env.watch, "STATE_LOCK_WAIT", 0.3)
    with pytest.raises(env.watch.Exit) as exc:
        store.update(lambda s, j: None)
    assert exc.value.code == 1


def test_state_writes_are_atomic_replace(env):
    cfg = env.watch.load_config(env.config())
    store = env.watch.Store(cfg.state_dir)
    store.update(lambda s, j: s.__setitem__("a", 1))
    with pytest.raises(RuntimeError):
        store.update(lambda s, j: (s.__setitem__("a", 2), (_ for _ in ()).throw(RuntimeError("boom"))))
    assert store.state()["a"] == 1
    assert not [f for f in os.listdir(cfg.state_dir) if f.startswith(".tmp-")]


# ----------------------------------------------------------------------------- slack errors

def test_429_exits_4_in_once(env):
    env.stub.fail("conversations.history", "429")
    assert main(env, "--once", "--config", env.config()) == 4


def test_5xx_retries_then_exits_4(env):
    env.stub.fail("conversations.history", "500", count=10)
    assert main(env, "--once", "--config", env.config()) == 4
    assert len(env.stub.calls_to("conversations.history")) == 4  # first try plus three retries


def test_auth_and_scope_errors_exit_2_naming_scope(env, capsys):
    env.stub.fail("conversations.history", "invalid_auth")
    assert main(env, "--once", "--config", env.config()) == 2
    env.stub.fail("conversations.history", "missing_scope")
    assert main(env, "--once", "--config", env.config()) == 2
    assert "channels:history" in capsys.readouterr().err


def test_loop_continues_after_429_and_caps_retry_after(env):
    env.link(1)
    env.stub.fail("conversations.history", "429", retry_after=900)
    cfg = env.watch.load_config(env.config(launch_mode="zellij"))
    env.watch.run_loop(cfg, max_cycles=2)
    assert any(s == 300 for s in env.sleeps)  # Retry-After capped at 300
    assert len(env.state()["claims"]) == 1


def test_loop_5xx_after_retries_exits_4(env):
    env.stub.fail("conversations.history", "500", count=10)
    assert main(env, "--loop", "--max-cycles", "3", "--config", env.config()) == 4


def test_loop_refreshes_lock_each_slack_call(env):
    cfg = env.watch.load_config(env.config())
    lock_path = os.path.join(cfg.state_dir, "watch.lock")
    seen = []

    def hook(stub, method, params, user):
        seen.append(json.load(open(lock_path))["time"])
    env.stub.call_hooks.append(hook)
    env.link(1)
    env.watch.run_loop(cfg, max_cycles=2)
    assert seen and all(isinstance(t, float) for t in seen) and seen == sorted(seen)
    assert not os.path.exists(lock_path)  # released at exit


# ----------------------------------------------------------------------------- config

def write_cfg(env, **over):
    return env.config(**over)


@pytest.mark.parametrize("over", [
    {"poll_interval_seconds": 601},
    {"review_skills": ["Bad_Name"]},
    {"review_skills": ["plugin:skill"]},
    {"review_skills": ["plugin:skill"], "review_skill_labels": {"plugin:skill": "Bad Label"}},
    {"launch_mode": "cursor"},
    {"slack_user_id": "ureview"},
])
def test_invalid_config_exits_1(env, over, capsys):
    assert main(env, "--once", "--config", env.config(**over)) == 1
    assert "agent-review-ready.example.json" in capsys.readouterr().err


def test_config_missing_exits_1_and_points_to_example(env, capsys):
    assert main(env, "--once", "--config", str(env.tmp / "nope.json")) == 1
    assert "agent-review-ready.example.json" in capsys.readouterr().err


def test_bot_token_rejected_at_config_load(env, capsys):
    cfg = env.config()
    data = json.load(open(cfg))
    open(data["slack_token_file"], "w").write("xoxb-123\n")
    assert main(env, "--once", "--config", cfg) == 1
    assert "xoxb" not in capsys.readouterr().err


def test_poll_interval_600_accepted_and_names_in_error(env, capsys):
    env.watch.load_config(env.config(poll_interval_seconds=600))
    main(env, "--once", "--config", env.config(review_skills=["Bad_Name"]))
    assert "Bad_Name" in capsys.readouterr().err


def test_plugin_skill_uses_label_in_claim_reply(env):
    w = env.watcher(review_skills=["my-plugin:deep-review", "plain"],
                    review_skill_labels={"my-plugin:deep-review": "deep-review"})
    msg = env.link(1)
    jobs = w.run_cycle()
    assert env.claim_replies(msg)[0]["text"].endswith("skills: deep-review,plain")
    assert jobs[0]["review_skills"] == ["my-plugin:deep-review", "plain"]


def test_token_never_logged(env, capsys):
    env.stub.fail("conversations.history", "500", count=10)
    main(env, "--once", "--config", env.config())
    assert "xoxp" not in capsys.readouterr().err


# ----------------------------------------------------------------------------- CLI contract (subprocess)

def run_cli(env, *argv, config=None):
    return subprocess.run([sys.executable, SCRIPT] + list(argv) + ["--config", config or env.config()],
                          capture_output=True, text=True, env=dict(os.environ))


def test_cli_once_stdout_is_only_job_lines_and_config_honored(env):
    env.link(1)
    cfg = env.config(state_dir=str(env.tmp / "custom-state"))
    r = run_cli(env, "--once", config=cfg)
    assert r.returncode == 0
    lines = r.stdout.strip().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["schema"] == "agent-review-ready/job/v1"
    assert os.path.exists(env.tmp / "custom-state" / "jobs.jsonl")
    assert len(open(env.tmp / "custom-state" / "jobs.jsonl").read().splitlines()) == 1


def test_cli_subcommands_print_documented_lines(env):
    env.link(1)
    r = run_cli(env, "--once")
    job = json.loads(r.stdout)
    for argv in (["heartbeat", job["job_id"]], ["release", job["pr_url"]]):
        r = run_cli(env, *argv)
        assert r.returncode == 0 and r.stdout == ""
    r = run_cli(env, "ack", "nope")
    assert r.returncode == 1 and r.stdout == ""


def test_cli_bad_usage_exits_1(env):
    assert run_cli(env).returncode == 1
    assert run_cli(env, "--once", "--loop").returncode == 1


def test_iterm_loop_keeps_polling_and_notifies_once(env, tmp_path):
    env.link(1)
    log = tmp_path / "osa.log"
    os.environ["OSASCRIPT_LOG"] = str(log)
    try:
        r = run_cli(env, "--loop", "--max-cycles", "3", config=env.config(notify=True, poll_interval_seconds=1))
    finally:
        del os.environ["OSASCRIPT_LOG"]
    assert r.returncode == 0
    assert len(r.stdout.strip().splitlines()) == 3  # re-emitted each cycle while unacked
    assert len(log.read_text().strip().splitlines()) == 1
    assert len(env.jobs()) == 1


# ----------------------------------------------------------------------------- end to end (eval 1 shape)

def test_e2e_claim_bundle_stub_skill_gate_post(env, tmp_path):
    env.stub.auto_replies = [GATE_POST]
    msg = env.link(1)
    r = run_cli(env, "--once")
    job = json.loads(r.stdout)
    bundle = run_cli(env, "prepare-diff", "--job", job["job_id"]).stdout.strip()
    assert sorted(os.listdir(bundle)) == ["meta.json", "pr.diff"]
    findings = str(tmp_path / "findings.json")
    skill = os.path.join(FILES, "stub-review", "review.py")
    sr = subprocess.run([sys.executable, skill, bundle, findings], capture_output=True, text=True, cwd=bundle)
    assert sr.returncode == 0
    data = json.load(open(findings))
    assert data["findings"] and data["findings"][0]["path"] == "src/a.py" and data["findings"][0]["line"] == 2
    assert not any(".git" in d for d in os.listdir(bundle))
    g = run_cli(env, "gate-wait", "--job", job["job_id"], "--findings", findings)
    assert g.stdout.strip() == "post"
    p = run_cli(env, "post", "--job", job["job_id"], "--findings", findings)
    assert p.returncode == 0 and p.stdout.strip().endswith("pullrequestreview-1")
    payload = env.reviews_posted()[0]["input"]
    assert payload["commit_id"] == job["head_sha"]
    assert json.loads(open(os.path.join(bundle, "meta.json")).read())["head_sha"] == job["head_sha"]
    assert run_cli(env, "ack", job["job_id"]).returncode == 0
    assert len(env.claim_replies(msg)) == 1
    assert [d for d in os.listdir(env.tmp) if d == ".git"] == []


# -- round 1 hardening

def test_gate_text_escapes_slack_markup(env):
    text = env.watch.render_gate_text("j1", "https://github.com/Workiva/w/pull/1", "see <!channel> & <http://x|y>",
                                      [{"path": "a<b>.py", "line": 1, "side": "RIGHT", "severity": "minor",
                                        "text": "<@U1> & co"}])
    assert "<!channel>" not in text and "<@U1>" not in text and "&lt;!channel&gt; &amp;" in text


def test_slack_base_must_be_https_or_loopback_http(env):
    assert env.watch.check_slack_base("https://slack.com/api") == "https://slack.com/api"
    assert env.watch.check_slack_base("http://127.0.0.1:9999") == "http://127.0.0.1:9999"
    for bad in ("file:///etc/passwd", "http://evil.example/api", "ftp://x"):
        with pytest.raises(env.watch.Exit):
            env.watch.check_slack_base(bad)


def test_corrupt_state_file_fails_loudly(env):
    cfg_path = env.config()
    cfg = env.watch.load_config(cfg_path)
    os.makedirs(cfg.state_dir, exist_ok=True)
    with open(os.path.join(cfg.state_dir, "state.json"), "w") as fh:
        fh.write("{not json")
    with pytest.raises(env.watch.Exit):
        env.watch.Store(cfg.state_dir).load()


def test_world_readable_token_warns(env, capsys):
    cfg_path = env.config()
    os.chmod(env.tmp / "token-rev", 0o644)
    env.watch.load_config(cfg_path)
    assert "readable by other users" in capsys.readouterr().err


def test_dot_segments_are_not_pr_refs(env):
    refs = env.watch.extract_pr_refs("https://github.com/../x/pull/1 https://github.com/Workiva/./pull/2")
    assert refs == []


# -- round 2 hardening

def test_main_maps_slack_and_gh_errors_to_exit_4(env, monkeypatch):
    for exc in (env.watch.SlackError("channel_not_found"), env.watch.GhError(404, "boom")):
        def boom(args, exc=exc):
            raise exc
        monkeypatch.setattr(env.watch, "dispatch", boom)
        assert env.watch.main(["--once"]) == 4


# -- round 3 hardening

def test_late_gate_outcome_does_not_revive_released_claim(env):
    w, msg, job = one_job(env)
    key = "Workiva/widgets#1"
    w.release_claim(key)
    w.finish_round(key, job["job_id"], "discard")
    claim = env.state()["claims"][key]
    assert claim["status"] == "released"


def test_poll_gate_stops_when_claim_released(env):
    w, msg, job = one_job(env)
    key = "Workiva/widgets#1"
    w.store.update(lambda s, j: s["claims"][key].update(
        pending_gate={"job_id": job["job_id"], "outcome": None, "started_at": time.time(), "dm_channel": "D1",
                      "dm_ts": "1.0", "own_ts": [], "seen_ts": []}))
    w.release_claim(key)
    with pytest.raises(env.watch.Exit) as exc:
        w.poll_gate(key, job["job_id"], lambda c: c(), lambda **kw: None)
    assert exc.value.code == 6


def test_prepare_diff_quotes_base_ref(env):
    w, msg, job = one_job(env)
    seen = []

    def fake_api(path, paginate=False, accept=None):
        seen.append(path)
        return "diff" if accept else {"base": {"ref": "feat/x#1?"}, "title": "t", "user": {"login": "u"}}
    w.gh.api = fake_api
    w.cmd_prepare_diff(job["job_id"])
    assert any("/compare/feat/x%231%3F..." in p for p in seen)


# -- review feedback: sibling claims and vanished claims

def test_own_emoji_does_not_block_sibling_pr_in_same_message(env):
    env.pr(2, draft=True)
    msg = env.link(text="<https://github.com/Workiva/widgets/pull/1|a> <https://github.com/Workiva/widgets/pull/2|b>")
    w = env.watcher()
    assert len(w.run_cycle()) == 1  # PR 1 claimed; PR 2 is a draft and skipped
    env.pr(2, draft=False)
    jobs = w.run_cycle()
    assert [j["number"] for j in jobs] == [2]
    assert len(env.claim_replies(msg)) == 2


def test_other_persons_emoji_still_blocks_claim(env):
    msg = env.link(1)
    env.stub.react(env.CHANNEL, msg["ts"], "eyes", "UOTHER")
    assert env.watcher().run_cycle() == []
    assert env.claim_replies(msg) == []


def test_gate_wait_exits_6_when_claim_vanishes_after_dm(env):
    w, msg, job, f = setup_gate(env, [])
    key = "Workiva/widgets#1"
    real = w.slack.call

    def call(method, **kw):
        out = real(method, **kw)
        if method == "chat.postMessage" and kw.get("channel", "").startswith("D"):
            w.store.update(lambda s, j: s["claims"].pop(key, None))
        return out
    w.slack.call = call
    with pytest.raises(env.watch.Exit) as ei:
        w.cmd_gate_wait(job["job_id"], f)
    assert ei.value.code == 6


# -- re-review round 2: footer wording/order and gate notification

def _posted_body(env):
    return env.pr_state(1)["reviews"][-1]["body"]


def test_footer_says_approved_only_with_gate_and_is_last(env):
    w, msg, job, f = setup_gate(env)
    approve(env, job, f)
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f) == 0
    body = _posted_body(env)
    assert "approved by the reviewer before posting" in body
    assert body.rstrip().endswith(W.review_marker(job["job_id"]))
    assert body.index("Agent-generated review") > body.index("review body")


def test_footer_without_gate_does_not_claim_approval_and_follows_extra_findings(env):
    w, msg, job = one_job(env, env.watcher(human_gate=False))
    f = env.findings([{"path": None, "line": None, "severity": "minor", "text": "no-line finding"}])
    assert cmd(env, "rev", "post", "--job", job["job_id"], "--findings", f,
               config=env.config("rev", human_gate=False)) == 0
    body = _posted_body(env)
    assert "approved" not in body and "without a human approval gate" in body
    assert body.index("no-line finding") < body.index("Agent-generated review")
    assert body.rstrip().endswith(W.review_marker(job["job_id"]))


def test_gate_wait_raises_macos_notification(env, tmp_path):
    log = tmp_path / "osa.log"
    os.environ["OSASCRIPT_LOG"] = str(log)
    try:
        w, msg, job, f = setup_gate(env, notify=True)
        assert cmd(env, "rev", "gate-wait", "--job", job["job_id"], "--findings", f,
                   config=env.config("rev", notify=True)) == 0
    finally:
        del os.environ["OSASCRIPT_LOG"]
    assert "Gate pending" in log.read_text()

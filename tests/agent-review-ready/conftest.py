"""Shared fixtures for the agent-review-ready tests.

Its presence makes CI run this directory with pytest (see .github/workflows/ci.yml). No network: Slack is the
local stub from the skill's evals/files, and `gh` is the PATH stub in evals/files/bin.
"""
import importlib.util
import json
import os
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SKILL = os.path.join(ROOT, "skills", "devex", "local-development", "agent-review-ready")
FILES = os.path.join(SKILL, "evals", "files")
SCRIPT = os.path.join(SKILL, "scripts", "watch.py")
sys.path.insert(0, FILES)

from slack_stub import SlackStub  # noqa: E402

DIFF = ("diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n@@ -1,2 +1,3 @@\n x = 1\n"
        "+# TODO: handle errors\n y = 2\n")


def load_watch():
    spec = importlib.util.spec_from_file_location("watch", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["watch"] = mod
    spec.loader.exec_module(mod)
    return mod


class Env:
    CHANNEL = "C1"

    def __init__(self, tmp_path, monkeypatch):
        self.tmp = tmp_path
        self.mp = monkeypatch
        self.watch = load_watch()
        self.stub = SlackStub(users={"rev": "UREV", "rev2": "UREV2", "auth": "UAUTH", "x": "UX"},
                              members=["UREV", "UREV2", "UAUTH"])
        self.stub.start()
        self.stub.counter = 1000
        self.gh_path = str(tmp_path / "gh-state.json")
        self.offset = 0.0
        self.sleeps = []
        self.write_gh({"user": "rev-gh", "prs": {}})
        monkeypatch.setenv("PATH", os.pathsep.join([os.path.join(FILES, "bin"), os.environ["PATH"]]))
        monkeypatch.setenv("GH_STUB_STATE", self.gh_path)
        monkeypatch.setenv("AGENT_REVIEW_READY_SLACK_BASE", self.stub.base_url)
        monkeypatch.setenv("AGENT_REVIEW_READY_TIME_SCALE", "0")
        monkeypatch.setattr(self.watch, "now", lambda: time.time() + self.offset)
        monkeypatch.setattr(self.watch, "sleep", self._sleep)
        self.pr(1)

    def _sleep(self, seconds):
        self.sleeps.append(seconds)
        self.offset += seconds

    def earlier_ts(self, k=1):
        return "%d.%06d" % (self.stub.base_sec, 500 + k)

    def advance(self, seconds):
        self.offset += seconds

    # -- gh state
    def gh(self):
        with open(self.gh_path) as fh:
            return json.load(fh)

    def write_gh(self, state):
        with open(self.gh_path, "w") as fh:
            json.dump(state, fh)

    def pr(self, n, repo="Workiva/widgets", **kw):
        st = self.gh()
        pr = {"state": "open", "merged": False, "draft": False, "title": "PR %d" % n, "author": "author-gh",
              "base_ref": "main", "head_sha": "a" * 40, "head_repo": repo, "diff": DIFF, "comments": [],
              "reviews": []}
        key = "%s#%d" % (repo, n)
        pr.update(st["prs"].get(key, {}))
        pr.update(kw)
        st["prs"][key] = pr
        self.write_gh(st)

    def pr_state(self, n, repo="Workiva/widgets"):
        return self.gh()["prs"]["%s#%d" % (repo, n)]

    def gh_calls(self):
        p = self.gh_path + ".calls.jsonl"
        return [json.loads(l) for l in open(p)] if os.path.exists(p) else []

    def reviews_posted(self):
        return [c for c in self.gh_calls()
                if "POST" in c["args"] and any(a.endswith("/pulls/%d/reviews" % 1) or a.endswith("/reviews")
                                               for a in c["args"])]

    # -- config / watchers
    def config(self, name="rev", **over):
        tok = self.tmp / ("token-" + name)
        tok.write_text("xoxp-%s\n" % name)
        tok.chmod(0o600)
        uid = {"rev": "UREV", "rev2": "UREV2"}[name]
        cfg = {"slack_token_file": str(tok), "slack_user_id": uid, "github_login": name + "-gh",
               "channel_id": self.CHANNEL, "claim_emoji": "eyes", "repo_allowlist": ["Workiva/*"],
               "review_skills": ["stub-review"], "launch_mode": "iterm", "notify": False,
               "state_dir": str(self.tmp / ("state-" + name)), "settle_seconds": 20, "gate_timeout_hours": 24}
        cfg.update(over)
        path = self.tmp / ("config-%s.json" % name)
        path.write_text(json.dumps(cfg))
        return str(path)

    def watcher(self, name="rev", mode="once", **over):
        cfg = self.watch.load_config(self.config(name, **over))
        return self.watch.Watcher(cfg, mode=mode)

    # -- slack helpers
    def link(self, n=1, user="UAUTH", repo="Workiva/widgets", text=None, **extra):
        text = text or "please review <https://github.com/%s/pull/%d|PR>" % (repo, n)
        return self.stub.post(self.CHANNEL, user, text, **extra)

    def replies(self, msg):
        return self.stub.replies(self.CHANNEL, msg["ts"])

    def claim_replies(self, msg):
        return [r for r in self.replies(msg) if r["text"].startswith("claiming:")]

    def cycle(self, w):
        return w.run_cycle()

    def state(self, name="rev"):
        return self.watch.Store(str(self.tmp / ("state-" + name))).state()

    def jobs(self, name="rev"):
        return self.watch.Store(str(self.tmp / ("state-" + name))).jobs()

    def findings(self, findings=None, body="review body"):
        path = self.tmp / "findings.json"
        data = {"body": body, "findings": findings if findings is not None else [
            {"path": "src/a.py", "line": 2, "side": "RIGHT", "severity": "minor", "text": "Handle errors"}]}
        path.write_text(json.dumps(data))
        return str(path)


@pytest.fixture
def env(tmp_path, monkeypatch):
    e = Env(tmp_path, monkeypatch)
    yield e
    e.stub.stop()

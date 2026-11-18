#!/usr/bin/env python3
"""Build a throwaway agent-review-ready eval environment (no network).

  eval_env.py setup <dir> <scenario 1|2|3>   writes config, token (mode 600), gh state, starts the Baymax stub
  eval_env.py push <dir> <sha>               moves the fake PR head to <sha> (a new push)
  eval_env.py trigger <dir>                  the PR author comments /agent-review-local
  eval_env.py calls <dir>                    prints the logged Baymax and gh calls as JSON

`setup` prints shell exports: PATH (fake gh and osascript first), GH_STUB_STATE, AGENT_REVIEW_READY_BAYMAX_BASE,
OSASCRIPT_LOG, OSASCRIPT_RESULT=Post, CONFIG. Run watch.py with `--config $CONFIG`. Stop the stub with `kill $(cat <dir>/stub.pid)`.
"""
import json
import os
import subprocess
import sys
import time

from slack_stub import BOT

HERE = os.path.dirname(os.path.abspath(__file__))
DIFF = """diff --git a/src/limiter.py b/src/limiter.py
--- a/src/limiter.py
+++ b/src/limiter.py
@@ -1,3 +1,5 @@
 def allow(key):
-    return True
+    # TODO: count per replica
+    return counts[key] < LIMIT
+counts = {}
"""


def read_jsonl(path):
    """Parse a JSON-lines file; [] when it does not exist."""
    if not os.path.exists(path):
        return []
    with open(path) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def scenario(n):
    ts = "%d.000100" % (int(time.time()) - 600)
    sc = {"users": {"reviewer": "UREVIEWER"}, "messages": [
        {"channel": "C0TEAM", "user": "UAUTHOR", "ts": ts,
         "text": "Please review <https://github.com/Workiva/widgets/pull/7|widgets#7>"}]}
    if n == 2:  # an earlier claim by another reviewer is already in the thread
        sc["messages"].append({"channel": "C0TEAM", "user": BOT, "thread_of": 0, "ts": "%d.000200" % (int(time.time()) - 590),
                               "text": "claiming: other-gh via iterm, skills: none sha=%s key=other-gh-%s-7-1" % ("c" * 40, ts)})
    return sc


def main():
    cmd, d = sys.argv[1], os.path.abspath(sys.argv[2])
    state_path = os.path.join(d, "gh-state.json")
    if cmd == "setup":
        os.makedirs(d, exist_ok=True)
        n = int(sys.argv[3])
        sc = scenario(n)
        sc_path = os.path.join(d, "scenario.json")
        json.dump(sc, open(sc_path, "w"))
        tok = os.path.join(d, "token")
        open(tok, "w").write("bx-reviewer\n")
        os.chmod(tok, 0o600)
        pr = {"state": "open", "merged": False, "draft": False, "title": "Add rate limiter", "author": "author-gh",
              "base_ref": "main", "head_sha": "a" * 40, "head_repo": "Workiva/widgets", "diff": DIFF,
              "comments": [], "reviews": []}
        json.dump({"user": "reviewer-gh", "prs": {"Workiva/widgets#7": pr}}, open(state_path, "w"))
        proc = subprocess.Popen([sys.executable, os.path.join(HERE, "slack_stub.py"), "--scenario", sc_path,
                                 "--call-log", os.path.join(d, "baymax-calls.jsonl")], stdout=subprocess.PIPE, text=True)
        base = proc.stdout.readline().strip()
        open(os.path.join(d, "stub.pid"), "w").write(str(proc.pid))
        cfg = {"baymax_token_file": tok, "baymax_base_url": base, "baymax_bot_user_id": BOT,
               "github_login": "reviewer-gh", "channel_id": "C0TEAM", "claim_emoji": "eyes",
               "repo_allowlist": ["Workiva/*"], "review_skills": ["stub-review"], "human_gate": True,
               "settle_seconds": 1, "launch_mode": "iterm", "notify": False,
               "state_dir": os.path.join(d, "state"), "gate_timeout_hours": 1}
        json.dump(cfg, open(os.path.join(d, "config.json"), "w"), indent=1)
        print("export PATH=%s:$PATH" % os.path.join(HERE, "bin"))
        print("export GH_STUB_STATE=%s" % state_path)
        print("export AGENT_REVIEW_READY_BAYMAX_BASE=%s" % base)
        print("export OSASCRIPT_LOG=%s" % os.path.join(d, "osascript.log"))
        print("export OSASCRIPT_RESULT=Post")
        print("export AGENT_REVIEW_READY_TIME_SCALE=0.05")
        print("export CONFIG=%s" % os.path.join(d, "config.json"))
    elif cmd == "push":
        st = json.load(open(state_path))
        st["prs"]["Workiva/widgets#7"]["head_sha"] = sys.argv[3]
        json.dump(st, open(state_path, "w"))
    elif cmd == "trigger":
        st = json.load(open(state_path))
        cs = st["prs"]["Workiva/widgets#7"]["comments"]
        cs.append({"id": 5000 + len(cs), "user": "author-gh", "body": "/agent-review-local",
                   "created_at": "2099-01-01T00:00:00Z"})
        json.dump(st, open(state_path, "w"))
    elif cmd == "calls":
        print(json.dumps({"gh": read_jsonl(state_path + ".calls.jsonl"),
                          "baymax": read_jsonl(os.path.join(d, "baymax-calls.jsonl"))}, indent=1))


if __name__ == "__main__":
    main()

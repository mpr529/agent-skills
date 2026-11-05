#!/usr/bin/env python3
"""Build a throwaway agent-review-ready eval environment (no network).

  eval_env.py setup <dir> <scenario 1|2|3>   writes config, token, gh state, starts the Slack stub
  eval_env.py push <dir> <sha>               moves the fake PR head to <sha> (a new push)
  eval_env.py trigger <dir>                  the PR author comments /agent-review-local
  eval_env.py calls <dir>                    prints the logged Slack and gh calls as JSON

`setup` prints shell exports: PATH (fake gh and osascript first), GH_STUB_STATE, AGENT_REVIEW_READY_SLACK_BASE,
CONFIG. Run watch.py with `--config $CONFIG`. Stop the stub with `kill $(cat <dir>/stub.pid)`.
"""
import json
import os
import subprocess
import sys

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


def scenario(n):
    msg = {"channel": "C0TEAM", "user": "UAUTHOR", "text": "Please review <https://github.com/Workiva/widgets/pull/7|widgets#7>"}
    sc = {"users": {"reviewer": "UREVIEWER", "author": "UAUTHOR", "other": "UOTHER"},
          "members": ["UREVIEWER", "UAUTHOR", "UOTHER"], "messages": [msg],
          "auto_replies": [{"when_text": "^agent-review-ready gate:", "channel_prefix": "D",
                            "user": "UREVIEWER", "reply": "post"}]}
    if n == 2:  # an earlier claim reply and the team emoji already present
        sc["messages"].append({"channel": "C0TEAM", "user": "UOTHER", "thread_of": 0,
                               "text": "claiming: <@UOTHER> via iterm, skills: stub-review"})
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
        open(os.path.join(d, "token"), "w").write("xoxp-reviewer\n")
        pr = {"state": "open", "merged": False, "draft": False, "title": "Add rate limiter", "author": "author-gh",
              "base_ref": "main", "head_sha": "a" * 40, "head_repo": "Workiva/widgets", "diff": DIFF,
              "comments": [], "reviews": []}
        json.dump({"user": "reviewer-gh", "prs": {"Workiva/widgets#7": pr}}, open(state_path, "w"))
        proc = subprocess.Popen([sys.executable, os.path.join(HERE, "slack_stub.py"), "--scenario", sc_path,
                                 "--call-log", os.path.join(d, "slack-calls.jsonl")], stdout=subprocess.PIPE, text=True)
        base = proc.stdout.readline().strip()
        open(os.path.join(d, "stub.pid"), "w").write(str(proc.pid))
        cfg = {"slack_token_file": os.path.join(d, "token"), "slack_user_id": "UREVIEWER", "github_login": "reviewer-gh",
               "channel_id": "C0TEAM", "claim_emoji": "eyes", "repo_allowlist": ["Workiva/*"],
               "review_skills": ["stub-review"], "human_gate": True, "settle_seconds": 1, "launch_mode": "iterm",
               "notify": False, "state_dir": os.path.join(d, "state"), "slack_api_base": base,
               "gate_timeout_hours": 1}
        json.dump(cfg, open(os.path.join(d, "config.json"), "w"), indent=1)
        print("export PATH=%s:$PATH" % os.path.join(HERE, "bin"))
        print("export GH_STUB_STATE=%s" % state_path)
        print("export AGENT_REVIEW_READY_SLACK_BASE=%s" % base)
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
        gh = [json.loads(l) for l in open(state_path + ".calls.jsonl")] if os.path.exists(state_path + ".calls.jsonl") else []
        slack = [json.loads(l) for l in open(os.path.join(d, "slack-calls.jsonl"))] if os.path.exists(os.path.join(d, "slack-calls.jsonl")) else []
        print(json.dumps({"gh": gh, "slack": slack}, indent=1))


if __name__ == "__main__":
    main()

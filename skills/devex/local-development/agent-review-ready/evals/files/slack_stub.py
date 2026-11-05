#!/usr/bin/env python3
"""Local Slack Web API stub for agent-review-ready tests and evals. Stdlib only.

Library:  stub = SlackStub(); stub.start(); base = stub.base_url (point AGENT_REVIEW_READY_SLACK_BASE at it)
CLI:      slack_stub.py --scenario scenario.json --call-log calls.jsonl   (prints the base URL, serves forever)
Tokens are "xoxp-<name>"; users map to Slack ids via `users` ({"alice": "UALICE", ...}).
"""
import argparse
import json
import re
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class SlackStub:
    def __init__(self, users=None, members=None, page_size=200, call_log=None):
        self.users = dict(users or {})            # token suffix -> user id
        self.members = list(members or [])        # channel members
        self.page_size = page_size
        self.messages = {}                        # channel -> [message dicts]
        self.calls = []                           # [{"method", "params", "user"}]
        self.failures = []                        # [{"method", "kind", "count", "retry_after"}]
        self.auto_replies = []                    # scripted human replies
        self.call_hooks = []                      # callables(stub, method, params, user)
        self.call_log = call_log
        self.base_sec = int(time.time()) - 600
        self.counter = 0
        self.lock = threading.RLock()
        self.server = None

    # -- clock / data
    def next_ts(self):
        self.counter += 1
        return "%d.%06d" % (self.base_sec, self.counter)

    def post(self, channel, user, text, thread_ts=None, ts=None, **extra):
        with self.lock:
            msg = {"type": "message", "user": user, "text": text, "ts": ts or self.next_ts()}
            if thread_ts:
                msg["thread_ts"] = thread_ts
            msg.update(extra)
            self.messages.setdefault(channel, []).append(msg)
            return msg

    def get(self, channel, ts):
        for m in self.messages.get(channel, []):
            if m["ts"] == ts:
                return m
        return None

    def thread(self, channel, ts):
        return [m for m in self.messages.get(channel, []) if m["ts"] == ts or m.get("thread_ts") == ts]

    def replies(self, channel, ts):
        return [m for m in self.thread(channel, ts) if m["ts"] != ts]

    def react(self, channel, ts, name, user):
        m = self.get(channel, ts)
        for r in m.setdefault("reactions", []):
            if r["name"] == name:
                r["users"].append(user)
                r["count"] = len(r["users"])
                return
        m["reactions"].append({"name": name, "users": [user], "count": 1})

    def fail(self, method, kind, count=1, retry_after=1, skip=0):
        self.failures.append({"method": method, "kind": kind, "count": count, "retry_after": retry_after, "skip": skip})

    def calls_to(self, method):
        return [c for c in self.calls if c["method"] == method]

    # -- request handling
    def user_for(self, token):
        name = token.replace("xoxp-", "", 1)
        return self.users.get(name)

    def handle(self, method, params, token):
        with self.lock:
            user = self.user_for(token)
            call = {"method": method, "params": dict(params), "user": user}
            self.calls.append(call)
            if self.call_log:
                with open(self.call_log, "a") as fh:
                    fh.write(json.dumps(call) + "\n")
            for hook in list(self.call_hooks):
                hook(self, method, params, user)
            for f in self.failures:
                if f["method"] in (method, "*") and f["count"] > 0:
                    if f.get("skip", 0) > 0:
                        f["skip"] -= 1
                        continue
                    f["count"] -= 1
                    return self.fail_response(f)
            if user is None:
                return 200, {"ok": False, "error": "invalid_auth"}, {}
            fn = getattr(self, "m_" + method.replace(".", "_"), None)
            if fn is None:
                return 200, {"ok": False, "error": "unknown_method"}, {}
            try:
                return 200, dict({"ok": True}, **fn(params, user)), {}
            except KeyError as exc:
                return 200, {"ok": False, "error": str(exc.args[0])}, {}

    def fail_response(self, f):
        kind = f["kind"]
        if kind == "429":
            return 429, {"ok": False, "error": "ratelimited"}, {"Retry-After": str(f["retry_after"])}
        if kind == "500":
            return 500, {"ok": False, "error": "internal"}, {}
        if kind == "missing_scope":
            return 200, {"ok": False, "error": "missing_scope", "needed": "channels:history"}, {}
        return 200, {"ok": False, "error": kind}, {}

    def paged(self, items, params, key):
        size = min(int(params.get("limit") or self.page_size), self.page_size)
        start = int(params.get("cursor") or 0)
        out = {key: items[start:start + size]}
        if start + size < len(items):
            out["response_metadata"] = {"next_cursor": str(start + size)}
        return out

    def m_conversations_history(self, p, user):
        msgs = [m for m in self.messages.get(p["channel"], []) if not m.get("thread_ts") or m["thread_ts"] == m["ts"]]
        oldest = float(p.get("oldest") or 0)
        msgs = [dict(m, reply_count=len(self.replies(p["channel"], m["ts"]))) for m in msgs
                if float(m["ts"]) >= oldest]
        msgs.sort(key=lambda m: tuple(int(x) for x in m["ts"].split(".")), reverse=True)
        return self.paged(msgs, p, "messages")

    def m_conversations_replies(self, p, user):
        if self.get(p["channel"], p["ts"]) is None:
            raise KeyError("thread_not_found")
        msgs = sorted(self.thread(p["channel"], p["ts"]), key=lambda m: tuple(int(x) for x in m["ts"].split(".")))
        return self.paged(msgs, p, "messages")

    def m_conversations_members(self, p, user):
        return self.paged(self.members, p, "members")

    def m_conversations_open(self, p, user):
        return {"channel": {"id": "D" + p["users"]}}

    def m_chat_postMessage(self, p, user):
        msg = self.post(p["channel"], user, p["text"], thread_ts=p.get("thread_ts"))
        for rule in self.auto_replies:
            if re.search(rule["when_text"], p["text"]) and p["channel"].startswith(rule.get("channel_prefix", "")):
                self.post(p["channel"], rule["user"], rule["reply"], thread_ts=p.get("thread_ts") or msg["ts"])
        return {"ts": msg["ts"], "channel": p["channel"]}

    def m_chat_delete(self, p, user):
        m = self.get(p["channel"], p["ts"])
        if m is None:
            raise KeyError("message_not_found")
        if m["user"] != user:
            raise KeyError("cant_delete_message")
        self.messages[p["channel"]].remove(m)
        return {}

    def m_chat_update(self, p, user):
        m = self.get(p["channel"], p["ts"])
        if m is None:
            raise KeyError("message_not_found")
        if m["user"] != user:
            raise KeyError("cant_update_message")
        m["text"] = p["text"]
        return {}

    def m_chat_getPermalink(self, p, user):
        return {"permalink": "https://stub.slack.test/archives/%s/p%s" % (p["channel"], p["message_ts"].replace(".", ""))}

    def m_reactions_get(self, p, user):
        m = self.get(p["channel"], p["timestamp"])
        if m is None:
            raise KeyError("message_not_found")
        return {"message": m}

    def m_reactions_add(self, p, user):
        m = self.get(p["channel"], p["timestamp"])
        if m is None:
            raise KeyError("message_not_found")
        for r in m.get("reactions", []):
            if r["name"] == p["name"] and user in r["users"]:
                raise KeyError("already_reacted")
        self.react(p["channel"], p["timestamp"], p["name"], user)
        return {}

    def m_reactions_remove(self, p, user):
        m = self.get(p["channel"], p["timestamp"])
        for r in (m or {}).get("reactions", []):
            if r["name"] == p["name"] and user in r["users"]:
                r["users"].remove(user)
                r["count"] = len(r["users"])
                if not r["users"]:
                    m["reactions"].remove(r)
                return {}
        raise KeyError("no_reaction")

    # -- server
    def start(self):
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                params = {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(length).decode()).items()}
                token = (self.headers.get("Authorization") or "").replace("Bearer ", "")
                method = self.path.strip("/")
                status, payload, headers = stub.handle(method, params, token)
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self.base_url

    @property
    def base_url(self):
        return "http://127.0.0.1:%d" % self.server.server_address[1]

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()

    @classmethod
    def from_scenario(cls, scenario, call_log=None):
        """Scenario JSON: users, members, messages [{channel, user, text, ts?, thread_ts? | thread_of: <index>}], auto_replies."""
        stub = cls(users=scenario.get("users"), members=scenario.get("members"), call_log=call_log)
        stub.auto_replies = scenario.get("auto_replies", [])
        posted = []
        for m in scenario.get("messages", []):
            parent = posted[m["thread_of"]]["ts"] if "thread_of" in m else m.get("thread_ts")
            posted.append(stub.post(m["channel"], m["user"], m["text"], thread_ts=parent, ts=m.get("ts")))
        return stub


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--call-log")
    args = ap.parse_args()
    with open(args.scenario) as fh:
        scenario = json.load(fh)
    stub = SlackStub.from_scenario(scenario, call_log=args.call_log)
    print(stub.start(), flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())

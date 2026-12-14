#!/usr/bin/env python3
"""Local Baymax stub for agent-review-ready tests and evals. Stdlib only. Never talks to a real service.

Serves POST /api/v1/tools/call (read_slack_messages, get_slack_reactions, add_slack_reaction,
remove_slack_reaction only) and POST /api/v1/ask (parses the fixed post-exactly-this-text template and
posts as the shared bot user).

Library:  stub = BaymaxStub(); stub.start(); stub.base_url (point AGENT_REVIEW_READY_BAYMAX_BASE at it)
CLI:      slack_stub.py --scenario scenario.json --call-log calls.jsonl   (prints the base URL, serves forever)
Tokens are "bx-<name>"; `users` maps <name> to a Slack user id. The call log records route and body, never
the token.
"""
import argparse
import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BOT = "U0AQFC46WBT"
TOOLS = ("read_slack_messages", "get_slack_reactions", "add_slack_reaction", "remove_slack_reaction")
ASK_RE = re.compile(r"channel=(\S+) thread_ts=(\S+) text=(.+)$", re.S)


def tskey(ts):
    a, _, b = str(ts).partition(".")
    return (int(a), int(b or 0))


class BaymaxStub:
    def __init__(self, users=None, page_size=200, call_log=None, bot=BOT):
        self.users = dict(users or {})            # token suffix -> user id (only used for auth)
        self.bot = bot
        self.page_size = page_size
        self.messages = {}                        # channel -> [message dicts]
        self.calls = []                           # [{"route", "tool", "body", "status"}]
        self.failures = []                        # [{"match", "kind", "count", "retry_after", "skip"}]
        self.ask_faults = []                      # one-shot: no_post, dup, altered, stray, extra_tool, timeout
        self.ask_hooks = []                       # callables(stub, channel, thread_ts, text) before a post
        self.call_log = call_log
        self.base_sec = int(time.time()) - 600
        self.counter = 0
        self.lock = threading.RLock()
        self.server = None

    # -- data
    def next_ts(self):
        self.counter += 1
        return "%d.%06d" % (self.base_sec, self.counter)

    def post(self, channel, user, text, thread_ts=None, ts=None, **extra):
        with self.lock:
            msg = {"type": "message", "user": user, "text": text, "ts": ts or self.next_ts(),
                   "reply_count": None, "latest_reply": None, "reactions": [], "bot_id": None,
                   "subtype": None, "text_truncated": False}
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
                if user not in r["users"]:
                    r["users"].append(user)
                r["count"] = len(r["users"])
                return
        m["reactions"].append({"name": name, "users": [user], "count": 1})

    def fail(self, match, kind, count=1, retry_after=1, skip=0):
        """match: a tool name, "ask", "tools" (any tool) or "*". kind: 401 403 429 500 504 400 400tool."""
        self.failures.append({"match": match, "kind": kind, "count": count, "retry_after": retry_after, "skip": skip})

    def asks(self):
        return [c for c in self.calls if c["route"] == "ask"]

    def tool_calls(self, tool=None):
        return [c for c in self.calls if c["route"] == "tools/call" and (tool is None or c["tool"] == tool)]

    # -- request handling
    def handle(self, route, body, token):
        with self.lock:
            tool = body.get("tool") if route == "tools/call" else None
            call = {"route": route, "tool": tool, "body": body}
            self.calls.append(call)
            if self.call_log:
                with open(self.call_log, "a") as fh:
                    fh.write(json.dumps(call) + "\n")
            matches = ("*", "ask") if route == "ask" else ("*", "tools", tool)
            for f in self.failures:
                if f["match"] in matches and f["count"] > 0:
                    if f["skip"] > 0:
                        f["skip"] -= 1
                        continue
                    f["count"] -= 1
                    return self.fail_response(f)
            if not token.startswith("bx-") or token[3:] not in self.users:
                return 401, {"success": False, "error": "unauthorized", "error_code": "unauthorized"}, {}
            if route == "ask":
                return self.ask(body)
            if tool not in TOOLS:
                return 400, {"success": False, "error": "tool is not available on this route",
                             "error_code": "invalid_input"}, {}
            try:
                data = getattr(self, "t_" + tool)(body.get("input") or {})
                return 200, {"result": {"data": data, "success": True}, "tool": tool}, {}
            except KeyError as exc:
                code = str(exc.args[0])
                return (404 if code.endswith("not_found") else 400), {
                    "success": False, "error": code, "error_code": code}, {}

    def fail_response(self, f):
        kind = f["kind"]
        status = int(kind[:3])
        headers = {"Retry-After": str(f["retry_after"])} if status == 429 else {}
        return status, {"success": False, "error": "stub %s" % kind, "error_code": "stub_%s" % status}, headers

    def paged(self, items, p):
        size = min(int(p.get("limit") or self.page_size), self.page_size)
        start = int(p.get("cursor") or 0)
        more = start + size < len(items)
        page = items[start:start + size]
        return {"count": len(page), "has_more": more, "messages": page,
                "next_cursor": str(start + size) if more else None, "truncated": False}

    def t_read_slack_messages(self, p):
        ch = p["channel_id"]
        if p.get("thread_ts"):
            if self.get(ch, p["thread_ts"]) is None:
                raise KeyError("thread_not_found")
            msgs = sorted(self.thread(ch, p["thread_ts"]), key=lambda m: tskey(m["ts"]))
        else:
            oldest = float(p.get("oldest") or 0)
            msgs = [m for m in self.messages.get(ch, [])
                    if (not m.get("thread_ts") or m["thread_ts"] == m["ts"]) and float(m["ts"]) >= oldest]
            msgs.sort(key=lambda m: tskey(m["ts"]), reverse=True)
        return self.paged([json.loads(json.dumps(m)) for m in msgs], p)

    def t_get_slack_reactions(self, p):
        m = self.get(p["channel_id"], p["timestamp"])
        if m is None:
            raise KeyError("message_not_found")
        return {"channel_id": p["channel_id"], "reactions": json.loads(json.dumps(m.get("reactions", [])))}

    def t_add_slack_reaction(self, p):
        if self.get(p["channel_id"], p["timestamp"]) is None:
            raise KeyError("message_not_found")
        self.react(p["channel_id"], p["timestamp"], p["name"], self.bot)
        return {"channel_id": p["channel_id"], "name": p["name"], "timestamp": p["timestamp"]}

    def t_remove_slack_reaction(self, p):
        m = self.get(p["channel_id"], p["timestamp"])
        for r in (m or {}).get("reactions", []):
            if r["name"] == p["name"] and self.bot in r["users"]:
                r["users"].remove(self.bot)
                r["count"] = len(r["users"])
                if not r["users"]:
                    m["reactions"].remove(r)
                return {"channel_id": p["channel_id"], "name": p["name"], "removed": True, "timestamp": p["timestamp"]}
        return {"channel_id": p["channel_id"], "name": p["name"], "removed": False, "timestamp": p["timestamp"]}

    def ask(self, body):
        m = ASK_RE.search(body.get("query") or "")
        if not m:
            return 200, {"query_id": "q", "response": {"format": "markdown", "text": "no post requested"},
                         "model": "sonnet", "tools_used": [], "stop_reason": "end_turn"}, {}
        channel, thread_ts, raw = m.group(1), m.group(2), m.group(3)
        text = json.loads(raw)
        fault = self.ask_faults.pop(0) if self.ask_faults else None
        for hook in list(self.ask_hooks):
            hook(self, channel, thread_ts, text)
        tools = ["baymax_post_slack_message"]
        if fault == "no_post":
            pass
        elif fault == "altered":
            self.post(channel, self.bot, text + " (edited)", thread_ts=thread_ts)
        elif fault == "stray":
            self.post(channel, self.bot, text)
        else:
            self.post(channel, self.bot, text, thread_ts=thread_ts)
            if fault == "dup":
                self.post(channel, self.bot, text, thread_ts=thread_ts)
        if fault == "extra_tool":
            tools.append("baymax_read_slack_messages")
        if fault == "timeout":
            return 504, {"success": False, "error": "timeout", "error_code": "timeout"}, {}
        return 200, {"query_id": "q", "response": {"format": "markdown", "text": "Posted the message."},
                     "model": "sonnet", "tools_used": tools, "stop_reason": "end_turn"}, {}

    # -- server
    def start(self):
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                try:
                    body = json.loads(self.rfile.read(length).decode() or "{}")
                except ValueError:
                    body = {}
                token = (self.headers.get("Authorization") or "").replace("Bearer ", "")
                route = self.path.replace("/api/v1/", "").strip("/")
                status, payload, headers = stub.handle(route, body, token)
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
        threading.Thread(target=lambda: self.server.serve_forever(poll_interval=0.02), daemon=True).start()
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
        """Scenario JSON: users, messages [{channel, user, text, ts?, thread_ts? | thread_of: <index>, reactions?}]."""
        stub = cls(users=scenario.get("users"), call_log=call_log)
        posted = []
        for m in scenario.get("messages", []):
            parent = posted[m["thread_of"]]["ts"] if "thread_of" in m else m.get("thread_ts")
            msg = stub.post(m["channel"], m["user"], m["text"], thread_ts=parent, ts=m.get("ts"))
            for r in m.get("reactions", []):
                stub.react(m["channel"], msg["ts"], r["name"], r["user"])
            posted.append(msg)
        return stub


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--call-log")
    args = ap.parse_args()
    with open(args.scenario) as fh:
        scenario = json.load(fh)
    stub = BaymaxStub.from_scenario(scenario, call_log=args.call_log)
    print(stub.start(), flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())

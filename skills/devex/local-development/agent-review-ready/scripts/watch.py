#!/usr/bin/env python3
"""agent-review-ready watcher: polls a Slack channel for PR links, claims PRs with a
thread reply plus a team emoji, queues review jobs, gates posting behind a Slack DM,
and posts one GitHub review. Stdlib only. It never runs Claude or any PR code.

Modes:   watch.py --once | --loop [--max-cycles N]
Agent:   next-job | prepare-diff --job ID | heartbeat ID | ack ID [--outcome X]
         gate-wait --job ID --findings F | post --job ID --findings F | release PR_URL
Every command takes --config PATH (default ~/.config/agent-review-ready/config.json).
stdout carries only job JSON lines (--once/--loop) or zero/one result line (commands);
all logs go to stderr. The Slack token is read from a file and never logged.

Exit codes: 0 ok, 1 config/usage, 2 auth or scope, 3 lock held, 4 Slack/network/429,
5 post refused (human gate), 6 yielded to an earlier claim, 7 post retries exhausted.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

SCHEMA = "agent-review-ready/job/v1"
EXAMPLE = "agent-review-ready.example.json"
DEFAULT_CONFIG = "~/.config/agent-review-ready/config.json"
TRIGGER = "/agent-review-local"
WATCH_LOCK_TTL = 15 * 60
STATE_LOCK_TTL = 30
STATE_LOCK_WAIT = 5.0
STALL_SECONDS = 2 * 3600
GATE_CHUNK = 3900
RETRY_AFTER_CAP = 300
GATE_POLL_SECONDS = 10
AUTH_ERRORS = {"invalid_auth", "not_authed", "token_revoked", "token_expired", "account_inactive",
               "missing_scope", "not_allowed_token_type"}
IGNORED_SUBTYPES = {"channel_join", "channel_leave", "message_deleted", "thread_broadcast"}
CLAIM_RE = re.compile(r"^claiming: <@(U[A-Z0-9]+)> via (zellij|iterm), skills: (none|[a-z0-9-]+(,[a-z0-9-]+)*)$")
SKILL_RE = re.compile(r"^[a-z0-9-]+$")
PLUGIN_SKILL_RE = re.compile(r"^[a-z0-9-]+:[a-z0-9-]+$")
PR_URL_RE = re.compile(r"(?:^|[\s<(|])https?://([^/\s|>]+)/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/pull/(\d+)(?!\d)")
REASK_TEXT = "Reply post or discard"
CHUNK_RE = re.compile(r"^part \d+/\d+\n")


# ----------------------------------------------------------------------------- errors / time

class Exit(Exception):
    def __init__(self, code, msg=""):
        Exception.__init__(self, msg)
        self.code = code
        self.msg = msg


class AuthError(Exception):
    def __init__(self, code, needed=None):
        Exception.__init__(self, code)
        self.code = code
        self.needed = needed


class RateLimited(Exception):
    def __init__(self, retry_after=30):
        Exception.__init__(self, "ratelimited")
        self.retry_after = retry_after


class SlackFatal(Exception):
    pass


class SlackError(Exception):
    def __init__(self, code, data=None):
        Exception.__init__(self, code)
        self.code = code
        self.data = data or {}


class GhError(Exception):
    def __init__(self, status, msg):
        Exception.__init__(self, msg)
        self.status = status


def log(msg):
    print("agent-review-ready: %s" % msg, file=sys.stderr, flush=True)


def now():
    return time.time()


def sleep(seconds):
    scale = float(os.environ.get("AGENT_REVIEW_READY_TIME_SCALE", "1"))
    if seconds > 0 and scale > 0:
        time.sleep(seconds * scale)


def tskey(ts):
    parts = str(ts).split(".")
    return (int(parts[0]), int(parts[1]) if len(parts) > 1 and parts[1] else 0)


def parse_iso(value):
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return 0.0


def safe_id(job_id):
    return job_id.replace("#", "_")


def atomic_write(path, text):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


# ----------------------------------------------------------------------------- config

class Config:
    def __init__(self, data, token):
        self.data = data
        self.token = token
        self.slack_user_id = data["slack_user_id"]
        self.channel_id = data["channel_id"]
        self.claim_emoji = data["claim_emoji"].strip(":")
        self.repo_allowlist = data["repo_allowlist"]
        self.review_skills = data["review_skills"]
        self.labels = data["_labels"]
        self.human_gate = data["human_gate"]
        self.gate_timeout_hours = data["gate_timeout_hours"]
        self.settle_seconds = data["settle_seconds"]
        self.lookback_hours = data["claim_lookback_hours"]
        self.watch_days = data["claim_watch_days"]
        self.poll_interval = data["poll_interval_seconds"]
        self.state_dir = os.path.expanduser(data["state_dir"])
        self.launch_mode = data["launch_mode"]
        self.notify = data["notify"]
        self.max_messages = data["max_messages_per_cycle"]
        self.slack_base = check_slack_base(os.environ.get("AGENT_REVIEW_READY_SLACK_BASE") or data["slack_api_base"])
        self._github_login = data.get("github_login")

    def claim_text(self):
        skills = ",".join(self.labels) if self.labels else "none"
        return "claiming: <@%s> via %s, skills: %s" % (self.slack_user_id, self.launch_mode, skills)

    def repo_allowed(self, full_name):
        return any(fnmatch.fnmatch(full_name.lower(), p.lower()) for p in self.repo_allowlist)


def check_slack_base(base):
    """urllib also opens file:// URLs; only https (or plain http on loopback, for the test stub) is allowed."""
    parts = urllib.parse.urlsplit(str(base))
    loopback = parts.hostname in ("127.0.0.1", "localhost", "::1")
    if parts.scheme == "https" or (parts.scheme == "http" and loopback):
        return base
    raise Exit(1, "slack_api_base %r must be an https URL" % (base,))


def _bad(msg):
    raise Exit(1, "%s (see %s)" % (msg, EXAMPLE))


def load_config(path):
    path = os.path.expanduser(path or DEFAULT_CONFIG)
    try:
        with open(path) as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        _bad("config %s missing or invalid: %s" % (path, exc))
    if not isinstance(data, dict):
        _bad("config %s must be a JSON object" % path)
    defaults = {
        "repo_allowlist": ["Workiva/*"], "review_skills": [], "review_skill_labels": {},
        "human_gate": True, "gate_timeout_hours": 24, "settle_seconds": 20,
        "claim_lookback_hours": 24, "claim_watch_days": 14, "poll_interval_seconds": 300,
        "state_dir": "~/.local/state/agent-review-ready", "launch_mode": "iterm",
        "slack_api_base": "https://slack.com/api", "max_messages_per_cycle": 100,
    }
    for k, v in defaults.items():
        data.setdefault(k, v)
    data.setdefault("notify", data["launch_mode"] == "iterm")
    for k in ("slack_token_file", "slack_user_id", "channel_id", "claim_emoji"):
        if not data.get(k) or not isinstance(data[k], str):
            _bad("config key %s is required" % k)
    if not re.match(r"^U[A-Z0-9]+$", data["slack_user_id"]):
        _bad("slack_user_id %r is not a Slack user id" % data["slack_user_id"])
    if data["launch_mode"] not in ("zellij", "iterm"):
        _bad("launch_mode must be zellij or iterm")
    if not isinstance(data["human_gate"], bool):
        _bad("human_gate must be true or false")
    for k in ("gate_timeout_hours", "settle_seconds", "claim_lookback_hours", "claim_watch_days",
              "poll_interval_seconds", "max_messages_per_cycle"):
        if not isinstance(data[k], (int, float)) or isinstance(data[k], bool) or data[k] < 0:
            _bad("config key %s must be a non-negative number" % k)
    if data["poll_interval_seconds"] > 600:
        _bad("poll_interval_seconds %s is over 600 (must stay below the 15-minute lock TTL)"
             % data["poll_interval_seconds"])
    if not isinstance(data["repo_allowlist"], list) or not isinstance(data["review_skills"], list):
        _bad("repo_allowlist and review_skills must be lists")
    labels = []
    mapping = data["review_skill_labels"]
    for name in data["review_skills"]:
        if not isinstance(name, str):
            _bad("review_skills entry %r is not a string" % (name,))
        if SKILL_RE.match(name):
            labels.append(name)
        elif PLUGIN_SKILL_RE.match(name):
            label = mapping.get(name)
            if not isinstance(label, str) or not SKILL_RE.match(label):
                _bad("review skill %r needs a review_skill_labels entry with a [a-z0-9-]+ label" % name)
            labels.append(label)
        else:
            _bad("review skill name %r must match [a-z0-9-]+" % name)
    data["_labels"] = labels
    token_path = os.path.expanduser(data["slack_token_file"])
    try:
        with open(token_path) as fh:
            token = fh.read().strip()
    except OSError as exc:
        _bad("cannot read slack_token_file: %s" % exc.strerror)
    try:
        if os.stat(token_path).st_mode & 0o077:
            log("warning: %s is readable by other users; run chmod 600 on it" % token_path)
    except OSError:
        pass
    if not token.startswith("xoxp-"):
        _bad("slack token must be a per-user xoxp- token; bot tokens are unsupported")
    return Config(data, token)


# ----------------------------------------------------------------------------- locks / store

def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except (PermissionError, ValueError, TypeError):
        return True
    return True


class FileLock:
    """Exclusive-create lock file holding {pid, host, time}."""

    def __init__(self, path, ttl):
        self.path = path
        self.ttl = ttl
        self.held = False

    def _read(self):
        try:
            with open(self.path) as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return None

    def _stale(self, info):
        if info is None:
            try:
                return time.time() - os.path.getmtime(self.path) > 5
            except OSError:
                return True
        if info.get("host") == socket.gethostname() and not pid_alive(info.get("pid")):
            return True
        return now() - float(info.get("time", 0)) > self.ttl

    def _payload(self):
        return json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "time": now()})

    def acquire(self, wait=0.0):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        deadline = time.monotonic() + wait
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                info = self._read()
                if self._stale(info):
                    try:
                        os.unlink(self.path)
                    except OSError:
                        pass
                    continue
                if time.monotonic() >= deadline:
                    return False
                time.sleep(0.05)
                continue
            with os.fdopen(fd, "w") as fh:
                fh.write(self._payload())
            self.held = True
            return True

    def refresh(self):
        if self.held:
            atomic_write(self.path, self._payload())

    def release(self):
        if self.held:
            self.held = False
            try:
                os.unlink(self.path)
            except OSError:
                pass


class Store:
    """state.json + jobs.jsonl, each read-modify-write under a short state.lock."""

    def __init__(self, state_dir):
        self.dir = state_dir
        self.state_path = os.path.join(state_dir, "state.json")
        self.jobs_path = os.path.join(state_dir, "jobs.jsonl")
        self.lock_path = os.path.join(state_dir, "state.lock")

    def load(self):
        state = {}
        try:
            with open(self.state_path) as fh:
                text = fh.read()
            if text.strip():
                state = json.loads(text)
        except OSError:
            pass
        except ValueError as exc:
            raise Exit(1, "%s is corrupt (%s); move it aside to start fresh" % (self.state_path, exc))
        if not isinstance(state, dict):
            raise Exit(1, "%s is corrupt: not a JSON object" % self.state_path)
        state.setdefault("version", 1)
        state.setdefault("claims", {})
        jobs = []
        try:
            with open(self.jobs_path) as fh:
                for line in fh:
                    if line.strip():
                        jobs.append(json.loads(line))
        except OSError:
            pass
        except ValueError as exc:
            raise Exit(1, "%s is corrupt (%s); move it aside to start fresh" % (self.jobs_path, exc))
        return state, jobs

    def state(self):
        return self.load()[0]

    def jobs(self):
        return self.load()[1]

    def update(self, fn):
        lock = FileLock(self.lock_path, STATE_LOCK_TTL)
        if not lock.acquire(wait=STATE_LOCK_WAIT):
            raise Exit(1, "state.lock still held after %ss" % STATE_LOCK_WAIT)
        try:
            state, jobs = self.load()
            before = (json.dumps(state, sort_keys=True), json.dumps(jobs, sort_keys=True))
            result = fn(state, jobs)
            if json.dumps(state, sort_keys=True) != before[0]:
                atomic_write(self.state_path, json.dumps(state, indent=1, sort_keys=True))
            if json.dumps(jobs, sort_keys=True) != before[1]:
                atomic_write(self.jobs_path, "".join(json.dumps(j, sort_keys=True) + "\n" for j in jobs))
            return result
        finally:
            lock.release()


# ----------------------------------------------------------------------------- Slack / GitHub

class Slack:
    def __init__(self, base, token, before_call=None):
        self.base = base.rstrip("/")
        self.token = token
        self.before_call = before_call

    def call(self, method, **params):
        if self.before_call:
            self.before_call()
        body = urllib.parse.urlencode({k: (str(v).lower() if isinstance(v, bool) else v)
                                       for k, v in params.items() if v is not None}).encode()
        last = None
        for attempt in range(4):
            req = urllib.request.Request("%s/%s" % (self.base, method), data=body, headers={
                "Authorization": "Bearer %s" % self.token,
                "Content-Type": "application/x-www-form-urlencoded"})
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = json.loads(resp.read().decode() or "{}")
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    try:
                        retry = int(exc.headers.get("Retry-After", 30))
                    except (TypeError, ValueError):
                        retry = 30
                    raise RateLimited(retry)
                last = "HTTP %s" % exc.code
                if exc.code < 500:
                    raise SlackFatal("%s: %s" % (method, last))
            except (urllib.error.URLError, OSError, ValueError) as exc:
                last = str(exc)
            else:
                if data.get("ok"):
                    return data
                err = data.get("error", "unknown_error")
                if err in AUTH_ERRORS:
                    raise AuthError(err, data.get("needed"))
                if err == "ratelimited":
                    raise RateLimited(int(data.get("retry_after", 30)))
                raise SlackError(err, data)
            if attempt < 3:
                sleep(2 ** attempt)
        raise SlackFatal("%s failed after retries: %s" % (method, last))

    def pages(self, method, key, **params):
        cursor = None
        while True:
            data = self.call(method, cursor=cursor, **params)
            for item in data.get(key, []):
                yield item
            cursor = (data.get("response_metadata") or {}).get("next_cursor")
            if not cursor:
                return


class GH:
    def run(self, args, stdin=None):
        try:
            proc = subprocess.run(["gh"] + args, input=stdin, capture_output=True, text=True)
        except OSError as exc:
            raise GhError(None, "gh not runnable: %s" % exc)
        if proc.returncode != 0:
            m = re.search(r"HTTP (\d{3})", proc.stderr + proc.stdout)
            raise GhError(int(m.group(1)) if m else None, (proc.stderr or proc.stdout).strip())
        return proc.stdout

    def api(self, path, paginate=False, accept=None):
        args = ["api"] + (["--paginate"] if paginate else []) + (["-H", "Accept: " + accept] if accept else []) + [path]
        out = self.run(args)
        if accept:
            return out
        items, dec, i = [], json.JSONDecoder(), 0
        out = out.strip()
        while i < len(out):
            obj, j = dec.raw_decode(out, i)
            i = j
            while i < len(out) and out[i].isspace():
                i += 1
            if isinstance(obj, list):
                items.extend(obj)
            else:
                return obj
        return items

    def post(self, path, payload):
        return json.loads(self.run(["api", "-X", "POST", path, "--input", "-"], stdin=json.dumps(payload)) or "{}")

    def login(self):
        return self.api("user")["login"]


# ----------------------------------------------------------------------------- helpers

def extract_pr_refs(text):
    seen, refs = set(), []
    for m in PR_URL_RE.finditer(text or ""):
        if m.group(2) in (".", "..") or m.group(3) in (".", ".."):
            continue
        ref = (m.group(1).lower(), m.group(2), m.group(3), int(m.group(4)))
        if ref not in seen:
            seen.add(ref)
            refs.append(ref)
    return refs


def parse_pr_url(url):
    m = re.match(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/pull/(\d+)/?$", url or "")
    if not m or m.group(1) in (".", "..") or m.group(2) in (".", ".."):
        raise Exit(1, "not a github.com PR URL: %s" % url)
    return m.group(1), m.group(2), int(m.group(3))


def pr_key(owner, repo, number):
    return "%s/%s#%d" % (owner, repo, number)


def split_chunks(text, limit):
    chunks, cur = [], ""
    for line in text.splitlines(True):
        while len(line) > limit:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(line[:limit])
            line = line[limit:]
        if len(cur) + len(line) > limit:
            chunks.append(cur)
            cur = ""
        cur += line
    if cur:
        chunks.append(cur)
    return chunks


def slack_escape(value):
    """Slack mrkdwn treats & < > as markup; escape them so review text cannot render as a link or mention."""
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_gate_text(job_id, pr_url, body, findings):
    lines = ["agent-review-ready gate: %s" % job_id, pr_url, "", "Review body:", slack_escape(body), "",
             "Findings (%d):" % len(findings)]
    for f in findings:
        lines.append("- %s:%s [%s/%s] %s" % tuple(slack_escape(f.get(k)) for k in ("path", "line", "side",
                                                                                   "severity", "text")))
    lines += ["", "Reply in this thread with `post` to post this review, or `discard`."]
    return "\n".join(lines)


def load_findings(path):
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
        data = json.loads(raw.decode())
    except (OSError, ValueError) as exc:
        raise Exit(1, "findings file unreadable: %s" % exc)
    if not isinstance(data, dict) or not isinstance(data.get("body", ""), str) \
            or not isinstance(data.get("findings", []), list):
        raise Exit(1, "findings file must be {body, findings: [...]}")
    if not all(isinstance(f, dict) for f in data.get("findings", [])):
        raise Exit(1, "every entry in findings must be an object")
    return data, hashlib.sha512(raw).hexdigest()


# ----------------------------------------------------------------------------- watcher

class Watcher:
    def __init__(self, cfg, slack=None, gh=None, store=None, mode="once", watch_lock=None):
        self.cfg = cfg
        self.mode = mode
        self.watch_lock = watch_lock
        self.slack = slack or Slack(cfg.slack_base, cfg.token,
                                    before_call=(lambda: self.watch_lock.refresh() if self.watch_lock else None))
        self.gh = gh or GH()
        self.store = store or Store(cfg.state_dir)
        self.new_jobs = []
        self.new_claims_posted = False
        self._members = None
        self._login = cfg._github_login

    # -- small utilities
    @property
    def github_login(self):
        if not self._login:
            self._login = self.gh.login()
        return self._login

    def members(self):
        if self._members is None:
            self._members = set(self.slack.pages("conversations.members", "members",
                                                 channel=self.cfg.channel_id, limit=200))
        return self._members

    def reset_cycle(self):
        self._members = None
        self.new_jobs = []
        self.new_claims_posted = False

    def thread(self, channel, ts):
        return list(self.slack.pages("conversations.replies", "messages", channel=channel, ts=ts, limit=200))

    def valid_claims(self, messages, parent_ts):
        """Matching claim replies, earliest first. The reply author must equal the named user."""
        out = []
        members = None
        for m in messages:
            if m.get("ts") == parent_ts:
                continue
            match = CLAIM_RE.match((m.get("text") or "").strip())
            if not match or m.get("user") != match.group(1):
                continue
            if m.get("user") != self.cfg.slack_user_id:
                if members is None:
                    members = self.members()
                if m.get("user") not in members:
                    continue
            out.append(m)
        return sorted(out, key=lambda m: tskey(m["ts"]))

    def say(self, claim, text):
        """Thread note on the claim thread. Only auth errors propagate."""
        try:
            self.slack.call("chat.postMessage", channel=claim["channel"], thread_ts=claim["thread_ts"],
                            text=text, unfurl_links=False, unfurl_media=False)
        except (RateLimited, SlackFatal, SlackError) as exc:
            log("thread note failed: %s" % exc)

    def drop_own_reply(self, claim):
        ts = claim.get("reply_ts")
        if not ts:
            return
        try:
            self.slack.call("chat.delete", channel=claim["channel"], ts=ts)
        except (SlackError, SlackFatal, RateLimited):
            try:
                self.slack.call("chat.update", channel=claim["channel"], ts=ts, text="released")
            except (SlackError, SlackFatal, RateLimited) as exc:
                log("could not delete or update own claim reply: %s" % exc)

    def drop_emoji(self, claim):
        if claim.get("emoji_added"):
            try:
                self.slack.call("reactions.remove", channel=claim["channel"], timestamp=claim["thread_ts"],
                                name=self.cfg.claim_emoji)
            except (SlackError, SlackFatal, RateLimited) as exc:
                log("could not remove emoji: %s" % exc)

    def strip_job_entries(self, key, jobs):
        jobs[:] = [j for j in jobs if j["job"].get("repo") + "#" + str(j["job"].get("number")) != key]

    def yield_claim(self, key):
        claim = self.store.state()["claims"].get(key)
        if not claim:
            return

        def fn(state, jobs):
            state["claims"].pop(key, None)
            self.strip_job_entries(key, jobs)
        self.drop_own_reply(claim)
        self.drop_emoji(claim)
        self.store.update(fn)

    def release_claim(self, key):
        claim = self.store.state()["claims"].get(key)
        if not claim or claim["status"] == "released":
            return
        self.drop_own_reply(claim)
        self.drop_emoji(claim)

        def fn(state, jobs):
            c = state["claims"].get(key)
            if c:
                c["status"] = "released"
                c["updated_at"] = now()
            self.strip_job_entries(key, jobs)
        self.store.update(fn)

    def still_winner(self, key, claim):
        try:
            msgs = self.thread(claim["channel"], claim["thread_ts"])
            valid = self.valid_claims(msgs, claim["thread_ts"])
        except SlackError as exc:
            log("claim re-read failed: %s" % exc)
            raise  # fail closed: unknown winner must not post or start work (main maps SlackError to exit 4)
        mine = claim.get("reply_ts")
        return not any(tskey(m["ts"]) < tskey(mine) and m.get("user") != self.cfg.slack_user_id for m in valid)

    # -- cycle
    def run_cycle(self):
        self.reset_cycle()
        self.scan()
        if self.new_claims_posted:
            sleep(self.cfg.settle_seconds)
        self.resolve()
        return self.emit()

    def scan(self):
        self.maintain()
        self.scan_channel()

    # maintenance of existing claims: expiry, orphan gates, stalls, triggers
    def maintain(self):
        state = self.store.state()
        for key in list(state["claims"]):
            claim = state["claims"][key]
            if claim["status"] == "released":
                if now() - float(claim.get("updated_at", now())) > self.cfg.watch_days * 86400:
                    self.store.update(lambda s, j, k=key: s["claims"].pop(k, None))
                continue
            if claim["status"] == "claiming":
                continue
            if now() - tskey(claim["claim_ts"] or claim["thread_ts"])[0] > self.cfg.watch_days * 86400:
                log("dropping %s after claim_watch_days" % key)
                self.store.update(lambda s, j, k=key: (s["claims"].pop(k, None), self.strip_job_entries(k, j)))
                continue
            self.expire_gate(key, claim)
            self.stall_check(key)
            try:
                self.check_pr(key)
            except (GhError, SlackError) as exc:
                log("maintenance for %s failed: %s" % (key, exc))

    def expire_gate(self, key, claim):
        pg = claim.get("pending_gate")
        if claim["status"] != "gated" or not pg or pg.get("outcome"):
            return
        if now() - pg["started_at"] <= self.cfg.gate_timeout_hours * 3600:
            return
        self.finish_round(key, pg["job_id"], "timeout")
        self.say(claim, "agent-review-ready: gate for %s expired without a reply; nothing was posted." % pg["job_id"])
        self.store.update(lambda s, j: [j.remove(e) for e in list(j) if e["job"]["job_id"].split("#")[0] ==
                                        pg["job_id"].split("#")[0]])

    def finish_round(self, key, job_id, outcome, **extra):
        def fn(state, jobs):
            c = state["claims"].get(key)
            if not c:
                return
            pg = c.get("pending_gate")
            if pg and pg.get("job_id") == job_id and not pg.get("outcome"):
                pg["outcome"] = outcome
            if not any(r.get("job_id") == job_id for r in c["rounds"]):
                c["rounds"].append(dict({"job_id": job_id, "outcome": outcome}, **extra))
            if c["status"] != "released":  # a released claim stays released; a late gate must not revive it
                c["status"] = "done"
            c["updated_at"] = now()
        self.store.update(fn)

    def stall_check(self, key):
        for entry in list(self.store.jobs()):
            job = entry["job"]
            if job["repo"] + "#" + str(job["number"]) != key or entry["status"] != "reviewing":
                continue
            claim = self.store.state()["claims"].get(key)
            if not claim or claim["status"] != "reviewing":
                continue
            if now() - entry["updated_at"] <= STALL_SECONDS:
                continue
            if entry["job_id"].endswith("#2"):
                log("second stall for %s: releasing" % key)
                self.release_claim(key)
                continue
            self.reemit_stalled(entry)

    def reemit_stalled(self, entry):
        new_job = dict(entry["job"], job_id=entry["job_id"] + "#2")
        new_job["bundle_dir"] = self.bundle_dir(new_job["job_id"])

        def fn(state, jobs):
            for e in jobs:
                if e["job_id"] == entry["job_id"]:
                    e["status"] = "superseded"
            jobs.append({"job_id": new_job["job_id"], "job": new_job,
                         "status": "reviewing" if self.mode == "once" else "queued",
                         "emitted_at": now(), "updated_at": now()})
        self.store.update(fn)
        self.new_jobs.append(new_job)

    def check_pr(self, key):
        claim = self.store.state()["claims"].get(key)
        owner, repo, number = parse_key(key)
        pr = self.gh.api("repos/%s/%s/pulls/%d" % (owner, repo, number))
        if pr.get("state") != "open" or pr.get("merged"):
            log("%s is closed or merged; dropping" % key)
            self.store.update(lambda s, j: (s["claims"].pop(key, None), self.strip_job_entries(key, j)))
            return
        author = (pr.get("user") or {}).get("login", "")
        if author.endswith("[bot]") or claim["status"] in ("claiming", "released"):
            return
        comments = self.gh.api("repos/%s/%s/issues/%d/comments" % (owner, repo, number), paginate=True)
        base_ts = float(claim["claim_ts"] or 0)
        handled = set(claim.get("handled_comment_ids", []))
        triggers = []
        for c in comments:
            body = (c.get("body") or "").strip().splitlines()
            if not body or body[0].strip() != TRIGGER:
                continue
            if (c.get("user") or {}).get("login") != author or c["id"] in handled:
                continue
            if parse_iso(c.get("created_at")) < base_ts:
                continue
            triggers.append(c)
        if not triggers or claim["status"] not in ("done", "post_failed"):
            return
        latest = max(triggers, key=lambda c: c["id"])
        # A trigger that arrived while this claim was busy (before it finished) was not missed by an offline
        # watcher, however long the gate took, so only triggers newer than the finish time can be stale.
        arrived_while_busy = parse_iso(latest["created_at"]) <= float(claim.get("updated_at") or 0)
        if not arrived_while_busy and now() - parse_iso(latest["created_at"]) > self.cfg.gate_timeout_hours * 3600:
            self.offline_notice(key, claim, latest, author)
            return
        ids = [c["id"] for c in triggers]
        self.store.update(lambda s, j: s["claims"][key]["handled_comment_ids"].extend(ids))
        for cid in sorted(ids):
            try:
                self.gh.post("repos/%s/%s/issues/%d/comments" % (owner, repo, number),
                             {"body": "agent-review-local ack-trigger %s" % cid})
            except GhError as exc:
                log("ack-trigger %s failed: %s" % (cid, exc))
        self.create_job(key, "rereview", trigger_id=latest["id"], head_sha=pr["head"]["sha"])

    def offline_notice(self, key, claim, comment, author_login):
        marker = "trigger %s" % comment["id"]
        try:
            msgs = self.thread(claim["channel"], claim["thread_ts"])
        except SlackError:
            msgs = []
        if not any("agent-review-local" in (m.get("text") or "") and marker in (m.get("text") or "") for m in msgs):
            self.say(claim, "<@%s> <@%s> agent-review-local %s arrived while this reviewer's watcher was offline "
                            "and was not reviewed; releasing the claim. Repost the PR link for a new claim."
                     % (claim.get("author_slack_id", ""), self.cfg.slack_user_id, marker))
        self.release_claim(key)

    # -- channel scan and claiming
    def scan_channel(self):
        oldest = now() - self.cfg.lookback_hours * 3600
        used = 0
        history = self.slack.pages("conversations.history", "messages", channel=self.cfg.channel_id,
                                   oldest="%.6f" % oldest, limit=200)
        for msg in history:
            pending = self.pending_prs(msg)
            if not pending:
                continue
            if used >= self.cfg.max_messages:
                break
            used += 1
            for owner, repo, number in pending:
                try:
                    self.claim_pr(msg, owner, repo, number)
                except (GhError, SlackError) as exc:
                    log("claim of %s failed: %s" % (pr_key(owner, repo, number), exc))

    def pending_prs(self, msg):
        ts = msg.get("ts")
        if not ts or (msg.get("thread_ts") and msg["thread_ts"] != ts):
            return []
        if msg.get("subtype") in IGNORED_SUBTYPES:
            return []
        out = []
        claims = self.store.state()["claims"]
        for host, owner, repo, number in extract_pr_refs(msg.get("text")):
            if host != "github.com":
                log("ignoring non-github.com PR link host %s" % host)
                continue
            if not self.cfg.repo_allowed("%s/%s" % (owner, repo)):
                log("ignoring %s/%s#%d: not in repo_allowlist" % (owner, repo, number))
                continue
            if msg.get("user") == self.cfg.slack_user_id:
                continue
            key = pr_key(owner, repo, number)
            claim = claims.get(key)
            if claim:
                if claim["status"] != "released" or tskey(ts) <= tskey(claim["thread_ts"]):
                    if claim["status"] != "released":
                        log("%s already has a claim entry; skipping message %s" % (key, ts))
                    continue
            elif msg.get("edited"):
                log("skipping edited message %s" % ts)
                continue
            out.append((owner, repo, number))
        return out

    def claim_pr(self, msg, owner, repo, number):
        key = pr_key(owner, repo, number)
        try:
            pr = self.gh.api("repos/%s/%s/pulls/%d" % (owner, repo, number))
        except GhError as exc:
            if exc.status in (403, 404):
                log("skipping %s: HTTP %s" % (key, exc.status))
                return
            raise
        if pr.get("state") != "open" or pr.get("merged") or pr.get("draft"):
            log("skipping %s: not an open non-draft PR" % key)
            return
        head_repo = ((pr.get("head") or {}).get("repo") or {}).get("full_name", "")
        if head_repo.lower() != ("%s/%s" % (owner, repo)).lower():
            log("skipping %s: fork or deleted head repo" % key)
            return
        if (pr.get("user") or {}).get("login", "").lower() == self.github_login.lower():
            return
        channel, ts = self.cfg.channel_id, msg["ts"]
        replies = self.thread(channel, ts) if msg.get("reply_count") else []
        valid = self.valid_claims(replies, ts)
        if valid:
            used = {c.get("reply_ts") for k, c in self.store.state()["claims"].items() if k != key}
            mine = [m for m in valid if m.get("user") == self.cfg.slack_user_id and m["ts"] not in used]
            others = [m for m in valid if m.get("user") != self.cfg.slack_user_id]
            if others and (not mine or tskey(others[0]["ts"]) < tskey(mine[0]["ts"])):
                log("%s already claimed by %s" % (key, others[0].get("user")))
                return
            if mine:
                self.record_claim(key, msg, mine[0]["ts"], pr)  # adopt our own orphaned reply
                return
        reactions = self.slack.call("reactions.get", channel=channel, timestamp=ts)
        # Only another person's emoji means a human claimed it; ours stays on the parent after a sibling PR
        # in the same message resolves, and must not block the remaining siblings.
        human_emoji = any(
            r.get("name") == self.cfg.claim_emoji
            and any(u != self.cfg.slack_user_id for u in (r.get("users") or [None]))
            for r in (reactions.get("message") or {}).get("reactions", []))
        if human_emoji:
            log("%s has the claim emoji but no claim reply; treating as human-claimed" % key)
            return
        posted = self.slack.call("chat.postMessage", channel=channel, thread_ts=ts, text=self.cfg.claim_text(),
                                 unfurl_links=False, unfurl_media=False)
        self.record_claim(key, msg, posted["ts"], pr)
        self.new_claims_posted = True

    def record_claim(self, key, msg, reply_ts, pr):
        entry = {"status": "claiming", "claim_ts": None, "thread_ts": msg["ts"], "channel": self.cfg.channel_id,
                 "reply_ts": reply_ts, "emoji_added": False, "updated_at": now(), "pending_gate": None,
                 "rounds": [], "handled_comment_ids": [], "author_slack_id": msg.get("user", ""),
                 "head_sha": pr["head"]["sha"], "round": 0}
        self.store.update(lambda s, j: s["claims"].__setitem__(key, entry))

    def resolve(self):
        for key, claim in list(self.store.state()["claims"].items()):
            if claim["status"] != "claiming":
                continue
            try:
                self.resolve_one(key, claim)
            except SlackError as exc:
                log("could not resolve claim for %s: %s" % (key, exc))

    def resolve_one(self, key, claim):
        msgs = self.thread(claim["channel"], claim["thread_ts"])
        valid = self.valid_claims(msgs, claim["thread_ts"])
        mine = claim["reply_ts"]
        if any(tskey(m["ts"]) < tskey(mine) and m.get("user") != self.cfg.slack_user_id for m in valid):
            log("lost the claim race for %s; yielding" % key)
            self.yield_claim(key)
            return
        if not any(m["ts"] == mine for m in valid):
            log("own claim reply for %s is gone; dropping the entry" % key)
            self.store.update(lambda s, j: s["claims"].pop(key, None))
            return
        info = self.slack.call("reactions.get", channel=claim["channel"], timestamp=claim["thread_ts"])
        names = [r.get("name") for r in (info.get("message") or {}).get("reactions", [])]
        added = False
        if self.cfg.claim_emoji not in names:
            try:
                self.slack.call("reactions.add", channel=claim["channel"], timestamp=claim["thread_ts"],
                                name=self.cfg.claim_emoji)
                added = True
            except SlackError as exc:
                if exc.code != "already_reacted":
                    raise

        def fn(state, jobs):
            c = state["claims"][key]
            c.update(status="won", claim_ts=mine, emoji_added=added, updated_at=now())
        self.store.update(fn)
        self.create_job(key, "review", head_sha=claim["head_sha"])

    # -- jobs
    def bundle_dir(self, job_id):
        return os.path.join(self.cfg.state_dir, "jobs", safe_id(job_id))

    def create_job(self, key, kind, trigger_id=None, head_sha=None):
        owner, repo, number = parse_key(key)
        holder = {}

        def fn(state, jobs):
            c = state["claims"][key]
            c["round"] = c.get("round", 0) + 1
            job_id = "%s-%s-%d-%s-r%d" % (owner, repo, number, c["claim_ts"], c["round"])
            if kind == "rereview":
                job_id += "-c%s" % trigger_id
            job = {"schema": SCHEMA, "job_id": job_id, "kind": kind,
                   "pr_url": "https://github.com/%s/%s/pull/%d" % (owner, repo, number),
                   "repo": "%s/%s" % (owner, repo), "number": number, "head_sha": head_sha or c["head_sha"],
                   "channel": c["channel"], "thread_ts": c["thread_ts"], "claim_ts": c["claim_ts"],
                   "review_skills": list(self.cfg.review_skills), "human_gate": self.cfg.human_gate,
                   "trigger_comment_id": trigger_id, "reviewer_slack_id": self.cfg.slack_user_id,
                   "bundle_dir": self.bundle_dir(job_id)}
            c["status"] = "reviewing" if self.mode == "once" else "won"
            c["updated_at"] = now()
            if not any(e["job_id"] == job_id for e in jobs):
                jobs.append({"job_id": job_id, "job": job, "status": "reviewing" if self.mode == "once" else "queued",
                             "emitted_at": now(), "updated_at": now()})
            holder["job"] = job
        self.store.update(fn)
        self.new_jobs.append(holder["job"])
        return holder["job"]

    def emit(self):
        printed = list(self.new_jobs)
        if self.mode == "loop":
            seen = {j["job_id"] for j in printed}
            for entry in self.store.jobs():
                if entry["status"] == "queued" and entry["job_id"] not in seen:
                    printed.append(entry["job"])
        for job in printed:
            print(json.dumps(job, sort_keys=True), flush=True)
        if self.mode == "loop" and self.cfg.notify:
            for job in self.new_jobs:
                self.notify(job)
        return printed

    def notify(self, job, text=None):
        text = text or "Review ready: %s" % job["pr_url"]
        try:
            subprocess.run(["osascript", "-e", 'display notification %s with title "agent-review-ready"'
                            % json.dumps(text)], capture_output=True)
        except OSError:
            pass

    # -- agent-facing commands
    def require_job(self, job_id):
        for e in self.store.jobs():
            if e["job_id"] == job_id:
                return e
        raise Exit(1, "unknown job_id %s" % job_id)

    def cmd_next_job(self):
        while True:
            entry = next((e for e in self.store.jobs() if e["status"] == "queued"), None)
            if not entry:
                return 0
            job = entry["job"]
            key = job["repo"] + "#" + str(job["number"])
            claim = self.store.state()["claims"].get(key)
            if not claim:
                self.store.update(lambda s, j, e=entry: j.remove(next(x for x in j if x["job_id"] == e["job_id"])))
                continue
            if not self.still_winner(key, claim):
                log("yielding %s to an earlier claim" % key)
                self.yield_claim(key)
                print("yielded")
                return 6
            owner, repo, number = parse_key(key)
            pr = self.gh.api("repos/%s/%s/pulls/%d" % (owner, repo, number))
            if pr.get("state") != "open" or pr.get("merged"):
                self.store.update(lambda s, j, k=key: (s["claims"].pop(k, None), self.strip_job_entries(k, j)))
                continue
            sha = pr["head"]["sha"]

            def fn(state, jobs, e=entry):
                out = None
                for x in jobs:
                    if x["job_id"] == e["job_id"] and x["status"] == "queued":
                        x["status"] = "reviewing"
                        x["updated_at"] = now()
                        x["job"]["head_sha"] = sha
                        x["job"]["human_gate"] = self.cfg.human_gate
                        out = x["job"]
                c = state["claims"].get(key)
                if c and c["status"] in ("won", "reviewing"):
                    c["status"] = "reviewing"
                    c["updated_at"] = now()
                return out
            job = self.store.update(fn)
            if job is None:
                continue  # another next-job caller took it first
            print(json.dumps(job, sort_keys=True))
            return 0

    def cmd_prepare_diff(self, job_id):
        entry = self.require_job(job_id)
        job = entry["job"]
        owner, repo, number = parse_key(job["repo"] + "#" + str(job["number"]))
        pr = self.gh.api("repos/%s/%s/pulls/%d" % (owner, repo, number))
        base = pr["base"]["ref"]
        diff = self.gh.api("repos/%s/%s/compare/%s...%s" % (owner, repo, urllib.parse.quote(base, safe="/"),
                                                                   job["head_sha"]),
                           accept="application/vnd.github.v3.diff")
        meta = {"pr_url": job["pr_url"], "owner": owner, "repo": repo, "pr": number, "title": pr.get("title", ""),
                "base_ref": base, "head_sha": job["head_sha"], "author": (pr.get("user") or {}).get("login", "")}
        bundle = self.bundle_dir(job_id)
        atomic_write(os.path.join(bundle, "pr.diff"), diff)
        atomic_write(os.path.join(bundle, "meta.json"), json.dumps(meta, indent=1, sort_keys=True))
        print(bundle)
        return 0

    def cmd_heartbeat(self, job_id):
        entry = self.require_job(job_id)
        key = entry["job"]["repo"] + "#" + str(entry["job"]["number"])

        def fn(state, jobs):
            for e in jobs:
                if e["job_id"] == job_id:
                    e["updated_at"] = now()
            c = state["claims"].get(key)
            if c:
                c["updated_at"] = now()
        self.store.update(fn)
        return 0

    def cmd_ack(self, job_id, outcome=None):
        entry = self.require_job(job_id)
        job = entry["job"]
        key = job["repo"] + "#" + str(job["number"])
        base = job_id.split("#")[0]
        holder = {}

        def fn(state, jobs):
            jobs[:] = [e for e in jobs if e["job_id"].split("#")[0] != base]
            c = state["claims"].get(key)
            if not c:
                return
            holder["claim"] = dict(c)
            if c["status"] in ("won", "reviewing", "gated"):
                pg = c.get("pending_gate") or {}
                got = outcome or (pg.get("outcome") if pg.get("job_id") == job_id else None) or "acked"
                if not any(r.get("job_id") == job_id for r in c["rounds"]):
                    c["rounds"].append({"job_id": job_id, "outcome": got})
                c["status"] = "done"
            if (c.get("pending_gate") or {}).get("job_id") == job_id:
                c["pending_gate"] = None
            c["updated_at"] = now()
        self.store.update(fn)
        notes = {"no-findings": "no findings; nothing was posted.",
                 "all-skills-failed": "every review skill failed; nothing was posted."}
        if outcome in notes and holder.get("claim"):
            self.say(holder["claim"], "agent-review-ready: review for %s: %s" % (job_id, notes[outcome]))
        return 0

    def cmd_release(self, pr_url):
        owner, repo, number = parse_pr_url(pr_url)
        key = pr_key(owner, repo, number)
        claim = self.store.state()["claims"].get(key)
        if not claim:
            raise Exit(1, "no claim for %s" % pr_url)
        if claim["status"] == "released":
            return 0
        self.release_claim(key)
        return 0

    # -- gate
    def dm_channel(self):
        return self.slack.call("conversations.open", users=self.cfg.slack_user_id)["channel"]["id"]

    def find_dm(self, channel, job_id):
        for m in self.slack.pages("conversations.history", "messages", channel=channel, limit=100):
            if (m.get("text") or "").startswith("agent-review-ready gate: %s" % job_id) \
                    and m.get("user") == self.cfg.slack_user_id:
                return m["ts"]
        return None

    def cmd_gate_wait(self, job_id, findings_path):
        entry = self.require_job(job_id)
        job = entry["job"]
        key = job["repo"] + "#" + str(job["number"])
        data, digest = load_findings(findings_path)
        path = os.path.realpath(findings_path)
        resumed = {}

        def begin(state, jobs):
            c = state["claims"].get(key)
            if not c:
                raise Exit(1, "no claim for %s" % key)
            pg = c.get("pending_gate")
            if pg and pg.get("job_id") == job_id:
                if pg["digest"] != digest or pg["findings_path"] != path:
                    raise Exit(1, "findings differ from the file recorded for this gate")
                resumed["yes"] = True
                return dict(pg)
            c["pending_gate"] = {"job_id": job_id, "dm_pending": True, "dm_ts": None, "dm_channel": None,
                                 "outcome": None, "findings_path": path, "digest": digest, "started_at": now(),
                                 "own_ts": [], "seen_ts": [], "notice_ts": None}
            c["status"] = "gated"
            c["updated_at"] = now()
            return dict(c["pending_gate"])
        pg = self.store.update(begin)
        if pg["outcome"]:
            print(pg["outcome"])
            return 0
        claim = self.store.state()["claims"].get(key)
        if not claim:
            raise Exit(6, "claim for %s vanished before the gate started" % key)

        def record(**fields):
            def fn(state, jobs):
                p = (state["claims"].get(key) or {}).get("pending_gate")
                if not p:
                    return
                for k, v in fields.items():
                    if k.startswith("own+"):
                        p["own_ts"].append(v)
                    elif k.startswith("seen+"):
                        p["seen_ts"].append(v)
                    else:
                        p[k] = v
            self.store.update(fn)

        def guarded(call):
            while True:
                try:
                    return call()
                except RateLimited as exc:
                    sleep(min(exc.retry_after, RETRY_AFTER_CAP))
                except SlackFatal as exc:
                    log("gate-wait: transient Slack error, still waiting: %s" % exc)
                    sleep(5)
        if pg["dm_pending"]:
            channel = pg["dm_channel"] or guarded(self.dm_channel)
            record(dm_channel=channel)
            ts = guarded(lambda: self.find_dm(channel, job_id)) if resumed else None
            if ts is None:
                text = render_gate_text(job_id, job["pr_url"], data.get("body", ""), data.get("findings", []))
                if len(text) <= GATE_CHUNK:
                    ts = guarded(lambda: self.slack.call("chat.postMessage", channel=channel, text=text,
                                                         unfurl_links=False)["ts"])
                    record(dm_ts=ts, **{"own+": ts})
                else:
                    head = "agent-review-ready gate: %s\n%s\nThe review text follows in this thread; reply here " \
                           "with `post` or `discard`." % (job_id, job["pr_url"])
                    ts = guarded(lambda: self.slack.call("chat.postMessage", channel=channel, text=head,
                                                         unfurl_links=False)["ts"])
                    record(dm_ts=ts, **{"own+": ts})
                    parts = split_chunks(text, GATE_CHUNK - 20)
                    for i, part in enumerate(parts, 1):
                        cts = guarded(lambda: self.slack.call(
                            "chat.postMessage", channel=channel, thread_ts=ts, unfurl_links=False,
                            text="part %d/%d\n%s" % (i, len(parts), part))["ts"])
                        record(**{"own+": cts})
            else:
                record(dm_ts=ts, **{"own+": ts})
            record(dm_pending=False)
        claim = self.store.state()["claims"].get(key)
        pg = (claim or {}).get("pending_gate")
        if not claim or not pg:
            raise Exit(6, "claim for %s vanished while waiting for the gate" % key)
        if not pg.get("notice_ts"):
            try:
                link = self.slack.call("chat.getPermalink", channel=pg["dm_channel"],
                                       message_ts=pg["dm_ts"]).get("permalink", "")
            except SlackError:
                link = "(DM %s)" % pg["dm_channel"]
            note = guarded(lambda: self.slack.call(
                "chat.postMessage", channel=claim["channel"], thread_ts=claim["thread_ts"], unfurl_links=False,
                text="<@%s> gate pending for %s: %s" % (self.cfg.slack_user_id, job_id, link)))
            record(notice_ts=note["ts"])
            if self.cfg.notify:  # the DM and thread note are self-messages and never alert; this does
                self.notify(job, "Gate pending: %s" % job["pr_url"])
        outcome = self.poll_gate(key, job_id, guarded, record)
        if outcome in ("discard", "timeout"):
            self.finish_round(key, job_id, outcome)
            self.say(claim, "agent-review-ready: review for %s %s; nothing was posted." % (job_id, outcome))
        print(outcome)
        return 0

    def poll_gate(self, key, job_id, guarded, record):
        while True:
            claim = self.store.state()["claims"].get(key)
            pg = (claim or {}).get("pending_gate")
            if not pg or claim["status"] == "released":
                raise Exit(6, "claim for %s is gone or released; stop work on this job" % key)
            if pg.get("outcome"):
                return pg["outcome"]
            if now() - pg["started_at"] > self.cfg.gate_timeout_hours * 3600:
                record(outcome="timeout")
                return "timeout"
            replies = guarded(lambda: self.thread(pg["dm_channel"], pg["dm_ts"]))
            for m in sorted(replies, key=lambda m: tskey(m["ts"])):
                text = (m.get("text") or "")
                if m["ts"] == pg["dm_ts"] or m["ts"] in pg["own_ts"] or m["ts"] in pg["seen_ts"]:
                    continue
                if m.get("user") != self.cfg.slack_user_id:
                    continue
                if CHUNK_RE.match(text) or text.strip() == REASK_TEXT:
                    continue
                if text.strip() in ("post", "discard"):
                    record(outcome=text.strip())
                    return text.strip()
                record(**{"seen+": m["ts"]})
                ask = guarded(lambda: self.slack.call("chat.postMessage", channel=pg["dm_channel"],
                                                      thread_ts=pg["dm_ts"], text=REASK_TEXT))
                record(**{"own+": ask["ts"]})
            sleep(GATE_POLL_SECONDS)

    # -- post
    def cmd_post(self, job_id, findings_path):
        entry = self.require_job(job_id)
        job = entry["job"]
        key = job["repo"] + "#" + str(job["number"])
        owner, repo, number = parse_key(key)
        data, digest = load_findings(findings_path)
        claim = self.store.state()["claims"].get(key)
        if not claim:
            raise Exit(1, "no claim for %s" % key)
        if not self.still_winner(key, claim):
            self.yield_claim(key)
            print("yielded")
            return 6
        done = next((r for r in claim["rounds"] if r.get("job_id") == job_id and r.get("outcome") == "posted"), None)
        if done and done.get("review_url"):
            print(done["review_url"])  # already posted for this job; never post twice
            return 0
        if self.cfg.human_gate:
            pg = claim.get("pending_gate") or {}
            if pg.get("job_id") != job_id or pg.get("outcome") != "post" or pg.get("digest") != digest:
                log("post refused: the human gate has not passed for %s" % job_id)
                return 5
        pr = self.gh.api("repos/%s/%s/pulls/%d" % (owner, repo, number))
        head = job["head_sha"]
        body = data.get("body", "")
        if pr["head"]["sha"] != head:
            body += "\n\nreviewed %s" % head
        marker = review_marker(job_id)
        footer = review_footer(self.cfg.human_gate, marker)  # always last, after findings and fallback lists
        path_api = "repos/%s/%s/pulls/%d/reviews" % (owner, repo, number)
        inline, extra = [], []
        for f in data.get("findings", []):
            if f.get("path") and isinstance(f.get("line"), int):
                inline.append({"path": f["path"], "line": f["line"], "side": f.get("side") or "RIGHT",
                               "body": "[%s] %s" % (f.get("severity", "info"), f.get("text", ""))})
            else:
                extra.append("- [%s] %s" % (f.get("severity", "info"), f.get("text", "")))
        full_body = body + ("\n\n" + "\n".join(extra) if extra else "") + footer
        fallback_body = body + "\n\n" + "\n".join(
            ["- %s:%s [%s] %s" % (f.get("path"), f.get("line"), f.get("severity", "info"), f.get("text", ""))
             for f in data.get("findings", [])]) + footer
        url = self.post_with_retries(path_api, job_id, head, full_body, inline, fallback_body, key, marker)
        if url is None:
            self.store.update(lambda s, j: s["claims"][key].update(status="post_failed", updated_at=now()))
            print("post_failed")
            text = "agent-review-ready: posting the review for %s failed after retries; the draft is kept." % job_id
            try:
                ch = self.dm_channel()
                self.slack.call("chat.postMessage", channel=ch, text=text)
            except (AuthError, RateLimited, SlackFatal, SlackError) as exc:
                log("post_failed DM failed: %s" % exc)
            try:
                self.say(claim, text)
            except AuthError as exc:
                log("auth error while reporting post_failed: %s" % exc.code)
            return 7
        self.finish_round(key, job_id, "posted", review_url=url)
        print(url)
        self.say(claim, "agent-review-ready: posted review for %s: %s" % (job_id, url))
        return 0

    def post_with_retries(self, path_api, job_id, head, full_body, inline, fallback_body, key, marker):
        prior = {r.get("review_url") for r in self.store.state()["claims"][key]["rounds"]}
        payload = {"commit_id": head, "event": "COMMENT", "body": full_body}
        if inline:
            payload["comments"] = inline
        fell_back = False
        for attempt in range(3):
            try:
                existing = self.gh.api(path_api, paginate=True)
            except GhError as exc:
                log("listing reviews failed: %s" % exc)
                existing = []
            for r in existing:  # also on attempt 0: a crashed earlier run may have posted
                if r.get("state") != "PENDING" and r.get("commit_id") == head and r.get("html_url") not in prior \
                        and marker in (r.get("body") or "") and (r.get("user") or {}).get("login", "").lower() == self.github_login.lower():
                    return r["html_url"]
            try:
                resp = self.gh.post(path_api, payload)
                return resp.get("html_url")
            except GhError as exc:
                log("review POST failed (attempt %d): %s" % (attempt + 1, exc))
                if exc.status == 422 and not fell_back:
                    fell_back = True
                    payload = {"commit_id": head, "event": "COMMENT", "body": fallback_body}
            if attempt < 2:
                sleep(2 ** attempt)
        return None


def review_footer(human_gate, marker):
    how = "approved by the reviewer before posting" if human_gate else "posted without a human approval gate"
    return "\n\n_Agent-generated review (agent-review-ready), %s._\n%s" % (how, marker)


def review_marker(job_id):
    return "<!-- agent-review-ready:job=%s -->" % job_id


def parse_key(key):
    m = re.match(r"^([^/]+)/([^#]+)#(\d+)$", key)
    return m.group(1), m.group(2), int(m.group(3))


# ----------------------------------------------------------------------------- run modes

def acquire_watch_lock(cfg):
    lock = FileLock(os.path.join(cfg.state_dir, "watch.lock"), WATCH_LOCK_TTL)
    if not lock.acquire():
        raise Exit(3, "")
    return lock


def run_once(cfg, **kw):
    lock = acquire_watch_lock(cfg)
    try:
        w = Watcher(cfg, mode="once", watch_lock=lock, **kw)
        w.run_cycle()
    finally:
        lock.release()
    return 0


def run_loop(cfg, max_cycles=None, **kw):
    lock = acquire_watch_lock(cfg)
    cycles = 0
    try:
        w = Watcher(cfg, mode="loop", watch_lock=lock, **kw)
        while True:
            try:
                w.run_cycle()
            except RateLimited as exc:
                log("rate limited; sleeping %ss" % min(exc.retry_after, RETRY_AFTER_CAP))
                sleep(min(exc.retry_after, RETRY_AFTER_CAP))
            cycles += 1
            if max_cycles and cycles >= max_cycles:
                return 0
            lock.refresh()
            sleep(cfg.poll_interval)
    finally:
        lock.release()


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default=argparse.SUPPRESS)
    p = argparse.ArgumentParser(prog="watch.py", parents=[common], description=__doc__.split("\n")[0])
    p.add_argument("--once", action="store_true")
    p.add_argument("--loop", action="store_true")
    p.add_argument("--max-cycles", type=int, default=None)
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("next-job", parents=[common])
    s = sub.add_parser("prepare-diff", parents=[common])
    s.add_argument("--job", required=True)
    for name in ("heartbeat", "ack"):
        s = sub.add_parser(name, parents=[common])
        s.add_argument("job_id")
        if name == "ack":
            s.add_argument("--outcome", choices=["no-findings", "all-skills-failed"])
    for name in ("gate-wait", "post"):
        s = sub.add_parser(name, parents=[common])
        s.add_argument("--job", required=True)
        s.add_argument("--findings", required=True)
    s = sub.add_parser("release", parents=[common])
    s.add_argument("pr_url")
    return p


def dispatch(args):
    cfg = load_config(getattr(args, "config", None))
    if args.cmd is None:
        if args.once == args.loop:
            raise Exit(1, "give exactly one of --once or --loop, or a subcommand")
        return run_once(cfg) if args.once else run_loop(cfg, args.max_cycles)
    w = Watcher(cfg)
    if args.cmd == "next-job":
        return w.cmd_next_job()
    if args.cmd == "prepare-diff":
        return w.cmd_prepare_diff(args.job)
    if args.cmd == "heartbeat":
        return w.cmd_heartbeat(args.job_id)
    if args.cmd == "ack":
        return w.cmd_ack(args.job_id, args.outcome)
    if args.cmd == "gate-wait":
        return w.cmd_gate_wait(args.job, args.findings)
    if args.cmd == "post":
        return w.cmd_post(args.job, args.findings)
    if args.cmd == "release":
        return w.cmd_release(args.pr_url)
    raise Exit(1, "unknown command")


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return 1 if exc.code else 0
    try:
        return dispatch(args)
    except Exit as exc:
        if exc.msg:
            log(exc.msg)
        return exc.code
    except AuthError as exc:
        log("Slack auth problem: %s%s" % (exc.code, " (needs %s)" % exc.needed if exc.needed else ""))
        return 2
    except (RateLimited, SlackFatal) as exc:
        log("Slack unavailable: %s" % exc)
        return 4
    except (SlackError, GhError) as exc:
        log("Slack or GitHub call failed: %s" % exc)
        return 4
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())

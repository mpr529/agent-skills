#!/usr/bin/env python3
"""agent-review-ready watcher: polls a Slack channel through Baymax for PR links, claims PRs with a bot
thread reply, queues review jobs, gates posting behind a local osascript dialog, and posts one GitHub
review. Stdlib only. It never runs Claude or any PR code.

Reads and reactions go through Baymax POST /api/v1/tools/call; claim and release replies go through
POST /api/v1/ask with a fixed post-exactly-this-text prompt and are verified by re-reading the thread.
Auth is the user's Baymax session token (~/.baymax_token, mode 600); no Slack token is used.

Modes:   watch.py --once | --loop [--max-cycles N]
Agent:   next-job [--job ID] | heartbeat ID | ack ID [--outcome X] | gate-wait --job ID --findings F
         gate-open --job ID --findings F | gate-status --job ID | post --job ID --findings F | release PR_URL
Every command takes --config PATH (default ~/.agent-review-ready/config.json).
stdout carries only job JSON lines (--once/--loop) or zero/one result line (commands); logs go to stderr.

Exit codes: 0 ok, 1 config/usage, 2 Baymax 401/403, 3 lock held, 4 Baymax network/5xx/429,
5 post refused (gate), 6 yielded to an earlier claim, 7 post_failed, 8 state.json corrupt/unknown version.
"""
import argparse
import fnmatch
import hashlib
import hmac
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

SCHEMA = "agent-review-ready/job/v1"
EXAMPLE = "agent-review-ready.example.json"
DEFAULT_CONFIG = "~/.agent-review-ready/config.json"
DEFAULT_BASE = "https://h.wk-dev.wdesk.org/s/baymax"
BASE_HOST_SUFFIXES = (".wdesk.org", ".workiva.com", ".workiva.net")
DEFAULT_BOT = "U0AQFC46WBT"
STATE_VERSION = 1
TRIGGER = "/agent-review-local"
WATCH_LOCK_TTL = 15 * 60
STATE_LOCK_TTL = 30
STATE_LOCK_WAIT = 5.0
STALL_SECONDS = 2 * 3600
OTHER_RECHECK_SECONDS = 3600
TRIGGER_SLACK_SECONDS = 120
RETRY_AFTER_CAP = 300
LOCK_RECHECK_SECONDS = 0.3
ASK_TIMEOUT = 270
GATE_WAIT_SECONDS = 55
FINDING_SHOWN = 400
DIALOG_PATH_MAX = 80
DIALOG_SEVERITY_MAX = 16
DIALOG_LINE_MAX = 560
DIALOG_FINDINGS_MAX = 25
DIALOG_FILES_MAX = 15
DIALOG_TOTAL_MAX = 8000
MAX_RESOLVE_FAILURES = 3
MAX_EMOJI_CLEANUP_FAILURES = 3
AUTH_HINT = "Baymax session expired or missing; run /connect-baymax or ask-baymax"
CLAIM_RE = re.compile(r"^claiming: ([A-Za-z0-9-]+) via (zellij|iterm), skills: (none|[a-z0-9:,-]+) "
                      r"sha=([0-9a-f]{40}) key=(\S+)\Z")
RELEASE_RE = re.compile(r"^released: (\S+)\Z")
REVIEWED_RE = re.compile(
    r"^reviewed: ([a-z0-9_.-]+-\d+-\d+\.\d+-r\d+(?:-c\d+)?) "
    r"<https://github\.com/([a-z0-9_.-]+)/([a-z0-9_.-]+)/pull/(\d+)#pullrequestreview-(\d+)"
    r"\|([a-z0-9_.-]+)#(\d+)> "
    r"\(COMMENT, (\d+) inline(?:: \d+ [A-Z0-9_-]{1,20}(?:, \d+ [A-Z0-9_-]{1,20})*)?\)\Z")
SEVERITY_RANK = ("CRITICAL", "MAJOR", "MINOR", "NIT", "INFO")
SEVERITY_RE = re.compile(r"^[A-Z0-9_-]{1,20}\Z")
KEY_RE = re.compile(r"^[A-Za-z0-9-]+-(\d+\.\d+)-(\d+)-(\d+)\Z")
SKILL_RE = re.compile(r"^[a-z0-9-]+(:[a-z0-9-]+)?\Z")
LOGIN_RE = re.compile(r"^[A-Za-z0-9-]+\Z")
PR_URL_RE = re.compile(r"(?:^|[\s<(|])https?://([^/\s|>]+)/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/pull/(\d+)(?!\d)")
IGNORED_SUBTYPES = {"channel_join", "channel_leave", "message_deleted", "thread_broadcast"}
ASK_TEMPLATE = ("Post exactly this text with post_slack_message, once. Use no other tools and make no reads. "
                "channel=%s thread_ts=%s text=%s")
ASK_TOOLS = ["baymax_post_slack_message"]
BASE_DEFAULTS = {
    "baymax_base_url": DEFAULT_BASE, "baymax_token_file": "~/.baymax_token", "baymax_bot_user_id": DEFAULT_BOT,
    "repo_allowlist": ["Workiva/*"], "review_skills": [], "human_gate": True, "gate_mode": "dialog", "gate_timeout_hours": 24,
    "settle_seconds": 20, "claim_lookback_hours": 24, "claim_watch_days": 14, "poll_interval_seconds": 300,
    "max_calls_per_cycle": 50, "max_asks_per_cycle": 3, "state_dir": "~/.local/state/agent-review-ready",
    "launch_mode": "iterm",
}


# ----------------------------------------------------------------------------- errors / time

MAX_PAGES = 50


class LockLost(Exception):
    """The watch lock was taken over; the cycle must stop before it posts anything else."""


class Exit(Exception):
    def __init__(self, code, msg=""):
        Exception.__init__(self, msg)
        self.code = code
        self.msg = msg


class RateLimited(Exception):
    def __init__(self, retry_after=30):
        Exception.__init__(self, "rate limited")
        self.retry_after = retry_after


class BaymaxError(Exception):
    """A 400 or 404 (or error envelope): that one call failed; callers skip the message."""

    def __init__(self, status, code, msg=""):
        Exception.__init__(self, "%s %s: %s" % (status, code, msg))
        self.status = status
        self.code = code


class Unavailable(Exception):
    """5xx, 504 or network failure on a Baymax route."""


class BudgetExhausted(Exception):
    pass


class AskBudgetExhausted(BudgetExhausted):
    pass


class GhError(Exception):
    def __init__(self, status, msg):
        Exception.__init__(self, msg)
        self.status = status


class PostRejected(Exception):
    pass


def log(msg):
    print("agent-review-ready: %s" % msg, file=sys.stderr, flush=True)


def now():
    return time.time()


def env_float(name, default):
    """A test hook from the environment; a missing, malformed, negative or non-finite value gives the default."""
    try:
        value = float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return float(default)
    return value if 0 <= value < float("inf") else float(default)


TIME_SCALE = env_float("AGENT_REVIEW_READY_TIME_SCALE", 1)
GATE_WAIT = env_float("AGENT_REVIEW_READY_GATE_WAIT", GATE_WAIT_SECONDS)


def sleep(seconds):
    if seconds > 0 and TIME_SCALE > 0:
        time.sleep(seconds * TIME_SCALE)


def platform():
    return sys.platform


def tskey(ts):
    """(seconds, micros) of a Slack ts; a missing or malformed one sorts after every real ts."""
    parts = str(ts).split(".")
    try:
        return (int(parts[0]), int(parts[1]) if len(parts) > 1 and parts[1] else 0)
    except ValueError:
        return (float("inf"), 0)


def parse_iso(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError, AttributeError):
        return 0.0


def ensure_dir(d):
    os.makedirs(d, mode=0o700, exist_ok=True)


def append_lines(path, text):
    """Append to a 0600 file. A torn last line (no trailing newline, e.g. a crash mid-write) gets a newline first so
    it cannot swallow the next record."""
    ensure_dir(os.path.dirname(path))
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "r+b") as fh:
        size = os.fstat(fh.fileno()).st_size
        if size:
            fh.seek(size - 1)
            if fh.read(1) != b"\n":
                text = "\n" + text
        fh.write(text.encode())
        fh.flush()
        os.fsync(fh.fileno())


def atomic_write(path, text):
    d = os.path.dirname(path)
    ensure_dir(d)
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
    def __init__(self, data, token, path):
        self.data = data
        self.token = token
        self.path = path
        self.base_url = data["baymax_base_url"]
        self.bot_id = data["baymax_bot_user_id"]
        self.channel_id = data["channel_id"]
        self.claim_emoji = data["claim_emoji"].strip(":")
        self.repo_allowlist = data["repo_allowlist"]
        self.review_skills = data["review_skills"]
        self.human_gate = data["human_gate"]
        self.gate_mode = data["gate_mode"]
        self.gate_timeout_hours = data["gate_timeout_hours"]
        self.settle_seconds = data["settle_seconds"]
        self.lookback_hours = data["claim_lookback_hours"]
        self.watch_days = data["claim_watch_days"]
        self.poll_interval = data["poll_interval_seconds"]
        self.max_calls = data["max_calls_per_cycle"]
        self.max_asks = data["max_asks_per_cycle"]
        self.state_dir = os.path.expanduser(data["state_dir"])
        self.launch_mode = data["launch_mode"]
        self.notify = data["notify"]
        self.github_login = data.get("github_login")

    def repo_allowed(self, full_name):
        return any(fnmatch.fnmatch(full_name.lower(), p.lower()) for p in self.repo_allowlist)


def same_digest(a, b):
    """Constant-time digest compare; state.json is untrusted, so non-strings never match."""
    if not (isinstance(a, str) and isinstance(b, str) and a.isascii() and b.isascii()):
        return False
    return hmac.compare_digest(a, b)


def check_base_url(base):
    """The Baymax bearer token goes to this URL, so pin the host: https on a Workiva domain, or plain http on
    loopback (for the test stub). urllib also opens file:// URLs, which this rejects."""
    parts = urllib.parse.urlsplit(str(base))
    host = (parts.hostname or "").lower()
    if parts.scheme == "http" and host in ("127.0.0.1", "localhost", "::1"):
        return base
    if parts.scheme == "https" and any(host.endswith(sfx) for sfx in BASE_HOST_SUFFIXES):
        return base
    raise Exit(1, "baymax_base_url %r must be https on a Workiva host (%s)" % (base, ", ".join(BASE_HOST_SUFFIXES)))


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
    for k, v in BASE_DEFAULTS.items():
        data.setdefault(k, v)
    data.setdefault("notify", data["launch_mode"] == "iterm")
    data["baymax_base_url"] = check_base_url(os.environ.get("AGENT_REVIEW_READY_BAYMAX_BASE") or data["baymax_base_url"])
    for k in ("channel_id", "claim_emoji", "baymax_token_file", "baymax_bot_user_id"):
        if not data.get(k) or not isinstance(data[k], str):
            _bad("config key %s is required" % k)
    if data.get("github_login") is not None and not (isinstance(data["github_login"], str)
                                                     and LOGIN_RE.match(data["github_login"])):
        _bad("github_login must match [A-Za-z0-9-]+")
    if data["launch_mode"] not in ("zellij", "iterm"):
        _bad("launch_mode must be zellij or iterm")
    if not isinstance(data["human_gate"], bool):
        _bad("human_gate must be true or false")
    if data["gate_mode"] not in ("dialog", "session"):
        _bad("gate_mode must be dialog or session")
    for k in ("gate_timeout_hours", "settle_seconds", "claim_lookback_hours", "claim_watch_days",
              "poll_interval_seconds", "max_calls_per_cycle", "max_asks_per_cycle"):
        if not isinstance(data[k], (int, float)) or isinstance(data[k], bool) or data[k] < 0:
            _bad("config key %s must be a non-negative number" % k)
    for k in ("max_calls_per_cycle", "max_asks_per_cycle"):
        if data[k] < 1:
            _bad("config key %s must be at least 1" % k)
    if not 60 <= data["poll_interval_seconds"] <= 600:
        _bad("poll_interval_seconds %s must be 60-600 (it stays below the 15-minute lock TTL)"
             % data["poll_interval_seconds"])
    if data["max_calls_per_cycle"] * 300 / data["poll_interval_seconds"] > 100:
        _bad("max_calls_per_cycle %s with poll_interval_seconds %s exceeds 100 calls per 5 minutes "
             "(20 are kept for subcommands)" % (data["max_calls_per_cycle"], data["poll_interval_seconds"]))
    if data["max_asks_per_cycle"] > 3:
        _bad("max_asks_per_cycle %s is over 3 (three 270 s asks fit the 15-minute lock TTL)"
             % data["max_asks_per_cycle"])
    if not isinstance(data["repo_allowlist"], list) or not isinstance(data["review_skills"], list):
        _bad("repo_allowlist and review_skills must be lists")
    if not all(isinstance(p, str) for p in data["repo_allowlist"]):
        _bad("every repo_allowlist entry must be a string")
    if data["gate_timeout_hours"] <= 0:
        _bad("gate_timeout_hours must be greater than 0")
    for name in data["review_skills"]:
        if not isinstance(name, str) or not SKILL_RE.match(name):
            _bad("review skill name %r must match [a-z0-9-]+(:[a-z0-9-]+)?" % (name,))
    token_path = os.path.expanduser(data["baymax_token_file"])
    try:
        mode = os.stat(token_path).st_mode
        with open(token_path) as fh:
            token = fh.read().strip()
    except OSError as exc:
        _bad("cannot read baymax_token_file (%s); run /connect-baymax to create it" % exc.strerror)
    if mode & 0o077:
        raise Exit(1, "%s must be mode 600 (no group or other access); run chmod 600 on it" % token_path)
    if not token:
        _bad("baymax_token_file is empty; run /connect-baymax to create it")
    return Config(data, token, path)


# ----------------------------------------------------------------------------- locks / store

def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except (PermissionError, ValueError, TypeError):
        return True
    return True


def proc_start(pid):
    """The start time `ps` reports for a pid, or None; recorded with a pid so a reused pid is never mistaken for it."""
    try:
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(int(pid))], capture_output=True, text=True).stdout
    except (OSError, ValueError, TypeError):
        return None
    return out.strip() or None


def gate_alive(pg, check_start=True):
    """A live process that is the one recorded for this gate (same pid, and same start time when both are known).
    check_start=False skips the `ps` fork and trusts the pid alone."""
    if not pg.get("pid") or not pid_alive(pg["pid"]):
        return False
    if not check_start:
        return True
    recorded, current = pg.get("pid_start"), proc_start(pg["pid"])
    if not recorded or current is None:
        return True  # no start time to compare (older state, or ps failed): trust the live pid
    return current == recorded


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
                return now() - os.path.getmtime(self.path) > 5
            except OSError:
                return True
        if info.get("host") == socket.gethostname() and not pid_alive(info.get("pid")):
            return True
        return now() - float(info.get("time", 0)) > self.ttl

    def _payload(self):
        return json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "time": now()})

    def acquire(self, wait=0.0):
        ensure_dir(os.path.dirname(self.path))
        deadline = now() + wait
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                if self._stale(self._read()):
                    self._steal()
                    continue
                if now() >= deadline:
                    return False
                sleep(0.05)
                continue
            with os.fdopen(fd, "w") as fh:
                fh.write(self._payload())
            self.held = True
            return True

    def _steal(self):
        """Move the lock aside under a unique name before deleting it. Another process may have replaced the stale
        lock with a fresh one since we read it; if what we moved is not stale, put it back (link fails if taken)."""
        aside = "%s.stale-%d-%s" % (self.path, os.getpid(), os.urandom(4).hex())
        try:
            os.rename(self.path, aside)
        except OSError:
            return
        try:
            with open(aside) as fh:
                info = json.load(fh)
        except (OSError, ValueError):
            info = None
        if info is not None and not self._stale(info):
            try:
                os.link(aside, self.path)
            except OSError:
                pass
        try:
            os.unlink(aside)
        except OSError:
            pass

    def _owned(self):
        info = self._read()
        return bool(info) and info.get("pid") == os.getpid() and info.get("host") == socket.gethostname()

    def refresh(self):
        """Rewrite the timestamp only while this process still owns the lock. Returns False when it does not."""
        if not self.held:
            return False
        if not self._owned():
            sleep(LOCK_RECHECK_SECONDS)  # a stealer may have the file renamed aside for a moment
        if not self._owned():
            self.held = False
            log("lost %s to another process" % self.path)
            return False
        atomic_write(self.path, self._payload())
        return True

    def release(self):
        if self.held:
            self.held = False
            if self._owned():
                try:
                    os.unlink(self.path)
                except OSError:
                    pass


class Store:
    """state.json (atomic replace) and append-only jobs.jsonl; each read-modify-write holds a short state.lock."""

    def __init__(self, state_dir):
        self.dir = state_dir
        self.state_path = os.path.join(state_dir, "state.json")
        self.jobs_path = os.path.join(state_dir, "jobs.jsonl")
        self.lock_path = os.path.join(state_dir, "state.lock")
        self._compacted = (None, 0.0)

    def _bad_state(self, why):
        backup = "%s.bad-%d" % (self.state_path, int(now()))
        try:
            shutil.copy2(self.state_path, backup)
        except OSError:
            pass
        raise Exit(8, "%s is %s; copied to %s and left untouched" % (self.state_path, why, backup))

    def _read_state(self):
        """(state, raw text). Corrupt or unknown-version files are copied aside and exit 8."""
        state = {"version": STATE_VERSION, "claims": {}}
        try:
            with open(self.state_path) as fh:
                text = fh.read()
        except OSError:
            text = ""
        if text.strip():
            try:
                state = json.loads(text)
            except ValueError as exc:
                self._bad_state("corrupt (%s)" % exc)
            if not isinstance(state, dict) or state.get("version") != STATE_VERSION \
                    or not isinstance(state.get("claims"), dict):
                self._bad_state("corrupt or of an unknown version")
        return state, text

    def state(self):
        return self._read_state()[0]

    def jobs(self):
        jobs = []
        try:
            with open(self.jobs_path) as fh:
                for line in fh:
                    if line.strip():
                        try:
                            jobs.append(json.loads(line))
                        except ValueError:
                            log("ignoring a malformed line in %s" % self.jobs_path)
        except OSError:
            pass
        return jobs

    def load(self):
        return self.state(), self.jobs()

    @staticmethod
    def _dump(state):
        return json.dumps(state, indent=1, sort_keys=True)

    def _locked(self):
        lock = FileLock(self.lock_path, STATE_LOCK_TTL)
        if not lock.acquire(wait=STATE_LOCK_WAIT):
            raise Exit(1, "state.lock still held after %ss" % STATE_LOCK_WAIT)
        return lock

    def update(self, fn):
        """fn(state, jobs, out): mutate state in place; append job records by adding them to `out`."""
        lock = self._locked()
        try:
            state, raw = self._read_state()
            before = raw or self._dump({"version": STATE_VERSION, "claims": {}})
            out = []
            result = fn(state, self.jobs(), out)
            after = self._dump(state)
            if out:  # job records first: a crash between the two writes must never leave state naming a missing job
                append_lines(self.jobs_path, "".join(json.dumps(r, sort_keys=True) + "\n" for r in out))
            if after != before:
                atomic_write(self.state_path, after)
            return result
        finally:
            lock.release()

    def compact_jobs(self, cutoff):
        """Drop every record of jobs acked before `cutoff`. The only place lines are removed.
        Skipped while jobs.jsonl is unchanged since the last pass here, up to an hour."""
        try:
            st = os.stat(self.jobs_path)
        except OSError:
            return
        sig = (st.st_size, st.st_mtime)
        if sig == self._compacted[0] and now() - self._compacted[1] < 3600:
            return
        lock = self._locked()
        try:
            jobs = self.jobs()
            old = {r["job_id"] for r in jobs if r.get("rec") == "ack" and r.get("at", now()) < cutoff}
            if old:
                keep = [r for r in jobs if r.get("job_id") not in old]
                atomic_write(self.jobs_path, "".join(json.dumps(r, sort_keys=True) + "\n" for r in keep))
            try:
                st = os.stat(self.jobs_path)
                self._compacted = ((st.st_size, st.st_mtime), now())
            except OSError:
                pass
        finally:
            lock.release()


def job_index(records):
    """job_id -> {job, acked, superseded}, in emission order, folded from the append-only records."""
    idx = {}
    for r in records:
        kind, jid = r.get("rec"), r.get("job_id")
        if kind == "job":
            idx.setdefault(jid, {"job": r["job"], "acked": False, "superseded": False})
        elif jid in idx and kind == "ack":
            idx[jid]["acked"] = True
        elif jid in idx and kind == "supersede":
            idx[jid]["superseded"] = True
    return idx


# ----------------------------------------------------------------------------- Baymax / GitHub

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse any redirect to another host or to non-https (loopback http excepted), so the bearer token never
    follows a redirect off the Baymax host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        loopback = new.hostname in ("127.0.0.1", "localhost", "::1")
        if new.netloc != old.netloc or not (new.scheme == "https" or (new.scheme == "http" and loopback)):
            raise urllib.error.HTTPError(req.full_url, code, "refused redirect to %s" % new.netloc, headers, fp)
        return urllib.request.HTTPRedirectHandler.redirect_request(self, req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(SafeRedirect)


class Baymax:
    def __init__(self, base, token, before_call=None):
        self.base = base.rstrip("/")
        self.token = token
        self.before_call = before_call
        self.max_calls = self.max_asks = None
        self.calls = self.asks = 0

    def begin_cycle(self, max_calls, max_asks):
        self.max_calls, self.max_asks, self.calls, self.asks = max_calls, max_asks, 0, 0

    def end_cycle(self):
        self.max_calls = self.max_asks = None

    def _count(self, is_ask):
        if self.max_calls is not None:
            if self.calls >= self.max_calls:
                raise BudgetExhausted()
            if is_ask and self.asks >= self.max_asks:
                raise AskBudgetExhausted()
        self.calls += 1
        self.asks += 1 if is_ask else 0

    def _post(self, route, body, timeout, retries):
        raw = json.dumps(body).encode()
        last = None
        for attempt in range(retries + 1):
            if self.before_call:
                self.before_call()
            req = urllib.request.Request("%s/api/v1/%s" % (self.base, route), data=raw, headers={
                "Authorization": "Bearer %s" % self.token, "Content-Type": "application/json"})
            try:
                with OPENER.open(req, timeout=timeout) as resp:
                    data = json.loads(resp.read().decode() or "{}")
            except urllib.error.HTTPError as exc:
                try:
                    payload = json.loads(exc.read().decode() or "{}")
                except (ValueError, OSError):
                    payload = {}
                self._http_error(exc.code, payload, exc.headers)
                last = "HTTP %s" % exc.code
            except (urllib.error.URLError, OSError, ValueError) as exc:
                last = type(exc).__name__
            else:
                if isinstance(data, dict) and data.get("success") is False:
                    raise BaymaxError(200, data.get("error_code"), data.get("error"))
                return data
            if attempt < retries:
                sleep(2 ** attempt)
        raise Unavailable("%s failed: %s" % (route, last))

    @staticmethod
    def _http_error(status, payload, headers):
        code, msg = payload.get("error_code"), str(payload.get("error") or "")
        if status == 401:
            raise Exit(2, AUTH_HINT)
        if status == 403:
            raise Exit(2, "Baymax refused the call (403): not a member of the channel, a restricted channel, "
                          "or no Slack identity for this session (%s)" % msg)
        if status == 429:
            try:
                retry = int(headers.get("Retry-After", 30))
            except (TypeError, ValueError):
                retry = 30
            raise RateLimited(retry)
        if status == 400 and code == "invalid_input" and "not available on this route" in msg:
            raise Exit(1, "Baymax tools/call rejected a tool as unavailable; this is a code bug: %s" % msg)
        if status in (400, 404):
            raise BaymaxError(status, code, msg)

    def tool(self, name, inp, retry=True):
        self._count(False)
        data = self._post("tools/call", {"tool": name, "input": inp}, 30, 3 if retry else 0)
        res = data.get("result")
        if not isinstance(res, dict):
            return {}
        if res.get("success") is False:
            raise BaymaxError(200, res.get("error_code"), res.get("error"))
        inner = res.get("data")  # live shape: {"result": {"data": {...}, "success": true}, "tool": name}
        return inner if isinstance(inner, dict) else res

    def ask(self, query):
        self._count(True)
        data = self._post("ask", {"query": query, "thread_context": []}, ASK_TIMEOUT, 0)
        return data  # live shape: {"query_id", "response": {"format", "text"}, "model", "tools_used", "stop_reason"}

    def pages(self, inp):
        """read_slack_messages, following next_cursor; every page counts against the budget."""
        cursor, seen = None, set()
        for _ in range(MAX_PAGES):
            res = self.tool("read_slack_messages", dict(inp, cursor=cursor) if cursor else inp)
            for m in res.get("messages", []):
                yield m
            cursor = res.get("next_cursor") if (res.get("has_more") or res.get("truncated")) else None
            if not cursor:
                return
            if cursor in seen:
                log("read_slack_messages returned a repeated cursor; stopping pagination")
                return
            seen.add(cursor)
        log("read_slack_messages hit the %d-page cap; stopping pagination" % MAX_PAGES)


class GH:
    def run(self, args, stdin=None):
        try:
            proc = subprocess.run(["gh"] + args, input=stdin, capture_output=True, text=True)
        except OSError as exc:
            raise GhError(None, "gh not runnable: %s" % exc)
        if proc.returncode != 0:
            m = re.search(r"HTTP (\d{3})", proc.stderr + proc.stdout)
            text = "\n".join(x.strip() for x in (proc.stderr, proc.stdout) if x.strip())  # gh puts the API error body on stdout
            raise GhError(int(m.group(1)) if m else None, text)
        return proc.stdout

    def api(self, path, paginate=False):
        out = self.run(["api"] + (["--paginate"] if paginate else []) + [path]).strip()
        items, dec, i = [], json.JSONDecoder(), 0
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
    m = re.match(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/pull/(\d+)/?\Z", url or "")
    if not m or m.group(1) in (".", "..") or m.group(2) in (".", ".."):
        raise Exit(1, "not a github.com PR URL: %s" % url)
    return m.group(1), m.group(2), int(m.group(3))


def pr_key(owner, repo, number):
    return "%s/%s#%d" % (owner.lower(), repo.lower(), number)


def parse_key(key):
    m = re.match(r"^([^/]+)/([^#]+)#(\d+)\Z", key)
    return m.group(1), m.group(2), int(m.group(3))


def claim_key_parts(key):
    """(message ts, pr number, attempt) of a claim key, or None."""
    m = KEY_RE.match(key or "")
    return (m.group(1), int(m.group(2)), int(m.group(3))) if m else None


def reviewed_consistent(m):
    """A REVIEWED_RE match whose URL, label and job id all name the same PR."""
    job_id, owner, repo, number, _, label, label_number = m.group(1, 2, 3, 4, 5, 6, 7)
    return repo == label and number == label_number and job_id.startswith("%s-%s-%s-" % (owner, repo, number))


def reply_key(text):
    """The claim key, release key or reviewed job id a bot reply is about, or None when it is none of them."""
    m = REVIEWED_RE.match(text)
    if m:
        return m.group(1) if reviewed_consistent(m) else None
    if CLAIM_RE.match(text):
        key = text.rsplit("key=", 1)[-1]
    elif RELEASE_RE.match(text):
        key = text.split(": ", 1)[-1]
    else:
        return None
    return key if claim_key_parts(key) else None


def severity_counts(severities):
    """`2 MINOR, 3 NIT`: uppercase names, ranked CRITICAL..INFO then A-Z, zeros left out, odd names as OTHER."""
    counts = {}
    for sev in severities:
        name = sev.strip().upper() if isinstance(sev, str) and sev.strip() else "INFO"
        name = name if SEVERITY_RE.match(name) else "OTHER"
        counts[name] = counts.get(name, 0) + 1
    order = [n for n in SEVERITY_RANK if n in counts] + sorted(n for n in counts if n not in SEVERITY_RANK)
    return ", ".join("%d %s" % (counts[n], n) for n in order)


def reviewed_text(job_id, repo_full, number, review_url, severities):
    """The thread reply for a posted review, or None when it cannot be built in the exact validated form.
    `severities` has one entry per inline comment that was sent."""
    m = re.search(r"#pullrequestreview-(\d+)\Z", review_url or "")
    if not m or "/" not in repo_full:
        return None
    counts = severity_counts(severities)
    text = "reviewed: %s <https://github.com/%s/pull/%d#pullrequestreview-%s|%s#%d> (COMMENT, %d inline%s)" % (
        job_id.split("#")[0], repo_full, number, m.group(1), repo_full.split("/", 1)[1], number,
        len(severities), ": " + counts if counts else "")
    hit = REVIEWED_RE.match(text)
    return text if hit and reviewed_consistent(hit) else None


def ask_query(channel, thread_ts, text):
    """The only /ask prompt: plan-controlled values only, validated, never Slack or PR text."""
    if not (re.match(r"^[A-Z0-9]+\Z", channel) and re.match(r"^\d+\.\d+\Z", thread_ts) and reply_key(text)):
        raise Exit(1, "refusing to build an /ask prompt from unvalidated values (code bug)")
    return ASK_TEMPLATE % (channel, thread_ts, json.dumps(text))


def review_marker(job_id):
    return "<!-- agent-review-ready job=%s -->" % job_id


def review_footer(human_gate, marker):
    how = "approved by the reviewer before posting" if human_gate else "posted without a human approval gate"
    return "\n\n_Agent-generated review (agent-review-ready), %s._\n%s" % (how, marker)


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
    return data, hashlib.sha256(raw).hexdigest()


APPROVAL_RE = re.compile(r"(?i)\b(?:security\s+)?sign[\s-]?off\b|\b(?:qa|security)\s?\+(?:1|10)(?!\d)|(?<![\w+])\+(?:1|10)(?!\d)")


def neutralize_approval(text):
    """Bracket approval phrases ("sign-off", "security sign-off", "+1", "+10") so agent-written review text
    posted under the reviewer's name cannot read as an approval to a merge-requirements bot."""
    return APPROVAL_RE.sub(lambda m: "[%s]" % m.group(0), text)


def _flat(value, limit):
    """One line, whitespace collapsed, cut at limit characters."""
    text = " ".join(str(value).split())
    return text[:limit] + ("..." if len(text) > limit else "")


def dialog_text(job_id, pr_url, data, path):
    findings = data.get("findings", [])
    per_file = {}
    for f in findings:
        name = _flat(f.get("path") or "(body only)", DIALOG_PATH_MAX)
        per_file[name] = per_file.get(name, 0) + 1
    body = data.get("body", "")
    truncated = len(per_file) > DIALOG_FILES_MAX
    lines = ["agent-review-ready: post this review?", job_id, _flat(pr_url, 200), "", "Findings: %d" % len(findings)]
    lines += ["  %s: %d" % (p, n) for p, n in sorted(per_file.items())[:DIALOG_FILES_MAX]]
    for f in findings[:DIALOG_FINDINGS_MAX]:
        text = " ".join(str(f.get("text", "")).split())
        name = _flat(f.get("path") or "(body only)", DIALOG_PATH_MAX)
        where = "%s:%s" % (name, f["line"]) if f.get("path") and isinstance(f.get("line"), int) else name
        shown = text[:FINDING_SHOWN]
        if len(text) > FINDING_SHOWN:
            shown += " [truncated, %d of %d chars shown]" % (FINDING_SHOWN, len(text))
            truncated = True
        line = "- %s [%s] %s" % (where, _flat(f.get("severity", "info"), DIALOG_SEVERITY_MAX), shown)
        if len(line) > DIALOG_LINE_MAX:
            line = line[:DIALOG_LINE_MAX] + "..."
            truncated = True
        lines.append(line)
    if len(findings) > DIALOG_FINDINGS_MAX:
        lines.append("(%d more findings not listed)" % (len(findings) - DIALOG_FINDINGS_MAX))
        truncated = True
    lines += ["", "Body (%d chars):" % len(body), body[:1000]]
    if len(body) > 1000:
        lines.append("(body truncated, full text in %s)" % _flat(path, 200))
        truncated = True
    text = "\n".join(lines)
    if len(text) > DIALOG_TOTAL_MAX:
        text = text[:DIALOG_TOTAL_MAX] + "..."
        truncated = True
    if truncated:
        text = "PART OF THIS REVIEW IS NOT SHOWN; the full text is in %s\n%s" % (_flat(path, 200), text)
    return text


class GateError(Exception):
    pass


def run_dialog(text, timeout_seconds):
    """osascript display dialog; the text is an argv item so quotes and `do shell script` text stay inert."""
    script = ["on run argv",
              'set r to display dialog (item 1 of argv) with title "agent-review-ready" '
              'buttons {"Discard", "Post"} default button "Discard" giving up after %d' % int(timeout_seconds),
              'return (button returned of r) & "|" & (gave up of r)', "end run"]
    cmd = ["osascript"]
    for line in script:
        cmd += ["-e", line]
    try:
        proc = subprocess.run(cmd + [text], capture_output=True, text=True)
    except OSError as exc:
        raise GateError("osascript not runnable: %s" % exc)
    if proc.returncode != 0:
        if "-128" in proc.stderr:
            return "discard"
        raise GateError("osascript failed (no GUI session?): %s" % proc.stderr.strip()[:200])
    button, _, gave = proc.stdout.strip().partition("|")
    if gave == "true":
        return "timeout"
    return "post" if button == "Post" else "discard"


# ----------------------------------------------------------------------------- watcher

class Watcher:
    def __init__(self, cfg, api=None, gh=None, store=None, mode="once", watch_lock=None):
        self.cfg = cfg
        self.mode = mode
        self.watch_lock = watch_lock
        self.api = api or Baymax(cfg.base_url, cfg.token,
                                 before_call=self._check_lock)
        self.gh = gh or GH()
        self.store = store or Store(cfg.state_dir)
        self.new_jobs = []
        self.posted = False
        self.cycle_errors = 0
        self._threads = {}
        self._login = cfg.github_login
        self._strays = set()

    def _check_lock(self):
        if self.watch_lock and not self.watch_lock.refresh():
            raise LockLost("the watch lock was taken over by another process")

    # -- small utilities
    @property
    def github_login(self):
        if not self._login:
            self._login = self.gh.login()
            if not LOGIN_RE.match(self._login):
                raise Exit(1, "gh reported a login that is not [A-Za-z0-9-]+")
        return self._login

    def reset_cycle(self):
        self.cycle_errors = 0
        self.new_jobs = []
        self.posted = False
        self._threads = {}

    def read_thread(self, channel, ts, fresh=False):
        if fresh or (channel, ts) not in self._threads:
            self._threads[(channel, ts)] = list(self.api.pages({"channel_id": channel, "thread_ts": ts}))
        return self._threads[(channel, ts)]

    def bot_notes(self, msgs, parent_ts):
        """Bot claim/release replies (not the parent), oldest first, as (kind, regex match, key parts, message)."""
        notes = []
        for m in sorted(msgs, key=lambda m: tskey(m["ts"])):
            if m["ts"] == parent_ts or m.get("user") != self.cfg.bot_id or tskey(m["ts"])[0] == float("inf"):
                continue
            text = m.get("text") or ""
            if REVIEWED_RE.match(text):
                continue  # a posted-review reply is neither a claim nor a release
            cm = CLAIM_RE.match(text)
            rm = None if cm else RELEASE_RE.match(text)
            hit = cm or rm
            parts = claim_key_parts(hit.group(5 if cm else 1)) if hit else None
            if parts and parts[0] == parent_ts:
                notes.append((bool(cm), hit, parts, m))
        return notes

    def live_claims(self, msgs, parent_ts, number, notes=None):
        """Bot claim replies for this PR that follow the latest release note, earliest first."""
        live = []
        for is_claim, hit, parts, m in notes if notes is not None else self.bot_notes(msgs, parent_ts):
            if parts[1] != number:
                continue
            if is_claim:
                if self.is_mine(hit.group(1)) and not self.own_key(hit.group(5), parent_ts, number):
                    continue  # our login on a key we would never mint: forged, never adopted
                if self.is_mine(hit.group(1)) and m["text"] != "claiming: %s via %s, skills: %s sha=%s key=%s" % (
                        hit.group(1), hit.group(2), hit.group(3), hit.group(4), hit.group(5)):
                    continue  # a reply that does not re-serialize exactly from its own parts never counts
                live.append({"ts": m["ts"], "login": hit.group(1), "key": hit.group(5), "text": m["text"]})
            else:
                live = []  # a release voids every earlier claim reply for this PR
        return live

    def own_key(self, key, parent_ts, number):
        """True when `key` is exactly <our login>-<thread ts>-<pr number>-<attempt>."""
        m = re.match(r"^(.+)-(\d+\.\d+)-(\d+)-(\d+)\Z", key or "")
        return bool(m) and self.is_mine(m.group(1)) and m.group(2) == parent_ts and int(m.group(3)) == number

    def any_live_claim(self, msgs, parent_ts):
        notes = self.bot_notes(msgs, parent_ts)
        return any(self.live_claims(msgs, parent_ts, n, notes) for n in {p[1] for _, _, p, _ in notes})

    def claim_text(self, key, head_sha):
        skills = ",".join(self.cfg.review_skills) or "none"
        return "claiming: %s via %s, skills: %s sha=%s key=%s" % (self.github_login, self.cfg.launch_mode, skills,
                                                                   head_sha, key)

    def is_mine(self, login):
        return login.lower() == self.github_login.lower()

    def notify(self, text):
        if not self.cfg.notify:
            return
        cmd = ["osascript", "-e", "on run argv", "-e", 'display notification (item 1 of argv) with title '
               '"agent-review-ready"', "-e", "end run", text]
        try:
            subprocess.run(cmd, capture_output=True)
        except OSError:
            pass

    def post_reply(self, channel, thread_ts, text):
        """Post through /ask, then verify by re-reading the thread. Returns (ts or None, altered).
        altered is True when a bot message carries this claim/release key with different text."""
        query = ask_query(channel, thread_ts, text)
        try:
            resp = self.api.ask(query)
            if resp.get("tools_used") != ASK_TOOLS:
                log("/ask fault: tools_used was %r, expected %r" % (resp.get("tools_used"), ASK_TOOLS))
            if os.environ.get("AGENT_REVIEW_READY_DEBUG"):
                log("/ask text: %s" % (resp.get("response") or {}).get("text"))
        except (Unavailable, BaymaxError) as exc:
            log("/ask failed (%s); checking whether the post landed" % exc)
        msgs = self.read_thread(channel, thread_ts, fresh=True)
        bot = [m for m in msgs if m.get("user") == self.cfg.bot_id and m["ts"] != thread_ts]
        exact = sorted((m for m in bot if m.get("text") == text), key=lambda m: tskey(m["ts"]))
        if len(exact) > 1:
            log("/ask fault: the same reply was posted %d times; the earliest counts" % len(exact))
        key = reply_key(text)
        key_re = re.compile(r"(?<![A-Za-z0-9._#-])%s(?![A-Za-z0-9._#-])" % re.escape(key))
        altered = any(m.get("text") != text and key_re.search(m.get("text") or "") for m in bot)
        if altered:
            log("/ask fault: the reply text was altered; it never counts")
        return (exact[0]["ts"] if exact else None), altered

    # -- cycle
    def run_cycle(self):
        self.reset_cycle()
        self.api.begin_cycle(self.cfg.max_calls, self.cfg.max_asks)
        try:
            for phase in (self.maintain, self.scan_channel, self.drive_claims):
                self.guard(phase)
            if self.posted:
                sleep(self.cfg.settle_seconds)
            self.guard(self.resolve)
        except LockLost:
            raise  # this process no longer owns the lock: emit and notify nothing
        except BaseException:
            self.emit(rescan=False)  # this cycle's jobs are already recorded; print and notify before re-raising
            raise
        finally:
            self.api.end_cycle()
        return self.emit()

    def guard(self, phase):
        try:
            phase()
        except BudgetExhausted:
            log("call budget exhausted in %s; remaining work waits for later cycles" % phase.__name__)
        except (Unavailable, GhError, BaymaxError) as exc:
            if self.mode != "loop":
                raise
            self.cycle_errors += 1
            log("%s failed (%s); the loop continues next cycle" % (phase.__name__, exc))

    def claims(self):
        return self.store.state()["claims"]

    def set_claim(self, key, **fields):
        def fn(state, jobs, out):
            if key in state["claims"]:
                state["claims"][key].update(fields, updated_at=now())
        self.store.update(fn)

    def bump_claim(self, key, field, scope=""):
        """Increment a failure counter inside the store update; it restarts when `scope` changes. Returns the count."""
        holder = {"n": 0}

        def fn(state, jobs, out):
            c = state["claims"].get(key)
            if c:
                if c.get(field + "_scope") != scope:
                    c[field] = 0
                c[field + "_scope"] = scope
                c[field] = c.get(field, 0) + 1
                c["updated_at"] = now()
                holder["n"] = c[field]
        self.store.update(fn)
        return holder["n"]

    def drop_claim(self, key):
        self.store.update(lambda s, j, o: s["claims"].pop(key, None))

    # -- maintenance of existing claims
    def maintain(self):
        self.store.compact_jobs(now() - self.cfg.watch_days * 86400)
        for key, c in list(self.claims().items()):
            try:
                self.maintain_one(key, c)
            except (GhError, BaymaxError, KeyError, ValueError, TypeError) as exc:
                log("maintenance for %s failed: %s %s" % (key, type(exc).__name__, exc))

    def maintain_one(self, key, c):
        status = c["status"]
        if status == "claiming":
            return
        if status == "other":
            if now() - tskey(c["thread_ts"])[0] > self.cfg.watch_days * 86400:
                log("dropping %s after claim_watch_days" % key)
                self.drop_claim(key)
            elif now() - c.get("checked_at", 0) > OTHER_RECHECK_SECONDS:
                self.recheck_other(key, c)
            return
        if status == "released":
            if c.get("emoji_cleanup"):
                self.cleanup_emoji(key, c)
            if now() - float(c.get("updated_at", now())) > self.cfg.watch_days * 86400:
                self.drop_claim(key)
            return
        if status == "releasing":
            self.finish_release(key)
            return
        if now() - tskey(c["claim_ts"] or c["thread_ts"])[0] > self.cfg.watch_days * 86400:
            log("dropping %s after claim_watch_days" % key)
            self.drop_claim(key)
            return
        if c.get("emoji_pending") and not c.get("emoji_added"):
            self.ensure_emoji(key)
            c = self.claims().get(key) or c
        c = self.expire_gate(key, c)
        if c and self.stall_check(key, c):
            c = self.claims().get(key)
        if c:
            self.check_pr(key, c)

    def recheck_other(self, key, c):
        owner, repo, number = parse_key(key)
        pr = self.gh.api("repos/%s/%s/pulls/%d" % (owner, repo, number))
        if pr.get("state") != "open" or pr.get("merged"):
            log("%s is closed or merged; dropping" % key)
            self.drop_claim(key)
            return
        msgs = self.read_thread(c["channel"], c["thread_ts"], fresh=True)
        live = self.live_claims(msgs, c["thread_ts"], number)
        winner = (c.get("winner") or {}).get("key")
        if any(x["key"] == winner for x in live):
            self.set_claim(key, checked_at=now())
        else:
            log("%s: the earlier claim is gone; the message is claimable again" % key)
            self.drop_claim(key)

    def expire_gate(self, key, c):
        """Returns the claim as it stands afterwards (reloaded only when the gate expired)."""
        pg = c.get("pending_gate")
        if c["status"] != "gated" or not pg:
            return c
        if pg.get("outcome") == "post":
            # Approved after gate-wait gave up and nothing ran `post`: tell the user and free the claim.
            if pg.get("outcome_at") and now() - pg["outcome_at"] > STALL_SECONDS:
                self.finish_round(key, pg["job_id"], "unposted")
                self.notify("agent-review-ready: review for %s was approved but never posted; "
                            "comment /agent-review-local on the PR to run it again" % pg["job_id"])
                log("gate for %s approved but not posted; released the gated claim" % pg["job_id"])
                return self.claims().get(key)
            return c
        if pg.get("outcome"):
            return c
        if now() - pg["started_at"] <= self.cfg.gate_timeout_hours * 3600:
            return c
        if gate_alive(pg):
            try:
                os.kill(int(pg["pid"]), signal.SIGTERM)
            except OSError:
                pass
        self.finish_round(key, pg["job_id"], "expired")
        log("gate for %s expired with nobody waiting; nothing was posted" % pg["job_id"])
        return self.claims().get(key)

    def finish_round(self, key, job_id, outcome, *, not_if_session_gate=False, **extra):
        """Ends the round. Returns False when it did nothing. `not_if_session_gate` is for the dialog process: a
        session approval that replaced its gate owns the round, so a late Discard or timeout must not end it."""
        def fn(state, jobs, out):
            c = state["claims"].get(key)
            if not c or (c.get("current_job_id") or "").split("#")[0] != job_id.split("#")[0]:
                return False  # the entry moved on to a newer job; this round must not touch it
            pg = c.get("pending_gate")
            if not_if_session_gate and pg and pg.get("job_id") == job_id and pg.get("source") == "session":
                return False
            if pg and pg.get("job_id") == job_id and not pg.get("outcome"):
                pg["outcome"] = outcome
            if not any(r.get("job_id") == job_id for r in c["rounds"]):
                c["rounds"].append(dict({"job_id": job_id, "outcome": outcome}, **extra))
            if c["status"] not in ("released", "releasing"):
                c["status"] = "done"
            c["updated_at"] = now()
            return True
        return self.store.update(fn)

    @staticmethod
    def stalled(c, old):
        """The claim, as it stands now, is still reviewing (or won and never picked up) job `old`, with no
        activity for STALL_SECONDS."""
        return bool(c) and c.get("status") in ("reviewing", "won") and c.get("current_job_id") == old \
            and now() - c["updated_at"] > STALL_SECONDS

    def stall_check(self, key, c):
        """True when it changed the claim (re-emitted or released). Acts only if the stored claim is still stalled."""
        old = c.get("current_job_id")
        if not self.stalled(c, old):
            return False
        if (old or "").endswith("#2"):
            def mark(state, jobs, out):
                cc = state["claims"].get(key)
                if not self.stalled(cc, old):
                    return False
                cc.update(status="releasing", updated_at=now())
                return True
            if not self.store.update(mark):
                return False
            log("second stall for %s: releasing" % key)
            self.finish_release(key)
            return True
        return self.reemit_stalled(key, c)

    def reemit_stalled(self, key, c):
        """True when it re-emitted or dropped the claim; False when the claim had moved on."""
        old = c.get("current_job_id")
        entry = job_index(self.store.jobs()).get(old)
        if not entry:
            log("job %s for %s is missing from jobs.jsonl; dropping the claim so the next scan rebuilds it" % (old, key))
            self.store.update(lambda s, j, o: s["claims"].pop(key) if self.stalled(s["claims"].get(key), old) else None)
            return True
        job = dict(entry["job"], job_id=old + "#2")

        def fn(state, jobs, out):
            cc = state["claims"].get(key)
            if not self.stalled(cc, old):
                return False
            cc.update(current_job_id=job["job_id"], status="reviewing" if self.mode == "once" else "won",
                      updated_at=now())
            out.append({"rec": "supersede", "job_id": old, "by": job["job_id"], "at": now()})
            if job["job_id"] not in job_index(jobs):
                out.append({"rec": "job", "job_id": job["job_id"], "job": job, "at": now()})
            return True
        if not self.store.update(fn):
            return False
        self.new_jobs.append(job)
        return True

    def check_pr(self, key, claim):
        owner, repo, number = parse_key(key)
        pr = self.gh.api("repos/%s/%s/pulls/%d" % (owner, repo, number))
        if pr.get("state") != "open" or pr.get("merged"):
            log("%s is closed or merged; dropping" % key)
            self.drop_claim(key)
            return
        author = (pr.get("user") or {}).get("login", "")
        if author.endswith("[bot]") or claim["status"] not in ("done", "post_failed", "won", "reviewing", "gated"):
            return
        comments = self.gh.api("repos/%s/%s/issues/%d/comments" % (owner, repo, number), paginate=True)
        baseline = tskey(claim["claim_ts"])[0] - TRIGGER_SLACK_SECONDS
        handled = set(claim.get("handled_comment_ids", []))
        triggers = []
        for c in comments:
            body = (c.get("body") or "").strip().splitlines()
            if not body or body[0].strip() != TRIGGER:
                continue
            if (c.get("user") or {}).get("login") != author or c["id"] in handled:
                continue
            if parse_iso(c.get("created_at")) < baseline:
                continue
            triggers.append(c)
        if not triggers or claim["status"] not in ("done", "post_failed"):
            return
        latest = max(triggers, key=lambda c: c["id"])
        # A trigger that arrived while this claim was busy was not missed by an offline watcher however long the
        # gate took, so only triggers newer than the finish time can be stale.
        arrived_while_busy = parse_iso(latest["created_at"]) <= float(claim.get("updated_at") or 0)
        if not arrived_while_busy and now() - parse_iso(latest["created_at"]) > self.cfg.gate_timeout_hours * 3600:
            self.offline_notice(key, comments, latest)
            return
        ids = [c["id"] for c in triggers]
        for cid in sorted(ids):
            text = "agent-review-local ack-trigger %s" % cid
            if any((c.get("body") or "").strip() == text for c in comments):
                continue  # a crash after acking and before the job was recorded must not ack twice
            try:
                self.gh.post("repos/%s/%s/issues/%d/comments" % (owner, repo, number),
                             {"body": "agent-review-local ack-trigger %s" % cid})
            except GhError as exc:
                log("ack-trigger %s failed: %s" % (cid, exc))
        self.create_job(key, "rereview", trigger_id=latest["id"], head_sha=pr["head"]["sha"], base_ref=pr["base"]["ref"],
                        handled_ids=ids)

    def offline_notice(self, key, comments, comment):
        owner, repo, number = parse_key(key)
        text = "agent-review-local offline-release %s" % comment["id"]
        if not any((c.get("body") or "").strip() == text for c in comments):
            try:
                self.gh.post("repos/%s/%s/issues/%d/comments" % (owner, repo, number), {"body": text})
            except GhError as exc:
                log("offline-release comment failed: %s" % exc)
        self.release_claim(key)

    # -- channel scan and claiming
    def scan_channel(self):
        oldest = now() - self.cfg.lookback_hours * 3600
        history = []
        try:
            for m in self.api.pages({"channel_id": self.cfg.channel_id, "oldest": "%.6f" % oldest, "limit": 200}):
                history.append(m)
        except BudgetExhausted:
            log("call budget exhausted while reading channel history")
        history.sort(key=lambda m: tskey(m["ts"]))  # oldest first, so none ages out of the lookback unread
        for msg in history:
            self.note_stray(msg)
            for owner, repo, number in self.pending_prs(msg):
                try:
                    self.claim_pr(msg, owner, repo, number)
                except (GhError, BaymaxError) as exc:
                    log("claim of %s failed: %s" % (pr_key(owner, repo, number), exc))

    def note_stray(self, msg):
        text = msg.get("text") or ""
        if msg.get("user") == self.cfg.bot_id and (CLAIM_RE.match(text) or RELEASE_RE.match(text)
                                                   or REVIEWED_RE.match(text)) \
                and msg["ts"] not in self._strays:
            self._strays.add(msg["ts"])
            log("stray bot post outside a thread at ts %s (undeletable): %s" % (msg["ts"], text[:60]))

    def pending_prs(self, msg):
        ts = msg.get("ts")
        if not ts or (msg.get("thread_ts") and msg["thread_ts"] != ts):
            return []
        if msg.get("subtype") in IGNORED_SUBTYPES or msg.get("user") == self.cfg.bot_id:
            return []
        out = []
        claims = self.claims()
        for host, owner, repo, number in extract_pr_refs(msg.get("text")):
            if host != "github.com":
                log("ignoring non-github.com PR link host %r" % host)
                continue
            if not self.cfg.repo_allowed("%s/%s" % (owner, repo)):
                log("ignoring %s/%s#%d: not in repo_allowlist" % (owner, repo, number))
                continue
            key = pr_key(owner, repo, number)
            entry = claims.get(key)
            if entry:
                if entry["status"] != "released" or tskey(ts) <= tskey(entry["thread_ts"]):
                    if entry["thread_ts"] != ts:
                        log("%s already has a claim entry; skipping message %s" % (key, ts))
                    continue
            elif msg.get("edited"):
                log("skipping edited message %s" % ts)
                continue
            out.append((owner, repo, number))
        return out

    def new_entry(self, msg, status, claim_key, pr, **extra):
        entry = {"status": status, "claim_ts": None, "claim_key": claim_key, "attempt": 1,
                 "thread_ts": msg["ts"], "channel": self.cfg.channel_id, "emoji_added": False,
                 "updated_at": now(), "pending_gate": None, "rounds": [], "handled_comment_ids": [], "round": 0,
                 "head_sha": pr["head"]["sha"], "base_ref": (pr.get("base") or {}).get("ref", ""),
                 "current_job_id": None, "verified": False}
        entry.update(extra)
        return entry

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
        if self.is_mine((pr.get("user") or {}).get("login", "")):
            return
        channel, ts = self.cfg.channel_id, msg["ts"]
        live = self.live_claims(self.read_thread(channel, ts), ts, number)
        mine = [c for c in live if self.is_mine(c["login"])]
        others = [c for c in live if not self.is_mine(c["login"])]
        if mine and (not others or tskey(mine[0]["ts"]) < tskey(others[0]["ts"])):
            entry = self.new_entry(msg, "claiming", mine[0]["key"], pr, verified=True, claim_ts=mine[0]["ts"],
                                   attempt=claim_key_parts(mine[0]["key"])[2])
        elif others:
            log("%s already claimed by %s" % (key, others[0]["login"]))
            entry = self.new_entry(msg, "other", None, pr, checked_at=now(),
                                   winner={"login": others[0]["login"], "key": others[0]["key"], "ts": others[0]["ts"]})
        elif self.human_emoji(channel, ts):
            log("%s has the claim emoji but no claim reply; treating as human-claimed" % key)
            entry = self.new_entry(msg, "other", None, pr, checked_at=now(),
                                   winner={"login": "human-emoji", "key": None, "ts": None})
        else:
            entry = self.new_entry(msg, "claiming", "%s-%s-%d-1" % (self.github_login, ts, number), pr)
        self.store.update(lambda s, j, o: s["claims"].__setitem__(key, entry))

    def emoji_users(self, channel, ts):
        """(listed users, count) of the claim emoji on a message; ([], 0) when absent."""
        res = self.api.tool("get_slack_reactions", {"channel_id": channel, "timestamp": ts})
        for r in res.get("reactions", []):
            if r.get("name") == self.cfg.claim_emoji:
                users = r.get("users") or []
                return users, r.get("count", len(users))
        return [], 0

    def human_emoji(self, channel, ts):
        users, count = self.emoji_users(channel, ts)
        bot = self.cfg.bot_id
        return any(u != bot for u in users) or (count > len(users) and bot not in users)

    def drive_claims(self):
        entries = [(k, c) for k, c in self.claims().items() if c["status"] == "claiming" and not c["verified"]]
        for key, c in sorted(entries, key=lambda kc: tskey(kc[1]["thread_ts"])):
            try:
                self.drive_claim(key, c)
            except AskBudgetExhausted:
                log("max_asks_per_cycle reached; remaining claims post next cycle")
                return
            except BaymaxError as exc:
                log("claim post for %s failed: %s" % (key, exc))

    def drive_claim(self, key, c):
        _, _, number = parse_key(key)
        channel, ts = c["channel"], c["thread_ts"]
        live = self.live_claims(self.read_thread(channel, ts), ts, number)
        mine = [x for x in live if self.is_mine(x["login"])]
        others = [x for x in live if not self.is_mine(x["login"])]
        if mine and (not others or tskey(mine[0]["ts"]) < tskey(others[0]["ts"])):
            self.set_claim(key, verified=True, claim_ts=mine[0]["ts"], claim_key=mine[0]["key"])
            return
        if others:
            log("%s already claimed by %s" % (key, others[0]["login"]))
            self.set_claim(key, status="other", checked_at=now(),
                           winner={"login": others[0]["login"], "key": others[0]["key"], "ts": others[0]["ts"]})
            return
        text = self.claim_text(c["claim_key"], c["head_sha"])
        reply_ts, altered = self.post_reply(channel, ts, text)  # the claiming entry was written before this call
        if reply_ts:
            self.posted = True
            self.set_claim(key, verified=True, claim_ts=reply_ts)
        elif altered:
            n = c["attempt"] + 1
            self.set_claim(key, attempt=n, claim_key="%s-%s-%d-%d" % (self.github_login, ts, number, n))
        else:
            log("claim reply for %s not found after /ask; retrying next cycle with the same key" % key)

    def resolve(self):
        for key, c in list(self.claims().items()):
            if c["status"] != "claiming" or not c["verified"]:
                continue
            try:
                self.resolve_one(key, c)
            except BaymaxError as exc:
                failures = self.bump_claim(key, "resolve_failures", "%s|%s|%s" % (
                    c["status"], c.get("claim_key"), c.get("claim_ts")))
                log("could not resolve claim for %s (failure %d of %d): %s" % (key, failures, MAX_RESOLVE_FAILURES, exc))
                if failures >= MAX_RESOLVE_FAILURES:
                    log("releasing the claim on %s rather than leaving it claiming" % key)
                    try:
                        self.release_claim(key)
                    except BaymaxError as rexc:
                        log("could not release the claim on %s yet (%s); retrying next cycle" % (key, rexc))
            else:
                if (self.claims().get(key) or {}).get("resolve_failures"):
                    self.set_claim(key, resolve_failures=0)

    def resolve_one(self, key, c):
        _, _, number = parse_key(key)
        live = self.live_claims(self.read_thread(c["channel"], c["thread_ts"], fresh=True), c["thread_ts"], number)
        if not live:
            log("own claim reply for %s is gone or voided; dropping the entry" % key)
            self.drop_claim(key)
            return
        first = live[0]
        if first["key"] == c["claim_key"] or self.is_mine(first["login"]):
            self.set_claim(key, claim_key=first["key"] if self.is_mine(first["login"]) else c["claim_key"],
                           claim_ts=first["ts"] if self.is_mine(first["login"]) else c["claim_ts"])
            self.ensure_emoji(key)
            self.create_job(key, "review")
            return
        log("lost the claim race for %s to %s" % (key, first["login"]))
        self.set_claim(key, status="other", checked_at=now(), emoji_pending=False,
                       winner={"login": first["login"], "key": first["key"], "ts": first["ts"]})

    # -- emoji
    def bot_has_emoji(self, channel, ts):
        return self.cfg.bot_id in self.emoji_users(channel, ts)[0]

    def ensure_emoji(self, key):
        c = self.claims()[key]
        if c.get("emoji_added"):
            return
        channel, ts = c["channel"], c["thread_ts"]
        if not self.bot_has_emoji(channel, ts):
            self.set_claim(key, emoji_pending=True)
            try:
                self.api.tool("add_slack_reaction", {"channel_id": channel, "timestamp": ts,
                                                     "name": self.cfg.claim_emoji}, retry=False)
            except Unavailable as exc:
                log("add reaction outcome unknown (%s); re-reading" % exc)
                if not self.bot_has_emoji(channel, ts):
                    return  # stays emoji_pending; the next cycle re-reads
        self.set_claim(key, emoji_added=True, emoji_pending=False)

    def remove_emoji(self, c):
        """Remove the shared bot emoji. Returns True when it is gone (removed=false counts)."""
        try:
            self.api.tool("remove_slack_reaction", {"channel_id": c["channel"], "timestamp": c["thread_ts"],
                                                    "name": self.cfg.claim_emoji}, retry=False)
            return True
        except Unavailable as exc:
            log("remove reaction outcome unknown (%s); re-reading" % exc)
            return not self.bot_has_emoji(c["channel"], c["thread_ts"])

    def cleanup_emoji(self, key, c):
        msgs = self.read_thread(c["channel"], c["thread_ts"], fresh=True)
        try:
            done = self.any_live_claim(msgs, c["thread_ts"]) or self.remove_emoji(c)
            if not done:
                self.set_claim(key, emoji_cleanup_failures=0)
        except BaymaxError as exc:
            failures = self.bump_claim(key, "emoji_cleanup_failures")
            log("emoji cleanup for %s failed (%s; failure %d of %d)" % (key, exc, failures, MAX_EMOJI_CLEANUP_FAILURES))
            done = failures >= MAX_EMOJI_CLEANUP_FAILURES
        if done:
            self.set_claim(key, emoji_cleanup=False, emoji_added=False)

    # -- release
    def release_claim(self, key):
        c = self.claims().get(key)
        if not c or c["status"] == "released":
            return True
        self.set_claim(key, status="releasing")
        return self.finish_release(key)

    def finish_release(self, key):
        c = self.claims()[key]
        text = "released: %s" % c["claim_key"]
        # An earlier attempt's note may have landed without being verified; never post a second one.
        landed = [m for m in self.read_thread(c["channel"], c["thread_ts"], fresh=True)
                  if m.get("user") == self.cfg.bot_id and m["ts"] != c["thread_ts"] and m.get("text") == text
                  and tskey(m["ts"]) > tskey(c["claim_ts"] or c["thread_ts"])]  # not an older entry's reused key
        try:
            ts = landed[0]["ts"] if landed else self.post_reply(c["channel"], c["thread_ts"], text)[0]
        except AskBudgetExhausted:
            log("max_asks_per_cycle reached; release of %s retries next cycle" % key)
            return False
        if not ts:
            log("release note for %s not verified; status stays releasing" % key)
            return False
        self.set_claim(key, status="released", emoji_cleanup=True)
        self.cleanup_emoji(key, self.claims()[key])
        return True

    # -- jobs
    def create_job(self, key, kind, trigger_id=None, head_sha=None, base_ref=None, handled_ids=()):
        owner, repo, number = parse_key(key)
        holder = {}

        def fn(state, jobs, out):
            c = state["claims"].get(key)
            if not c or c["status"] not in (("done", "post_failed") if kind == "rereview" else ("claiming",)):
                return  # a released or busy claim is never revived
            c["handled_comment_ids"].extend(i for i in handled_ids if i not in c["handled_comment_ids"])
            idx = job_index(jobs)
            while True:  # a new entry restarts `round` at 0; never reuse the id of an earlier (acked) job
                c["round"] += 1
                job_id = "%s-%s-%d-%s-r%d" % (owner, repo, number, c["claim_ts"], c["round"])
                if kind == "rereview":
                    job_id += "-c%s" % trigger_id
                if job_id not in idx:
                    break
            job = {"schema": SCHEMA, "job_id": job_id, "kind": kind,
                   "pr_url": "https://github.com/%s/%s/pull/%d" % (owner, repo, number),
                   "repo": "%s/%s" % (owner, repo), "number": number, "head_sha": head_sha or c["head_sha"],
                   "base_ref": base_ref or c["base_ref"], "channel": c["channel"], "thread_ts": c["thread_ts"],
                   "claim_ts": c["claim_ts"], "review_skills": list(self.cfg.review_skills),
                   "human_gate": self.cfg.human_gate, "gate_mode": self.cfg.gate_mode,
                   "trigger_comment_id": trigger_id}
            c.update(status="reviewing" if self.mode == "once" else "won", current_job_id=job_id,
                     head_sha=job["head_sha"], base_ref=job["base_ref"], updated_at=now())
            out.append({"rec": "job", "job_id": job_id, "job": job, "at": now()})
            holder["job"] = job
        self.store.update(fn)
        if "job" not in holder:
            log("%s is not in a state that takes a %s job; nothing created" % (key, kind))
            return None
        self.new_jobs.append(holder["job"])
        return holder["job"]

    def emit(self, rescan=True):
        printed = list(self.new_jobs)
        if self.mode == "loop" and rescan:
            state, records = self.store.load()
            seen = {j["job_id"] for j in printed}
            for jid, e in job_index(records).items():
                c = state["claims"].get(self.job_key(e))
                if c and c["status"] == "won" and c["current_job_id"] == jid and not e["acked"] \
                        and not e["superseded"] and jid not in seen:
                    printed.append(e["job"])
        for job in printed:
            print(json.dumps(job, sort_keys=True), flush=True)
        if self.mode == "loop":
            for job in self.new_jobs:
                self.notify("Review ready: %s" % job["pr_url"])
        return printed

    # -- agent-facing commands
    def require_job(self, job_id):
        entry = job_index(self.store.jobs()).get(job_id)
        if not entry:
            raise Exit(1, "unknown job_id %s" % job_id)
        return entry

    def job_key(self, entry):
        return entry["job"]["repo"] + "#" + str(entry["job"]["number"])

    def yield_claim(self, key):
        self.drop_claim(key)
        print("yielded")
        return 6

    def still_winner(self, key, claim):
        """Re-read the claim thread; a read error fails closed (the caller exits 4)."""
        _, _, number = parse_key(key)
        live = self.live_claims(self.read_thread(claim["channel"], claim["thread_ts"], fresh=True),
                                claim["thread_ts"], number)
        return bool(live) and live[0]["key"] == claim["claim_key"]

    def cmd_next_job(self, job_id=None):
        records = self.store.jobs()
        for jid, e in job_index(records).items():
            if e["acked"] or e["superseded"] or (job_id and jid != job_id):
                continue
            key = self.job_key(e)
            claim = self.claims().get(key)
            if not claim or claim["current_job_id"] != jid:
                continue
            if not (claim["status"] == "won" or (job_id and claim["status"] in ("reviewing", "gated"))):
                continue
            if not self.still_winner(key, claim):
                log("yielding %s to an earlier claim" % key)
                return self.yield_claim(key)
            owner, repo, number = parse_key(key)
            pr = self.gh.api("repos/%s/%s/pulls/%d" % (owner, repo, number))
            if pr.get("state") != "open" or pr.get("merged"):
                self.drop_claim(key)
                continue
            fresh = (pr["head"]["sha"], pr["base"]["ref"])

            def fn(state, jobs, out, key=key):
                c = state["claims"].get(key)
                # Slack and GitHub were read outside the lock: a concurrent cycle may have dropped or moved the claim.
                if not c or c.get("current_job_id") != jid or c["status"] not in ("won", "reviewing", "gated"):
                    return None
                if c.get("pinned_job_id") != jid:  # the first next-job pins the head; later calls never move it
                    c.update(head_sha=fresh[0], base_ref=fresh[1], pinned_job_id=jid)
                c["updated_at"] = now()
                if c["status"] == "won":
                    c["status"] = "reviewing"
                return c["head_sha"], c["base_ref"]
            pinned = self.store.update(fn)
            if pinned is None:
                raise Exit(6, "claim for %s changed while confirming it; stop work on this job" % key)
            sha, base_ref = pinned
            gated = self.cfg.human_gate or bool(e["job"].get("human_gate"))
            print(json.dumps(dict(e["job"], head_sha=sha, base_ref=base_ref, human_gate=gated,
                                  gate_mode=self.job_gate_mode(e["job"])),
                             sort_keys=True))
            return 0
        if job_id:
            raise Exit(1, "unknown or finished job_id %s" % job_id)
        return 0

    def cmd_heartbeat(self, job_id):
        key = self.job_key(self.require_job(job_id))
        self.store.update(lambda s, j, o: s["claims"].get(key, {}).update(updated_at=now()))
        return 0

    def cmd_ack(self, job_id, outcome=None):
        base = job_id.split("#")[0]
        key = self.job_key(self.require_job(job_id))

        def fn(state, jobs, out):
            idx = job_index(jobs)
            for jid in (base, base + "#2"):
                if jid in idx and not idx[jid]["acked"]:
                    out.append({"rec": "ack", "job_id": jid, "at": now()})
            c = state["claims"].get(key)
            if not c:
                return
            if (c.get("current_job_id") or "").split("#")[0] == base and c["status"] in ("won", "reviewing", "gated"):
                pg = c.get("pending_gate") or {}
                got = outcome or (pg.get("outcome") if pg.get("job_id") == job_id else None) or "acked"
                if not any(r.get("job_id") == job_id for r in c["rounds"]):
                    c["rounds"].append({"job_id": job_id, "outcome": got})
                c["status"] = "done"
            if (c.get("pending_gate") or {}).get("job_id") == job_id:
                c["pending_gate"] = None
            c["updated_at"] = now()
        self.store.update(fn)
        if outcome:
            self.notify("agent-review-ready: %s for %s; nothing was posted" % (outcome, job_id))
        return 0

    def cmd_release(self, pr_url):
        owner, repo, number = parse_pr_url(pr_url)
        key = pr_key(owner, repo, number)
        claim = self.claims().get(key)
        if not claim:
            raise Exit(1, "no claim for %s" % pr_url)
        if claim["status"] == "released":
            return 0
        if claim["status"] in ("claiming", "other"):
            raise Exit(1, "%s is not an active claim (status %s)" % (pr_url, claim["status"]))
        return 0 if self.release_claim(key) else 4

    # -- gate
    def gate_claim(self, job_id):
        entry = self.require_job(job_id)
        key = self.job_key(entry)
        claim = self.claims().get(key)
        if not claim:
            raise Exit(6, "no claim for %s; stop work on this job" % key)
        if (claim.get("current_job_id") or "").split("#")[0] != job_id.split("#")[0]:
            raise Exit(6, "job %s is not the current job for %s (%s); stop work on it"
                       % (job_id, key, claim.get("current_job_id")))
        return entry, key

    @staticmethod
    def require_gate_status(claim, key):
        """A gate only opens on a live claim; released, releasing, done or missing claims exit 6 and stay as they are."""
        if not claim or claim.get("status") not in ("won", "reviewing", "gated"):
            raise Exit(6, "claim for %s is %s; stop work on this job" % (key, (claim or {}).get("status") or "gone"))

    def cmd_gate_wait(self, job_id, findings_path):
        entry, key = self.gate_claim(job_id)
        data, digest = load_findings(findings_path)
        path = os.path.realpath(findings_path)
        self.require_gate_status(self.claims().get(key), key)
        if not (self.cfg.human_gate or entry["job"].get("human_gate")):
            raise Exit(1, "human_gate is false in the config; skip gate-wait and run post")
        if platform() != "darwin":
            raise Exit(1, "human_gate needs the local osascript dialog (plan D10), which needs macOS")
        if not shutil.which("osascript"):
            raise Exit(1, "osascript not found; the gate dialog cannot open (pending_gate left intact)")

        def begin(state, jobs, out):
            c = state["claims"].get(key)
            self.require_gate_status(c, key)
            pg = c.get("pending_gate")
            if pg and pg.get("job_id") == job_id:
                if not same_digest(pg["findings_sha256"], digest) or pg["findings_path"] != path:
                    raise Exit(1, "findings differ from the file recorded for this gate")
                return dict(pg)
            c["pending_gate"] = {"job_id": job_id, "outcome": None, "findings_path": path,
                                 "findings_sha256": digest, "started_at": now(), "pid": None, "pid_start": None,
                                 "error": None}
            c.update(status="gated", updated_at=now())
            return dict(c["pending_gate"])
        pg = self.store.update(begin)
        if not pg["outcome"] and not gate_alive(pg):
            proc = subprocess.Popen([sys.executable, os.path.abspath(__file__), "gate-run", "--job", job_id,
                                     "--config", self.cfg.path], stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            start = proc_start(proc.pid)

            def record(g):
                if g.get("outcome"):
                    return
                if g.get("pid") != proc.pid or not g.get("pid_start"):
                    g.update(pid=proc.pid, pid_start=start)
                g["error"] = None
            self.update_gate(key, job_id, record)
        print(self.wait_gate(key, job_id))
        return 0

    def update_gate(self, key, job_id, fn):
        def run(state, jobs, out):
            g = (state["claims"].get(key) or {}).get("pending_gate")
            if g and g.get("job_id") == job_id:
                fn(g)
        self.store.update(run)

    def wait_gate(self, key, job_id):
        deadline = time.monotonic() + GATE_WAIT
        delay = 0.1
        verified = None  # (pid, pid_start) whose start time `ps` has already confirmed
        while True:
            pg = (self.store.state()["claims"].get(key) or {}).get("pending_gate")
            if not pg or pg.get("job_id") != job_id:
                raise Exit(6, "claim for %s is gone; stop work on this job" % key)
            if pg.get("outcome"):
                return pg["outcome"]
            if pg.get("error"):
                err = pg["error"]
                self.update_gate(key, job_id, lambda g: g.update(error=None, pid=None, pid_start=None))
                raise Exit(1, "gate dialog failed: %s (pending_gate kept; rerun gate-wait)" % err)
            ident = (pg.get("pid"), pg.get("pid_start"))
            alive = gate_alive(pg, check_start=verified != ident) if pg.get("pid") else True
            if alive and pg.get("pid"):
                verified = ident
            if not alive:
                pg2 = (self.claims().get(key) or {}).get("pending_gate") or {}
                if not pg2.get("outcome") and not pg2.get("error"):
                    self.update_gate(key, job_id, lambda g: g.update(pid=None, pid_start=None))
                    raise Exit(1, "gate process exited without an outcome; rerun gate-wait")
                continue
            if time.monotonic() >= deadline:
                return "pending"
            time.sleep(delay)
            delay = min(delay * 1.5, 0.5)

    def cmd_gate_status(self, job_id):
        _, key = self.gate_claim(job_id)
        pg = self.claims()[key].get("pending_gate")
        if not pg or pg.get("job_id") != job_id:
            raise Exit(1, "no gate recorded for %s" % job_id)
        print(pg.get("outcome") or "pending")
        return 0

    def cmd_gate_run(self, job_id):
        """Detached gate process: record the pid, show the dialog, record the outcome."""
        entry, key = self.gate_claim(job_id)
        pg = self.claims()[key].get("pending_gate") or {}
        start = proc_start(os.getpid())
        self.update_gate(key, job_id, lambda g: g.get("source") == "session"
                         or g.update(pid=os.getpid(), pid_start=start))
        try:
            data, digest = load_findings(pg["findings_path"])
            if not same_digest(digest, pg["findings_sha256"]):
                raise GateError("findings file changed after the gate started")
            outcome = run_dialog(dialog_text(job_id, entry["job"]["pr_url"], data, pg["findings_path"]),
                                 self.cfg.gate_timeout_hours * 3600)
        except (GateError, Exit) as exc:
            self.update_gate(key, job_id, lambda g: g.update(error=str(exc)))
            return 1
        # A session gate replaced this dialog's gate: its outcome is stale and must not close the session gate.
        self.update_gate(key, job_id, lambda g: g.get("source") == "session"
                         or g.update(outcome=g.get("outcome") or outcome, outcome_at=now()))
        if outcome in ("discard", "timeout"):
            if self.finish_round(key, job_id, outcome, not_if_session_gate=True):
                self.notify("agent-review-ready: review for %s %s; nothing was posted" % (job_id, outcome))
        return 0

    # -- post
    def cmd_post(self, job_id, findings_path, approve_in_session=False):
        entry, key = self.gate_claim(job_id)
        job = entry["job"]
        owner, repo, number = parse_key(key)
        data, digest = load_findings(findings_path)
        claim = self.claims().get(key)
        if not claim or claim.get("status") not in ("won", "reviewing", "gated", "post_failed", "done"):
            raise Exit(6, "claim for %s is %s; stop work on this job" % (key, (claim or {}).get("status") or "gone"))
        if not self.still_winner(key, claim):
            return self.yield_claim(key)
        base = job_id.split("#")[0]
        done = next((r for r in claim["rounds"] if r.get("job_id", "").split("#")[0] == base
                     and r.get("outcome") == "posted"), None)
        if done and done.get("review_url"):
            print(done["review_url"])
            if done.get("reviewed_text"):
                self.reply_reviewed(key, done["reviewed_text"])  # retries a reply that did not land; never fails post
            return 0
        gated = self.cfg.human_gate or bool(job.get("human_gate"))  # a config can add the gate, never remove it
        if gated and approve_in_session:
            # The reviewer approved these exact findings in the Claude session; the permission prompt on this
            # command is the human gate. Record it as the gate outcome, bound to the findings hash like a dialog click.
            if not self.session_gate_allowed(job):
                raise Exit(1, "--approve-in-session needs gate_mode \"session\" in both the job and the config")
            pg = claim.get("pending_gate") or {}
            if not (pg.get("source") == "session" and pg.get("job_id") == job_id
                    and same_digest(pg.get("findings_sha256"), digest)):
                log("post refused: run gate-open on this exact findings file and show the reviewer its output first")
                return 5
            self.record_session_approval(key, job_id, os.path.realpath(findings_path), digest)
            claim = self.claims().get(key)
            if not claim:
                raise Exit(6, "claim for %s is gone; stop work on this job" % key)
        if gated:
            pg = claim.get("pending_gate") or {}
            if pg.get("job_id") != job_id or pg.get("outcome") != "post" or not same_digest(pg.get("findings_sha256"), digest):
                log("post refused: the human gate has not passed for %s" % job_id)
                return 5
        head = claim["head_sha"] if claim.get("current_job_id") == job_id else job["head_sha"]
        try:
            url, severities = self.post_review(owner, repo, number, job_id, head, data, gated)
        except PostRejected as exc:
            log("review rejected by GitHub: %s" % exc)
            url, severities = None, []
        if url is None:
            self.set_claim(key, status="post_failed")
            print("post_failed")
            self.notify("agent-review-ready: posting the review for %s failed; the draft is kept" % job_id)
            return 7
        text = reviewed_text(job_id, "%s/%s" % (owner, repo), number, url, severities)
        self.finish_round(key, job_id, "posted", review_url=url, **({"reviewed_text": text} if text else {}))
        print(url)
        if text:
            self.reply_reviewed(key, text)
        else:
            log("no thread reply: could not build a valid reply text for %s" % url)
        return 0

    def reply_reviewed(self, key, text):
        """One bot reply in the claim's thread after a posted review. Never raises: the review is already posted,
        so every failure is one log line and `post` still exits 0. Retried only when `post` runs again.
        Two `post` runs at the same moment could both ask; the scanner ignores the extra reply."""
        try:
            m = REVIEWED_RE.match(text)
            c = self.claims().get(key) or {}
            channel, thread_ts = c.get("channel") or "", c.get("thread_ts") or ""
            if not (m and re.match(r"^[A-Z0-9]+\Z", channel) and re.match(r"^\d+\.\d+\Z", thread_ts)):
                log("no thread reply for %s: the claim has no valid Slack thread" % key)
                return
            prefix = "reviewed: %s " % m.group(1)
            self.api.begin_cycle(self.cfg.max_calls, 1)
            try:
                if any(x.get("user") == self.cfg.bot_id and x["ts"] != thread_ts and (x.get("text") or "").startswith(prefix)
                       for x in self.read_thread(channel, thread_ts, fresh=True)):
                    log("thread reply for %s is already there" % m.group(1))
                    return
                ts, altered = self.post_reply(channel, thread_ts, text)
            finally:
                self.api.end_cycle()
            if ts:
                log("thread reply for %s posted" % m.group(1))
            elif altered:
                log("thread reply for %s was altered by Baymax; not re-posting" % m.group(1))
            else:
                log("thread reply for %s not verified; run post again to retry" % m.group(1))
        except Exception as exc:  # noqa: BLE001 - the review is posted; nothing here may fail the command
            log("thread reply failed (%s)" % (exc.msg if isinstance(exc, Exit) and exc.msg else "%s: %s" % (type(exc).__name__, exc)))

    def record_session_gate(self, key, job_id, path, digest, approved):
        """Record the session gate for `job_id`: open (`approved` False, waiting on the reviewer) or approved."""
        old = {}

        def write(state, jobs, out):
            c = state["claims"].get(key)
            if c and c.get("current_job_id") != job_id:  # a watcher cycle moved the claim to a newer job
                raise Exit(6, "job %s is not the current job for %s (%s); stop work on it"
                           % (job_id, key, c.get("current_job_id")))
            if not (c and c.get("status") == "post_failed"):  # a failed post may be re-approved and retried
                self.require_gate_status(c, key)
            old.update(c.get("pending_gate") or {})
            keep = old.get("job_id") == job_id and old.get("source") == "session" and not old.get("outcome")
            c["pending_gate"] = {"job_id": job_id, "outcome": "post" if approved else None,
                                 "outcome_at": now() if approved else None, "findings_path": path,
                                 "findings_sha256": digest, "started_at": old["started_at"] if keep else now(),
                                 "pid": None, "pid_start": None, "error": None, "source": "session"}
            c.update(status="gated", updated_at=now())
        self.store.update(write)
        if old.get("pid") and not old.get("outcome") and gate_alive(old):
            try:  # stop the dialog process and its osascript child (own session, so pgid == pid)
                os.killpg(int(old["pid"]), signal.SIGTERM)
            except OSError:
                pass

    def job_gate_mode(self, job):
        """The mode the job was claimed under; a config given later cannot switch it. Jobs from before the
        field existed fall back to the config."""
        return job.get("gate_mode") or self.cfg.gate_mode

    def session_gate_allowed(self, job):
        """Session approval needs the job and the config to both say session: a config can strengthen the
        gate, never weaken it."""
        return self.job_gate_mode(job) == "session" and self.cfg.gate_mode == "session"

    def record_session_approval(self, key, job_id, path, digest):
        self.record_session_gate(key, job_id, path, digest, True)

    def cmd_gate_open(self, job_id, findings_path):
        """Session mode: record an open gate while the reviewer reads the review, so the claim is not stalled
        or released and `gate_timeout_hours` bounds the wait."""
        entry, key = self.gate_claim(job_id)
        data, digest = load_findings(findings_path)
        if not (self.cfg.human_gate or entry["job"].get("human_gate")):
            raise Exit(1, "human_gate is false in the config; skip gate-open and run post")
        if not self.session_gate_allowed(entry["job"]):
            raise Exit(1, "gate-open needs gate_mode \"session\" in both the job and the config")
        self.record_session_gate(key, job_id, os.path.realpath(findings_path), digest, False)
        marker = review_marker(job_id.split("#")[0])
        full, inline, _ = self.build_bodies(data, review_footer(True, marker), "")
        print("=== REVIEW BODY (exactly as it will be posted) ===")
        print(full)
        print("=== INLINE COMMENTS (%d) ===" % len(inline))
        for c in inline:
            print("%s:%s %s" % (c["path"], c["line"], c["body"]))
        print("=== END ===")
        print("sha256: %s" % digest)
        print("Show the reviewer this output as printed. After they approve, run post --approve-in-session; "
              "it refuses if the findings file changed since this gate-open.")
        print("pending")
        return 0

    @staticmethod
    def inline_findings(data):
        """(inline comments, body-only lines, [(path, line, severity, text)]) for the findings, deduplicated."""
        inline, extra, seen, flat = [], [], set(), []
        for f in data.get("findings", []):
            sev, text = f.get("severity", "info"), neutralize_approval(f.get("text", ""))
            if f.get("path") and isinstance(f.get("line"), int):
                sig = (f["path"], f["line"], text)
                if sig not in seen:
                    seen.add(sig)
                    flat.append((f["path"], f["line"], sev, text))
                    inline.append({"path": f["path"], "line": f["line"], "side": f.get("side") or "RIGHT",
                                   "body": "[%s] %s" % (sev, text)})
            elif "- [%s] %s" % (sev, text) not in extra:
                extra.append("- [%s] %s" % (sev, text))
        return inline, extra, flat

    @staticmethod
    def build_bodies(data, footer, note):
        body = neutralize_approval(data.get("body", "")) + note
        inline, extra, flat = Watcher.inline_findings(data)
        full = body + ("\n\n" + "\n".join(extra) if extra else "") + footer
        lines = ["- %s:%s [%s] %s" % t for t in flat]
        fallback = body + "\n\n" + "\n".join(lines + extra) + footer
        return full, inline, fallback

    def sent_severities(self, payload, data):
        """Severities of the inline comments in `payload` (none when the line-422 fallback dropped them).
        When an earlier attempt's review is adopted, this reflects the current payload, not that review."""
        return [t[2] for t in self.inline_findings(data)[2]] if payload.get("comments") else []

    def post_review(self, owner, repo, number, job_id, head, data, gated):
        api = "repos/%s/%s/pulls/%d" % (owner, repo, number)
        marker = review_marker(job_id.split("#")[0])  # X and X#2 are one review
        footer = review_footer(gated, marker)
        try:
            current = self.gh.api(api)["head"]["sha"]
        except GhError as exc:
            log("could not read the PR head before posting: %s" % exc)
            return None, []
        note = "\n\nreviewed %s" % head if current != head else ""
        full, inline, fallback = self.build_bodies(data, footer, note)
        payload = {"commit_id": head, "event": "COMMENT", "body": full}
        if inline:
            payload["comments"] = inline
        fell_back = refreshed = False
        attempts = 0
        while attempts < 3:
            try:
                for r in self.gh.api(api + "/reviews", paginate=True):  # a crashed or lost-response POST may have landed
                    if marker in (r.get("body") or "") and r.get("state") != "PENDING" \
                            and self.is_mine((r.get("user") or {}).get("login", "")):
                        return r["html_url"], self.sent_severities(payload, data)
            except GhError as exc:  # cannot rule out a duplicate, so do not POST this attempt
                log("review list failed (attempt %d): %s" % (attempts + 1, exc))
                attempts += 1
                if attempts < 3:
                    sleep(2 ** (attempts - 1))
                continue
            try:
                return self.gh.post(api + "/reviews", payload).get("html_url"), self.sent_severities(payload, data)
            except GhError as exc:
                log("review POST failed (attempt %d): %s" % (attempts + 1, exc))
                low = str(exc).lower()
                if exc.status == 422:
                    if "commit_id" in low and not refreshed:
                        refreshed = True
                        try:
                            new = self.gh.api(api)["head"]["sha"]
                        except GhError as exc2:
                            log("could not re-read the PR head: %s" % exc2)
                        else:
                            full, inline, fallback = self.build_bodies(data, footer, "\n\nreviewed %s" % head)
                            payload = {"commit_id": new, "event": "COMMENT", "body": fallback if fell_back else full}
                            if inline and not fell_back:
                                payload["comments"] = inline
                            continue
                    elif ("line" in low or "diff" in low) and not fell_back:
                        fell_back = True
                        payload = {"commit_id": payload["commit_id"], "event": "COMMENT", "body": fallback}
                        continue
                    else:
                        raise PostRejected(str(exc))
            attempts += 1
            if attempts < 3:
                sleep(2 ** (attempts - 1))
        return None, []


# ----------------------------------------------------------------------------- run modes

def acquire_watch_lock(cfg):
    lock = FileLock(os.path.join(cfg.state_dir, "watch.lock"), WATCH_LOCK_TTL)
    if not lock.acquire():
        raise Exit(3, "")
    return lock


def run_once(cfg, **kw):
    lock = acquire_watch_lock(cfg)
    try:
        Watcher(cfg, mode="once", watch_lock=lock, **kw).run_cycle()
    except LockLost as exc:
        raise Exit(3, "%s; stopping" % exc)
    finally:
        lock.release()
    return 0


def run_loop(cfg, max_cycles=None, **kw):
    lock = acquire_watch_lock(cfg)
    cycles = 0
    try:
        w = Watcher(cfg, mode="loop", watch_lock=lock, **kw)
        failures = 0
        while True:
            pause = cfg.poll_interval
            rate_limited = False
            try:
                w.run_cycle()
                failures = failures + 1 if w.cycle_errors else 0
            except LockLost as exc:
                raise Exit(3, "%s; stopping" % exc)
            except RateLimited as exc:
                pause = min(exc.retry_after, RETRY_AFTER_CAP)
                rate_limited = True
                log("rate limited; sleeping %ss" % pause)
            except (Unavailable, GhError, BaymaxError) as exc:
                failures += 1
                log("cycle failed (%s); the loop continues" % exc)
            if failures:  # back off, staying under the 15-minute lock TTL
                backoff = min(cfg.poll_interval * 2 ** min(failures, 4), 600)
                pause = max(pause, backoff) if rate_limited else backoff
            cycles += 1
            if max_cycles and cycles >= max_cycles:
                return 0
            if not lock.refresh():
                raise Exit(3, "the watch lock was taken over by another process; stopping")
            sleep(pause)  # sleep-after: the next cycle starts poll_interval_seconds after this one ended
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
    s = sub.add_parser("next-job", parents=[common])
    s.add_argument("--job", default=None)
    for name in ("heartbeat", "ack"):
        s = sub.add_parser(name, parents=[common])
        s.add_argument("job_id")
        if name == "ack":
            s.add_argument("--outcome", choices=["no-findings", "all-skills-failed"])
    for name in ("gate-status", "gate-run"):
        sub.add_parser(name, parents=[common]).add_argument("--job", required=True)
    for name in ("gate-wait", "gate-open", "post"):
        s = sub.add_parser(name, parents=[common])
        s.add_argument("--job", required=True)
        s.add_argument("--findings", required=True)
        if name == "post":
            s.add_argument("--approve-in-session", action="store_true",
                           help="record the in-session approval as the gate outcome, then post (gate_mode session)")
    sub.add_parser("release", parents=[common]).add_argument("pr_url")
    return p


def dispatch(args):
    if args.max_cycles is not None and args.max_cycles < 0:
        raise Exit(1, "--max-cycles must not be negative (0 or omitted means no limit)")
    cfg = load_config(getattr(args, "config", None))
    if args.cmd is None:
        if args.once == args.loop:
            raise Exit(1, "give exactly one of --once or --loop, or a subcommand")
        return run_once(cfg) if args.once else run_loop(cfg, args.max_cycles)
    w = Watcher(cfg)
    if args.cmd == "next-job":
        return w.cmd_next_job(args.job)
    if args.cmd == "heartbeat":
        return w.cmd_heartbeat(args.job_id)
    if args.cmd == "ack":
        return w.cmd_ack(args.job_id, args.outcome)
    if args.cmd == "gate-wait":
        return w.cmd_gate_wait(args.job, args.findings)
    if args.cmd == "gate-open":
        return w.cmd_gate_open(args.job, args.findings)
    if args.cmd == "gate-status":
        return w.cmd_gate_status(args.job)
    if args.cmd == "gate-run":
        return w.cmd_gate_run(args.job)
    if args.cmd == "post":
        return w.cmd_post(args.job, args.findings, args.approve_in_session)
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
    except (RateLimited, Unavailable, BaymaxError, GhError) as exc:
        log("Baymax or GitHub unavailable: %s" % exc)
        return 4
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        log("unexpected data (%s: %s); state.json or gh output may be corrupt" % (type(exc).__name__, exc))
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())

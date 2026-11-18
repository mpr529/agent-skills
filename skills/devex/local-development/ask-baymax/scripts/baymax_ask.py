#!/usr/bin/env python3
"""Ask Baymax questions from a terminal (stdlib only).

Subcommands: ask, initiate, verify, logout. Every run prints exactly one JSON
object on stdout and exits with a code from the table in SKILL.md. The token is
read from and written to a mode-600 file and never appears in output or argv.
"""
import argparse
from http.client import HTTPException
import hashlib
import json
import math
import os
import re
import shutil
import socket
import stat
import subprocess
import tempfile
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import timezone
from email.utils import parsedate_to_datetime

DEFAULT_BASE_URL = "https://h.wk-dev.wdesk.org/s/baymax"
DEFAULT_TOKEN_FILE = "~/.baymax_token"
DEFAULT_TIMEOUT = 270.0
DEADLINE_SLACK = 60.0
WAIT_CAP = 20.0
BACKOFF = (2.0, 4.0, 8.0)
MAX_RETRIES = 3
INITIATE_COOLDOWN = 60.0
AUTH_TIMEOUT = 30.0
QUERY_LIMIT = 16000
BODY_LIMIT = 64 * 1024
RESPONSE_LIMIT = 8 * 1024 * 1024  # cap on any response body held in memory
CONTEXT_ITEMS = 50
CONTEXT_CHARS = 48000
DETAIL_LIMIT = 500
PREFIX = "READ-ONLY TASK: do not post, create, edit or react to anything."
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
CODE_RE = re.compile(r"\b[A-Za-z0-9]{4}-[A-Za-z0-9]{4}-[A-Za-z0-9]{5}\b")
BEARER_RE = re.compile(r"(?i)\bBearer\s+[^\s\"',;]+")
AUTH_HDR_RE = re.compile(r"(?i)(authorization\"?\s*[:=]\s*)[^\r\n,}]*")
MENTION_RE = re.compile(r"^\s*<@U[A-Z0-9]+(\|[^>]*)?> ?")


def sleep(seconds):
    time.sleep(seconds)


class Fail(Exception):
    def __init__(self, code, kind, error, **extra):
        super().__init__(error)
        self.code, self.kind, self.error, self.extra = code, kind, error, extra


class Run:
    """Per-invocation state: secrets to redact and warnings to report."""

    def __init__(self):
        self.secrets = []
        self.warnings = []

    def secret(self, value):
        if value and len(value) >= 6 and value not in self.secrets:
            self.secrets.append(value)

    def redact_secrets(self, text):
        for s in self.secrets:
            text = text.replace(s, "[redacted]")
        return text

    def redact(self, text):
        text = self.redact_secrets(text if isinstance(text, str) else str(text))
        text = AUTH_HDR_RE.sub(lambda m: m.group(1) + "[redacted]", text)
        text = BEARER_RE.sub("Bearer [redacted]", text)
        return CODE_RE.sub("[redacted]", text)


def emit(run, payload, code):
    out = run.redact_secrets(json.dumps(payload))
    sys.stdout.write(out + "\n")
    sys.stdout.flush()
    return code


# ---------- token file ----------

def token_path(args):
    return os.path.expanduser(args.token_file or os.environ.get("BAYMAX_TOKEN_FILE") or DEFAULT_TOKEN_FILE)


def sidecar_path(path):
    return path + ".initiated"


def origin_path(path):
    return path + ".origin"


def origin_record(url, token):
    """`.origin` content: the issuing base URL, then a SHA-256 of the token it belongs to."""
    return "%s\n%s\n" % (url, hashlib.sha256(token.encode("utf-8")).hexdigest())


API_SUFFIX = "/api/v1"


def api_root(args):
    return base_url(args) + API_SUFFIX


def is_loopback(url):
    return urllib.parse.urlparse(url).hostname in LOOPBACK_HOSTS


def is_default_token(path):
    return os.path.realpath(path) == os.path.realpath(os.path.expanduser(DEFAULT_TOKEN_FILE))


def retry_after_s(headers):
    """Whole seconds to wait after a 429 (the Retry-After header, else 60)."""
    ra = retry_after(headers)
    return int(math.ceil(ra)) if ra is not None else 60


def bound_url(url):
    """Normalised base URL (scheme, host, port, path) a token is bound to; the shared gateway hosts other services under /s/."""
    if url.endswith(API_SUFFIX):
        url = url[:-len(API_SUFFIX)]
    p = urllib.parse.urlparse(url)
    host = (p.hostname or "").lower()
    if ":" in host:
        host = "[%s]" % host
    if p.port and p.port != {"https": 443, "http": 80}.get(p.scheme):
        host += ":%d" % p.port
    return "%s://%s%s" % (p.scheme, host, p.path.rstrip("/"))


def read_token(run, path):
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError as e:
        raise Fail(2, "bad_input", "cannot read token file", detail=e.strerror)
    if stat.S_ISDIR(st.st_mode):
        raise Fail(2, "bad_input", "token file path is a directory", field="token_file")
    if stat.S_ISREG(st.st_mode) and st.st_mode & 0o077:  # never chmod through a symlink
        try:
            os.chmod(path, 0o600)
            run.warnings.append("token file mode was wider than 600; changed to 600")
        except OSError:
            run.warnings.append("token file mode is wider than 600 and could not be changed")
    try:
        with open(path, encoding="utf-8") as f:
            token = f.read().strip()
    except (OSError, UnicodeDecodeError) as e:
        raise Fail(2, "bad_input", "cannot read token file", detail=str(e))
    run.secret(token)
    return token or None


def preflight_token_dir(path):
    """Create the token file's parent (0700) if missing and check it is a writable, non-symlink directory."""
    parent = os.path.dirname(os.path.realpath(path))  # a symlinked parent (macOS /tmp, managed home) is fine
    try:
        if not os.path.lexists(parent):
            os.makedirs(parent, mode=0o700)
    except OSError as e:
        raise Fail(2, "bad_input", "cannot create token directory", detail=e.strerror, field="token_file")
    if os.path.islink(path):
        raise Fail(2, "bad_input", "token file is a symlink; remove it or point --token-file at a regular file", field="token_file")
    if not os.path.isdir(parent):
        raise Fail(2, "bad_input", "token file's directory is not a directory", field="token_file")
    if not os.access(parent, os.W_OK):
        raise Fail(2, "bad_input", "token file's directory is not writable", field="token_file")


def safe_write(path, data):
    """Atomic 0o600 write; refuses a symlinked target file."""
    preflight_token_dir(path)
    parent = os.path.dirname(os.path.realpath(path))
    fd, tmp = tempfile.mkstemp(dir=parent, prefix=".%s." % os.path.basename(path), suffix=".tmp")
    try:
        try:
            os.fchmod(fd, 0o600)
            os.write(fd, data.encode("utf-8"))
        finally:
            os.close(fd)
        os.replace(tmp, path)
    except OSError as e:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise Fail(2, "bad_input", "cannot write file", detail=e.strerror, field="token_file")


# ---------- email ----------

def _run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def _valid(email):
    return bool(email) and email.strip().lower() != "null"


def resolve_email(flag=None):
    """Return (email, source); (None, "none") when nothing resolves."""
    if _valid(flag):
        return flag.strip(), "flag"
    git = _run(["git", "config", "user.email"])
    if _valid(git):
        return git, "git"
    if shutil.which("gh"):
        gh = _run(["gh", "api", "user", "--jq", ".email"])
        if _valid(gh):
            return gh, "gh"
    return None, "none"


# ---------- HTTP ----------

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def base_url(args):
    url = (args.base_url or os.environ.get("BAYMAX_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
    if url.endswith(API_SUFFIX):  # tolerate a base URL that already includes the API prefix
        url = url[:-len(API_SUFFIX)].rstrip("/")
    p = urllib.parse.urlparse(url)
    if p.scheme == "https" and p.hostname:
        return url
    if p.scheme == "http" and is_loopback(url):
        return url
    raise Fail(2, "bad_input", "base URL must be https (http only for a loopback host)", field="base_url")


def encode_body(body):
    """The one JSON encoding used for both the size check and the wire (UTF-8, not \\uXXXX escapes)."""
    return json.dumps(body, ensure_ascii=False).encode("utf-8")


def http(run, method, url, body=None, token=None, timeout=AUTH_TIMEOUT):
    """One request. Returns (status, headers, text). Raises Fail for timeouts and network errors."""
    data = encode_body(body) if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    handlers = [NoRedirect]
    if is_loopback(url):
        handlers.append(urllib.request.ProxyHandler({}))  # never send a loopback request (and its token) through an environment proxy
    opener = urllib.request.build_opener(*handlers)
    try:
        end = time.monotonic() + max(timeout, 0.1)
        with opener.open(req, timeout=max(timeout, 0.1)) as resp:
            chunks = []
            size = 0
            while True:  # total wall-clock limit: a trickling body cannot outlast the deadline
                if time.monotonic() > end and not resp.isclosed():
                    raise Fail(7, "timeout", "request timed out", timeout_s=timeout)  # body still incomplete at the deadline
                try:
                    resp.fp.raw._sock.settimeout(max(end - time.monotonic(), 1.0))  # a stalled read must not outlast the deadline
                except AttributeError:
                    pass
                chunk = resp.read1(8192)  # one recv, so the per-recv timeout above and the check at the top bound the total time
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
                if size > RESPONSE_LIMIT:
                    raise Fail(9, "http_error", "response body too large", status=resp.status, limit=RESPONSE_LIMIT)
            return resp.status, resp.headers, b"".join(chunks).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            text = e.read(RESPONSE_LIMIT).decode("utf-8", "replace")
        except Exception:
            text = ""
        return e.code, e.headers, text
    except (socket.timeout, TimeoutError):
        raise Fail(7, "timeout", "request timed out", timeout_s=timeout)
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            raise Fail(7, "timeout", "request timed out", timeout_s=timeout)
        raise Fail(9, "http_error", "network error", status=None, detail=run.redact(str(e.reason))[:DETAIL_LIMIT])
    except (OSError, ValueError, HTTPException) as e:
        raise Fail(9, "http_error", "network error", status=None, detail=run.redact(str(e))[:DETAIL_LIMIT])


def check_origin(args, path, api_root, token):
    """Refuse to send the token to a base URL other than the one that issued it (loopback is allowed for a mock token with no record)."""
    if args.allow_host:
        return
    origin = bound_url(api_root)
    try:
        with open(origin_path(path), encoding="utf-8") as f:
            lines = f.read().split("\n")
        # a record for a different token (a later login, for example through connect-baymax) or an old url-only record is not usable
        issued = lines[0].strip() if len(lines) > 1 and lines[1].strip() == hashlib.sha256(token.encode("utf-8")).hexdigest() else ""
    except (OSError, UnicodeDecodeError):
        issued = ""
    if is_loopback(api_root) and not issued and not is_default_token(path):
        return  # a seeded mock token with no record; a token with a record, or the default file, is never sent to loopback unasked
    issued = issued or bound_url(DEFAULT_BASE_URL)  # no usable record: assume the default URL
    if origin != issued:
        raise Fail(2, "bad_input", "token was issued by %s, not %s; pass --allow-host to send it there anyway" % (issued, origin),
                   field="base_url")


def check_loopback_default(args, path, api_root):
    """Login commands: never point the default (shared) token file at a loopback URL unless --allow-host."""
    if not args.allow_host and is_loopback(api_root) and is_default_token(path):
        raise Fail(2, "bad_input", "a loopback base URL needs a non-default --token-file (or --allow-host)", field="base_url")


def http_fail(run, status, text, what):
    """Exit 9 for an unexpected status."""
    detail = run.redact(text)[:DETAIL_LIMIT]
    if 300 <= status < 400:
        err = "%s: redirect not followed (HTTP %d)" % (what, status)
    else:
        err = "%s: unexpected HTTP %d" % (what, status)
    return Fail(9, "http_error", err, status=status, detail=detail)


def parse_json(text):
    try:
        return json.loads(text)
    except ValueError:
        return None


MAX_TIMEOUT = 3600


def retry_after(headers):
    raw = headers.get("Retry-After") if headers else None
    if not raw:
        return None
    raw = raw.strip()
    try:
        value = float(raw)
        return max(0.0, value) if math.isfinite(value) else None
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:  # a "-0000" zone parses as naive: it means UTC
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, dt.timestamp() - time.time())
    except (TypeError, ValueError):
        return None


# ---------- commands ----------

def get_timeout(args):
    raw = args.timeout if args.timeout is not None else os.environ.get("BAYMAX_TIMEOUT")
    if raw in (None, ""):
        return DEFAULT_TIMEOUT
    try:
        value = float(raw)
    except ValueError:
        value = 0
    if not math.isfinite(value) or not 0 < value <= MAX_TIMEOUT:
        raise Fail(2, "bad_input", "timeout must be between 0 and %d seconds" % MAX_TIMEOUT, field="timeout")
    return value


def read_stdin(field):
    try:
        return sys.stdin.read()
    except UnicodeDecodeError as e:
        raise Fail(2, "bad_input", "stdin is not valid UTF-8", detail=str(e), field=field)


def read_query(args):
    sources = [s for s in (args.query, args.query_file, args.query_pos) if s is not None]
    if len(sources) != 1:
        raise Fail(2, "bad_input", "give the query exactly once: positional, --query, or --query-file", field="query")
    if args.query_file is not None:
        try:
            with open(args.query_file, encoding="utf-8") as f:
                return f.read()
        except (OSError, UnicodeDecodeError) as e:
            raise Fail(2, "bad_input", "cannot read query file", detail=str(e), field="query_file")
    q = sources[0]
    return read_stdin("query") if q == "-" else q


def load_context(path):
    try:
        with open(path, encoding="utf-8") as f:
            items = json.load(f)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        raise Fail(2, "bad_input", "thread_context file is missing or not valid JSON", detail=str(e), field="thread_context")
    if not isinstance(items, list):
        raise Fail(2, "bad_input", "thread_context must be a JSON array", field="thread_context")
    if len(items) > CONTEXT_ITEMS:
        raise Fail(2, "bad_input", "thread_context exceeds %d items" % CONTEXT_ITEMS, field="thread_context", limit=CONTEXT_ITEMS)
    total = 0
    for i, it in enumerate(items):
        if not isinstance(it, dict) or it.get("role") not in ("user", "assistant") or not isinstance(it.get("content"), str):
            raise Fail(2, "bad_input", "thread_context item %d needs role user|assistant and string content" % i, field="thread_context")
        total += len(it["content"])
    if total > CONTEXT_CHARS:
        raise Fail(2, "bad_input", "thread_context exceeds %d characters" % CONTEXT_CHARS, field="thread_context", limit=CONTEXT_CHARS)
    return [{"role": it["role"], "content": it["content"]} for it in items]


def auth_needed(reason, why):
    email, source = resolve_email()
    return Fail(3, "auth_needed", why, reason=reason, email=email, email_source=source,
                next="confirm email with user, run initiate --email <addr>, then verify")


def cmd_ask(run, args):
    api = api_root(args)
    timeout = get_timeout(args)
    query = MENTION_RE.sub("", read_query(args), count=1)
    if not query.strip():
        raise Fail(2, "bad_input", "query is empty", field="query")
    if not args.no_readonly_prefix:
        query = PREFIX + "\n\n" + query
    if len(query) > QUERY_LIMIT:
        raise Fail(2, "bad_input", "query exceeds %d characters (prefix included)" % QUERY_LIMIT, field="query", limit=QUERY_LIMIT)
    body = {"query": query}
    if args.thread_context is not None:
        body["thread_context"] = load_context(args.thread_context)
    if len(encode_body(body)) > BODY_LIMIT:
        raise Fail(2, "bad_input", "request body exceeds 64 KB", field="body", limit=BODY_LIMIT)
    token = read_token(run, token_path(args))
    if not token:
        raise auth_needed("no_token", "no token; log in first")
    check_origin(args, token_path(args), api, token)

    start = time.time()
    deadline = start + timeout + DEADLINE_SLACK
    attempts = 0
    while True:
        attempts += 1
        status, headers, text = http(run, "POST", api + "/ask", body, token, min(timeout, max(deadline - time.time(), 0.1)))
        # 503 may mean a pod died mid-run: only retry it when the query cannot have side effects
        if status == 429 or (status == 503 and not args.no_readonly_prefix):
            if attempts > MAX_RETRIES:
                raise Fail(8, "busy", "Baymax is busy (HTTP %d) after %d retries" % (status, MAX_RETRIES), status=status, attempts=attempts)
            wait = retry_after(headers)
            wait = BACKOFF[attempts - 1] if wait is None else wait
            if wait > WAIT_CAP or time.time() + wait >= deadline:
                raise Fail(8, "busy", "retry wait (%ds) is too long (HTTP %d)" % (wait, status), status=status, attempts=attempts,
                           retry_after_s=int(math.ceil(wait)))
            sleep(wait)
            continue
        break
    if status == 503 and args.no_readonly_prefix:
        raise Fail(8, "busy", "Baymax returned 503; not retried because this query may have side effects", status=status, attempts=attempts)
    if status == 401:
        raise auth_needed("unauthorized", "token rejected (401)")
    if status == 403:
        raise Fail(5, "forbidden", "403: the token likely has no linked Slack identity", next="use a session token from initiate + verify; if you just did, the 403 may come from a gateway (see detail)", detail=run.redact(text)[:DETAIL_LIMIT])
    if not 200 <= status < 300:
        raise http_fail(run, status, text, "ask")
    data = parse_json(text)
    resp = data.get("response") if isinstance(data, dict) else None
    answer = resp.get("text") if isinstance(resp, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        raise Fail(9, "http_error", "ask: response had no response.text", status=status, detail=run.redact(text)[:DETAIL_LIMIT])
    if data.get("stop_reason") == "deadline":
        run.warnings.append("server hit its 240s cutoff; the answer may be partial. Split the question.")
    return {"ok": True, "answer": answer, "query_id": data.get("query_id"), "model": data.get("model"),
            "tools_used": data.get("tools_used"), "stop_reason": data.get("stop_reason")}


def cmd_initiate(run, args):
    api = api_root(args)
    path = token_path(args)
    check_loopback_default(args, path, api)
    side = sidecar_path(path)
    try:
        with open(side, encoding="utf-8") as f:
            age = time.time() - float(f.read().strip())
        if 0 <= age < INITIATE_COOLDOWN:
            raise Fail(6, "initiate_rate_limited", "initiate was sent less than a minute ago; wait ~1 min",
                       retry_after_s=int(math.ceil(INITIATE_COOLDOWN - age)))
    except (OSError, ValueError):
        pass
    preflight_token_dir(path)  # do not spend the DM and the cooldown if the token cannot be saved
    email, source = resolve_email(args.email)
    if not email:
        raise Fail(2, "bad_input", "no email found; pass --email", field="email")
    status, headers, text = http(run, "POST", api + "/auth/initiate", {"email": email})
    if status == 429:
        raise Fail(6, "initiate_rate_limited", "initiate rate limited (429); wait ~1 min", retry_after_s=retry_after_s(headers))
    if not 200 <= status < 300:
        raise http_fail(run, status, text, "initiate")
    try:
        safe_write(side, str(int(time.time())))
    except Fail:
        run.warnings.append("could not record the initiate time; the 1-minute cooldown is not enforced locally")
    return {"ok": True, "email": email, "email_source": source,
            "note": "check Slack DM for the pairing code, then run verify (no DM means the email is probably wrong)"}


def read_code(args):
    if args.code_file is not None and args.code is not None:
        raise Fail(2, "bad_input", "give the code once: --code - or --code-file", field="code")
    if args.code_file is not None:
        try:
            with open(args.code_file, encoding="utf-8") as f:
                raw = f.read()
        except (OSError, UnicodeDecodeError) as e:
            raise Fail(2, "bad_input", "cannot read code file", detail=str(e), field="code_file")
    elif args.code == "-":
        raw = read_stdin("code")
    else:
        raise Fail(2, "bad_input", "pass the code with --code - (stdin) or --code-file", field="code")
    code = re.sub(r"\s+", "", raw)
    if not code:
        raise Fail(2, "bad_input", "pairing code is empty", field="code")
    return code


def cmd_verify(run, args):
    api = api_root(args)
    code = read_code(args)
    run.secret(code)
    path = token_path(args)
    check_loopback_default(args, path, api)
    preflight_token_dir(path)  # the pairing code is single-use: fail before the server consumes it
    try:
        status, headers, text = http(run, "POST", api + "/auth/verify", {"code": code})
    except Fail as f:
        f.extra["next"] = "the single-use pairing code may already be consumed: run initiate again, then verify"
        raise
    if status == 429:
        raise Fail(8, "busy", "verify rate limited (429); the code is still unused, retry shortly", retry_after_s=retry_after_s(headers))
    if status in (400, 401, 403, 410, 422):
        raise Fail(4, "verify_failed", "verify rejected (HTTP %d); code wrong or already used" % status, next="re-run initiate")
    if not 200 <= status < 300:
        raise http_fail(run, status, text, "verify")
    data = parse_json(text)
    token = data.get("token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token.strip():
        raise Fail(4, "verify_failed", "verify returned an empty token; code wrong or already used", next="re-run initiate")
    token = token.strip()
    run.secret(token)
    old_origin = None
    try:
        with open(origin_path(path), encoding="utf-8") as f:
            old_origin = f.read()
        os.unlink(origin_path(path))  # never leave a previous login's host bound to the new token
    except (OSError, UnicodeDecodeError):
        pass
    try:
        safe_write(path, token + "\n")
    except Fail as f:
        if old_origin:  # the old token is still on disk: keep its binding
            try:
                safe_write(origin_path(path), old_origin)
            except Fail:
                pass
        raise Fail(2, "bad_input", "the code was consumed but the token could not be saved (%s); run initiate again" % f.extra.get("detail", f.error),
                   field="token_file", next="re-run initiate, then verify; the unsaved session expires on its own")
    try:
        safe_write(origin_path(path), origin_record(bound_url(api), token))
    except Fail:
        run.warnings.append("could not record the token's host; later asks to a non-default host will need --allow-host")
    return {"ok": True, "token_file": path}


def cmd_logout(run, args):
    path = token_path(args)
    try:
        token = read_token(run, path)
    except Fail:
        token = None
        run.warnings.append("token file unreadable; removing it without a server logout")
    if token is None and not os.path.lexists(path):
        return {"ok": True, "note": "no token file; nothing to do"}
    if token:
        try:
            api = api_root(args)
            check_origin(args, path, api, token)
            status, _, _ = http(run, "DELETE", api + "/auth/logout", None, token)
            if not (200 <= status < 300 or status == 401):
                run.warnings.append("server logout returned HTTP %d; token may still be valid server-side" % status)
        except Fail as f:
            run.warnings.append("server logout skipped or failed (%s); token may still be valid server-side" % f.error)
    for p in (path, sidecar_path(path), origin_path(path)):
        try:
            os.unlink(p)
        except FileNotFoundError:
            pass
        except OSError as e:
            raise Fail(2, "bad_input", "cannot remove %s" % p, detail=e.strerror)
    return {"ok": True, "note": "local token file was removed"}


# ---------- main ----------

def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--base-url")
    common.add_argument("--token-file")
    common.add_argument("--allow-host", action="store_true", help="send the token to a host other than the one that issued it")
    ap = argparse.ArgumentParser(prog="baymax_ask.py", description="Ask Baymax questions from a terminal.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ask", parents=[common])
    a.add_argument("query_pos", nargs="?", metavar="QUERY")
    a.add_argument("--query")
    a.add_argument("--query-file")
    a.add_argument("--thread-context")
    a.add_argument("--timeout")
    a.add_argument("--no-readonly-prefix", action="store_true")
    i = sub.add_parser("initiate", parents=[common])
    i.add_argument("--email")
    v = sub.add_parser("verify", parents=[common])
    v.add_argument("--code")
    v.add_argument("--code-file")
    sub.add_parser("logout", parents=[common])
    return ap


def main(argv=None):
    run = Run()
    try:
        try:
            args = build_parser().parse_args(argv)
        except SystemExit as e:
            if e.code in (0, None):
                return 0
            payload = {"ok": False, "kind": "bad_input", "error": "usage error; see --help"}
            if (argv if argv is not None else sys.argv[1:])[:1] == ["ask"]:
                payload["hint"] = "a query starting with '-' must be passed as --query=<text>, --query-file or --query -"
            return emit(run, payload, 2)
        handler = {"ask": cmd_ask, "initiate": cmd_initiate, "verify": cmd_verify, "logout": cmd_logout}[args.cmd]
        result = handler(run, args)
        result["warnings"] = list(run.warnings)
        return emit(run, result, 0)
    except Fail as f:
        payload = {"ok": False, "kind": f.kind, "error": f.error}
        payload.update(f.extra)
        return emit(run, payload, f.code)
    except Exception as e:  # keep the one-JSON-object contract even on an unexpected bug
        return emit(run, {"ok": False, "kind": "internal", "error": run.redact("unexpected %s" % type(e).__name__)}, 1)


if __name__ == "__main__":
    sys.exit(main())

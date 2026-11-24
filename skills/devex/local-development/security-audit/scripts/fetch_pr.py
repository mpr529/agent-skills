#!/usr/bin/env python3
"""Read-only data fetcher for the security-audit skill.

Usage:
  fetch_pr.py fetch <PR-number|PR-URL> [--repo owner/name] [--out-dir DIR]
  fetch_pr.py save-report --out FILE [--force]        (report text on stdin)

`fetch` collects a PR into a bundle directory and prints only the bundle path on stdout:
  meta.json, diff.patch, files.json, comments.json (no comment bodies), raven.json,
  sinks.json, aviary.json, aviary-base.yaml / aviary-head.yaml (only when present at that ref).
`save-report` writes the finished report to FILE (inside the current directory only).

Every GitHub call goes through _gh(), which accepts only three read-only forms:
  gh api --method GET [--paginate --slurp] [-H hdr] <repos/... path>
  gh pr view <N> [-R owner/repo] --json <fields>
  gh pr diff <N> -R owner/repo
Anything else raises DisallowedGhCall before a process is started.

Exit codes: 0 ok, 2 bad input or disallowed call, 3 gh failure.
Runtime dependencies: python3, gh 2.48.0 or newer (`gh api --slurp` was added in 2.48.0); PyYAML only for the Aviary check (absent: parse_error).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse

# Raven authors. btr-github-actions[bot] is verified (it posted the real Raven comment on PR #230).
# github-actions[bot] is spoofable (any workflow can post as it), so it is not trusted.
TRUSTED_RAVEN_AUTHORS = ("btr-github-actions[bot]",)
# Representative production-looking paths. An exclusion that matches any of them is broad.
SAMPLE_PROD_PATHS = (
    "src/main.py", "src/app.ts", "lib/app.js", "lib/x.ts", "app/server.go", "app/models/user.rb",
    "cmd/main.go", "internal/core/server.go", "pkg/util/strings.go", "services/auth/login.py",
    "services/api/handler.java", "main.go", "index.js", "app.py", "server.ts", "build/output.js",
    "generated/api.ts", "foo/bar.py", "package.json", "Dockerfile", ".github/workflows/ci.yml",
    "infra/template.yaml", "aviary.yaml", "aviary.yml", "README.md", "scripts/run.sh",
    "skills/devex/local-development/pr-qa/SKILL.md",
    # main source trees of other ecosystems (Dart, JVM, Terraform, Kotlin) and common top-level dirs
    "lib/src/foo.dart", "src/main/java/App.java", "src/main/kotlin/App.kt", "infra/main.tf",
    "web/main.dart", "packages/x/index.ts", "helm/values.yaml", "deploy/run.sh",
)
AVIARY_NAMES = ("aviary.yaml", "aviary.yml")  # the scanner accepts either
GH_TIMEOUT = 60  # seconds per gh call
REPORT_PREFIX = "\U0001F916 Automated InfoSec Pre-Analysis"
META_FIELDS = "title,body,url,number,baseRefName,headRefOid,changedFiles,isCrossRepository"
BODY_CAP = 64 * 1024
DIFF_CAP = 1024 * 1024
LINE_CAP = 300
WRAP_AT = 1500  # file readers (e.g. Claude Code Read) truncate lines over ~2000 chars
WRAP_MARK = "\u23ce "  # prefixes each continuation chunk of a hard-wrapped line
KIND_RANK = {"issue": 0, "review": 1, "review_comment": 2}
# The owner must start alphanumeric; the repo segment is checked by REPO_SEG.
REPO_SEG = r"(?!(?:\.{1,2}|\.git)(?:/|$))[A-Za-z0-9_.-]+"  # may start with "." (.github); "." ".." ".git" are rejected
REPO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*/" + REPO_SEG)
URL_RE = re.compile(r"^https://github\.com/([A-Za-z0-9][A-Za-z0-9_.-]*)/(" + REPO_SEG + r")/pull/(\d+)(?:[/?#].*)?$")
SHA_RE = re.compile(r"[0-9a-f]{40}\Z")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
PATTERN_CAP = 200
# Agent instruction files (and variants like CLAUDE.local.md, GEMINI.md) are never a valid report name.
DENIED_REPORT_PREFIXES = ("agents", "claude", "gemini", "skill", "copilot", "cursor", "windsurf", "codex")
YAML_CAP = 64 * 1024


class DisallowedGhCall(Exception):
    """A gh call outside the read-only allowlist."""


class GhFailure(Exception):
    """gh ran and failed (auth, network, 404, rate limit)."""

    def __init__(self, message, stderr=""):
        super().__init__(message)
        self.stderr = stderr


class UsageError(Exception):
    """Bad user input."""


# ---------------------------------------------------------------- gh wrapper

def check_gh_args(args):
    """Raise DisallowedGhCall unless args is one of the three accepted read-only forms."""
    args = list(args)
    if not args or not all(isinstance(a, str) for a in args):
        raise DisallowedGhCall("empty gh call")
    if args[0] == "api":
        method = paginate = slurp = False
        endpoint = None
        i = 1
        while i < len(args):
            a = args[i]
            if a == "--method":
                if i + 1 >= len(args) or args[i + 1] != "GET":
                    raise DisallowedGhCall("gh api requires --method GET")
                method = True
                i += 2
            elif a == "--paginate":
                paginate = True
                i += 1
            elif a == "--slurp":
                slurp = True
                i += 1
            elif a in ("-H", "--header"):
                if i + 1 >= len(args):
                    raise DisallowedGhCall(f"{a} needs a value")
                if not re.fullmatch(r"Accept:[ \t]*[^\r\n]+", args[i + 1]):
                    raise DisallowedGhCall("only an Accept header is allowed")
                i += 2
            elif a.startswith("-"):
                raise DisallowedGhCall(f"gh api flag not allowed: {a}")
            else:
                if endpoint is not None:
                    raise DisallowedGhCall("gh api takes one endpoint")
                endpoint = a
                i += 1
        if not method:
            raise DisallowedGhCall("gh api requires --method GET")
        if paginate != slurp:
            raise DisallowedGhCall("--paginate and --slurp must be used together")
        if endpoint is None or not endpoint.startswith("repos/"):
            raise DisallowedGhCall("gh api endpoint must start with repos/")
        raw_path = endpoint.partition("?")[0]
        if ".." in raw_path.split("/") or ".." in urllib.parse.unquote(raw_path).split("/"):
            raise DisallowedGhCall("gh api endpoint may not contain '..' segments")
        return
    if args[:2] == ["pr", "view"]:
        rest = args[2:]
        if not rest or not re.fullmatch(r"[0-9]+", rest[0]):
            raise DisallowedGhCall("gh pr view needs a PR number")
        rest = rest[1:]
        if rest[:1] == ["-R"]:
            if len(rest) < 2 or not REPO_RE.fullmatch(rest[1]):
                raise DisallowedGhCall("bad -R value")
            rest = rest[2:]
        if len(rest) != 2 or rest[0] != "--json" or not re.fullmatch(r"[A-Za-z,]+", rest[1]):
            raise DisallowedGhCall("gh pr view accepts only --json <fields>")
        return
    if args[:2] == ["pr", "diff"]:
        if len(args) != 5 or not re.fullmatch(r"[0-9]+", args[2]) or args[3] != "-R" or not REPO_RE.fullmatch(args[4]):
            raise DisallowedGhCall("gh pr diff needs: <N> -R owner/repo")
        return
    raise DisallowedGhCall(f"gh subcommand not allowed: {' '.join(args[:2])}")


def _gh(args):
    """The only place a process is started. Returns stdout text."""
    check_gh_args(args)
    try:
        proc = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=GH_TIMEOUT)
    except FileNotFoundError:
        raise GhFailure("gh is not installed or not on PATH")
    except subprocess.TimeoutExpired:
        raise GhFailure(f"gh timed out after {GH_TIMEOUT}s")
    if proc.returncode != 0:
        stderr = proc.stderr or ""
        if "--slurp" in stderr and re.search(r"unknown flag|flag provided but not defined", stderr, re.I):
            raise GhFailure("upgrade gh (needs --slurp support, gh 2.48.0 or newer)", stderr)
        raise GhFailure(f"gh failed: {stderr.strip()}", stderr)
    return proc.stdout


def gh_json(args):
    return json.loads(_gh(args))


def gh_list(path):
    """Paginated GET; one flat JSON list however many pages."""
    sep = "&" if "?" in path else "?"
    pages = json.loads(_gh(["api", "--method", "GET", "--paginate", "--slurp",
                            f"{path}{sep}per_page=100"]))
    flat = []
    for page in pages:
        if isinstance(page, list):
            flat.extend(page)
        else:
            flat.append(page)
    return flat


def get_repo_file(repo, path, ref):
    """File text at ref, or None when it does not exist there."""
    ep = f"repos/{repo}/contents/{urllib.parse.quote(path, safe='/')}?ref={urllib.parse.quote(ref, safe='')}"
    try:
        return _gh(["api", "--method", "GET", "-H", "Accept: application/vnd.github.raw", ep])
    except GhFailure as e:
        if "HTTP 404" in e.stderr:
            return None
        raise


# ---------------------------------------------------------------- parsing

def parse_pr_ref(ref, repo=None):
    """Return (owner/repo or None, number)."""
    m = URL_RE.match(ref)
    if m:
        url_repo = f"{m.group(1)}/{m.group(2)}"
        if repo and repo.lower() != url_repo.lower():
            raise UsageError(f"--repo {repo} conflicts with the URL's {url_repo}")
        return url_repo, int(m.group(3))
    if re.fullmatch(r"\d+", ref):
        return repo, int(ref)
    raise UsageError(f"not a PR number or github.com PR URL: {ref}")


def _cap(text):
    """(text capped at BODY_CAP bytes, truncated?)"""
    raw = (text or "").encode("utf-8")
    if len(raw) <= BODY_CAP:
        return text or "", False
    return raw[:BODY_CAP].decode("utf-8", "ignore"), True


def _line(s):
    s = s.strip()
    return s if len(s) <= LINE_CAP else s[:LINE_CAP] + "..."


# ---------------------------------------------------------------- Raven

HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.*)$")
MARKER_RE = re.compile(r"Security Audit Results|\bRaven\b", re.I)
FAIL_RE = re.compile(r":x:|❌")
OK_RE = re.compile(r":white_check_mark:|✅")
STRIKE_RE = re.compile(r"~~[^~]*~~")
OK_LEAD_RE = re.compile(r"\s*(?:(?:[-*+]|\d+[.)])\s+)?(?:>\s*)*(?::white_check_mark:|✅)")


def is_resolved(text):
    """A FAIL_RE line is resolved only if its first status marker is a check, or every fail
    marker sits inside a ~~strikethrough~~ span. Anything else is unresolved."""
    ok = OK_LEAD_RE.match(text)  # anchored: a check mark echoed from PR text mid-line cannot resolve a finding
    fails = list(FAIL_RE.finditer(text))
    if ok and (not fails or ok.end() <= fails[0].start()):
        return True
    spans = [m.span() for m in STRIKE_RE.finditer(text)]
    return bool(fails) and all(any(s0 <= f.start() and f.end() <= s1 for s0, s1 in spans) for f in fails)


def scan_body(body, skip_fences=True):
    """Return (heading, items, resolved) for a comment body; heading None = no marker.

    A fence left open at the end of the body means the skipped text is not trustworthy as
    "code", so the body is reparsed without fence skipping (items are never silently dropped)."""
    heading, items, resolved = None, [], []
    fence = None
    level = 0  # heading level of the first Raven marker heading; a later heading at or above it ends the section
    for raw in body.splitlines():
        stripped = raw.strip()
        if skip_fences:
            if fence is not None:
                cm = re.fullmatch(r"(`{3,}|~{3,})\s*", stripped)
                if cm and cm.group(1)[0] == fence[0] and len(cm.group(1)) >= len(fence):
                    fence = None
                continue
            fm = re.match(r"^(`{3,}|~{3,})(.*)$", stripped)
            if fm:
                info = fm.group(2)
                # a backtick fence's info string has no backtick; a ~~~ line with a closing ~~~ is strikethrough
                if not (("`" in info and fm.group(1)[0] == "`") or ("~~~" in info and fm.group(1)[0] == "~")):
                    fence = fm.group(1)
                    continue
            if fence is not None:
                continue
        text = raw
        hm = HEADING_RE.match(raw)
        if hm:
            hlevel = len(raw.strip()) - len(raw.strip().lstrip("#"))
            if heading is None and MARKER_RE.search(hm.group(1)):
                heading, level = _line(raw), hlevel
                if not FAIL_RE.search(hm.group(1)):
                    continue
            elif heading is not None and hlevel <= level and not MARKER_RE.search(hm.group(1)):
                break  # another check's section (Commit Signing, Images, ...): its marks are not Raven items
            text = hm.group(1)
        if heading is None:
            continue
        if FAIL_RE.search(text):
            (resolved if is_resolved(text) else items).append(_line(raw))
        elif OK_LEAD_RE.match(text):  # Raven rewrites a reviewed item as "✅ ... reviewed by", a clean scan as "✅ N checks pass"
            resolved.append(_line(raw))
    if fence is not None:
        return scan_body(body, skip_fences=False)
    return heading, items, resolved


def analyze_raven(comments):
    """comments: dicts with id, kind, author, url, updated_at, body. Returns (raven.json dict, public comments list)."""
    matches, unverified, public = [], [], []
    for c in comments:
        trusted = c["author"] in TRUSTED_RAVEN_AUTHORS
        body, truncated = _cap(c.get("body"))
        public.append({"id": c["id"], "kind": c["kind"], "author": c["author"], "url": c["url"],
                       "updated_at": c["updated_at"], "trusted": trusted})
        heading, items, resolved = scan_body(body)
        if heading is None:
            continue
        if not trusted:
            unverified.append(c["url"])
            continue
        matches.append({"c": c, "heading": heading, "items": items, "resolved": resolved,
                        "truncated": truncated})
    out = {"found": False, "verdict": "N/A", "detail": "no Raven comment found",
           "comment_url": None, "author": None, "heading": None, "items": [], "resolved": [],
           "body_truncated": False, "superseded": [],
           "unverified": unverified, "trusted_authors": list(TRUSTED_RAVEN_AUTHORS)}
    if not matches:
        return out, public
    matches.sort(key=lambda m: (m["c"]["updated_at"] or "", KIND_RANK[m["c"]["kind"]], m["c"]["id"]),
                 reverse=True)
    best = matches[0]
    out.update(found=True, comment_url=best["c"]["url"], author=best["c"]["author"],
               heading=best["heading"], items=best["items"], resolved=best["resolved"],
               body_truncated=best["truncated"],
               superseded=[m["c"]["url"] for m in matches[1:]], detail=None)
    n = len(best["items"])
    worse = [m for m in matches[1:] if len(m["items"]) > n]
    if best["truncated"]:
        out.update(verdict="⚠️ Raven comment truncated, review manually")
    elif worse:
        out.update(verdict="⚠️ conflicting Raven comments, review manually",
                   detail="newest: " + best["c"]["url"] + "; older with more unresolved items: "
                   + ", ".join(m["c"]["url"] for m in worse))
    elif n:
        out.update(verdict=f"⚠️ {n} unresolved")
    elif best["resolved"]:
        out.update(verdict="✅ All addressed")
    else:
        out.update(verdict="⚠️ 0 unresolved", detail="Raven comment not parsed")
    return out, public


# ---------------------------------------------------------------- Aviary

def _safe_yaml(yaml, text):
    """safe_load with a size cap and no anchors or aliases (an alias bomb expands exponentially on load)."""
    if len(text.encode("utf-8")) > YAML_CAP:
        raise ValueError("aviary file too large")
    for ev in yaml.parse(text):
        if isinstance(ev, yaml.AliasEvent) or getattr(ev, "anchor", None):
            raise ValueError("YAML anchors and aliases are not supported")
    return yaml.safe_load(text)


def _exclusions(text, strict=False):
    """List of exclude patterns from aviary.yaml text; raises ValueError with a message.

    strict (used for base and head alike): any top-level key besides version/exclude is not understood, so it
    raises rather than being read as "no exclusions". A version-only file has no exclusions."""
    try:
        import yaml  # noqa: PLC0415 - imported late so a missing PyYAML is a parse_error, not a crash
    except ImportError:
        raise ValueError("pyyaml not installed")
    try:
        data = _safe_yaml(yaml, text)
    except Exception as e:  # yaml.YAMLError and friends
        raise ValueError(f"invalid YAML: {str(e).splitlines()[0] if str(e) else type(e).__name__}")
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError("top level is not a mapping")
    known = {"version", "exclude", "exclude_rules"} | set(MONITORED_KEYS)
    if strict and set(data) - known:
        raise ValueError("unsupported top-level keys: " + ", ".join(sorted(str(k) for k in set(data) - known)))
    ex = data.get("exclude")
    if ex is None:
        return []
    if not isinstance(ex, list) or not all(isinstance(x, str) for x in ex):
        raise ValueError("exclude is not a list of strings")
    return ex


MONITORED_KEYS = ("raven_monitored_files", "raven_monitored_keywords", "raven_monitored_classes",
                  "raven_monitored_functions")  # what Raven watches; removing entries lowers coverage


def _exclude_rules(text, key="exclude_rules"):
    """Entries of a list-like key (exclude_rules, raven_monitored_*) as stable strings.
    Shape-tolerant: a list, a mapping or a scalar all work. Returns [] when text is None or has none."""
    if text is None:
        return []
    import yaml  # noqa: PLC0415 - _exclusions already ran and proved it imports
    data = _safe_yaml(yaml, text)
    val = data.get(key) if isinstance(data, dict) else None
    if val is None:
        return []
    if isinstance(val, dict):
        val = [f"{k}: {v}" for k, v in val.items()]
    elif not isinstance(val, list):
        val = [val]
    return [x if isinstance(x, str) else json.dumps(x, sort_keys=True, default=str) for x in val]


BRACE_RE = re.compile(r"\{(\d*)(,?)(\d*)\}")
UNBOUNDED_MIN = 10  # a brace quantifier with an upper bound at or above this (or none) counts as unbounded


def brace_unbounded(pattern, pos):
    """True when pattern[pos:] starts with {n,m}, {,m}, {n,} or {n} whose upper bound (or exact count) is
    missing or >= 10."""
    m = BRACE_RE.match(pattern, pos)
    if not m:
        return False
    lo, comma, hi = m.groups()
    if not comma:
        return lo != "" and int(lo) >= UNBOUNDED_MIN
    return hi == "" or int(hi) >= UNBOUNDED_MIN


def open_quant_at(pattern, pos):
    return pattern[pos:pos + 1] in ("*", "+") or brace_unbounded(pattern, pos)


# three or more unbounded-quantified atoms with no literal between them (.*.*.*Z): polynomial backtracking
# (* + {n,} {n,m} with m >= 10, or {n} with n >= 10, the same cut-off as brace_unbounded)
ADJACENT_QUANT_RE = re.compile(
    r"(?:(?:\.|\\.|\[(?:\\.|[^\]\\])*\])(?:[*+]|\{\d*,\}|\{\d*,\d{2,}\}|\{\d{2,}\})\??){3,}")


def has_risky_group(pattern):
    """True when an unbounded-quantified group contains an alternation or another unbounded
    quantifier (at any depth): the shapes that backtrack exponentially. Conservative by design."""
    stack = []  # per open group: [has_alternation, has_unbounded_quantifier]
    i, n, in_class = 0, len(pattern), False
    while i < n:
        c = pattern[i]
        if c == "\\":
            i += 2
            continue
        if in_class:
            in_class = c != "]"
        elif c == "[":
            in_class = True
            if pattern[i + 1:i + 2] == "^":
                i += 1
            if pattern[i + 1:i + 2] == "]":
                i += 1
        elif c == "(":
            stack.append([False, False])
        elif c == "|" and stack:
            stack[-1][0] = True
        elif c in "*+" and stack and pattern[i - 1:i] != "(":
            stack[-1][1] = True
        elif c == "{" and stack and brace_unbounded(pattern, i):
            stack[-1][1] = True
        elif c == ")" and stack:
            alt, quant = stack.pop()
            if (alt or quant) and open_quant_at(pattern, i + 1):
                return True
            if stack:
                stack[-1][0] |= alt
                stack[-1][1] |= quant
        i += 1
    return False


def js_incompatible(pattern):
    """Reason string when pattern uses Python-only regex syntax. The scanner runs RegExp.test (JavaScript),
    so these either throw there or silently mean something else."""
    i, n, in_class = 0, len(pattern), False
    while i < n:
        c = pattern[i]
        if c == "\\":
            if pattern[i + 1:i + 2] in ("A", "Z"):
                return f"\\{pattern[i + 1]} is not JavaScript"
            i += 2
            continue
        if in_class:
            in_class = c != "]"
        elif c == "[":
            in_class = True
            i += 1 if pattern[i + 1:i + 2] == "^" else 0
            i += 1 if pattern[i + 1:i + 2] == "]" else 0
        elif c == "(" and pattern[i + 1:i + 2] == "?" and pattern[i + 2:i + 3] not in (":", "=", "!", "<"):
            return "inline flags or Python group syntax (?...) is not JavaScript"
        elif c == "+" and pattern[i - 1:i] in ("*", "+", "?", "}") and pattern[i - 2:i - 1] != "\\":
            return "possessive quantifier is not JavaScript"
        i += 1
    return None


def compile_pattern(pattern):
    """Compile an exclusion regex or raise ValueError (too long, nested quantifiers, bad syntax)."""
    if len(pattern) > PATTERN_CAP:
        raise ValueError("pattern too long")
    if ADJACENT_QUANT_RE.search(pattern):
        raise ValueError("adjacent unbounded quantifiers")
    if has_risky_group(pattern):
        raise ValueError("nested quantifiers or quantified alternation")
    reason = js_incompatible(pattern)
    if reason:
        raise ValueError(f"not valid JavaScript RegExp: {reason}")
    try:
        return re.compile(pattern)
    except (re.error, RecursionError, OverflowError) as e:
        raise ValueError(f"bad regex: {e}")


MATCH_TIMEOUT = 2  # seconds for one pattern against all sample paths


class _MatchTimeout(Exception):
    pass


def matches_sample_paths(pattern, rx):
    """Whether compiled rx matches any sample production path, under a hard SIGALRM time bound so a
    catastrophic-backtracking regex (which no denylist fully covers) cannot hang the audit. Raises ValueError
    on timeout. Without SIGALRM (Windows, or not the main thread) there is no bound and the denylist is the guard."""
    import signal  # noqa: PLC0415
    import threading  # noqa: PLC0415
    if not hasattr(signal, "setitimer") or threading.current_thread() is not threading.main_thread():
        return any(rx.search(p) for p in SAMPLE_PROD_PATHS)

    def _fire(signum, frame):
        raise _MatchTimeout()

    old = signal.signal(signal.SIGALRM, _fire)
    signal.setitimer(signal.ITIMER_REAL, MATCH_TIMEOUT)
    try:
        return any(rx.search(p) for p in SAMPLE_PROD_PATHS)
    except _MatchTimeout:
        raise ValueError("pattern timed out (catastrophic backtracking)")
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def is_broad(pattern):
    """(broad, invalid) for one exclusion pattern. Judged by what it matches: broad when it matches
    any representative production path (or is a match-everything pattern), whatever its text says."""
    try:
        rx = compile_pattern(pattern)
    except ValueError:
        return True, True
    bare = pattern
    if bare.startswith("^"):
        bare = bare[1:]
    if bare.endswith("$"):
        bare = bare[:-1]
    if bare in (".*", ".+", ".", ""):
        return True, False
    try:
        return matches_sample_paths(pattern, rx), False
    except ValueError:
        return True, True


def aviary_check_needed(files, changed_files):
    """(needed, truncated): aviary.yaml touched, or the file list is truncated so it cannot be ruled out."""
    names = {f.get("filename") for f in files} | {f.get("previous_filename") for f in files}
    truncated = len(files) >= 3000 or len(files) != changed_files
    return any(a in names for a in AVIARY_NAMES) or truncated, truncated


def aviary_names_touched(files):
    """Which of aviary.yaml / aviary.yml the PR touches, in AVIARY_NAMES order."""
    names = {f.get("filename") for f in files} | {f.get("previous_filename") for f in files}
    return [a for a in AVIARY_NAMES if a in names]


def analyze_aviary(files, changed_files, base_text, head_text, fetch_failed=None, name="aviary.yaml"):
    needed, truncated = aviary_check_needed(files, changed_files)
    out = {"checked": False, "verdict": "N/A", "detail": None, "changed": False, "added": [],
           "removed": [], "file_removed": False, "overly_broad": [], "invalid": [],
           "parse_error": None, "files_truncated": truncated, "file": name,
           "exclude_rules_added": [], "exclude_rules_removed": [],
           "raven_monitored_added": [], "raven_monitored_removed": []}
    if not needed:
        out["detail"] = f"{name} not modified"
        return out
    out["checked"] = True
    if fetch_failed:  # a failed fetch leaves (None, None), which must never read as "unchanged"
        refs = ", ".join(fetch_failed)
        out["parse_error"] = f"{name} not retrievable ({refs})"
        out["verdict"] = "⚠️ Overly broad"
        out["detail"] = f"not evaluated: {name} not retrievable ({refs}); review manually"
        return out
    if base_text is None and head_text is None and any(
            name in (f.get("filename"), f.get("previous_filename")) for f in files):
        # both fetches 404ed although the PR touches the file (changed, removed or renamed away): not "unchanged", just unreadable
        out["parse_error"] = f"{name} not retrievable (changed in PR, absent at both refs)"
        out["verdict"] = "⚠️ Overly broad"
        out["detail"] = f"not evaluated: {name} not retrievable; review manually"
        return out
    note = f"file list truncated; {name} compared by content" if truncated else None
    out["changed"] = base_text != head_text
    if base_text is not None and head_text is None:
        removed = any((f.get("filename") == name and f.get("status") == "removed")
                      or f.get("previous_filename") == name for f in files)
        if removed:
            out.update(file_removed=True, verdict=f"⚠️ {name} removed — review manually")
            out["detail"] = note
        else:  # a failed or unresolvable head fetch is not proof of removal
            out["parse_error"] = f"head {name} not retrievable"
            out["verdict"] = "⚠️ Overly broad"
            out["detail"] = f"not evaluated: head {name} not retrievable; review manually"
        return out
    if not out["changed"]:
        out["detail"] = "; ".join(x for x in (f"{name} unchanged", note) if x)
        return out
    try:
        base = _exclusions(base_text, strict=True) if base_text is not None else []
        head = _exclusions(head_text, strict=True) if head_text is not None else []
    except ValueError as e:
        out["parse_error"] = str(e)
        out["verdict"] = "⚠️ Overly broad"
        out["detail"] = f"not evaluated: {e}; review manually"
        return out
    out["added"] = list(dict.fromkeys(p for p in head if p not in base))
    out["removed"] = list(dict.fromkeys(p for p in base if p not in head))
    for p in out["added"]:
        broad, invalid = is_broad(p)
        if invalid:
            out["invalid"].append(p)
        elif broad:
            out["overly_broad"].append(p)
    bad = out["overly_broad"] or out["invalid"]
    out["verdict"] = "⚠️ Overly broad" if bad else "✅ Appropriately scoped"
    out["detail"] = note
    rules_base, rules_head = _exclude_rules(base_text), _exclude_rules(head_text)
    out["exclude_rules_added"] = [r for r in dict.fromkeys(rules_head) if r not in rules_base]
    out["exclude_rules_removed"] = [r for r in dict.fromkeys(rules_base) if r not in rules_head]
    for key in MONITORED_KEYS:
        mb, mh = _exclude_rules(base_text, key), _exclude_rules(head_text, key)
        out["raven_monitored_added"] += [f"{key}: {x}" for x in dict.fromkeys(mh) if x not in mb]
        out["raven_monitored_removed"] += [f"{key}: {x}" for x in dict.fromkeys(mb) if x not in mh]
    if out["raven_monitored_removed"]:  # fewer files/keywords watched means less Raven coverage
        out["verdict"] = "⚠️ raven_monitored coverage reduced — InfoSec approval required"
    if out["exclude_rules_added"]:  # suppresses scanner rules: InfoSec approves these, whatever the paths say
        out["verdict"] = "⚠️ exclude_rules changed — InfoSec approval required"
    return out


# ---------------------------------------------------------------- fetch

def _write_json(dirpath, name, data):
    with open(os.path.join(dirpath, name), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def _write_text(dirpath, name, text):
    with open(os.path.join(dirpath, name), "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _fallback_diff(files):
    parts, unreviewed = [], []
    for f in files:
        name = f["filename"]
        old = f.get("previous_filename") or name
        patch = f.get("patch")
        if patch is None or CTRL_RE.search(name) or CTRL_RE.search(old):
            unreviewed.append(name)
            continue
        parts.append(f"diff --git a/{old} b/{name}\n--- a/{old}\n+++ b/{name}\n{patch}\n")
    return "".join(parts), unreviewed


def wrap_long_lines(diff, width=WRAP_AT):
    """Hard-wrap lines longer than width; each continuation chunk is prefixed with WRAP_MARK.
    Returns (text, number of source lines wrapped)."""
    out, wrapped = [], 0
    for line in diff.split("\n"):
        if len(line) <= width:
            out.append(line)
            continue
        wrapped += 1
        out.append(line[:width])
        out.extend(WRAP_MARK + line[i:i + width] for i in range(width, len(line), width))
    return "\n".join(out), wrapped


def binary_diff_files(diff):
    """b-side names of files whose diff section carries no readable content (binary patches)."""
    names = []
    sections = re.split(r"^(?=diff --git )", diff, flags=re.M)
    for sec in sections:
        m = re.match(r"diff --git a/(.+) b/(.+)\n", sec)
        if m and re.search(r"^(Binary files .* differ|GIT binary patch)$", sec, re.M):
            names.append(m.group(2))
    return names


def diff_file_names(diff):
    """b-side names of complete (newline-terminated), line-anchored `diff --git a/X b/Y` headers."""
    names = set()
    for m in re.finditer(r"^diff --git a/(.+) b/(.+)\n", diff, re.M):
        a, b = m.group(1), m.group(2)
        # for a no-rename header a == b; with spaces the split is ambiguous, so accept any split
        names.add(b)
        if a == b:
            names.add(a)
    return names


SINK_CAP = 200  # candidates kept in sinks.json
# Split so this file's own scan patterns are not mistaken for calls.
_EV, _EX, _SH = "ev" + "al", "ex" + "ec", "shell" + r"\s*=\s*True"
SINK_PATTERNS = (
    ("log_output", re.compile(
        r"sys\.std(?:err|out)\.write|\bprint\(f|\becho\b(?![^|]*\|)|::(?:error|warning|notice|debug|set-output|add-mask"
        r"|stop-commands|group|save-state)|GITHUB_(?:STEP_SUMMARY|OUTPUT|ENV|PATH)\b"
        r"|\b(?:logger|logging|log)\.(?:debug|info|warning|error|exception|critical)\(f|\bconsole\.(?:log|error|warn)\(")),
    ("shell_exec", re.compile(rf"{_SH}|\bos\.(?:system|popen)\(|\b{_EV}\(|\b{_EX}\(|\b(?:ba|z)?sh\s+-c\b")),
    ("dynamic_subprocess", re.compile(r"subprocess\.\w+\(.*(?:\bf[\"']|\+\s*\w|%\s*\()")),
    ("workflow_expression", re.compile(
        r"\$\{\{\s*(?:github\.event\.(?:issue|pull_request|comment|review|head_commit|pages|workflow_run|discussion"
        r"|release|client_payload|commits|inputs)|github\.head_ref\b|inputs\.)")),
)
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def scan_sinks(diff):
    """Added lines that write, run or log something: candidates for the log/command-injection check.

    Returns {"count", "truncated", "candidates": [{file, line, kind, text}]}; line is the new-file line.
    A hit is only a candidate: the audit decides whether PR- or model-controlled data reaches it."""
    found, name, new_ln, in_hunk = [], None, 0, False
    for raw in diff.split("\n"):
        if raw.startswith("diff --git "):
            in_hunk, name = False, None
            continue
        if not in_hunk:
            if raw.startswith("+++ "):
                name = None if raw[4:] == "/dev/null" else raw[4:].removeprefix("b/")
            m = HUNK_RE.match(raw)
            if m:
                in_hunk, new_ln = True, int(m.group(1))
            continue
        m = HUNK_RE.match(raw)
        if m:
            new_ln = int(m.group(1))
            continue
        if raw.startswith("+"):
            if name is not None:
                text = raw[1:]
                for kind, rx in SINK_PATTERNS:
                    if rx.search(text):
                        found.append({"file": name, "line": new_ln, "kind": kind,
                                      "text": CTRL_RE.sub(" ", text.strip())[:LINE_CAP]})
            new_ln += 1
        elif raw.startswith(" "):
            new_ln += 1
    return {"count": len(found), "truncated": len(found) > SINK_CAP, "candidates": found[:SINK_CAP]}


def _private(path):
    """Bundles hold full private diffs: owner-only, whatever the umask."""
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def prepare_out_dir(out_dir):
    """Return (dir, created): created is True only for a directory this call made."""
    if out_dir is None:
        return tempfile.mkdtemp(prefix="security-audit-"), True
    if os.path.exists(out_dir):
        if not os.path.isdir(out_dir) or os.listdir(out_dir):
            raise UsageError(f"--out-dir must be empty or absent: {out_dir}")
        _private(out_dir)
        return out_dir, False
    os.makedirs(out_dir, mode=0o700)
    _private(out_dir)
    return out_dir, True


BUNDLE_FILES = ("meta.json", "diff.patch", "files.json", "comments.json", "raven.json", "sinks.json", "aviary.json",
                "aviary-base.yaml", "aviary-head.yaml")


def merge_base_sha(repo, base_sha, head_oid):
    """The PR's real merge base (base.sha can be the base-branch tip); base_sha if compare gives none."""
    try:
        data = gh_json(["api", "--method", "GET", f"repos/{repo}/compare/{base_sha}...{head_oid}?per_page=1"])
        sha = ((data.get("merge_base_commit") or {}).get("sha") or "") if isinstance(data, dict) else ""
    except (GhFailure, ValueError):
        return base_sha
    return sha if SHA_RE.match(sha) else base_sha


def fetch(ref, repo=None, out_dir=None):
    if repo is not None and not REPO_RE.fullmatch(repo):
        raise UsageError(f"bad --repo: {repo}")
    repo, number = parse_pr_ref(ref, repo)
    out_dir, created = prepare_out_dir(out_dir)
    try:
        return _fetch_into(out_dir, repo, number)
    except BaseException:
        if created:  # never leave a half-made bundle behind; only remove a dir we made
            shutil.rmtree(out_dir, ignore_errors=True)
        else:  # a caller-supplied empty dir stays, but not the bundle files we wrote into it
            for name in BUNDLE_FILES:
                try:
                    os.remove(os.path.join(out_dir, name))
                except OSError:
                    pass
        raise


RAVEN_CHECK_NAME = "gha-security"


def raven_check_run(repo, head_oid):
    """(check_run, error): the Raven check's conclusion at the head commit; metadata only, no output text."""
    try:
        data = gh_json(["api", "--method", "GET", f"repos/{repo}/commits/{head_oid}/check-runs?check_name={RAVEN_CHECK_NAME}&per_page=100"])
    except GhFailure as e:
        return None, str(e)[:LINE_CAP]
    runs = [r for r in (data.get("check_runs") or []) if r.get("name") == RAVEN_CHECK_NAME]
    if not runs:
        return None, None
    r = max(runs, key=lambda r: r.get("started_at") or "")
    return {"name": r["name"], "status": r.get("status"), "conclusion": r.get("conclusion"),
            "url": r.get("html_url") or ""}, None


def _fetch_into(out_dir, repo, number):
    if repo is None:
        url = gh_json(["pr", "view", str(number), "--json", "url"]).get("url", "")
        m = URL_RE.match(url)
        if not m:
            raise GhFailure(f"could not determine repo from {url!r}")
        repo = f"{m.group(1)}/{m.group(2)}"
    n = str(number)
    meta = gh_json(["pr", "view", n, "-R", repo, "--json", META_FIELDS])
    head_oid, base_ref = meta["headRefOid"], meta["baseRefName"]

    files_raw = gh_list(f"repos/{repo}/pulls/{n}/files")
    files = [{"filename": f["filename"], "status": f.get("status"), "additions": f.get("additions", 0),
              "deletions": f.get("deletions", 0), "patch": f.get("patch"),
              **({"previous_filename": f["previous_filename"]} if f.get("previous_filename") else {})}
             for f in files_raw]

    unreviewed = []
    diff_fallback_reason = None
    try:
        diff = _gh(["pr", "diff", n, "-R", repo])
        diff_source = "pr_diff"
    except GhFailure as e:
        detail = f"{e} {e.stderr}"
        if not (re.search(r"\bHTTP 406\b|diff exceeded|too large", detail, re.I)
                and not re.search(r"rate limit", detail, re.I)):
            raise  # auth, rate limit, network, 5xx: do not silently degrade to the files API
        diff, unreviewed = _fallback_diff(files)
        diff_source = "files_api"
        diff_fallback_reason = (e.stderr or str(e)).strip()[:LINE_CAP]
    unreviewed = sorted(set(unreviewed) | set(binary_diff_files(diff)))
    sink_diff = diff
    diff, wrapped_lines = wrap_long_lines(diff)  # before the cap so the cap bounds the final size
    diff_truncated = False
    raw = diff.encode("utf-8")
    if len(raw) > DIFF_CAP:
        diff = raw[:DIFF_CAP].decode("utf-8", "ignore")
        diff_truncated = True
        present = diff_file_names(diff)
        last = list(re.finditer(r"^diff --git a/(.+) b/(.+)\n", diff, re.M))
        if last:  # the cut can fall inside the last file's hunks, so its header alone proves nothing
            present -= {last[-1].group(1), last[-1].group(2)}
        unreviewed = sorted(set(unreviewed) | {f["filename"] for f in files if f["filename"] not in present})

    diff_bytes = len(diff.encode("utf-8"))
    diff_lines = diff.count("\n") + (1 if diff and not diff.endswith("\n") else 0)
    files_missing = max(meta["changedFiles"] - len(files), 0)

    comments, approvals = [], []
    for kind, path, ts in (("issue", f"repos/{repo}/issues/{n}/comments", "updated_at"),
                           ("review_comment", f"repos/{repo}/pulls/{n}/comments", "updated_at"),
                           ("review", f"repos/{repo}/pulls/{n}/reviews", "submitted_at")):
        for c in gh_list(path):
            comments.append({"id": c.get("id"), "kind": kind,
                             "author": (c.get("user") or {}).get("login") or "",
                             "url": c.get("html_url") or "", "updated_at": c.get(ts) or "",
                             "body": c.get("body") or ""})
            if kind == "review" and c.get("state") == "APPROVED":
                approvals.append({"login": (c.get("user") or {}).get("login") or "",
                                  "commit_id": c.get("commit_id") or "", "url": c.get("html_url") or ""})
    raven, public_comments = analyze_raven(comments)
    raven["approvals"] = [{"login": a["login"], "commit_id": a["commit_id"], "current": a["commit_id"] == head_oid,
                           "url": a["url"]} for a in approvals]
    raven["check_run"], raven["check_run_error"] = raven_check_run(repo, head_oid)

    base_text = head_text = base_sha = None
    aviary_name = AVIARY_NAMES[0]
    missing = []
    if aviary_check_needed(files, meta["changedFiles"])[0]:
        base_sha = (gh_json(["api", "--method", "GET", f"repos/{repo}/pulls/{n}"]).get("base") or {}).get("sha", "")
        if not SHA_RE.match(base_sha or ""):
            raise GhFailure(f"could not determine base sha for PR {n}")
        base_sha = merge_base_sha(repo, base_sha, head_oid)
        touched = aviary_names_touched(files)
        for aviary_name in (touched or list(AVIARY_NAMES)):  # file list truncated: try both spellings
            texts, failed = [], []
            for ref in (base_sha, head_oid):
                try:
                    texts.append(get_repo_file(repo, aviary_name, ref))  # None: absent at ref, which is normal
                except GhFailure:  # a real failure (not a 404): say so rather than abort the whole bundle
                    texts.append(None)
                    failed.append(f"{aviary_name}@{ref}")
            base_text, head_text, missing = texts[0], texts[1], failed
            if touched or base_text is not None or head_text is not None or failed:
                break
        else:  # neither spelling found anywhere: report on the canonical name
            aviary_name = AVIARY_NAMES[0]
    aviary = analyze_aviary(files, meta["changedFiles"], base_text, head_text, fetch_failed=missing, name=aviary_name)

    head_now = gh_json(["pr", "view", n, "-R", repo, "--json", "headRefOid"]).get("headRefOid")
    body, body_truncated = _cap(meta.get("body"))
    meta_out = {"repo": repo, "title": meta.get("title"), "body": body, "body_truncated": body_truncated,
                "url": meta.get("url"), "number": meta.get("number"), "baseRefName": base_ref,
                "headRefOid": head_oid, "baseSha": base_sha, "changedFiles": meta["changedFiles"],
                "isCrossRepository": meta.get("isCrossRepository"), "missing": missing,
                "diff_source": diff_source, "diff_fallback_reason": diff_fallback_reason,
                "diff_truncated": diff_truncated,
                "diff_lines": diff_lines, "diff_bytes": diff_bytes, "wrapped_lines": wrapped_lines, "files_missing": files_missing,
                "unreviewed": unreviewed, "head_moved": head_now != head_oid}
    _write_json(out_dir, "meta.json", meta_out)
    _write_text(out_dir, "diff.patch", diff)
    _write_json(out_dir, "files.json", files)
    _write_json(out_dir, "comments.json", public_comments)
    _write_json(out_dir, "raven.json", raven)
    _write_json(out_dir, "sinks.json", scan_sinks(sink_diff))
    _write_json(out_dir, "aviary.json", aviary)
    if base_text is not None:
        _write_text(out_dir, "aviary-base.yaml", base_text)
    if head_text is not None:
        _write_text(out_dir, "aviary-head.yaml", head_text)
    return out_dir


# ---------------------------------------------------------------- save-report

DOMAIN_LABELS = ("Raven Findings", "Cryptographic Hashing", "Secrets & Credentials", "Auth & Access Control",
                 "HTTP Security Headers", "Aviary Exclusions", "Infrastructure/IAM", "Supply Chain",
                 "CI Scripts & Workflows")


def lint_report(text):
    """Raise UsageError unless every domain has one verdict line (no parentheticals) and Detailed findings exists."""
    lines = text.splitlines()
    # verdict lines are the summary above "Detailed findings:"; detail lines below may repeat a domain name
    cut = next((i for i, ln in enumerate(lines) if ln.strip() == "Detailed findings:"), len(lines))
    for label in DOMAIN_LABELS:
        hits = [ln for ln in lines[:cut] if re.match(rf"^\S+\s+{re.escape(label)}:\s", ln)]
        if len(hits) != 1:
            raise UsageError(f"report needs exactly one '{label}:' verdict line, found {len(hits)}")
        verdict = hits[0].split(":", 1)[1].strip()
        if not re.match(r"(✅|⚠️|N/A)", verdict):
            raise UsageError(f"'{label}' verdict must start with ✅, ⚠️ or N/A: {verdict[:60]!r}")
        if "(" in verdict or ")" in verdict:
            raise UsageError(f"'{label}' verdict line may not have a parenthetical; put detail under Detailed findings")
    if not any(ln.strip() == "Detailed findings:" for ln in lines):
        raise UsageError("report needs a 'Detailed findings:' line")


def save_report(out, text, force=False):
    """Write the report to out. Raises UsageError (exit 2) when refused."""
    if not text.lstrip().startswith(REPORT_PREFIX):
        raise UsageError(f"report must start with {REPORT_PREFIX!r}")
    lint_report(text)
    path = os.path.abspath(out)
    base = os.path.basename(path)
    if os.path.splitext(base)[1].lower() not in (".md", ".txt"):
        raise UsageError(f"--out must be a .md or .txt file: {out}")
    if base.lower().startswith(DENIED_REPORT_PREFIXES):
        raise UsageError(f"--out may not overwrite {base}")
    if os.path.islink(path):
        raise UsageError(f"--out is a symlink: {out}")
    real = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
    cwd = os.path.realpath(os.getcwd())
    if os.path.commonpath([cwd, real]) != cwd or real == cwd:
        raise UsageError(f"--out must be inside the current directory: {out}")
    if any(p.startswith(".") for p in os.path.relpath(real, cwd).split(os.sep)):
        raise UsageError(f"--out may not have a path component starting with '.': {out}")
    if os.path.exists(real):
        if not force:
            raise UsageError(f"--out exists (use --force to overwrite): {out}")
        try:
            fd = os.open(real, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(fd, encoding="utf-8") as f:
                head = f.read(256)
        except (OSError, UnicodeDecodeError):
            head = ""
        if not head.lstrip().startswith(REPORT_PREFIX):
            raise UsageError(f"--force only overwrites an earlier report (a file starting with the report title): {out}")
    os.makedirs(os.path.dirname(real), exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    if not force:
        flags |= os.O_EXCL
    fd = os.open(real, flags, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text if text.endswith("\n") else text + "\n")
    return real


# ---------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    fp = sub.add_parser("fetch")
    fp.add_argument("pr")
    fp.add_argument("--repo")
    fp.add_argument("--out-dir")
    sp = sub.add_parser("save-report")
    sp.add_argument("--out", required=True)
    sp.add_argument("--force", action="store_true")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        if args.cmd == "fetch":
            print(fetch(args.pr, args.repo, args.out_dir))
        else:
            try:
                text = sys.stdin.buffer.read().decode("utf-8")
            except UnicodeDecodeError as e:
                raise UsageError(f"report on stdin is not valid UTF-8: {e}")
            print(save_report(args.out, text, args.force))
        return 0
    except (UsageError, DisallowedGhCall) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except GhFailure as e:
        print(f"error: {e}", file=sys.stderr)
        return 3
    except (json.JSONDecodeError, KeyError, AttributeError, TypeError) as e:
        print(f"error: unexpected gh output: {e!r}", file=sys.stderr)
        return 3
    except OSError as e:
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

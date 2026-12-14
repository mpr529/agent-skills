#!/usr/bin/env python3
"""review-combined: deterministic plumbing for a multi-reviewer, verified PR review.

The orchestrating agent spawns the reviewer and verifier subagents. This script does everything
that must not depend on a model: pin a PR head, pre-fetch the diff and changed files, validate
and merge reviewer candidates, and assemble an agent-review-ready findings file.

Subcommands (every file lives in the run dir R):
  pin        --repo o/r --pr N [--head-sha SHA] [--out-dir D] [--force-clean]   exits 0, 1, 2, 5
  fetch      --run-dir R                                                        exits 0, 1, 2
  candidates --run-dir R [--max N]                                              exits 0, 1, 3
  assemble   --run-dir R [--out PATH]                                           exits 0, 1, 4
  resolve    [--reviewers a,b@m] [--reviewer-model M] [--verifier-model M] [--config P]   exits 0, 1

Exit codes: 0 ok, 1 usage/preflight/size/config, 2 gh, 3 all reviewers failed, 4 verifier, 5 closed.

Read-only by construction: every GitHub call goes through gh_get, which runs `gh api` with no
method or field flags (a GET). Nothing here writes to GitHub or runs PR code.
"""
import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
from urllib.parse import quote

SEVERITIES = ["CRITICAL", "MAJOR", "MINOR", "NIT"]
RANK = {s: i for i, s in enumerate(SEVERITIES)}
VERDICTS = ("CONFIRMED", "PLAUSIBLE", "REJECTED")
CAND_KEYS = ("severity", "path", "line", "side", "title", "failure_path")
STAMP_KEYS = ("reviewer",)
MAX_CANDIDATES = 30
MAX_FILES = 300
MAX_FILE_BYTES = 1_000_000
TEXT_CAP = 4000
BODY_CAP = 60000
DEFAULT_REVIEWERS = ["code-review", "skeptic-review"]
DEFAULT_REVIEWER_MODEL = "sonnet"
DEFAULT_VERIFIER_MODEL = "opus"
DEFAULT_OUT_DIR = "~/.cache/review-combined"
# assemble runs the cross-check inline; keep it under a 10 minute (600000 ms) tool timeout.
ASSEMBLE_CROSS_CHECK_TIMEOUT = 480
CROSS_CHECK_TOOLS = ("cursor",)
DEFAULT_CROSS_CHECK_MODEL = "auto"
SECURITY_WORDS = ("auth", "authn", "authz", "injection", "xss", "csrf", "sanitize")
SECURITY_STEMS = ("authoriz", "authentic", "credential", "password", "token", "secret", "permission")

PART_RE = re.compile(r"^[A-Za-z0-9._-]+$")
SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
SPEC_NAME_RE = re.compile(r"^[a-z0-9-]+(:[a-z0-9-]+)?$")
MODEL_RE = re.compile(r"^[A-Za-z0-9._\[\]-]+$")


class Exit(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class GhError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- gh (GET only)

def gh_get(path, accept=None):
    """The only place this script talks to GitHub. `gh api` with no method or field flags is a GET."""
    cmd = ["gh", "api"]
    if accept:
        cmd += ["-H", "Accept: " + accept]
    cmd.append(path)
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GhError(None, "gh could not run: %s" % exc)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip()
        found = re.search(r"HTTP (\d{3})", err)
        raise GhError(int(found.group(1)) if found else None, err[:300])
    return proc.stdout.decode("utf-8", "replace")


def gh_json(path):
    try:
        return json.loads(gh_get(path))
    except ValueError as exc:
        raise GhError(None, "gh returned invalid JSON for %s: %s" % (path, exc))


# ---------------------------------------------------------------- scrub and small helpers

_SCRUBS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    re.compile(r"github_pat_[A-Za-z0-9_]+"),
    re.compile(r"gh[pousr]_[A-Za-z0-9_]+"),
    re.compile(r"AKIA[0-9A-Z]{4,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]+"),
    re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]+"),
]


ZWSP = "\u200b"
# Words and emoji that a downstream bot or reviewer could read as an approval or a merge request.
_APPROVALS = re.compile(
    r"\b(sign[\s-]*off|looks\s+good|lgtm|approved?|ship\s+it|automerge|auto-merge)\b", re.I)
_EMOJI = re.compile("[\U0001F44D\u2705\u2714\U0001F680\U0001F389]\ufe0f?|:(?:\\+1|thumbsup|white_check_mark|heavy_check_mark|shipit|rocket|tada):")
_MENTION = re.compile(r"(?<![A-Za-z0-9_.+-])@(?=[A-Za-z0-9_])")
_CODE_SPAN = re.compile(r"(`+)(?:(?!\1).)*?\1", re.S)


def neutralize(text):
    """Break @-mentions and approval phrases quoted from PR content so a posted finding cannot act as one."""
    out, pos = [], 0
    for m in _CODE_SPAN.finditer(text):
        out.append(_MENTION.sub("@" + ZWSP, text[pos:m.start()]))
        out.append(m.group(0))
        pos = m.end()
    out.append(_MENTION.sub("@" + ZWSP, text[pos:]))
    text = _EMOJI.sub("", "".join(out))
    return _APPROVALS.sub(lambda m: m.group(0)[:1] + ZWSP + m.group(0)[1:], text)


def scrub(text):
    for pattern in _SCRUBS:
        text = pattern.sub("[redacted]", text)
    return neutralize(text)


def cap(text, limit, what):
    if len(text) <= limit:
        return text
    return text[:limit] + "\n[%s truncated at %d characters]" % (what, limit)


def die(code, message):
    raise Exit(code, message)


def check_part(value, what):
    if not isinstance(value, str) or not PART_RE.match(value) or set(value) <= {"."}:
        die(1, "%s %r is not a valid name (allowed: letters, digits, '.', '_', '-')" % (what, value))
    return value


def split_repo(repo):
    parts = (repo or "").split("/")
    if len(parts) != 2:
        die(1, "--repo must be owner/repo, got %r" % repo)
    return check_part(parts[0], "owner"), check_part(parts[1], "repo")


def norm_title(title):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", title.lower()).split())


SECURITY_RE = re.compile(r"(?<![A-Za-z0-9])(?:(?:%s)(?![A-Za-z0-9])|(?:%s))" % (
    "|".join(SECURITY_WORDS), "|".join(SECURITY_STEMS)), re.I)


def security_match(*texts):
    """True when a SECURITY_WORDS word or a SECURITY_STEMS prefix appears (case-insensitive); `author` never matches."""
    blob = " ".join(t for t in texts if t)
    return SECURITY_RE.search(blob) is not None


def stem(name):
    return name.replace(":", "__")


def read_text(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def read_json_file(path, what):
    try:
        return json.loads(read_text(path))
    except (OSError, ValueError) as exc:
        die(1, "%s unreadable (%s): %s" % (what, path, exc))


def write_text(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def read_jsonl(path):
    rows = []
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for no, line in enumerate(fh, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except ValueError as exc:
                    raise ValueError("line %d: %s" % (no, exc))
    return rows


# ---------------------------------------------------------------- unified diff parser
# Vendored from guided-review scripts/review_payload.py (the skills install separately, so they
# cannot import each other). tests/review-combined checks parity against the original.

HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def normalize_text(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _strip_diff_path(raw):
    raw = raw.split("\t", 1)[0].strip()
    if raw == "/dev/null":
        return None
    if raw.startswith('"') and raw.endswith('"') and len(raw) >= 2:
        try:
            raw = raw[1:-1].encode("latin-1", "backslashreplace").decode(
                "unicode_escape",
            ).encode("latin-1").decode("utf-8", "replace")
        except (UnicodeDecodeError, UnicodeEncodeError):
            raw = raw[1:-1]
    if raw.startswith("a/") or raw.startswith("b/"):
        return raw[2:]
    return raw


def parse_unified_diff(diff_text):
    """Map every commentable line in a unified diff: {(path, side): {line_number: content}}."""
    lines = normalize_text(diff_text).split("\n")
    result = {}
    old_path = new_path = None
    old_ln = new_ln = 0
    old_left = new_left = 0
    in_hunk = False

    def record(side, path, number, content):
        if path is None:
            return
        result.setdefault((path, side), {})[number] = content

    for line in lines:
        if in_hunk and (old_left > 0 or new_left > 0):
            consumed = True
            if line.startswith("\\"):
                pass
            elif line.startswith("+"):
                record("RIGHT", new_path, new_ln, line[1:])
                new_ln += 1
                new_left -= 1
            elif line.startswith("-"):
                record("LEFT", old_path, old_ln, line[1:])
                old_ln += 1
                old_left -= 1
            elif line.startswith(" ") or line == "":
                content = line[1:] if line else ""
                record("RIGHT", new_path, new_ln, content)
                record("LEFT", old_path, old_ln, content)
                old_ln += 1
                new_ln += 1
                old_left -= 1
                new_left -= 1
            else:
                consumed = False
            if consumed:
                continue
        in_hunk = False
        if line.startswith("diff --git "):
            old_path = new_path = None
            continue
        if line.startswith("--- "):
            old_path = _strip_diff_path(line[4:])
            continue
        if line.startswith("+++ "):
            new_path = _strip_diff_path(line[4:])
            continue
        hunk = HUNK_HEADER_RE.match(line)
        if hunk:
            old_ln = int(hunk.group(1))
            old_left = int(hunk.group(2) or "1")
            new_ln = int(hunk.group(3))
            new_left = int(hunk.group(4) or "1")
            in_hunk = True
    return result


def changed_files(diff_text):
    """[{path, old_path, status}] per `diff --git` block; status is modified, deleted, binary or renamed."""
    files, cur, in_hunk = [], None, False
    for line in normalize_text(diff_text).split("\n"):
        m = re.match(r"^diff --git a/(.+) b/(.+)$", line)
        q = re.match(r'^diff --git ("a/(?:[^"\\]|\\.)*") ("b/(?:[^"\\]|\\.)*")$', line)
        if q or m:
            in_hunk = False
        if q:
            cur = {"path": _strip_diff_path(q.group(2)), "old_path": _strip_diff_path(q.group(1)), "status": "modified"}
            files.append(cur)
        elif m:
            cur = {"path": m.group(2), "old_path": m.group(1), "status": "modified"}
            files.append(cur)
        elif cur is not None and (in_hunk or line.startswith("@@")):
            # Past the first hunk header every line is content; an added "++ b/x" must not rewrite the path.
            in_hunk = True
        elif cur is not None:
            if line.startswith("+++ b/") and cur["status"] != "deleted":
                cur["path"] = _strip_diff_path(line[4:])
            elif line.startswith("--- a/"):
                cur["old_path"] = _strip_diff_path(line[4:])
            elif line.startswith("deleted file mode"):
                cur["status"] = "deleted"
            elif line.startswith("rename to "):
                cur["path"] = line[len("rename to "):]
                if cur["status"] == "modified":
                    cur["status"] = "renamed"
            elif line.startswith("Binary files") or line.startswith("GIT binary patch"):
                if cur["status"] != "deleted":
                    cur["status"] = "binary"
    return files


# ---------------------------------------------------------------- resolve (reviewers and config)

def parse_spec(spec):
    """`name[@model]` -> (name, model or None). Splits on the single `@`, never on `:`."""
    if spec.count("@") > 1:
        die(1, "reviewer spec %r has more than one '@'" % spec)
    name, _, model = spec.partition("@")
    if not SPEC_NAME_RE.match(name):
        die(1, "reviewer name %r must match [a-z0-9-]+ or plugin:skill" % name)
    if "@" in spec and not (model and MODEL_RE.match(model)):
        die(1, "reviewer spec %r has an empty or invalid model" % spec)
    return name, (model or None)


def load_config(config_arg=None, skill_dir=None):
    """First of --config, ~/.review-combined/review-combined.json, <skill dir>/review-combined.json."""
    skill_dir = skill_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if config_arg:
        candidates = [os.path.expanduser(config_arg)]
    else:
        candidates = [os.path.join(os.path.expanduser("~"), ".review-combined", "review-combined.json"),
                      os.path.join(skill_dir, "review-combined.json")]
    for path in candidates:
        if not os.path.exists(path):
            if config_arg:
                die(1, "config file %s does not exist" % path)
            continue
        try:
            data = json.loads(read_text(path))
        except (OSError, ValueError) as exc:
            die(1, "config file %s is unreadable: %s" % (path, exc))
        if not isinstance(data, dict):
            die(1, "config file %s must be a JSON object" % path)
        return data, path
    return {}, None


def parse_cross_check(value, where):
    """None or {"tool","model"} from config (a dict with `tool`, optional `model`, `enabled`) or an
    argument spec `cursor[@model]` / `off`. Off by default: it sends the diff to an outside service."""
    if value is None:
        return None
    if isinstance(value, str):
        if value in ("", "off", "none", "false"):
            return None
        tool, model = parse_spec(value)
        value = {"tool": tool, "model": model}
    if not isinstance(value, dict):
        die(1, "%s: cross_check must be an object or `tool[@model]`" % where)
    if value.get("enabled") is False:
        return None
    tool, model = value.get("tool"), value.get("model") or DEFAULT_CROSS_CHECK_MODEL
    if tool not in CROSS_CHECK_TOOLS:
        die(1, "%s: cross_check tool must be one of %s" % (where, ", ".join(CROSS_CHECK_TOOLS)))
    if not (isinstance(model, str) and MODEL_RE.match(model)):
        die(1, "%s: invalid cross_check model" % where)
    return {"tool": tool, "model": model}


def resolve_config(reviewers_arg=None, reviewer_model=None, verifier_model=None, config_arg=None, skill_dir=None,
                   cross_check_arg=None):
    """Precedence: per-reviewer name@model arg > reviewer_model= arg > config file > defaults."""
    cfg, path = load_config(config_arg, skill_dir)
    where = "config file %s" % path
    cfg_models, cfg_list = {}, []
    raw = cfg.get("reviewers", None)
    if raw is not None:
        if not isinstance(raw, list):
            die(1, "%s: reviewers must be a list of {skill, model}" % where)
        for item in raw:
            if not isinstance(item, dict) or not isinstance(item.get("skill"), str):
                die(1, "%s: each reviewer needs a string `skill`" % where)
            name, _ = parse_spec(item["skill"])
            model = item.get("model")
            if model is not None and not (isinstance(model, str) and MODEL_RE.match(model)):
                die(1, "%s: invalid model for %s" % (where, name))
            cfg_list.append(name)
            cfg_models[name] = model
    cfg_verifier = cfg.get("verifier_model")
    if cfg_verifier is not None and not (isinstance(cfg_verifier, str) and MODEL_RE.match(cfg_verifier)):
        die(1, "%s: invalid verifier_model" % where)
    max_cand = cfg.get("max_candidates", MAX_CANDIDATES)
    if isinstance(max_cand, bool) or not isinstance(max_cand, int) or max_cand < 1:
        die(1, "%s: max_candidates must be a positive integer" % where)
    out_dir = cfg.get("out_dir", DEFAULT_OUT_DIR)
    if not isinstance(out_dir, str) or not out_dir:
        die(1, "%s: out_dir must be a non-empty string" % where)
    for label, value in (("reviewer_model", reviewer_model), ("verifier_model", verifier_model)):
        if value is not None and not MODEL_RE.match(value):
            die(1, "%s= %r is not a valid model name" % (label, value))

    if reviewers_arg is not None:
        entries = [parse_spec(s.strip()) for s in reviewers_arg.split(",") if s.strip()]
    else:
        entries = [(n, None) for n in (cfg_list or DEFAULT_REVIEWERS)]
    if not entries:
        die(1, "at least one reviewer is required")
    seen, reviewers = set(), []
    for name, arg_model in entries:
        if name in seen:
            die(1, "reviewer %s listed twice" % name)
        seen.add(name)
        model = arg_model or reviewer_model or cfg_models.get(name) or DEFAULT_REVIEWER_MODEL
        reviewers.append({"skill": name, "model": model})
    cross_check = parse_cross_check(cross_check_arg if cross_check_arg is not None else cfg.get("cross_check"), where)
    return {"reviewers": reviewers,
            "cross_check": cross_check,
            "verifier_model": verifier_model or cfg_verifier or DEFAULT_VERIFIER_MODEL,
            "max_candidates": min(max_cand, MAX_CANDIDATES),
            "out_dir": out_dir,
            "config_path": path}


# ---------------------------------------------------------------- pin

def clean_dir(run_dir):
    for entry in os.listdir(run_dir):
        full = os.path.join(run_dir, entry)
        if os.path.isdir(full) and not os.path.islink(full):
            shutil.rmtree(full)
        else:
            os.remove(full)


def cmd_pin(args):
    owner, repo = split_repo(args.repo)
    if not re.match(r"^[0-9]+$", str(args.pr)) or int(args.pr) < 1:
        die(1, "--pr must be digits only, got %r" % args.pr)
    number = int(args.pr)
    head_arg = None
    if args.head_sha:
        if not SHA_RE.match(args.head_sha):
            die(1, "--head-sha must be 40 hex characters")
        head_arg = args.head_sha.lower()
    out_dir = os.path.expanduser(args.out_dir or DEFAULT_OUT_DIR)
    if ".." in out_dir.split(os.sep):
        die(1, "--out-dir must not contain '..'")

    try:
        pr = gh_json("repos/%s/%s/pulls/%d" % (owner, repo, number))
    except GhError as exc:
        die(2, "could not read PR %s/%s#%d: %s" % (owner, repo, number, exc))
    state = "merged" if pr.get("merged") else (pr.get("state") or "unknown")
    if state != "open":
        die(5, "PR %s/%s#%d is %s; nothing to review" % (owner, repo, number, state))
    changed = pr.get("changed_files")
    if isinstance(changed, int) and changed > MAX_FILES:
        die(1, "PR changes %d files; the compare API caps at %d files, so it is too large to review here" % (changed, MAX_FILES))
    try:
        current_head = pr["head"]["sha"]
        base_ref = pr["base"]["ref"]
    except (KeyError, TypeError):
        die(2, "PR response has no head sha or base ref")
    head_sha = head_arg or current_head
    head_repo = ((pr.get("head") or {}).get("repo") or {}).get("full_name")
    if not head_repo:
        die(2, "the PR's head repository is gone (deleted fork); cannot compare")

    run_dir = os.path.join(out_dir, "%s__%s-%d-%s" % (owner, repo, number, head_sha[:12]))
    if os.path.islink(run_dir):
        die(1, "run dir %s is a symlink" % run_dir)
    if os.path.isdir(run_dir) and os.listdir(run_dir):
        if not args.force_clean:
            die(1, "run dir %s is not empty; pass --force-clean to start over" % run_dir)

    basehead = "%s...%s" % (quote(base_ref, safe="/"), head_sha)
    if head_repo.lower() != ("%s/%s" % (owner, repo)).lower():
        basehead = "%s:%s" % (owner, basehead)
    try:
        diff = gh_get("repos/%s/compare/%s" % (head_repo, basehead), accept="application/vnd.github.diff")
    except GhError as exc:
        if exc.status == 406:
            die(1, "the diff is too large for the compare API (HTTP 406; cap %d files)" % MAX_FILES)
        die(2, "compare %s failed: %s" % (basehead, exc))
    n_files = len(changed_files(diff))
    if n_files >= MAX_FILES:
        die(1, "the diff reaches the compare API's %d-file cap and may be truncated; too large to review here" % MAX_FILES)
    if os.path.isdir(run_dir) and os.listdir(run_dir):
        clean_dir(run_dir)

    meta = {"owner": owner, "repo": repo, "pr": number, "head_sha": head_sha, "base_ref": base_ref,
            "current_head": current_head, "state": state, "head_repo": head_repo, "run_dir": run_dir}
    os.makedirs(os.path.expanduser(out_dir), mode=0o700, exist_ok=True)  # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions
    os.makedirs(run_dir, mode=0o700, exist_ok=True)  # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions
    os.chmod(run_dir, 0o700)  # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions
    write_text(os.path.join(run_dir, "diff.patch"), diff)
    write_text(os.path.join(run_dir, "meta.json"), json.dumps(meta, indent=2) + "\n")
    print(json.dumps(meta, indent=2))
    return 0


# ---------------------------------------------------------------- fetch

def load_meta(run_dir):
    meta = read_json_file(os.path.join(run_dir, "meta.json"), "meta.json")
    if not isinstance(meta, dict) or not all(k in meta for k in ("owner", "repo", "pr", "head_sha")):
        die(1, "meta.json in %s is missing keys" % run_dir)
    return meta


def cmd_fetch(args):
    run_dir = args.run_dir
    if not os.path.isdir(run_dir):
        die(1, "run dir %s does not exist; run pin first" % run_dir)
    meta = load_meta(run_dir)
    try:
        diff = read_text(os.path.join(run_dir, "diff.patch"))
    except OSError as exc:
        die(1, "diff.patch unreadable: %s" % exc)
    head_repo = meta.get("head_repo") or "%s/%s" % (meta["owner"], meta["repo"])
    out = {"not_reviewed_in_full": [], "contents_404": []}
    written = set()
    files_root = os.path.realpath(os.path.join(run_dir, "files"))
    os.makedirs(files_root, exist_ok=True)

    def skip(path, reason):
        out["not_reviewed_in_full"].append({"path": path, "reason": reason})

    for item in changed_files(diff):
        path = item["path"]
        if item["status"] == "deleted":
            skip(path, "deleted")
            continue
        if item["status"] == "binary":
            skip(path, "binary")
            continue
        target = os.path.realpath(os.path.join(files_root, path))
        if path.startswith("/") or ".." in path.split("/") or not target.startswith(files_root + os.sep):
            skip(path, "unsafe path")
            continue
        try:
            data = gh_json("repos/%s/contents/%s?ref=%s" % (head_repo, quote(path, safe="/"), meta["head_sha"]))
        except GhError as exc:
            if exc.status == 404:
                out["contents_404"].append(path)
                continue
            die(2, "could not fetch %s: %s" % (path, exc))
        if not isinstance(data, dict):
            skip(path, "directory")
        elif data.get("type") in ("submodule", "symlink"):
            skip(path, data["type"])
        elif (data.get("size") or 0) > MAX_FILE_BYTES or data.get("encoding") != "base64":
            skip(path, "over 1 MB")
        else:
            try:
                raw = base64.b64decode(data.get("content") or "")
            except ValueError:
                skip(path, "undecodable")
                continue
            folded = target.lower()
            if folded in written:
                skip(path, "path collision (case-insensitive)")
                continue
            try:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "wb") as fh:
                    fh.write(raw)
            except OSError as exc:
                skip(path, "cannot write (%s)" % exc.__class__.__name__)
                continue
            written.add(folded)
    write_text(os.path.join(run_dir, "fetch.json"), json.dumps(out, indent=2) + "\n")
    print("fetched; not reviewed in full: %d; contents 404: %d" % (len(out["not_reviewed_in_full"]), len(out["contents_404"])))
    return 0


# ---------------------------------------------------------------- reviewers and candidates

def load_run(run_dir):
    path = os.path.join(run_dir, "run.json")
    if not os.path.exists(path):
        return {}
    data = read_json_file(path, "run.json")
    return data if isinstance(data, dict) else {}


def reviewer_names(run_dir, run):
    """Display names from run.json plus any reviewer stem found on disk."""
    names = []
    for item in run.get("reviewers") or []:
        name = item.get("name") if isinstance(item, dict) else item
        if isinstance(name, str) and name not in names:
            names.append(name)
    known = {stem(n) for n in names}
    rdir = os.path.join(run_dir, "reviewers")
    if os.path.isdir(rdir):
        for entry in sorted(os.listdir(rdir)):
            for suffix in (".candidates.jsonl", ".failed"):
                if entry.endswith(suffix) and entry[:-len(suffix)] not in known:
                    known.add(entry[:-len(suffix)])
                    names.append(entry[:-len(suffix)])
    return names


def failed_reason(run_dir, name):
    """Reason string when the reviewer failed, else None."""
    base = os.path.join(run_dir, "reviewers", stem(name))
    if os.path.exists(base + ".failed"):
        text = " ".join(read_text(base + ".failed").split())
        return scrub(text)[:300] or "failed"
    if not os.path.exists(base + ".candidates.jsonl"):
        return "no output recorded"
    return None


def validate_candidate(row, name):
    if not isinstance(row, dict):
        return "not an object"
    for key in ("id", "sources"):
        if key in row:
            return "reviewer-emitted key %r is not allowed" % key
    for key in row:
        if key not in CAND_KEYS and key not in STAMP_KEYS:
            return "unknown key %r" % key
    if "reviewer" in row and row["reviewer"] not in (name, stem(name)):
        return "reviewer key does not match the spawn"
    sev = row.get("severity")
    if not isinstance(sev, str) or sev.upper() not in RANK:
        return "severity missing or not one of %s" % "/".join(SEVERITIES)
    for key in ("path", "title"):
        if not isinstance(row.get(key), str) or not row[key].strip():
            return "%s missing" % key
    if row["path"].startswith("/") or ".." in row["path"].split("/"):
        return "path must be repository-relative"
    line = row.get("line")
    if line is not None and (isinstance(line, bool) or not isinstance(line, int) or line < 1):
        return "line must be a positive integer or null"
    if (row.get("side") or "RIGHT") not in ("RIGHT", "LEFT"):
        return "side must be RIGHT or LEFT"
    if row.get("failure_path") is not None and not isinstance(row["failure_path"], str):
        return "failure_path must be a string"
    return None


def normalize_candidate(row, name):
    sev = row["severity"].upper()
    failure = (row.get("failure_path") or "").strip()
    if sev in ("CRITICAL", "MAJOR") and not failure:
        sev = "MINOR"
    return {"severity": sev, "path": row["path"].strip(), "line": row.get("line"),
            "side": row.get("side") or "RIGHT", "title": row["title"].strip(), "failure_path": failure,
            "reviewer": name}


SNIPPET_RE = re.compile(r"`([^`\n]{4,120})`")


def check_anchor(run_dir, cand, cache):
    """Check a candidate's cited line against the fetched file (RIGHT side only). Reviewers read the
    diff and sometimes cite a diff line or a stale number. Returns a note, or None when the line is fine.
    Mutates cand: an unambiguous backticked snippet found on exactly one other line moves the line
    there; a line past the end of the file becomes null (the finding then goes in the body)."""
    line = cand.get("line")
    if not line or (cand.get("side") or "RIGHT") != "RIGHT":
        return None
    path = os.path.join(run_dir, "files", cand["path"])
    if cand["path"] not in cache:
        try:
            file_lines = read_text(path).split("\n") if os.path.isfile(path) else None
            if file_lines and file_lines[-1] == "":
                file_lines.pop()  # a trailing newline is not another line
            cache[cand["path"]] = file_lines
        except OSError:
            cache[cand["path"]] = None
    lines = cache[cand["path"]]
    if lines is None:
        return None
    if line > len(lines):
        cand["line"] = None
        return "line %d is past the end of %s (%d lines); anchor dropped" % (line, cand["path"], len(lines))
    snippets = SNIPPET_RE.findall(cand["title"] + " " + (cand.get("failure_path") or ""))
    if not snippets:
        return None
    window = "\n".join(lines[max(0, line - 4):line + 3])
    if any(sn in window for sn in snippets):
        return None
    hits = sorted({i + 1 for sn in snippets for i, text in enumerate(lines) if sn in text})
    if len(hits) == 1:
        cand["line"] = hits[0]
        return "line %d does not show %s; moved to line %d" % (line, " / ".join("`%s`" % x for x in snippets[:2]), hits[0])
    if not hits:
        return "line %d does not show the quoted code and it appears nowhere in %s" % (line, cand["path"])
    return "line %d does not show the quoted code; it appears on lines %s (not moved)" % (
        line, ", ".join(str(h) for h in hits[:5]))


def cmd_candidates(args):
    run_dir = args.run_dir
    if not os.path.isdir(run_dir):
        die(1, "run dir %s does not exist" % run_dir)
    limit = MAX_CANDIDATES
    if args.max is not None:
        if args.max < 1:
            die(1, "--max must be at least 1")
        limit = min(args.max, MAX_CANDIDATES)
    run = load_run(run_dir)
    names = reviewer_names(run_dir, run)
    if not names:
        die(1, "no reviewers recorded: run.json lists none and reviewers/ is empty")
    merged, ok, anchor_cache, anchor_notes = [], 0, {}, []
    for name in names:
        base = os.path.join(run_dir, "reviewers", stem(name))
        if failed_reason(run_dir, name) is not None:
            continue
        try:
            rows = read_jsonl(base + ".candidates.jsonl")
        except ValueError as exc:
            write_text(base + ".failed", "unparsable candidates: %s" % exc)
            continue
        good, bad = [], []
        for i, r in enumerate(rows, 1):
            err = validate_candidate(r, name)
            if err:
                bad.append((i, err))
            else:
                good.append(r)
        if os.path.exists(base + ".dropped"):
            os.remove(base + ".dropped")
        if bad and not good:
            write_text(base + ".failed", "invalid candidate %d: %s" % bad[0])
            continue
        if bad:
            write_text(base + ".dropped", "dropped %d of %d rows: %s" % (
                len(bad), len(rows), "; ".join("row %d: %s" % b for b in bad[:5])))
        ok += 1
        for r in good:
            cand = normalize_candidate(r, name)
            note = check_anchor(run_dir, cand, anchor_cache)
            if note:
                cand["anchor_note"] = note
                anchor_notes.append("%s: %s: %s" % (name, cand["title"][:60], note))
            merged.append(cand)
    if ok == 0:
        for stale in ("candidates.jsonl", "overflow.jsonl"):
            if os.path.exists(os.path.join(run_dir, stale)):
                os.remove(os.path.join(run_dir, stale))
        print("0")
        print("all %d reviewer(s) failed" % len(names), file=sys.stderr)
        return 3

    by_key = {}
    for cand in merged:
        key = (cand["path"], cand["line"], cand["side"], norm_title(cand["title"]))
        cur = by_key.get(key)
        if cur is None:
            cand["sources"] = [cand["reviewer"]]
            by_key[key] = cand
            continue
        if cand["reviewer"] not in cur["sources"]:
            cur["sources"].append(cand["reviewer"])
        if RANK[cand["severity"]] < RANK[cur["severity"]]:
            cand["sources"] = cur["sources"]
            by_key[key] = cand
    ordered = sorted(by_key.values(), key=lambda c: (RANK[c["severity"]], c["path"],
                                                     c["line"] if c["line"] is not None else 10 ** 9, c["title"]))
    kept, overflow = ordered[:limit], ordered[limit:]
    rows = [{"id": "c%d" % i, **cand} for i, cand in enumerate(kept, 1)]
    for stale in ("verdicts.jsonl", "findings.json"):  # ids are renumbered: old verdicts would hit the wrong candidates
        if os.path.exists(os.path.join(run_dir, stale)):
            os.remove(os.path.join(run_dir, stale))
    write_text(os.path.join(run_dir, "candidates.jsonl"), "".join(json.dumps(r) + "\n" for r in rows))
    write_text(os.path.join(run_dir, "overflow.jsonl"), "".join(json.dumps(c) + "\n" for c in overflow))
    print(len(rows))
    sec = [r["id"] for r in rows if security_match(r["title"], r["failure_path"])]
    print("security_ids: %s" % ",".join(sec))
    for note in anchor_notes:
        print("anchor: %s" % scrub(note))
    return 0


# ---------------------------------------------------------------- assemble

def load_verdicts(run_dir, cand_ids):
    path = os.path.join(run_dir, "verdicts.jsonl")
    if not os.path.exists(path):
        die(4, "verdicts.jsonl is missing")
    try:
        rows = read_jsonl(path)
    except ValueError as exc:
        die(4, "verdicts.jsonl is unparsable: %s" % exc)
    if not rows:
        die(4, "verdicts.jsonl is empty")
    out = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row["id"] not in cand_ids:
            die(4, "verdict for an unknown candidate id: %r" % (row.get("id") if isinstance(row, dict) else row))
        if row["id"] in out:
            die(4, "duplicate verdict for %s" % row["id"])
        if row.get("verdict") not in VERDICTS:
            die(4, "verdict for %s must be one of %s" % (row["id"], "/".join(VERDICTS)))
        for key in ("severity", "evidence", "text", "duplicate_of"):
            if row.get(key) is not None and not isinstance(row[key], str):
                die(4, "verdict for %s: %s must be a string" % (row["id"], key))
        out[row["id"]] = row
    # A bad duplicate_of (unknown, self, rejected, chained) must not sink the run: the claim stays a candidate.
    for row in out.values():
        target = row.get("duplicate_of")
        kept = out.get(target) if target else None
        if target and (kept is None or target == row["id"] or kept["verdict"] == "REJECTED" or kept.get("duplicate_of")):
            row["duplicate_of"] = None
    return out


def one_line(text):
    return " ".join(str(text).split())


def where(c):
    return "%s:%s" % (c["path"], c["line"]) if c.get("line") else c["path"]


def raw_candidates_text(cands):
    return scrub("\n".join("%s [%s] %s - %s%s" % (c["id"], c["severity"], where(c), c["title"],
                                                  (": " + c["failure_path"]) if c.get("failure_path") else "")
                           for c in cands))


def stale_note(meta):
    try:
        pr = gh_json("repos/%s/%s/pulls/%d" % (meta["owner"], meta["repo"], int(meta["pr"])))
        fresh = pr["head"]["sha"]
    except (GhError, KeyError, TypeError, ValueError):
        return "PR head was not rechecked (the GitHub call failed)."
    if fresh != meta["head_sha"]:
        return "The PR head is now %s; this review is of %s." % (fresh[:12], meta["head_sha"][:12])
    return None


def cmd_assemble(args):
    run_dir = args.run_dir
    if not os.path.isdir(run_dir):
        die(1, "run dir %s does not exist" % run_dir)
    out_path = os.path.expanduser(args.out) if args.out else os.path.join(run_dir, "findings.json")
    if ".." in out_path.split(os.sep):
        die(1, "--out must not contain '..'")
    if os.path.isfile(out_path):
        os.remove(out_path)
    meta = load_meta(run_dir)
    run = load_run(run_dir)
    fetch = {}
    if os.path.exists(os.path.join(run_dir, "fetch.json")):
        fetch = read_json_file(os.path.join(run_dir, "fetch.json"), "fetch.json")
    cpath = os.path.join(run_dir, "candidates.jsonl")
    try:
        cands = read_jsonl(cpath) if os.path.exists(cpath) else []
    except ValueError as exc:
        die(1, "candidates.jsonl unreadable: %s" % exc)
    overflow = []
    if os.path.exists(os.path.join(run_dir, "overflow.jsonl")):
        try:
            overflow = read_jsonl(os.path.join(run_dir, "overflow.jsonl"))
        except ValueError:
            overflow = []
    failed = []
    for n in reviewer_names(run_dir, run):
        reason = failed_reason(run_dir, n)
        if reason:
            failed.append((n, reason))
    ref = "%s/%s#%s at %s" % (meta["owner"], meta["repo"], meta["pr"], meta["head_sha"][:12])

    def summary(lines):
        print("\n".join(["review-combined: " + ref] + lines))

    dropped = []
    for n in reviewer_names(run_dir, run):
        dpath = os.path.join(run_dir, "reviewers", stem(n) + ".dropped")
        if os.path.exists(dpath):
            dropped.append((n, scrub(" ".join(read_text(dpath).split()))[:300]))
    failed_lines = ["reviewer %s failed: %s" % (n, r) for n, r in failed]
    failed_lines += ["reviewer %s partly dropped: %s" % (n, r) for n, r in dropped]
    if not cands:
        summary(["0 candidates; verifier skipped; no findings file written"] + failed_lines)
        return 0

    cand_ids = {c["id"] for c in cands}
    try:
        verdicts = load_verdicts(run_dir, cand_ids)
    except Exit as exc:
        print("verifier output unusable (%s); raw candidates, unverified:" % exc.message)
        print(raw_candidates_text(cands))
        raise

    by_id = {c["id"]: c for c in cands}
    for v in verdicts.values():
        target = v.get("duplicate_of")
        if target:
            tv = verdicts.get(target)
            if tv is not None and v.get("verdict") in VERDICTS:
                if VERDICTS.index(v["verdict"]) < VERDICTS.index(tv["verdict"]):
                    tv["verdict"] = v["verdict"]
                dsev = (v.get("severity") or "").upper()
                if dsev not in RANK or RANK[dsev] < RANK[by_id[v["id"]]["severity"]]:
                    dsev = by_id[v["id"]]["severity"]
                if RANK[dsev] < RANK[by_id[target]["severity"]]:
                    by_id[target]["severity"] = dsev
                    tv["severity"] = dsev
            src = by_id[target]["sources"]
            for r in by_id[v["id"]].get("sources", []):
                if r not in src:
                    src.append(r)

    diff = read_text(os.path.join(run_dir, "diff.patch")) if os.path.exists(os.path.join(run_dir, "diff.patch")) else ""
    anchors = parse_unified_diff(diff)
    counts = {"CONFIRMED": 0, "PLAUSIBLE": 0, "REJECTED": 0}
    findings, unanchored, restored, not_verified = [], 0, [], []
    for c in cands:
        v = verdicts.get(c["id"])
        if v is None:
            not_verified.append(c)
            continue
        if v.get("duplicate_of"):
            continue
        counts[v["verdict"]] += 1
        if v["verdict"] == "REJECTED":
            continue
        sev = (v.get("severity") or "").upper()
        if sev not in RANK or RANK[sev] < RANK[c["severity"]]:
            sev = c["severity"]
        text = one_line(v["text"]) if v.get("text") and v["text"].strip() else (
            c["title"] + (": " + c["failure_path"] if c.get("failure_path") else ""))
        evidence = one_line(v.get("evidence") or "")
        if v["verdict"] == "CONFIRMED":
            if evidence:
                text += "\nEvidence: " + evidence
        else:
            text = "PLAUSIBLE (not confirmed): " + text
            if evidence:
                text += "\nNeeds: " + evidence
        if evidence.startswith("restored:"):
            restored.append((c["id"], evidence[len("restored:"):].strip()))
        text = cap(scrub(text), TEXT_CAP, "text")
        side = c.get("side") or "RIGHT"
        if c.get("line") and c["line"] in anchors.get((c["path"], side), {}):
            findings.append({"path": c["path"], "line": c["line"], "side": side, "severity": sev, "text": text})
        else:
            unanchored += 1
            findings.append({"path": None, "line": None, "side": side, "severity": sev,
                             "text": cap(scrub("%s: %s" % (where(c), text)), TEXT_CAP, "text")})

    lines = ["**review-combined** review of %s." % ref]
    rv = []
    for item in run.get("reviewers") or []:
        if isinstance(item, dict):
            rv.append("%s (%s)" % (item.get("name"), item.get("model") or "host default"))
    if rv:
        lines.append("Reviewers: %s. Verifier: %s." % (", ".join(rv), run.get("verifier_model") or "host default"))
    lines.append("Verdicts: %d CONFIRMED, %d PLAUSIBLE, %d REJECTED (rejected findings are not shown)." %
                 (counts["CONFIRMED"], counts["PLAUSIBLE"], counts["REJECTED"]))
    for n, r in failed:
        lines.append("Reviewer `%s` did not contribute: %s." % (n, r))
    for n, r in dropped:
        lines.append("Reviewer `%s` had invalid rows dropped: %s." % (n, r))
    for w in run.get("warnings") or []:
        lines.append("Warning: %s" % one_line(w))
    for fb in run.get("model_fallbacks") or []:
        lines.append("Model note: %s" % one_line(fb))
    if run.get("allow_unrestricted"):
        lines.append("Warning: reviewers ran with allow_unrestricted=true; read-only was not enforced for them.")
    nrf = fetch.get("not_reviewed_in_full") or []
    if nrf:
        lines.append("Not reviewed in full (diff hunks only): " + "; ".join(
            "%s (%s)" % (i.get("path"), i.get("reason")) for i in nrf if isinstance(i, dict)))
    if fetch.get("contents_404"):
        lines.append("File contents not found at the pinned sha: " + ", ".join(fetch["contents_404"]))
    if restored:
        lines.append("Restored after spot-check (rejection not supported by the evidence): " +
                     "; ".join("%s (%s)" % r for r in restored))
    if unanchored:
        lines.append("%d finding(s) could not be anchored to a changed line; they are listed below." % unanchored)
    unver = [("%s [%s] %s - %s" % (c["id"], c["severity"], where(c), c["title"])) for c in not_verified]
    unver += [("[%s] %s - %s" % (c["severity"], where(c), c["title"])) for c in overflow if isinstance(c, dict)]
    if unver:
        lines.append("Not verified (%d), treat as unconfirmed:" % len(unver))
        lines += ["- " + u for u in unver]
    note = stale_note(meta)
    if note:
        lines.append(note)

    kept = len(findings)
    if kept == 0 and not unver:
        summary(["%d candidates; %d CONFIRMED, %d PLAUSIBLE, %d REJECTED; no findings file written" % (
            len(cands), counts["CONFIRMED"], counts["PLAUSIBLE"], counts["REJECTED"])] + failed_lines)
        return 0
    # Unverified candidates still need a body-only file so the PR is not presented as clean.
    body = cap(scrub("\n".join(lines)), BODY_CAP, "body")
    write_text(out_path, json.dumps({"body": body, "findings": findings}, indent=2) + "\n")
    summary(["%d candidates; %d CONFIRMED, %d PLAUSIBLE, %d REJECTED; %d not verified" % (
        len(cands), counts["CONFIRMED"], counts["PLAUSIBLE"], counts["REJECTED"], len(unver)),
        "%d finding(s) written to %s (%d anchored inline)" % (kept, out_path, kept - unanchored)] + failed_lines)
    # Configured cross-check runs here, so it never depends on the orchestrator remembering step 10.
    # Advisory and never fatal. cross_check_arg=None means "use config"; `--cross-check off` disables it.
    # Everything, including config resolution and the import, sits inside the try: die() raises Exit.
    try:
        import argparse as _ap
        config_arg = getattr(args, "config", None)
        cross_arg = getattr(args, "cross_check", None)
        if resolve_config(config_arg=config_arg, cross_check_arg=cross_arg)["cross_check"] is not None:
            # Isolated (-I), -m and importlib launches leave this directory off sys.path.
            here = os.path.dirname(os.path.abspath(__file__))
            if here not in sys.path:
                sys.path.insert(0, here)
            import cross_check as _cc
            _cc.cmd_cross_check(_ap.Namespace(run_dir=run_dir, findings=out_path, config=config_arg,
                                              cross_check=cross_arg, timeout=ASSEMBLE_CROSS_CHECK_TIMEOUT))
    except Exception as exc:  # advisory step: the review stands without it
        print("cross-check: failed to run (%s); the review stands without it" % getattr(exc, "message", exc))
    return 0


CREDENTIAL_WARNING = ("reviewers can read any file the host allows; add Read deny rules for the credential "
                      "directories listed under Limits in SKILL.md and run with human_gate on.")


def cmd_resolve(args):
    result = resolve_config(args.reviewers, args.reviewer_model, args.verifier_model, args.config,
                            cross_check_arg=args.cross_check)
    result["warnings"] = [CREDENTIAL_WARNING]
    print(json.dumps(result, indent=2))
    return 0


# ---------------------------------------------------------------- cli

def build_parser():
    p = argparse.ArgumentParser(prog="combine.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("pin")
    s.add_argument("--repo", required=True)
    s.add_argument("--pr", required=True)
    s.add_argument("--head-sha")
    s.add_argument("--out-dir")
    s.add_argument("--force-clean", action="store_true")
    s.set_defaults(fn=cmd_pin)
    s = sub.add_parser("fetch")
    s.add_argument("--run-dir", required=True)
    s.set_defaults(fn=cmd_fetch)
    s = sub.add_parser("candidates")
    s.add_argument("--run-dir", required=True)
    s.add_argument("--max", type=int)
    s.set_defaults(fn=cmd_candidates)
    s = sub.add_parser("assemble")
    s.add_argument("--run-dir", required=True)
    s.add_argument("--out")
    s.add_argument("--cross-check", help="cursor[@model] or off; default: config")
    s.add_argument("--config", help="config file path, as passed to resolve")
    s.set_defaults(fn=cmd_assemble)
    s = sub.add_parser("resolve")
    s.add_argument("--reviewers")
    s.add_argument("--reviewer-model")
    s.add_argument("--verifier-model")
    s.add_argument("--config")
    s.add_argument("--cross-check")
    s.set_defaults(fn=cmd_resolve)
    return p


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return 1 if exc.code else 0
    try:
        return args.fn(args)
    except Exit as exc:
        print("error: %s" % exc.message, file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())

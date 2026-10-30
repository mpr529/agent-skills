#!/usr/bin/env python3
"""Print a plan's scope facts as a two-column markdown table.

Usage:
  scope_facts.py --plan PLAN.md [--base BRANCH]
  scope_facts.py --compare PLAN.md [--base BRANCH]
  scope_facts.py --plan PLAN.md [--base BRANCH] --write
  scope_facts.py --plan PLAN.md [--base BRANCH] --check

Inputs: the plan's `## Files to change` bullets (a `[CHECK]`-style tag on the heading is optional; each
top-level bullet starts with one backticked repo-relative path) plus the committed diff of HEAD against its
merge-base with origin/<base>. Run from inside the target repo.

Rows: Files, Size, Protected paths touched, Shared code changed, New dependencies, Network writes, then any
Note rows. Rows that need code to exist say `not yet known (no diff)` until a diff exists.

  --base      branch name; a leading `origin/` is stripped, nothing else (`release/1.2` stays). Default: the
              target of origin/HEAD. Both the config read and the merge-base use origin/<base>.
  --compare   also add a `Changed since plan` row comparing this run with the table between the plan's
              scope-facts markers. Declared paths are read from this plan unless --plan is given.
  --write     replace the text between the --plan file's scope-facts markers with the table (in place).
  --check     recompute the table and compare it byte for byte with the text between the --plan file's
              markers; print nothing and exit 0 when they match, exit 1 when they don't. Never writes.

Config: `.claude/pr-plan.yml` read from origin/<base> (never the working tree or PR head). Keys, each a list
of globs that replaces the built-in default: ignore_paths, protected_paths, shared_paths, shared_ignore,
dependency_manifests. See pr-plan.repo.example.yml.

Exit 0 on success, 1 when --check finds a mismatch, 2 on bad input (not a git repo, malformed config, missing PyYAML while a config exists,
an empty or missing Files to change list, an invalid --base name or no origin/HEAD, unreadable plan). A valid
base that isn't fetched is not an error: the table uses default config, declared paths only, and says so in a
Note row. Output is byte-identical
across runs for the same repo state.
"""
import argparse, functools, os, re, subprocess, sys, unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plan_format import BEGIN, END, FILE_BULLET, bad_path, clean_path, fenced_lines, marker_block, section, sections  # noqa: E402

# Placeholder wording for facts that need code to exist; --compare skips any row that contains one.
NOT_YET_KNOWN, NO_DIFF_YET = "not yet known", "no diff yet"
NOT_YET = NOT_YET_KNOWN + " (no diff)"
PLACEHOLDERS = (NOT_YET_KNOWN, NO_DIFF_YET)
SHARED_SCAN_CAP = 50

DEFAULTS = {
    "ignore_paths": [],
    "protected_paths": [
        ".github/**",
        "CODEOWNERS*",
        ".claude/**",
        "AGENTS.md",
        "CLAUDE.md",
    ],
    "shared_paths": [],
    "shared_ignore": [],
    "dependency_manifests": [
        "package.json", "requirements*.txt", "pyproject.toml", "setup.py", "setup.cfg", "Pipfile",
        "**/requirements/*.txt", "go.mod", "pom.xml", "build.gradle", "build.gradle.kts", "pubspec.yaml", "Gemfile", "Cargo.toml",
        "*.csproj",
    ],
}

NETWORK = [
    re.compile(r"\b(?:requests|httpx|session)\.(?:post|put|patch|delete)\(", re.I),
    re.compile(r"\bcurl\b.*(?:-X\s*|--request[ =])['\"]?(?:POST|PUT|PATCH|DELETE)\b"),
    # fetch/axios/urllib config: the method is often on its own line, so match it alone
    re.compile(r"\bmethod\s*[:=]\s*['\"](?:POST|PUT|PATCH|DELETE)['\"]", re.I),
    # Dart/Go/JS clients: http.post(, http.Post(, client.put(, dio.delete(, axios.patch(
    re.compile(r"\b(?:http|https|client|dio|axios|got|ky|superagent)\.(?:post|put|patch|delete)(?:Form)?\(", re.I),
    # Go: http.NewRequest("POST", ...)
    re.compile(r"\bNewRequest(?:WithContext)?\(.*['\"](?:POST|PUT|PATCH|DELETE)['\"]"),
    re.compile(r"\bgh\s+api\b.*(?:-X|--method)[ =]\s*['\"]?(?:POST|PUT|PATCH|DELETE)\b", re.I),
    re.compile(r"\bcurl\b.*\s(?:-d|--data(?:-\w+)?)\b"),
]


class BadInput(Exception):
    pass


# ---------- helpers ----------

def norm(p):
    return unicodedata.normalize("NFC", p)


def bkey(p):
    return p.encode("utf-8", "surrogateescape")


def git(*args, check=True, raw=False):
    r = subprocess.run(["git", "-c", "core.quotepath=off", *args], capture_output=True)
    if check and r.returncode != 0:
        raise BadInput("git %s failed: %s" % (args[0], r.stderr.decode("utf-8", "replace").strip()))
    if raw:
        return r
    return r.stdout.decode("utf-8", "surrogateescape")


def ere_escape(text):
    """Escape for git grep -E (POSIX ERE); Python's re.escape adds escapes such as `\\-` that ERE leaves undefined."""
    return re.sub(r"([.^$*+?()\[\]{}|\\])", r"\\\1", text)


def zsplit(out):
    return [norm(x) for x in out.split("\0") if x]


@functools.lru_cache(maxsize=None)
def glob_re(pattern):
    """Glob to regex: `**` crosses `/`, `*` and `?` don't. A pattern with no `/` matches the basename too."""
    if pattern.endswith("/"):  # `infra/` is the directory: everything under it (anchored when it has a `/` inside)
        pattern = pattern + "**" if "/" in pattern[:-1] else "**/" + pattern + "**"
    i, out = 0, ""
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"; i += 3; continue
        if pattern.startswith("**", i):
            out += ".*"; i += 2; continue
        out += "[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c)
        i += 1
    return re.compile(out + r"\Z")


def covers(declared, path):
    """A declared path ending in `/` is a directory and covers everything under it; otherwise an exact match,
    or a directory declared without its `/` (files under `declared/`)."""
    return path.startswith(declared) if is_dir(declared) else path == declared or path.startswith(declared + "/")


def is_dir(p):
    return p.endswith("/")


def matches(path, patterns):
    base = path.rstrip("/").rsplit("/", 1)[-1]
    for p in patterns:
        r = glob_re(p)
        if r.match(path) or ("/" not in p.rstrip("/") and r.match(base)):
            return True
    return False


def cell(text):
    return text.replace("|", "\\|")


def code(p):
    return "`%s`" % p


def listing(items, limit=10):
    items = list(items)
    shown = ", ".join(items[:limit])
    return shown + (" (+%d more)" % (len(items) - limit) if len(items) > limit else "")


# ---------- plan parsing ----------

def declared_paths(plan_text):
    """Return (paths, skipped) from the Files to change section. Raises BadInput if missing or empty."""
    lines = plan_text.splitlines()
    fenced = fenced_lines(lines)
    start, block = section(lines, sections(lines, fenced), "Files to change")
    if block is None:
        raise BadInput("plan has no `## Files to change` section")
    paths, skipped = [], []
    for k, line in enumerate(block):
        m = None if start + 1 + k in fenced else FILE_BULLET.match(line)
        if not m:
            continue
        p = norm(m.group(1).strip())
        if not p or bad_path(p):
            skipped.append(p)
        else:
            paths.append(clean_path(p))
    if not paths and not skipped:
        raise BadInput("`## Files to change` is empty (each bullet must start with a backticked path)")
    return sorted(set(paths), key=bkey), sorted(set(skipped), key=bkey)


def parse_table(text, block):
    rows = {}
    for line in text.splitlines()[block[0] + 1:block[1]]:
        line = line.strip()
        if not line.startswith("|") or re.match(r"^\|\s*\|\s*\|$", line) or re.match(r"^\|[-\s|:]+\|$", line):
            continue
        line = line[1:-1] if line.endswith("|") and not line.endswith("\\|") else line[1:]  # outer pipes only
        parts = re.split(r"(?<!\\)\|", line, maxsplit=1)
        if len(parts) == 2:
            rows.setdefault(parts[0].strip(), parts[1].strip())
    return rows


# ---------- config ----------

def load_config(base_ref):
    r = git("show", "%s:.claude/pr-plan.yml" % base_ref, check=False, raw=True)
    if r.returncode != 0:
        return dict(DEFAULTS)
    try:
        import yaml
    except ImportError:
        raise BadInput("PyYAML is required to read .claude/pr-plan.yml: pip install pyyaml")
    try:
        data = yaml.safe_load(r.stdout.decode("utf-8", "replace"))
    except yaml.YAMLError as e:
        raise BadInput("malformed .claude/pr-plan.yml on %s: %s" % (base_ref, str(e).splitlines()[0]))
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise BadInput("malformed .claude/pr-plan.yml on %s: top level must be a mapping" % base_ref)
    cfg = dict(DEFAULTS)
    for k, v in data.items():
        if k not in DEFAULTS:
            print("warning: unknown key %r in .claude/pr-plan.yml ignored" % k, file=sys.stderr)
            continue
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise BadInput("malformed .claude/pr-plan.yml on %s: %s must be a list of strings" % (base_ref, k))
        cfg[k] = v
    return cfg


# ---------- facts ----------

def resolve_base(arg):
    if not arg:  # absent or empty (`--base ""` from an unset shell variable): origin/HEAD
        r = git("symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD", check=False, raw=True)
        arg = r.stdout.decode().strip() if r.returncode == 0 else ""
        if not arg:
            raise BadInput("origin/HEAD is not set: pass --base <branch>")
    base = arg[len("origin/"):] if arg.startswith("origin/") else arg
    if not base or base.startswith("-") or git("check-ref-format", "--branch", base, check=False, raw=True).returncode:
        raise BadInput("--base %r is not a valid branch name" % arg)
    return base


def head_files():
    """Set of every file path at HEAD (empty for an unborn branch), from one `git ls-tree`."""
    return set(zsplit(git("ls-tree", "-r", "-z", "--name-only", "HEAD", check=False)))


def exists_in(path, files):
    return any(f.startswith(path) for f in files) if is_dir(path) else path in files


# --submodule=short: `diff.submodule=log` prints a submodule with no `diff --git` header, which would shift
# every later block onto the wrong file.
DIFF_OPTS = ("--no-renames", "--no-color", "--no-ext-diff", "--no-textconv", "--submodule=short",
             "--inter-hunk-context=0")


def diff_facts(mb):
    """Return {path: status}, {path: (added, deleted) or None for binary}, {path: [(lineno, added text)]},
    {path: [removed text]}.

    One `--raw --numstat` call for the first two and one `-U0` patch for the added lines. The patch has one
    `diff --git` block per file pair, in the same order as the raw records, so blocks are matched by position
    rather than by parsing (possibly quoted) names out of the patch headers. A type change (file to symlink)
    prints two blocks with the same header for one raw record, so a repeated header stays on the same file.
    """
    status, numstat, order = {}, {}, []
    toks = git("diff", "-z", "--raw", "--numstat", *DIFF_OPTS, mb, "HEAD").split("\0")
    i = 0
    while i < len(toks):
        t = toks[i]
        if t.startswith(":"):  # raw record: `:mode mode sha sha S`, then the path
            p = norm(toks[i + 1])
            status[p] = t.split()[-1][0]
            order.append(p)
            i += 2
            continue
        if t:
            a, d, p = t.split("\t", 2)
            numstat[norm(p)] = None if a == "-" else (int(a), int(d))
        i += 1
    added, removed = {p: [] for p in order}, {p: [] for p in order}
    blocks, lineno, cur, gone, header = iter(order), 0, None, None, None
    for line in git("diff", "-U0", *DIFF_OPTS, mb, "HEAD").split("\n"):
        if line.startswith("diff --git "):
            if line != header:
                p = next(blocks, None)
                cur, gone, header = added.get(p), removed.get(p), line
            lineno = None
            continue
        if cur is None:
            continue
        m = re.match(r"^@@ -\S+ \+(\d+)", line)
        if m:
            lineno = int(m.group(1))
        elif lineno is not None and line.startswith("+"):
            cur.append((lineno, line[1:])); lineno += 1
        elif lineno is not None and line.startswith("-"):
            gone.append(line[1:])
    return status, numstat, added, removed


def grep_lines(patterns, fixed=True):
    """[(file, line)] for every line at HEAD matching any of the patterns (binary files skipped)."""
    args = ["grep", "--no-color", "-I", "-z", "-F" if fixed else "-E"]
    for p in patterns:
        args += ["-e", p]
    r = git(*args, "HEAD", "--", check=False, raw=True)
    if r.returncode > 1:  # 1 is "no match"
        raise BadInput("git grep failed: %s" % r.stderr.decode("utf-8", "replace").strip())
    out = r.stdout.decode("utf-8", "surrogateescape")
    res = []
    for rec in out.split("\n"):
        if rec.startswith("HEAD:") and "\0" in rec:
            f, text = rec[len("HEAD:"):].split("\0", 1)
            res.append((norm(f), text))
    return res


def referencers(paths):
    """{path: set of files at HEAD that name it as a whole path}, from one `git grep` over all paths.
    `src/app.py` is named by `./src/app.py`, not by `lib/src/app.py`, `mysrc/app.py` or `src/app.pyc`."""
    refs = {p: set() for p in paths}
    whole = {p: re.compile(r"(?:^|[^\w./-]|(?:^|[^\w.-])\./)%s(?!\.?[\w/-])" % re.escape(p)) for p in paths}
    if paths:
        for f, text in grep_lines(paths):
            for p in paths:
                if p in text and whole[p].search(text):
                    refs[p].add(f)
    return refs


def skill_referencers(skill_dirs, ignore):
    """{skill dir: files outside it that name the skill (`find_skill_dir <name>` or `/<name>`)}, one `git grep`."""
    refs = {sd: set() for sd in skill_dirs}
    if not skill_dirs:
        return refs
    names = sorted({os.path.basename(sd) for sd in skill_dirs})
    hits = grep_lines(["(find_skill_dir |/)(%s)([^A-Za-z0-9_-]|$)" % "|".join(ere_escape(n) for n in names)], fixed=False)
    named = {n: re.compile(r"(?:find_skill_dir |/)%s(?:[^A-Za-z0-9_-]|$)" % re.escape(n)) for n in names}
    for f, text in hits:
        for sd in skill_dirs:
            if named[os.path.basename(sd)].search(text) and not covers(sd + "/", f) and not matches(f, ignore):
                refs[sd].add(f)
    return refs


def skill_dir_of(path, skill_dirs):
    best = None
    for d in skill_dirs:
        if covers(d + "/", path) and (best is None or len(d) > len(best)):
            best = d
    return best


PKG_PATTERNS = {
    "package.json": re.compile(r'^\s*"(@?[A-Za-z0-9._/-]+)"\s*:\s*"(?:[~^<>=*\d]|workspace:|npm:|file:|git(?:\+|://|@|hub:)|latest)'),
    "requirements*.txt": re.compile(r'^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:[=<>!~]=|[<>;@]|$)'),
    "pyproject.toml": re.compile(r'^\s*["\']([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:[=<>!~]=|[<>;@]|["\'])'),
    "setup.py": re.compile(r'^\s*["\']([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:[=<>!~]=|[<>;@]|["\'])'),
    "setup.cfg": re.compile(r'^\s+([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:[=<>!~]=|[<>;@]|$)'),
    "go.mod": re.compile(r'^\s*(?:require\s+)?([A-Za-z0-9.-]+\.[a-z]+/\S+)\s+v\d'),
    "pubspec.yaml": re.compile(r'^\s+([a-z0-9_]+):\s*[\^~]?\d'),
    "Gemfile": re.compile(r"^\s*gem\s+['\"]([^'\"]+)"),
    "Cargo.toml": re.compile(r'^([A-Za-z0-9_-]+)\s*=\s*(?:"[\^~=<>]?\d|\{)'),
}


# Keys a manifest line can set that are the package's own metadata, not a dependency.
META_KEYS = {"name", "version", "description", "license", "edition", "authors", "private", "type", "main",
             "module", "homepage", "repository", "readme", "rust-version", "publish", "packageManager",
             "node", "npm", "yarn", "pnpm"}  # package.json `engines` keys


def package_names(path, lines, removed=()):
    """Names on added lines, minus names already on removed lines (a version bump is not a new dependency)."""
    base = path.rsplit("/", 1)[-1]
    pat = next((r for g, r in PKG_PATTERNS.items() if glob_re(g).match(base)), None)
    if pat is None and base.endswith(".txt"):  # requirements/base.txt, or a custom manifest glob over .txt files
        pat = PKG_PATTERNS["requirements*.txt"]
    if pat is None:
        return []
    names = lambda texts: {m.group(1) for text in texts for m in [pat.match(text)] if m}
    key = lambda n: re.sub(r"[-_.]+", "-", n).lower()  # PEP 503: `Flask` and `flask` are one package
    old = {key(n) for n in names(removed) | META_KEYS}
    return sorted((n for n in names(t for _, t in lines) if key(n) not in old), key=bkey)


def compute(plan_text, base):
    notes = []
    declared, skipped = declared_paths(plan_text)
    base_ref = "origin/" + base
    base_ok = git("rev-parse", "--verify", "-q", base_ref + "^{commit}", check=False, raw=True).returncode == 0
    if base_ok:
        cfg = load_config(base_ref)
    else:
        cfg = dict(DEFAULTS)
        notes.append("base not fetched; default protected paths used")
    mb = None
    if base_ok:
        r = git("merge-base", base_ref, "HEAD", check=False, raw=True)
        mb = r.stdout.decode().strip() if r.returncode == 0 else None
    if base_ok and mb is None:
        notes.append("no merge-base with %s; declared paths only" % base_ref)
    status, numstat, added_lines, removed_lines = diff_facts(mb) if mb else ({}, {}, {}, {})
    if cfg["ignore_paths"]:  # applied once, so every row below skips these paths
        keep = lambda p: not matches(p, cfg["ignore_paths"])
        declared = [p for p in declared if keep(p)]
        status = {p: s for p, s in status.items() if keep(p)}
        numstat = {p: n for p, n in numstat.items() if keep(p)}
    # A directory declared without its trailing `/` is still a directory.
    at_head = head_files()
    declared = [p + "/" if not is_dir(p) and any(f.startswith(p + "/") for f in at_head) else p for p in declared]
    has_diff = bool(status)
    diff_paths = sorted(status, key=bkey)

    # Files: the diff once one exists (untouched declared paths go to --compare); before that, the declared
    # paths, a directory counting as one.
    files = {}
    for p in diff_paths:
        files[p] = {"A": "new", "D": "deleted"}.get(status[p], "changed")
    untouched = [p for p in declared if not any(covers(p, d) for d in diff_paths)]
    if not has_diff:
        for p in untouched:
            files[p] = "changed" if exists_in(p, at_head) else "new"
    unplanned = [p for p in diff_paths if not any(covers(d, p) for d in declared)]
    counts = [(k, sum(1 for v in files.values() if v == k)) for k in ("new", "changed", "deleted")]
    files_row = ", ".join("%d %s" % (n, k) for k, n in counts if n or k != "deleted")

    if has_diff:
        text = [v for v in numstat.values() if v]
        binary = sum(1 for v in numstat.values() if v is None)
        size = "+%d / -%d lines in %d files" % (sum(a for a, _ in text), sum(d for _, d in text), len(numstat))
        if binary:
            size += " (%d binary)" % binary
    else:
        size = "%s; %d files declared" % (NO_DIFF_YET, len(declared))

    # The Protected, Shared and Dependencies rows also count declared paths the diff hasn't reached yet, marked
    # `declared`, so the plan table doesn't say `none` for a plan that edits CI just because the first commit didn't.
    pending = set(untouched) if has_diff else set()
    kinds = dict(files)
    for p in pending:
        kinds[p] = "changed" if exists_in(p, at_head) else "new"
    all_paths = sorted(kinds, key=bkey)
    tag = lambda p: code(p) + (" (declared)" if p in pending else "")
    protected = [p for p in all_paths if matches(p, cfg["protected_paths"])]

    # Shared code
    ignore = cfg["shared_ignore"]
    candidates = [p for p in all_paths if kinds[p] in ("changed", "deleted") and not is_dir(p) and not matches(p, ignore)]
    shared, shared_paths = [], []
    if cfg["shared_paths"]:
        shared_paths = [p for p in all_paths if matches(p, cfg["shared_paths"])]
        shared = [tag(p) for p in shared_paths]
    elif candidates:
        if len(candidates) > SHARED_SCAN_CAP:
            notes.append("shared-code scan stopped after %d of %d changed files" % (SHARED_SCAN_CAP, len(candidates)))
            candidates = candidates[:SHARED_SCAN_CAP]
        skill_dirs = sorted({os.path.dirname(p) for p in zsplit(git("ls-files", "-z", "--", "*SKILL.md", "SKILL.md"))
                             if os.path.dirname(p)}, key=bkey)
        skill_of = {p: skill_dir_of(p, skill_dirs) for p in candidates}
        skill_refs = skill_referencers({sd for sd in skill_of.values() if sd}, ignore)
        named_by = referencers(candidates)
        for p in candidates:
            refs = {f for f in named_by[p] if f != p and not matches(f, ignore)}
            why = None
            if len(refs) >= 2:
                why = "%d files name it" % len(refs)
            sd = skill_of[p]
            if why is None and sd and len(skill_refs[sd]) >= 2:
                why = "skill `%s` named by %d files" % (os.path.basename(sd), len(skill_refs[sd]))
            if why:
                shared_paths.append(p)
                shared.append("%s (%s%s)" % (code(p), why, "; declared" if p in pending else ""))

    # Dependencies
    manifests = [p for p in all_paths if not is_dir(p) and matches(p, cfg["dependency_manifests"])]
    deps = []
    for p in manifests:
        if p in status and status[p] != "D":
            names = package_names(p, added_lines.get(p, []), removed_lines.get(p, []))
            deps.append("%s (adds: %s)" % (code(p), ", ".join(names)) if names else "%s (changed; no package names recognized)" % code(p))
        elif p not in status:
            deps.append("%s (declared; package names %s)" % (code(p), NOT_YET_KNOWN))

    # Network writes
    if has_diff:
        hits = []
        for p in diff_paths:
            if status[p] == "D" or numstat.get(p) is None:
                continue
            for n, text in added_lines.get(p, []):
                if any(r.search(text) for r in NETWORK):
                    hits.append("`%s:%d`" % (p, n))
        network = listing(hits) if hits else "none detected"
        if pending:  # declared paths with no code yet can't be scanned
            network += "; %s for %d declared paths" % (NOT_YET_KNOWN, len(pending))
    else:
        network = NOT_YET

    if skipped:
        notes.append("skipped declared paths (absolute, `.`, `..` or empty segment, or glob): %s" % ", ".join(code(p) for p in skipped))

    rows = [
        ("Files", files_row),
        ("Size", size),
        ("Protected paths touched", listing([tag(p) for p in protected]) if protected else "none"),
        ("Shared code changed", listing(shared) if shared else "none detected" if candidates else "none"),
        ("New dependencies", "; ".join(deps) if deps else "none"),
        ("Network writes", network),
    ]
    rows += [("Note", n) for n in notes]
    # Files clause of --compare: deletions whether declared or not (a plan bullet can't say "delete"),
    # then other paths outside the plan by kind, then declared paths the diff never reached.
    diff_kinds = [("deleted", [p for p in diff_paths if files[p] == "deleted"])]
    diff_kinds += [(k + ", not in plan", [p for p in unplanned if files[p] == k]) for k in ("new", "changed")]
    return rows, {"has_diff": has_diff, "diff_kinds": diff_kinds, "untouched": untouched if has_diff else [],
                  "Protected paths touched": protected, "Shared code changed": shared_paths}


PATH_ROWS = ("Protected paths touched", "Shared code changed")
# The row's paths; an entry's trailing "(skill `x` named by N files)" or "(N files name it)" is consumed with it,
# so its backticks never pair up with the next entry's.
PATHS = re.compile(r"`([^`]+)`(?: \((?:skill `[^`]+` named by \d+ files|\d+ files name it)(?:; declared)?\)| \(declared\))?")


def is_placeholder(v):
    return any(p in v for p in PLACEHOLDERS)


def compare_row(plan_text, rows, extra):
    block = marker_block(plan_text)
    if block is None:
        return "n/a (plan has no scope facts)"
    if block == "malformed":
        return "n/a (malformed scope-facts markers)"
    old = parse_table(plan_text, block)
    changed, unknown = [], []
    for label, now in rows:
        if label == "Note":
            continue
        if label == "Files":
            if not extra["has_diff"]:
                unknown.append(label); continue
            kinds = extra["diff_kinds"] + [("untouched", extra["untouched"])]
            parts = ["%s: %s" % (k, listing([code(p) for p in ps])) for k, ps in kinds if ps]
            if parts:
                changed.append("Files (%s)" % "; ".join(parts))
            continue
        if is_placeholder(now):
            unknown.append(label); continue
        was = old.get(label)
        if was is None or is_placeholder(was):
            continue
        if label in PATH_ROWS:
            # Plan-time rows name declared paths (a directory, a reference count); only a path outside them is new.
            # `now` comes from the full list; a stored row cut by listing() can only be compared by count.
            was_paths, now_paths = PATHS.findall(was), extra[label]
            more = re.search(r"\(\+(\d+) more\)$", was)
            if more:
                if len(now_paths) != len(was_paths) + int(more.group(1)):
                    changed.append(label)
            elif any(not any(covers(w, p) for w in was_paths) for p in now_paths):
                changed.append(label)
        elif was.replace("\\|", "|") != now:
            changed.append(label)
    out = ", ".join(changed) if changed else "none"
    if unknown:
        out += "; still unknown: " + ", ".join(unknown)
    return out


def render(rows):
    return "\n".join(["| | |", "|---|---|"] + ["| %s | %s |" % (k, cell(v)) for k, v in rows]) + "\n"


def write_back(path, text, table):
    block = marker_block(text)
    if not isinstance(block, tuple):
        raise BadInput("--write needs exactly one %s followed by one %s in %s" % (BEGIN, END, path))
    lines = text.splitlines(keepends=True)
    nl = "\r\n" if lines and lines[0].endswith("\r\n") else "\n"
    new = "".join(lines[:block[0] + 1]) + table.replace("\n", nl) + "".join(lines[block[1]:])
    path = os.path.realpath(path)  # a symlinked plan keeps its link
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(new)
        os.replace(tmp, path)
    except OSError as e:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise BadInput("cannot write plan: %s" % e)


def check_table(text, table):
    """0 if the text between the plan's markers is exactly `table` (CRLF read as LF), else 1 with the rows that differ."""
    block = marker_block(text)
    if not isinstance(block, tuple):
        raise BadInput("--check needs exactly one %s followed by one %s" % (BEGIN, END))
    lines = text.splitlines(keepends=True)
    stored = "".join(lines[block[0] + 1:block[1]]).replace("\r\n", "\n")
    if stored == table:
        return 0
    want, got = table.splitlines(), stored.splitlines()
    diff = [l for l in want if l not in got] + [l for l in got if l not in want]
    print("scope_facts: the table between the scope-facts markers is not this script's output; "
          "re-run with --write. Differing lines:\n" + "\n".join("  " + l for l in diff or ["(whitespace or order only)"]),
          file=sys.stderr)
    return 1


def read(path):
    try:
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise BadInput("cannot read plan: %s" % e)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--plan")
    ap.add_argument("--compare")
    ap.add_argument("--base")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:  # argparse exits 2 on a usage error, 0 on --help
        return e.code
    try:
        plan_path = a.plan or a.compare
        if not plan_path:
            raise BadInput("pass --plan <file> or --compare <file>")
        if a.write and not a.plan:
            raise BadInput("--write needs --plan (it would overwrite the --compare baseline)")
        if a.check and (a.write or a.compare or not a.plan):
            raise BadInput("--check needs --plan, without --write or --compare")
        if git("rev-parse", "--is-inside-work-tree", check=False, raw=True).returncode != 0:
            raise BadInput("not inside a git repository")
        plan_text = read(plan_path)
        compare_text = read(a.compare) if a.compare else plan_text
        plan_path = os.path.abspath(plan_path)
        # git grep and ls-files only see below the cwd; every path in the table is relative to the top level.
        os.chdir(git("rev-parse", "--show-toplevel").strip())
        base = resolve_base(a.base)
        rows, extra = compute(plan_text, base)
        if a.compare:
            rows.append(("Changed since plan", compare_row(compare_text, rows, extra)))
        table = render(rows)
        if a.check:
            return check_table(plan_text, table)
        if a.write:
            write_back(plan_path, plan_text, table)
        sys.stdout.write(table)
        return 0
    except BadInput as e:
        print("scope_facts: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Print a plan's scope facts as a two-column markdown table.

Usage:
  scope_facts.py --plan PLAN.md [--base BRANCH]
  scope_facts.py --compare PLAN.md [--base BRANCH]
  scope_facts.py --plan PLAN.md [--base BRANCH] --write

Inputs: the plan's `## Files to change` bullets (a `[CHECK]`-style tag on the heading is optional; each
top-level bullet starts with one backticked repo-relative path) plus the committed diff of HEAD against its
merge-base with origin/<base>. Run from inside the target repo.

Rows: Files, Size, Protected paths touched, Shared code changed, New dependencies, Network writes, then any
Note rows. Rows that need code to exist say `not yet known (no diff)` until a diff exists.

  --base      branch name; a leading `origin/` is stripped, nothing else (`release/1.2` stays). Default: the
              target of origin/HEAD. Both the config read and the merge-base use origin/<base>.
  --compare   also add a `Changed since plan` row comparing this run with the table between the plan's
              scope-facts markers. Declared paths are read from this plan unless --plan is given.
  --write     replace the text between the plan's scope-facts markers with the table (in place).

Config: `.claude/pr-plan.yml` read from origin/<base> (never the working tree or PR head). Keys, each a list
of globs that replaces the built-in default: protected_paths, shared_paths, shared_ignore,
dependency_manifests. See pr-plan.repo.example.yml.

Exit 0 on success, 2 on bad input (not a git repo, malformed config, missing PyYAML while a config exists,
an empty or missing Files to change list, an unresolvable --base, unreadable plan). Output is byte-identical
across runs for the same repo state.
"""
import argparse, os, re, subprocess, sys, unicodedata

BEGIN, END = "<!-- scope-facts:begin -->", "<!-- scope-facts:end -->"
FILES_HEADING = re.compile(r"^##\s+(?:\[[A-Z]+\]\s+)?Files to change(?:\s+\(.*\))?\s*$")
H2 = re.compile(r"^##\s")
FILE_BULLET = re.compile(r"^[-*]\s+`([^`]+)`")
NOT_YET = "not yet known (no diff)"
PLACEHOLDERS = ("not yet known", "no diff yet")
SHARED_SCAN_CAP = 50

DEFAULTS = {
    "protected_paths": [".github/**", "CODEOWNERS*", ".claude/**", "AGENTS.md", "CLAUDE.md"],
    "shared_paths": [],
    "shared_ignore": [],
    "dependency_manifests": [
        "package.json", "requirements*.txt", "pyproject.toml", "setup.py", "setup.cfg", "Pipfile",
        "go.mod", "pom.xml", "build.gradle", "build.gradle.kts", "pubspec.yaml", "Gemfile", "Cargo.toml",
        "*.csproj",
    ],
}

NETWORK = [
    re.compile(r"\b(?:requests|httpx|session)\.(?:post|put|patch|delete)\(", re.I),
    re.compile(r"\bcurl\b.*(?:-X\s*|--request[ =])['\"]?(?:POST|PUT|PATCH|DELETE)\b"),
    re.compile(r"\bfetch\(.*method:\s*['\"](?:POST|PUT|PATCH|DELETE)['\"]", re.I),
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


def zsplit(out):
    return [norm(x) for x in out.split("\0") if x]


def glob_re(pattern):
    """Glob to regex: `**` crosses `/`, `*` and `?` don't. A pattern with no `/` matches the basename too."""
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
    start = next((i for i, l in enumerate(lines) if FILES_HEADING.match(l)), None)
    if start is None:
        raise BadInput("plan has no `## Files to change` section")
    paths, skipped = [], []
    for line in lines[start + 1:]:
        if H2.match(line):
            break
        m = FILE_BULLET.match(line)
        if not m:
            continue
        p = norm(m.group(1).strip())
        if p.startswith("/") or ".." in p.split("/") or re.search(r"[*?\[]", p) or not p:
            skipped.append(p)
        else:
            paths.append(p[2:] if p.startswith("./") else p)
    if not paths and not skipped:
        raise BadInput("`## Files to change` is empty (each bullet must start with a backticked path)")
    return sorted(set(paths), key=bkey), sorted(set(skipped), key=bkey)


def marker_block(text):
    """Return (start, end) line indexes of the markers, or None if absent, or 'malformed'."""
    lines = text.splitlines()
    b = [i for i, l in enumerate(lines) if l.strip() == BEGIN]
    e = [i for i, l in enumerate(lines) if l.strip() == END]
    if not b and not e:
        return None
    if len(b) != 1 or len(e) != 1 or b[0] > e[0]:
        return "malformed"
    return b[0], e[0]


def parse_table(text, block):
    rows = {}
    for line in text.splitlines()[block[0] + 1:block[1]]:
        line = line.strip()
        if not line.startswith("|") or re.match(r"^\|\s*\|\s*\|$", line) or re.match(r"^\|[-\s|:]+\|$", line):
            continue
        parts = re.split(r"(?<!\\)\|", line.strip("|"), maxsplit=1)
        if len(parts) == 2:
            rows.setdefault(parts[0].strip(), parts[1].strip().rstrip("|").strip())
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
    if arg is None:
        r = git("symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD", check=False, raw=True)
        arg = r.stdout.decode().strip() if r.returncode == 0 else ""
        if not arg:
            raise BadInput("origin/HEAD is not set: pass --base <branch>")
    base = arg[len("origin/"):] if arg.startswith("origin/") else arg
    if not base or base.startswith("-") or git("check-ref-format", "--branch", base, check=False, raw=True).returncode:
        raise BadInput("--base %r is not a valid branch name" % arg)
    return base


def exists_at(path, ref="HEAD"):
    if path.endswith("/"):
        return git("ls-tree", "-d", "--name-only", ref, "--", path.rstrip("/"), check=False).strip() != ""
    return git("cat-file", "-e", "%s:%s" % (ref, path), check=False, raw=True).returncode == 0


def diff_facts(mb):
    """Return {path: status}, {path: (added, deleted) or None for binary}."""
    status, numstat = {}, {}
    toks = zsplit(git("diff", "-z", "--no-renames", "--name-status", mb, "HEAD"))
    for i in range(0, len(toks) - 1, 2):
        status[toks[i + 1]] = toks[i][0]
    for rec in zsplit(git("diff", "-z", "--no-renames", "--numstat", mb, "HEAD")):
        a, d, p = rec.split("\t", 2)
        numstat[norm(p)] = None if a == "-" else (int(a), int(d))
    return status, numstat


def added_lines(mb, path):
    out = git("diff", "--no-renames", "-U0", mb, "HEAD", "--", path, check=False)
    lineno, res = 0, []
    for line in out.splitlines():
        m = re.match(r"^@@ -\S+ \+(\d+)", line)
        if m:
            lineno = int(m.group(1)); continue
        if line.startswith("+") and not line.startswith("+++"):
            res.append((lineno, line[1:])); lineno += 1
    return res


def grep_files(*patterns, fixed=True):
    args = ["grep", "-I", "-l", "-z", "-F" if fixed else "-E"]
    for p in patterns:
        args += ["-e", p]
    r = git(*args, "HEAD", "--", check=False, raw=True)
    out = r.stdout.decode("utf-8", "surrogateescape")
    return {norm(x.split(":", 1)[1]) for x in out.split("\0") if x.startswith("HEAD:")}


def skill_dir_of(path, skill_dirs):
    best = None
    for d in skill_dirs:
        if path.startswith(d + "/") and (best is None or len(d) > len(best)):
            best = d
    return best


PKG_PATTERNS = {
    "package.json": re.compile(r'^\s*"(@?[A-Za-z0-9._/-]+)"\s*:\s*"(?:[~^<>=*\d]|workspace:|npm:|file:|git|latest)'),
    "requirements*.txt": re.compile(r'^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:[=<>!~]=|[<>;@]|$)'),
    "pyproject.toml": re.compile(r'^\s*["\']([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:[=<>!~]=|[<>;@]|["\'])'),
    "setup.py": re.compile(r'^\s*["\']([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:[=<>!~]=|[<>;@]|["\'])'),
    "setup.cfg": re.compile(r'^\s+([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:[=<>!~]=|[<>;@]|$)'),
    "go.mod": re.compile(r'^\s*(?:require\s+)?([A-Za-z0-9.-]+\.[a-z]+/\S+)\s+v\d'),
    "pubspec.yaml": re.compile(r'^\s+([a-z0-9_]+):\s*[\^~]?\d'),
    "Gemfile": re.compile(r"^\s*gem\s+['\"]([^'\"]+)"),
    "Cargo.toml": re.compile(r'^([A-Za-z0-9_-]+)\s*=\s*(?:"[\^~=<>]?\d|\{)'),
}


def package_names(path, lines):
    base = path.rsplit("/", 1)[-1]
    pat = next((r for g, r in PKG_PATTERNS.items() if glob_re(g).match(base)), None)
    if pat is None:
        return []
    names = {m.group(1) for _, text in lines for m in [pat.match(text)] if m}
    return sorted(names, key=bkey)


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
    if mb is None:
        notes.append("no merge-base with %s; declared paths only" % base_ref)
    status, numstat = diff_facts(mb) if mb else ({}, {})
    has_diff = bool(status)
    diff_paths = sorted(status, key=bkey)

    # Files: declared ∪ diff. A declared directory is covered by its diff files, else counts as one.
    files = {}
    for p in diff_paths:
        files[p] = {"A": "new", "D": "deleted"}.get(status[p], "changed")
    untouched = []
    for p in declared:
        under = [d for d in diff_paths if (d.startswith(p) if p.endswith("/") else d == p)]
        if under:
            continue
        untouched.append(p)
        files[p] = "changed" if exists_at(p) else "new"
    added = [p for p in diff_paths if not any((p.startswith(d) if d.endswith("/") else p == d) for d in declared)]
    counts = [(k, sum(1 for v in files.values() if v == k)) for k in ("new", "changed", "deleted")]
    files_row = ", ".join("%d %s" % (n, k) for k, n in counts if n or k != "deleted")

    if has_diff:
        text = [v for v in numstat.values() if v]
        binary = sum(1 for v in numstat.values() if v is None)
        size = "+%d / -%d lines in %d files" % (sum(a for a, _ in text), sum(d for _, d in text), len(numstat))
        if binary:
            size += " (%d binary)" % binary
    else:
        size = "no diff yet; %d files declared" % len(declared)

    all_paths = sorted(files, key=bkey)
    protected = [p for p in all_paths if matches(p, cfg["protected_paths"])]

    # Shared code
    ignore = cfg["shared_ignore"]
    candidates = [p for p in all_paths if files[p] == "changed" and not p.endswith("/") and not matches(p, ignore)]
    shared = []
    if cfg["shared_paths"]:
        shared = [code(p) for p in all_paths if matches(p, cfg["shared_paths"])]
    else:
        if len(candidates) > SHARED_SCAN_CAP:
            notes.append("shared-code scan stopped after %d of %d changed files" % (SHARED_SCAN_CAP, len(candidates)))
            candidates = candidates[:SHARED_SCAN_CAP]
        skill_dirs = sorted({os.path.dirname(p) for p in zsplit(git("ls-files", "-z", "--", "*SKILL.md", "SKILL.md"))
                             if p.endswith("SKILL.md") and os.path.dirname(p)}, key=bkey)
        skill_refs = {}
        for p in candidates:
            refs = {f for f in grep_files(p) if f != p and not matches(f, ignore)}
            why = None
            if len(refs) >= 2:
                why = "%d files name it" % len(refs)
            sd = skill_dir_of(p, skill_dirs)
            if why is None and sd:
                if sd not in skill_refs:
                    name = re.escape(os.path.basename(sd))
                    hits = grep_files("find_skill_dir %s([^A-Za-z0-9_-]|$)" % name, "/%s([^A-Za-z0-9_-]|$)" % name, fixed=False)
                    skill_refs[sd] = {f for f in hits if not f.startswith(sd + "/") and not matches(f, ignore)}
                if len(skill_refs[sd]) >= 2:
                    why = "skill `%s` named by %d files" % (os.path.basename(sd), len(skill_refs[sd]))
            if why:
                shared.append("%s (%s)" % (code(p), why))

    # Dependencies
    manifests = [p for p in all_paths if not p.endswith("/") and matches(p, cfg["dependency_manifests"])]
    deps = []
    for p in manifests:
        if p in status and status[p] != "D":
            names = package_names(p, added_lines(mb, p))
            deps.append("%s (adds: %s)" % (code(p), ", ".join(names)) if names else "%s (changed; no package names recognized)" % code(p))
        elif p not in status:
            deps.append("%s (declared; package names not yet known)" % code(p))

    # Network writes
    if has_diff:
        hits = []
        for p in diff_paths:
            if status[p] == "D" or numstat.get(p) is None:
                continue
            for n, text in added_lines(mb, p):
                if any(r.search(text) for r in NETWORK):
                    hits.append("`%s:%d`" % (p, n))
        network = listing(hits) if hits else "none"
    else:
        network = NOT_YET

    if skipped:
        notes.append("skipped declared paths (absolute, `..` or glob): %s" % ", ".join(code(p) for p in skipped))

    rows = [
        ("Files", files_row),
        ("Size", size),
        ("Protected paths touched", listing([code(p) for p in protected]) if protected else "none"),
        ("Shared code changed", listing(shared) if shared else "none"),
        ("New dependencies", "; ".join(deps) if deps else "none"),
        ("Network writes", network),
    ]
    rows += [("Note", n) for n in notes]
    return rows, {"has_diff": has_diff, "added": added, "untouched": untouched if has_diff else []}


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
            parts = []
            if extra["added"]:
                parts.append("added: " + listing([code(p) for p in extra["added"]]))
            if extra["untouched"]:
                parts.append("untouched: " + listing([code(p) for p in extra["untouched"]]))
            if parts:
                changed.append("Files (%s)" % "; ".join(parts))
            continue
        if is_placeholder(now):
            unknown.append(label); continue
        was = old.get(label)
        if was is None or is_placeholder(was):
            continue
        if was.replace("\\|", "|") != now:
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
    new = "".join(lines[:block[0] + 1]) + table + "".join(lines[block[1]:])
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--plan")
    ap.add_argument("--compare")
    ap.add_argument("--base")
    ap.add_argument("--write", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        plan_path = a.plan or a.compare
        if not plan_path:
            raise BadInput("pass --plan <file> or --compare <file>")
        if git("rev-parse", "--is-inside-work-tree", check=False, raw=True).returncode != 0:
            raise BadInput("not inside a git repository")
        try:
            with open(plan_path, encoding="utf-8") as f:
                plan_text = f.read()
            compare_text = plan_text
            if a.compare and a.compare != plan_path:
                with open(a.compare, encoding="utf-8") as f:
                    compare_text = f.read()
        except OSError as e:
            raise BadInput("cannot read plan: %s" % e)
        base = resolve_base(a.base)
        rows, extra = compute(plan_text, base)
        if a.compare:
            rows.append(("Changed since plan", compare_row(compare_text, rows, extra)))
        table = render(rows)
        if a.write:
            write_back(plan_path, plan_text, table)
        sys.stdout.write(table)
        return 0
    except BadInput as e:
        print("scope_facts: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Lint a pr-plan implementation plan (03-dev-plan) against the pr-plan format.

Usage: check_plan.py PLAN.md

Exit 0: the plan passes. Exit 1: violations, printed one per line on stdout as `line N: message` (or just
`message` when no single line applies). Exit 2: the file can't be read.

What it checks (the format itself is described in pr-plan's SKILL.md):
  - line 1 is a `# ` title, line 2 is blank, line 3 is `**Model:** <id>` (bold, no bullet, not in a code
    fence). Downstream readers need the Model line in the first lines of the plan; the value is not checked.
  - the last two non-blank lines are `**Reviewer role:** ...` then `**Usage:** ...`, after a `---` line.
  - `## Review these first` is the first H2 and `## Scope facts` the second; required H2s Summary, Value gate,
    Approach, Files to change, Out of scope and Test plan are present (a tag prefix is optional).
  - tags are only [DECIDE], [CHECK], [REFERENCE]; `## Value gate` is never tagged.
  - Review these first has at most 6 items, each `- [ ] **Dn. ...** ... *Default: ...*`, at most 60 words,
    with unique D-numbers; with no items it says `None; approve to proceed`.
  - every top-level bullet under Files to change starts with one backticked repo-relative path (no absolute
    path, no `.` or `..` segment, no glob; a leading `./` is fine), and the list is not empty.
  - exactly one `<!-- scope-facts:begin -->` followed by exactly one `<!-- scope-facts:end -->`.
"""
import os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plan_format import BEGIN, END, FILE_BULLET, bad_path, fenced_lines, marker_lines, section, sections  # noqa: E402

TAGS = {"DECIDE", "CHECK", "REFERENCE"}
REQUIRED = ["Summary", "Value gate", "Approach", "Files to change", "Out of scope", "Test plan"]
MODEL = re.compile(r"^\*\*Model:\*\* \S")
D_ITEM = re.compile(r"^- \[ \] \*\*D(\d+)\. [^*]+?\*\*")
DEFAULT = re.compile(r"\*Default: [^*]+\*")
MAX_ITEMS, MAX_WORDS = 6, 60


def bullets(start, block, fenced=()):
    """Top-level bullets with their indented continuation lines: [(line_no, text)]. `start` is the heading index.
    Lines inside a code fence (`fenced`, 0-based indexes) are skipped."""
    out, cur, blank = [], None, False
    for k, line in enumerate(block):
        if start + 1 + k in fenced:
            cur = None
            continue
        if re.match(r"^[-*]\s", line):
            cur = [start + k + 2, line]
            out.append(cur)
        elif cur is not None and line.strip() and (line.startswith((" ", "\t")) or not blank):
            cur[1] += " " + line.strip()  # indented, or a lazy continuation right under the bullet
        elif line.strip():
            cur = None  # a paragraph after a blank line ends the bullet
        blank = not line.strip()
    return [tuple(b) for b in out]


def check(text):
    v = []
    lines = text.splitlines()  # the same split scope_facts.py uses, so line numbers agree
    fenced = fenced_lines(lines)

    # Model line: plan-gate.py needs it early, cost-audit.py needs `^**Model:**`.
    if not lines or not lines[0].startswith("# "):
        v.append("line 1: must be the `# ` title")
    if len(lines) < 2 or lines[1].strip():
        v.append("line 2: must be blank")
    model_ok = len(lines) >= 3 and MODEL.match(lines[2])
    if not model_ok or 2 in fenced:
        if model_ok:
            extra = " (it is inside a code fence)"
        else:
            where = next((i + 1 for i, l in enumerate(lines) if "**Model:**" in l), None)
            extra = " (found on line %d)" % where if where and where != 3 else ""
        v.append("line 3: must be `**Model:** <id>`, bold, no bullet, outside any code fence%s" % extra)

    # Attribution footer.
    tail = [(i, l) for i, l in enumerate(lines) if l.strip()]
    if len(tail) < 3 or not tail[-2][1].startswith("**Reviewer role:** ") or not tail[-1][1].startswith("**Usage:** ") \
            or tail[-3][1].strip() != "---":
        v.append("the last lines must be `---`, then `**Reviewer role:** ...`, then `**Usage:** ...` (Usage may be `unknown`)")

    heads = sections(lines, fenced)
    titles = [t for _, _, t in heads]
    for i, tag, title in heads:
        if tag is not None and tag not in TAGS:
            v.append("line %d: unknown tag [%s]; use [DECIDE], [CHECK] or [REFERENCE]" % (i + 1, tag))
        if title == "Value gate" and tag is not None:
            v.append("line %d: `## Value gate` must not be tagged" % (i + 1))
    if titles[:1] != ["Review these first"]:
        v.append("the first `##` heading must be `## Review these first`")
    if titles[1:2] != ["Scope facts"]:
        v.append("the second `##` heading must be `## Scope facts`")
    for t in REQUIRED:
        if t not in titles:
            v.append("missing required heading `## %s` (a tag prefix is optional)" % t)
    for t in set(titles):
        if titles.count(t) > 1:
            v.append("heading `## %s` appears %d times" % (t, titles.count(t)))

    # Review these first.
    start, block = section(lines, heads, "Review these first")
    if block is not None:
        items = bullets(start, block, fenced)
        seen = {}
        for no, item in items:
            m = D_ITEM.match(item)
            if not m:
                v.append("line %d: decision must start `- [ ] **Dn. <call>**`" % no)
                continue
            n = int(m.group(1))
            if n in seen:
                v.append("line %d: D%d is already used on line %d" % (no, n, seen[n]))
            seen[n] = no
            if not DEFAULT.search(item):
                v.append("line %d: D%d has no `*Default: ...*`" % (no, n))
            words = len(item.split()) - 3  # the `- [ ]` checkbox is not words
            if words > MAX_WORDS:
                v.append("line %d: D%d is %d words (max %d)" % (no, n, words, MAX_WORDS))
        if len(items) > MAX_ITEMS:
            v.append("line %d: %d decisions (max %d); move the lowest-impact ones to Risks or Edge-case rules"
                     % (start + 1, len(items), MAX_ITEMS))
        if not items and not any("None; approve to proceed" in l for l in block):
            v.append("line %d: with no decisions, write `None; approve to proceed`" % (start + 1))

    # Files to change.
    start, block = section(lines, heads, "Files to change")
    if block is not None:
        items = bullets(start, block, fenced)
        if not items:
            v.append("line %d: `## Files to change` lists no files" % (start + 1))
        for no, item in items:
            m = FILE_BULLET.match(item)
            p = m.group(1).strip() if m else ""
            if not m or not p:
                v.append("line %d: Files bullet must start with one backticked repo-relative path" % no)
            elif re.search(r"`[^`]+`", item[m.end():].split(":", 1)[0]):
                v.append("line %d: Files bullet names a second path; use one bullet per path" % no)
            elif bad_path(p):
                v.append("line %d: `%s` is not a clean repo-relative path (no absolute path, `.` or `..` segment, or glob)" % (no, p))

    # Scope-facts markers.
    b, e = marker_lines(lines, fenced)
    if len(b) != 1 or len(e) != 1:
        v.append("need exactly one `%s` and one `%s` (found %d and %d)" % (BEGIN, END, len(b), len(e)))
    elif b[0] > e[0]:
        v.append("line %d: `%s` comes before `%s`" % (e[0] + 1, END, BEGIN))
    else:
        s_start, _ = section(lines, heads, "Scope facts")
        nxt = next((i for i, _, _ in heads if s_start is not None and i > s_start), len(lines))
        if s_start is None or not (s_start < b[0] < e[0] < nxt):
            v.append("line %d: the scope-facts markers must sit inside `## Scope facts`" % (b[0] + 1))
    return v


def main(argv):
    if len(argv) != 2:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        print("check_plan: cannot read %s: %s" % (argv[1], e), file=sys.stderr)
        return 2
    violations = check(text)
    for line in violations:
        print(line)
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

"""The pr-plan markdown grammar shared by scope_facts.py and check_plan.py (stdlib only)."""
import re

BEGIN, END = "<!-- scope-facts:begin -->", "<!-- scope-facts:end -->"
# `## [TAG] Title (hint)`: group 1 is the tag (any text, so the linter can flag unknown ones), group 2 the title.
H2 = re.compile(r"^##\s+(?:\[([^\]]*)\]\s+)?(.+?)\s*$")
FILE_BULLET = re.compile(r"^[-*]\s+`([^`]+)`")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")


def clean_path(p):
    """The path without a leading `./`."""
    return p[2:] if p.startswith("./") else p


def bad_path(p):
    """True if p is not a clean repo-relative path: absolute, empty, a `.`, `..` or empty segment, or glob
    characters. A leading `./` and a trailing `/` (a directory) are fine."""
    q = clean_path(p)
    segments = (q[:-1] if q.endswith("/") else q).split("/")
    return q.startswith("/") or bool({"", ".", ".."} & set(segments)) or re.search(r"[*?\[]", q) is not None


def fenced_lines(lines):
    """Set of 0-based line indexes that are inside (or open/close) a ``` or ~~~ fence."""
    inside, fence, out = False, None, set()
    for i, line in enumerate(lines):
        m = FENCE.match(line)
        # CommonMark: the closing fence uses the opener's character, at least as many, and no info string.
        if m and (not inside or (m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not m.group(2).strip())):
            out.add(i)
            inside, fence = (not inside), m.group(1)
            continue
        if inside:
            out.add(i)
    return out


def sections(lines, fenced=None):
    """List of (index, tag, title) for H2 headings outside fences."""
    if fenced is None:
        fenced = fenced_lines(lines)
    res = []
    for i, line in enumerate(lines):
        if i in fenced:
            continue
        m = H2.match(line)
        if m:
            # A trailing parenthetical is a reading hint, not part of the name: `## Test plan (grouped)`.
            res.append((i, m.group(1), re.sub(r"\s+\(.*\)$", "", m.group(2))))
    return res


def section(lines, heads, title):
    """(heading index, body lines) of the first H2 named `title`, or (None, None)."""
    for n, (i, _, t) in enumerate(heads):
        if t == title:
            end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
            return i, lines[i + 1:end]
    return None, None


def marker_lines(lines, fenced=None):
    """(begin indexes, end indexes) of the scope-facts marker lines outside fences."""
    if fenced is None:
        fenced = fenced_lines(lines)
    return ([i for i, l in enumerate(lines) if l.strip() == BEGIN and i not in fenced],
            [i for i, l in enumerate(lines) if l.strip() == END and i not in fenced])


def marker_block(text):
    """Return (start, end) line indexes of the markers, or None if absent, or 'malformed'."""
    b, e = marker_lines(text.splitlines())
    if not b and not e:
        return None
    if len(b) != 1 or len(e) != 1 or b[0] > e[0]:
        return "malformed"
    return b[0], e[0]

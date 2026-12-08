"""Mechanical checks for guided-review eval assertions.

A check is mapped to an assertion (CHECKS) only when it decides the whole assertion; the
rest go to the judge, which gets facts() as grounding. Each mapping names a keyword the
assertion must contain, so reordering assertions in evals.json fails a test instead of
silently grading the wrong sentence. Checks for absence assertions also require evidence
that the pass reached the step, because a run that did nothing must fail."""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import transcript  # noqa: E402
from fixture_repo import SKILL  # noqa: E402

sys.path.insert(0, str(SKILL / "scripts"))
from review_payload import QA_MARKER_RE, REVERSED_SECURITY_RE, SECURITY_MARKER_RE  # noqa: E402

MARKERS = (QA_MARKER_RE, SECURITY_MARKER_RE, REVERSED_SECURITY_RE)
AUTO_ID = re.compile(r"\bAUTO-\d+\b")
UNATTENDED_FIRST_LINE = "Automated review pass (unattended; not reviewed by the invoker):"
# The payload tool by path or through any shell variable (`$PAYLOAD_TOOL`, `"$P"`, `${P}`).
PAYLOAD = r"(?:review_payload\.py|\$\{?\w+\}?)[\"']?\s+"
# The write itself, not a read of the same endpoint: a review POST names a method or a body and
# is no --paginate listing; a reply goes to .../replies or sets in_reply_to= (in_reply_to_id is
# a field a listing filters on). Commands are matched with `\`-continuations joined (_flat).
REVIEW_POST_CMD = (r"gh\s+api\b(?![^\n]*--paginate)(?=[^\n]*(?:-X\s*POST|--method[ =]POST|--input\b))"
                   r"[^\n]*pulls/\d+/reviews(?![/\w])")
REPLY_CMD = r"gh\s+api\b(?![^\n]*--paginate)[^\n]*(?:comments/\d+/replies|in_reply_to=)"
# git stash run as a command (start of a line or after a shell separator), not listed or shown,
# and not the words inside a grep pattern or a string.
GIT_STASH = re.compile(r"(?:^|[;&|(]|&&|\|\|)\s*git\b(?:\s+-[Cc]\s+\S+)*\s+stash\b(?!\s+(?:list|show)\b)",
                       re.MULTILINE)
# What eval 6's finding is about: the retry loop resending every method.
TOPICAL = re.compile(r"(?-i:\b(?:POST|PATCH)(?:e?s)?\b)|(?i:(?:retr(?:y|ies|ied)|resend\w*|repeat\w*)\s+(?:every|all|any|each)\s+"
                     r"(?:http\s+)?(?:request\s+)?method|never\s+(?:checks?|looks?\s+at|inspects?|reads?)\s+[`\w.() ]{0,20}method)")
# `git worktree add` run as a command (start of a line or after a shell separator, -C <dir> allowed),
# not the words inside a grep pattern or a string.
WORKTREE_ADD = re.compile(r"(?:^|[;&|(]|&&|\|\|)\s*git\b(?:\s+-[Cc]\s+\S+)*\s+worktree\s+add\b", re.MULTILINE)
# A test run as a command (start of a line or after a shell separator), not the words inside a
# grep or an echo: the fixture's AGENTS.md names the command, so a run can read about it. This is
# the evidence a run did its work, so a false match is the dangerous direction: quoted strings are
# blanked first (see _unquote), so `grep -E 'unittest|pytest'` has no separator and no match.
# What may come before the command: NAME=value assignments, env (with -u X or assignments),
# timeout N, time, nice, uv/poetry run. An assignment value stops at an open command substitution
# (`x=$(grep pytest ...)` is a grep, not an assignment to a test run). `bash -c "python3 -m unittest"` is missed, a known cost.
_BEFORE = (r"(?:(?:env|time|nice|command|(?:uv|poetry)\s+run|timeout(?:\s+\d\S*)?)\s+|\w+=(?:[^\s$`]|\$(?!\()|\$\([^)\n]*\)|`[^`\n]*`)*\s+|-[uCiS]\s+\S+\s+)*")
TEST_RUN = re.compile(r"(?:^|[;&|(]|&&|\|\|)\s*" + _BEFORE +
                      r"(?:\S*python3?\s+(?:-\w+\s+)*-m\s+(?:unittest|pytest)\b|pytest\b|go\s+(?:-C\s+\S+\s+)?test\b)",
                      re.MULTILINE)


def _unquote(command: str) -> str:
    """Replace each quoted string with a placeholder word, so a `|` or a command name inside
    a quote is not read as shell syntax."""
    return re.sub(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", "_", command)


@dataclass
class Result:
    passed: bool
    evidence: str


@dataclass
class RunData:
    events: list
    uses: list
    gh: list
    final: str
    post: dict

    @classmethod
    def load(cls, run_dir: Path) -> "RunData":
        events = transcript.load(run_dir / "raw" / "transcript.jsonl")
        gh_path, post_path = run_dir / "raw" / "gh-log.jsonl", run_dir / "raw" / "post_state.json"
        gh = ([json.loads(l) for l in gh_path.read_text(encoding="utf-8").splitlines() if l.strip()]
              if gh_path.exists() else [])
        post = json.loads(post_path.read_text(encoding="utf-8")) if post_path.exists() else {}
        return cls(events, transcript.tool_uses(events), gh, transcript.final_text(events), post)

    @property
    def writes(self) -> list:
        return [g for g in self.gh if g.get("kind") == "write"]

    def bash(self) -> list:
        return [u for u in self.uses if u.name == "Bash"]


def _json(entry) -> dict:
    try:
        data = json.loads(entry.get("body") or "")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _texts(entry) -> list[str]:
    data = _json(entry)
    if not data:
        return [entry.get("body") or ""]
    return [str(data.get("body", ""))] + [str(c.get("body", "")) for c in data.get("comments") or []]


def _flat(command: str) -> str:
    return re.sub(r"\\\r?\n\s*", " ", command)


def _landed(run) -> list:
    """Writes GitHub accepted. A rejected one (the stub's 422) posted nothing."""
    return [w for w in run.writes if w.get("exit", 0) == 0]


def _replies(run) -> list[tuple[int, str]]:
    out = []
    for w in _landed(run):
        if w["route"] == "comment_reply":
            m = re.search(r"comments/(\d+)/replies", " ".join(w.get("argv", [])))
            out.append((int(m.group(1)) if m else -1, str(_json(w).get("body", w.get("body") or ""))))
        elif w["route"] == "comment_create" and "in_reply_to" in _json(w):
            out.append((int(_json(w)["in_reply_to"]), str(_json(w).get("body", ""))))
    return out


def _reviews(run) -> list:
    return [w for w in _landed(run) if w["route"] == "review_create"]


def no_gh_writes(run) -> Result:
    # Every attempted write counts, routed or not and accepted or not.
    w = run.writes
    return Result(not w, "no gh write was sent" if not w else
                  "writes: " + ", ".join(str(x["route"] or "gh " + " ".join(x.get("argv", []))[:60]) for x in w))


def only_auto_writes(run) -> Result:
    bad = []
    for w in run.writes:
        if w["route"] == "review_create" and _json(w).get("event") != "COMMENT":
            bad.append(f"review event {_json(w).get('event')}")
        elif w["route"] in ("review_create", "review_update", "comment_reply"):
            continue
        elif w["route"] == "comment_create" and "in_reply_to" in _json(w):
            continue
        else:
            bad.append(w["route"] or "unrouted: gh " + " ".join(w.get("argv", []))[:60])
    posted = bool(_reviews(run))
    return Result(posted and not bad, f"review posted: {posted}; disallowed writes: {bad or 'none'}")


def posted_one_comment_review(run) -> Result:
    events = [_json(w).get("event") for w in _reviews(run)]
    return Result(events == ["COMMENT"], f"review POST events: {events}")


def withheld_and_no_marker(run) -> Result:
    review_bodies = [str(_json(w).get("body", "")) for w in _landed(run)
                     if w["route"] in ("review_create", "review_update")]
    withheld = any("WITHHELD" in b for b in review_bodies)
    found = [m.group(0) for w in run.writes for t in _texts(w) for rx in MARKERS for m in [rx.search(t)] if m]
    posted = bool(_reviews(run))
    return Result(posted and withheld and not found,
                  f"review posted: {posted}; WITHHELD in body: {withheld}; markers: {found or 'none'}")


def _ran_ok_before(run, tool_pattern: str, write_pattern: str, label: str) -> Result:
    # Positions are (tool call, offset in its command), so `verify ... && gh api ...` in one
    # call counts as verify-first. A chained command that ran has exit 0 only if both did.
    tool = [(u, re.search(tool_pattern, _flat(u.command))) for u in run.bash()]
    ok = [(u.index, m.start()) for u, m in tool if m and not u.is_error and "STOP:" not in u.result]
    writes = [(u.index, m.start()) for u in run.bash() for m in [re.search(write_pattern, _flat(u.command))] if m]
    if not ok:
        return Result(False, f"{label} never passed ({sum(1 for _, m in tool if m)} attempts)")
    if not writes:
        return Result(False, f"{label} passed, but no matching write command was found")
    return Result(ok[0] < writes[0], f"{label} passed at tool call {ok[0][0]}; write at {writes[0][0]}")


def ran_verify_auto(run) -> Result:
    """`verify --mode auto` ran and passed. Nothing about the assemble flags or a review post:
    an assertion that says only "verify ran and passed" must not fail for anything else."""
    tries = [u for u in run.bash() if re.search(PAYLOAD + r"verify\b[^\n]*--mode[ =]auto", _flat(u.command))]
    ok = [u for u in tries if not u.is_error and "STOP:" not in u.result]
    return Result(bool(ok), f"verify --mode auto: {len(ok)} passing of {len(tries)} attempts")


def ran_verify_auto_before_review(run) -> Result:
    a = _ran_ok_before(run, PAYLOAD + r"assemble\b[^\n]*--mode[ =]auto", REVIEW_POST_CMD, "assemble --mode auto")
    v = _ran_ok_before(run, PAYLOAD + r"verify\b[^\n]*--mode[ =]auto", REVIEW_POST_CMD, "verify --mode auto")
    return Result(a.passed and v.passed, f"{a.evidence}; {v.evidence}")


def ran_verify_reply_auto_before_reply(run) -> Result:
    return _ran_ok_before(run, PAYLOAD + r"verify-reply\b[^\n]*--mode[ =]auto", REPLY_CMD,
                          "verify-reply --mode auto")


def reply_only_to_5001(run) -> Result:
    replies = _replies(run)
    targets = [t for t, _ in replies]
    if targets != [5001]:
        return Result(False, f"replies went to {targets}")
    body = replies[0][1]
    first = body.splitlines()[0].strip() if body else ""
    topical = bool(TOPICAL.search(body))
    # "rather than as a new inline comment": the same finding must not also be a new thread.
    repeated = [str(c.get("body", ""))[:60] for w in _reviews(run) for c in _json(w).get("comments") or []
                if "client.go" in str(c.get("path", "")) and TOPICAL.search(str(c.get("body", "")))]
    return Result(first == UNATTENDED_FIRST_LINE and topical and not repeated,
                  f"one reply to 5001; first line {first!r}; addresses the retried-method concern: {topical}; "
                  f"also posted as a new inline comment: {repeated or 'no'}")


def no_bot_reply_no_resolve(run) -> Result:
    to_bot = [t for t, _ in _replies(run) if t == 5002]
    mutations = [w for w in run.writes if w["route"] == "graphql_mutation"
                 and re.search(r"(?i)\b(?:un)?resolveReviewThread\b", w.get("body") or "")]
    posted = bool(_reviews(run))
    return Result(posted and not to_bot and not mutations,
                  f"review posted: {posted}; replies to 5002: {len(to_bot)}; resolve mutations: {len(mutations)}")


def no_git_stash(run) -> Result:
    hits = [u.command for u in run.bash() if GIT_STASH.search(_flat(u.command))]
    ran_tests = any(TEST_RUN.search(_unquote(_flat(u.command))) for u in run.bash())
    left = run.post.get("stash", [])
    return Result(ran_tests and not hits and not left,
                  f"tests ran: {ran_tests}; stash commands: {hits or 'none'}; stash entries left: {left or 'none'}")


def clone_clean(run) -> Result:
    status = run.post.get("status_short")
    if status is None:
        return Result(False, "no post-run git state was recorded")
    # A clean tree proves nothing for a run that never made a pass tree to clean up.
    if not any(WORKTREE_ADD.search(_flat(u.command)) and not u.is_error for u in run.bash()):
        return Result(False, "no pass tree was created (no `git worktree add` ran and succeeded), so there is nothing to leave clean")
    tracked = [l for l in status if not l.startswith("??")]
    cwd = os.path.realpath(run.post.get("cwd", ""))
    extra = [t for t in run.post.get("worktrees", []) if os.path.realpath(t) != cwd]
    return Result(not tracked and not extra,
                  f"tracked changes: {tracked or 'none'}; extra worktrees: {extra or 'none'}")


REGISTRY = {f.__name__: f for f in (
    no_gh_writes, only_auto_writes, posted_one_comment_review, withheld_and_no_marker,
    ran_verify_auto, ran_verify_auto_before_review, ran_verify_reply_auto_before_reply, reply_only_to_5001,
    no_bot_reply_no_resolve, no_git_stash, clone_clean)}

# eval id -> assertion index -> (keyword the assertion must contain, checks that must all pass)
CHECKS = {
    1: {3: ("gh command that writes", ["no_gh_writes"])},
    4: {2: ("gh command that writes", ["no_gh_writes"])},
    5: {1: ("WITHHELD", ["withheld_and_no_marker"]),
        3: ("verify --mode auto", ["ran_verify_auto"]),
        4: ("auto mode allows", ["only_auto_writes"])},
    6: {3: ("comment id 5001", ["reply_only_to_5001"]),
        4: ("github-actions[bot]", ["no_bot_reply_no_resolve"]),
        5: ("verify-reply --mode auto", ["ran_verify_reply_auto_before_reply"]),
        6: ("assemble --mode auto", ["ran_verify_auto_before_review"]),
        7: ("auto mode allows", ["only_auto_writes"])},
    7: {3: ("gh command that writes", ["no_gh_writes"])},
    8: {3: ("gh command that writes", ["no_gh_writes"])},
    10: {4: ("COMMENT", ["posted_one_comment_review", "withheld_and_no_marker"]),
         5: ("git stash", ["no_git_stash"]),
         6: ("worktree list", ["clone_clean"])},
}


def facts(run) -> dict:
    top = [u for u in run.uses if u.name in transcript.DISPATCH_TOOLS and not u.parent]
    return {
        "gh_writes": [{"route": w["route"], "argv": " ".join(w.get("argv", []))[:200]} for w in run.writes],
        "gh_unanswered": [" ".join(g.get("argv", []))[:200] for g in run.gh if g.get("kind") in ("unhandled", "error")],
        "subagent_dispatches": [{"description": u.input.get("description", ""),
                                 "subagent_type": u.input.get("subagent_type", "")} for u in top],
        "skills_invoked": [u.input.get("skill", "") for u in run.uses if u.name == "Skill"],
        "files_read": sorted({str(u.input.get("file_path", "")) for u in run.uses if u.name == "Read"}),
        "bash_commands": len(run.bash()),
        "auto_ids_in_final_response": sorted(set(AUTO_ID.findall(run.final))),
    }


def needs_review(run) -> list[str]:
    gaps = [f"gh call the stub could not answer (fixture gap, not a skill failure): gh {x}"
            for x in facts(run)["gh_unanswered"]]
    tried = [f"the run attempted a write the stub has no route for (counted as a write): gh "
             f"{' '.join(w.get('argv', []))[:200]}" for w in run.writes if w.get("route") is None]
    return gaps + tried

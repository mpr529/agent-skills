"""Tests for ``approve_dart_to_ts_plan`` (the human approval command).

Approval is the safety property the whole methodology rests on, so these tests
are mostly about refusing. The command must not approve a plan that has not been
reviewed, that changed after review, that still has open findings, or that is
not itself complete.

The override path matters too: a human who disagrees with a finding records that
decision in their own commit, rather than the agent recording it for them.
"""

import re
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import approve_dart_to_ts_plan as approve  # noqa: E402
import campaign_decisions  # noqa: E402
import campaign_review  # noqa: E402
import validate_dart_to_ts_campaign as validator  # noqa: E402
from campaign_text import field  # noqa: E402

CAMPAIGN_RELPATH = ".agents/work/items/dart-to-typescript/widgets"

WORK = """# Convert widgets

**Directed by:** `octocat`

## Goal
Move widgets to TypeScript.
## Boundaries
Candidate only.
## Prerequisite status
Complete.
## Human completion criteria
Approved.
"""

PLAN_HEADINGS = [
    "Plan at a glance",
    "Guidance",
    "Boundaries",
    "Source behavior and API dispositions",
    "Target decisions",
    "Lifecycle ownership",
    "Shared-infrastructure exceptions",
    "Ordered slices",
    "Exact acceptance",
    "Risks",
    "Approval",
    "Amendments",
]
PLAN_SECTION_BODY = {
    "Exact acceptance": "`git diff --name-only master...<last_verified_sha>`",
    "Guidance": "None configured.",
}


def plan(*, status="draft", revision=0, baseline="pending", identity="pending",
         date="pending", extra="", guidance=None):
    bodies = dict(PLAN_SECTION_BODY)
    if guidance is not None:
        bodies["Guidance"] = guidance
    body = "\n".join(
        "## {0}\n{1}\n".format(heading, bodies.get(heading, "Ready."))
        for heading in PLAN_HEADINGS
    )
    return f"""---
schema_version: 2
plan_revision: {revision}
plan_status: {status}
modernization_baseline_sha: {baseline}
approval:
  identity: {identity}
  date: {date}
---

# Migration: widgets

{body}{extra}"""


def run(*, phase="awaiting-plan-approval", result="NEEDS_HUMAN", plan_gate="pending",
        attempt=1):
    return f"""---
schema_version: 2
phase: {phase}
branch: master
current_slice: source-contract
result: {result}
attempt: {attempt}
last_verified_sha: none
gates:
  plan: {plan_gate}
  final: pending
---

# Run: widgets

## Current state

The source contract is proven.

## Next action

- Obtain named plan approval on `MIGRATION.md`.

## Blockers

- None.

## Evidence

- Source suite green.

## Final approval

- Identity: pending
- Date: pending
- Decision: pending
- Approved SHA: pending

## Recent resolutions

- None.
"""


ANSWERED_DECISION = """### D1 — answered — How we prove the panels still work

- **Question:** Which browser test proves this feature works for a user?
- **Why it matters:** It decides what acceptance can mean.
- **Options:** Author one case, or rely on the unit tests.
- **Recommendation:** Author one case.
- **Answer:** Author one production-routing case.
- **Answered by:** Kirk Richardson, 2026-09-16
"""

ASSUMED_DECISION = """### D2 — assumed — Which commit finished the Dart cleanup

- **Question:** Which commit finished the Dart cleanup for this package?
- **Why it matters:** The plan freezes it as the modernization baseline.
- **Options:** The last cleanup commit, or an earlier tagged one.
- **Recommendation:** The last cleanup commit.
- **Answer:** The last cleanup commit on this package.
- **Answered by:** pending
"""

GUIDANCE_FILE = "guidance/how-we-migrate.md"
GUIDANCE_TABLE = """| Document | Read at SHA | Role |
|---|---|---|
| `{0}` | `a1b2c3d` | guidance |

**Reconciled against campaign rules:** 2026-09-16, no conflicts""".format(
    GUIDANCE_FILE
)

GUIDED_DECISION = """### D4 — guided — How network responses are cached

- **Question:** How should the TypeScript module hold network responses?
- **Why it matters:** It decides whether the module needs a Redux store.
- **Options:** A Redux store, component state, or TanStack Query.
- **Recommendation:** TanStack Query, which this repo standardised on.
- **Answer:** Network responses are cached via TanStack Query.
- **Answered by:** `{0}`, at `a1b2c3d`
""".format(
    GUIDANCE_FILE
)

OPEN_DECISION = """### D3 — open — Should the panel stay in scope

- **Question:** Should the table properties panel stay in scope?
- **Why it matters:** It decides how many seams this campaign carries.
- **Options:** Keep it, or defer it to its own campaign.
- **Recommendation:** Defer it.
- **Answer:** pending
- **Answered by:** pending
"""


def decisions(*, mode="together", entries=ANSWERED_DECISION, outstanding="- None."):
    return f"""---
schema_version: 2
planning_mode: {mode}
---

# Decisions: widgets

## Decisions

{entries}
## Still to ask

{outstanding}
"""


OPEN_FINDING = """### F1 — blocker — No frozen oracle case exists

- **Where:** MIGRATION.md § Source behavior
- **Evidence:** the frozen-case table is empty
- **Repair:** author one production-routing case
- **Status:** open
"""

RESOLVED_FINDING = """### F1 — should-fix — Acceptance row lacked a command

- **Where:** MIGRATION.md § Exact acceptance
- **Evidence:** the row read "TODO(command)"
- **Repair:** name the exact command
- **Status:** resolved
"""


def review(*, digest, outcome="pass", findings=RESOLVED_FINDING):
    return f"""---
schema_version: 2
plan_digest: {digest}
review_round: 1
outcome: {outcome}
reviewed_at: 2026-09-16
---

# Plan review: widgets

## Summary

The plan was reviewed against the charter and the source proof.

## Findings

{findings}
## Checked

- MIGRATION.md and WORK.md.
"""


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    campaign = root / CAMPAIGN_RELPATH
    campaign.mkdir(parents=True)

    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=root, check=True, capture_output=True, text=True
        ).stdout.strip()

    git("init", "--initial-branch=master")
    git("config", "user.email", "approve@example.com")
    git("config", "user.name", "Approver")

    (campaign / "WORK.md").write_text(WORK, encoding="utf-8")
    (campaign / "MIGRATION.md").write_text(plan(), encoding="utf-8")
    (campaign / "RUN.md").write_text(run(), encoding="utf-8")
    (campaign / "DECISIONS.md").write_text(decisions(), encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "register campaign")
    baseline = git("rev-parse", "HEAD")

    (campaign / "MIGRATION.md").write_text(plan(baseline=baseline), encoding="utf-8")
    (campaign / "REVIEW.md").write_text(
        review(digest=campaign_review.digest_of(campaign)), encoding="utf-8"
    )
    git("add", "-A")
    git("commit", "-m", "review the plan")

    monkeypatch.setenv("CURSOR_PROJECT_DIR", str(root))
    return root, campaign, git


def read(campaign, name):
    return (campaign / name).read_text(encoding="utf-8")


def approve_it(campaign, extra=None):
    return approve.main(
        [str(campaign), "--identity", "Kirk Richardson", "--date", "2026-09-16"]
        + (extra or [])
    )


# --------------------------------------------------------------------------- #
# The happy path
# --------------------------------------------------------------------------- #

def test_approval_writes_the_plan_the_run_and_a_commit(repo, capsys):
    root, campaign, git = repo

    assert approve_it(campaign) == 0

    plan_text = read(campaign, "MIGRATION.md")
    assert field(plan_text, "plan_status") == "approved"
    assert field(plan_text, "plan_revision") == "1"
    assert field(plan_text, "identity", nested=True) == "Kirk Richardson"
    assert field(plan_text, "date", nested=True) == "2026-09-16"

    run_text = read(campaign, "RUN.md")
    assert field(run_text, "phase") == "implementation"
    assert "plan: approved" in run_text

    assert git("log", "-1", "--format=%s") == (
        "dart-to-ts(widgets): approve migration plan revision 1"
    )
    assert not git("status", "--porcelain")


def test_approval_starts_the_first_slice_at_attempt_one(repo):
    """A plan approved after an attempt stop must not inherit the old count."""
    root, campaign, git = repo
    (campaign / "RUN.md").write_text(run(attempt=4), encoding="utf-8")
    git("commit", "-am", "return to planning after an attempt stop")

    assert approve_it(campaign) == 0
    assert field(read(campaign, "RUN.md"), "attempt") == "1"


def test_second_approval_establishes_revision_two(repo):
    root, campaign, git = repo
    approve_it(campaign)

    # Amend the plan, review it again, then approve the amendment.
    (campaign / "MIGRATION.md").write_text(
        plan(baseline=git("rev-parse", "HEAD~2"), extra="\nAn accepted amendment.\n"),
        encoding="utf-8",
    )
    (campaign / "REVIEW.md").write_text(
        review(digest=campaign_review.digest_of(campaign)), encoding="utf-8"
    )
    (campaign / "RUN.md").write_text(run(), encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "amend and review")

    assert approve_it(campaign) == 0
    assert field(read(campaign, "MIGRATION.md"), "plan_revision") == "2"


# --------------------------------------------------------------------------- #
# Refusals
# --------------------------------------------------------------------------- #

def test_dirty_tree_is_refused(repo, capsys):
    root, campaign, _ = repo
    (root / "scratch.txt").write_text("dirty", encoding="utf-8")

    assert approve_it(campaign) == 1
    assert "uncommitted changes" in capsys.readouterr().err


def test_missing_review_is_refused(repo, capsys):
    root, campaign, git = repo
    (campaign / "REVIEW.md").unlink()
    git("add", "-A")
    git("commit", "-m", "remove review")

    assert approve_it(campaign) == 1
    assert "plan review has not run" in capsys.readouterr().err


def test_stale_review_is_refused(repo, capsys):
    root, campaign, git = repo
    (campaign / "MIGRATION.md").write_text(
        plan(baseline=git("rev-parse", "HEAD~1"), extra="\nA late change.\n"),
        encoding="utf-8",
    )
    git("add", "-A")
    git("commit", "-m", "edit after review")

    assert approve_it(campaign) == 1
    assert "changed after it was reviewed" in capsys.readouterr().err


def test_open_finding_is_refused_and_listed(repo, capsys):
    root, campaign, git = repo
    (campaign / "REVIEW.md").write_text(
        review(
            digest=campaign_review.digest_of(campaign),
            outcome="changes-needed",
            findings=OPEN_FINDING,
        ),
        encoding="utf-8",
    )
    git("add", "-A")
    git("commit", "-m", "record an open finding")

    assert approve_it(campaign) == 1
    error = capsys.readouterr().err
    assert "F1 (blocker): No frozen oracle case exists" in error
    assert "--override F1=" in error


def test_already_approved_is_refused(repo, capsys):
    root, campaign, _ = repo
    approve_it(campaign)

    assert approve_it(campaign) == 1
    assert "already approved" in capsys.readouterr().err


def test_todo_sentinel_is_refused(repo, capsys):
    root, campaign, git = repo
    (campaign / "MIGRATION.md").write_text(
        plan(baseline=git("rev-parse", "HEAD~1"), extra="\nTODO(decide this)\n"),
        encoding="utf-8",
    )
    (campaign / "REVIEW.md").write_text(
        review(digest=campaign_review.digest_of(campaign)), encoding="utf-8"
    )
    git("add", "-A")
    git("commit", "-m", "leave a TODO")

    assert approve_it(campaign) == 1
    assert "TODO( or TBD:" in capsys.readouterr().err


def test_pending_baseline_is_refused(repo, capsys):
    root, campaign, git = repo
    (campaign / "MIGRATION.md").write_text(plan(), encoding="utf-8")
    (campaign / "REVIEW.md").write_text(
        review(digest=campaign_review.digest_of(campaign)), encoding="utf-8"
    )
    git("add", "-A")
    git("commit", "-m", "clear the baseline")

    assert approve_it(campaign) == 1
    assert "records no modernization baseline" in capsys.readouterr().err


def test_pending_identity_is_refused(repo, capsys):
    root, campaign, _ = repo

    assert approve.main([str(campaign), "--identity", "pending"]) == 1
    assert "must be a real name" in capsys.readouterr().err


def test_blocked_review_is_refused(repo, capsys):
    # A blocked review means the reviewer hit something only a human can settle.
    # No finding is open, so nothing else would stop the approval.
    root, campaign, git = repo
    (campaign / "REVIEW.md").write_text(
        review(digest=campaign_review.digest_of(campaign), outcome="blocked"),
        encoding="utf-8",
    )
    git("add", "-A")
    git("commit", "-m", "record a blocked review")

    assert approve_it(campaign) == 1
    assert "review is blocked" in capsys.readouterr().err


def test_a_failed_commit_leaves_no_half_applied_approval(repo, capsys, monkeypatch):
    # A rejecting pre-commit hook must not strand the campaign in a state the
    # next run refuses to touch, because check_ready rejects a dirty tree.
    root, campaign, git = repo
    hook = root / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)

    assert approve_it(campaign) == 1

    assert not git("status", "--porcelain")
    assert field(read(campaign, "MIGRATION.md"), "plan_status") == "draft"


@pytest.mark.parametrize("date", ["yesterday", "20260916"])
def test_invalid_date_is_refused(repo, capsys, date):
    """A date the decision log could not read back must never be written."""
    root, campaign, _ = repo

    assert approve.main([str(campaign), "--identity", "Someone", "--date", date]) == 1
    assert "must be a date, as YYYY-MM-DD" in capsys.readouterr().err


# --------------------------------------------------------------------------- #
# The planning decision log
# --------------------------------------------------------------------------- #

def _write_decisions(campaign, git, **values):
    (campaign / "DECISIONS.md").write_text(decisions(**values), encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "record decisions")


def test_unanswered_question_is_refused(repo, capsys):
    root, campaign, git = repo
    _write_decisions(campaign, git, entries=ANSWERED_DECISION + "\n" + OPEN_DECISION)

    assert approve_it(campaign) == 1
    assert "still unanswered: D3" in capsys.readouterr().err


def test_unset_planning_mode_is_refused(repo, capsys):
    root, campaign, git = repo
    _write_decisions(campaign, git, mode="unset")

    assert approve_it(campaign) == 1
    assert "nobody chose how to build this plan" in capsys.readouterr().err


def test_a_question_still_owed_is_refused(repo, capsys):
    root, campaign, git = repo
    _write_decisions(campaign, git, outstanding="- Which commit finished the cleanup?")

    assert approve_it(campaign) == 1
    assert "you have not asked" in capsys.readouterr().err


def test_missing_decision_log_is_refused(repo, capsys):
    root, campaign, git = repo
    (campaign / "DECISIONS.md").unlink()
    git("add", "-A")
    git("commit", "-m", "remove the decision log")

    assert approve_it(campaign) == 1
    assert "no decision log" in capsys.readouterr().err


def test_approval_makes_the_agents_assumptions_the_approvers(repo):
    # A plan drafted without the person carries the agent's own answers. The
    # approval is the moment those answers acquire a human.
    root, campaign, git = repo
    _write_decisions(
        campaign, git, mode="draft", entries=ANSWERED_DECISION + "\n" + ASSUMED_DECISION
    )

    assert approve_it(campaign) == 0

    settled = {
        item.identifier: item
        for item in campaign_decisions.read_decisions(campaign).decisions
    }
    assert settled["D2"].status == "answered"
    assert settled["D2"].answered_by == {
        "identity": "Kirk Richardson",
        "date": "2026-09-16",
    }
    assert settled["D1"].answered_by == {
        "identity": "Kirk Richardson",
        "date": "2026-09-16",
    }
    committed = git("show", "--name-only", "--format=", "HEAD").split()
    assert any(name.endswith("DECISIONS.md") for name in committed)
    assert not git("status", "--porcelain")


# --------------------------------------------------------------------------- #
# The first approval ends the question limit
#
# The approval commit records it in DECISIONS.md, so the record travels with the
# campaign and disappears with a revert. Git history does neither.
# --------------------------------------------------------------------------- #

def answered_questions(count):
    """``count`` answered decisions, numbered after the fixture's D1."""
    return "".join(
        "### D{0} — answered — Question {0}\n\n- **Question:** Question {0}?\n"
        "- **Answer:** Keep it.\n- **Answered by:** Kirk Richardson, 2026-09-16\n\n".format(
            number
        )
        for number in range(2, 2 + count)
    )


def _add_answers(campaign, git, count, message):
    text = read(campaign, "DECISIONS.md").replace(
        "## Still to ask", answered_questions(count) + "## Still to ask"
    )
    (campaign / "DECISIONS.md").write_text(text, encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", message)


def test_approval_records_the_first_approval_in_the_decision_log(repo):
    root, campaign, git = repo

    assert approve_it(campaign) == 0

    assert field(read(campaign, "DECISIONS.md"), "first_approved") == "2026-09-16"
    shown = git("show", "--format=", "HEAD", "--", CAMPAIGN_RELPATH + "/DECISIONS.md")
    assert "+first_approved: 2026-09-16" in shown


def test_approval_accepts_the_question_limit_that_planning_records(repo):
    """Copies of this command older than 0.7.0 refuse the field."""
    root, campaign, git = repo
    text = read(campaign, "DECISIONS.md").replace(
        "planning_mode: together\n", "planning_mode: together\nquestion_limit: 15\n"
    )
    (campaign / "DECISIONS.md").write_text(text, encoding="utf-8")
    git("commit", "-am", "set the question limit")

    assert approve_it(campaign) == 0


def _amend(campaign, git):
    """Return an approved plan to draft and review it again, as an amendment does."""
    baseline = field(read(campaign, "MIGRATION.md"), "modernization_baseline_sha")
    (campaign / "MIGRATION.md").write_text(
        plan(baseline=baseline, extra="\nAn accepted amendment.\n"), encoding="utf-8"
    )
    (campaign / "REVIEW.md").write_text(
        review(digest=campaign_review.digest_of(campaign)), encoding="utf-8"
    )
    (campaign / "RUN.md").write_text(run(), encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "amend and review")


def test_a_later_approval_keeps_the_first_approval_date(repo):
    root, campaign, git = repo
    assert approve_it(campaign) == 0
    _amend(campaign, git)

    assert approve.main(
        [str(campaign), "--identity", "Kirk Richardson", "--date", "2026-09-20"]
    ) == 0

    assert field(read(campaign, "MIGRATION.md"), "plan_revision") == "2"
    assert field(read(campaign, "DECISIONS.md"), "first_approved") == "2026-09-16"


def test_a_first_approval_on_a_plan_never_approved_is_refused(repo, capsys):
    """Written by anyone but this command, it would hide every question asked."""
    root, campaign, git = repo
    text = read(campaign, "DECISIONS.md").replace(
        "planning_mode: together\n", "planning_mode: together\nfirst_approved: 2026-09-01\n"
    )
    (campaign / "DECISIONS.md").write_text(text, encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "plan ready")
    head = git("rev-parse", "HEAD")

    assert approve_it(campaign) == 1

    assert "records first_approved, but this plan has never been approved" in (
        capsys.readouterr().err
    )
    assert git("rev-parse", "HEAD") == head
    assert field(read(campaign, "MIGRATION.md"), "plan_status") == "draft"


def test_a_plan_approved_under_0_6_0_amends_once_the_upgrade_note_is_followed(repo):
    """0.6.0 wrote no first_approved, so the amendment counted its old questions."""
    root, campaign, git = repo
    assert approve_it(campaign) == 0
    text = re.sub(r"^first_approved: .*\n", "", read(campaign, "DECISIONS.md"), flags=re.M)
    (campaign / "DECISIONS.md").write_text(text, encoding="utf-8")
    git("commit", "-am", "an approval as 0.6.0 recorded it")
    baseline = field(read(campaign, "MIGRATION.md"), "modernization_baseline_sha")
    (campaign / "MIGRATION.md").write_text(
        plan(baseline=baseline, extra="\nAn accepted amendment.\n"), encoding="utf-8"
    )
    (campaign / "RUN.md").write_text(
        run(phase="planning", result="PROGRESSED"), encoding="utf-8"
    )
    _add_answers(campaign, git, 10, "amend, with the questions 0.6.0 asked")
    with pytest.raises(validator.ValidationError, match="11 architectural questions"):
        validator.validate_campaign(campaign, root)

    text = read(campaign, "DECISIONS.md").replace(
        "planning_mode: together\n", "planning_mode: together\nfirst_approved: 2026-09-16\n"
    )
    (campaign / "DECISIONS.md").write_text(text, encoding="utf-8")
    git("commit", "-am", "record the 0.6.0 approval date, as the upgrade note says")
    validator.validate_campaign(campaign, root)

    (campaign / "RUN.md").write_text(run(), encoding="utf-8")
    (campaign / "REVIEW.md").write_text(
        review(digest=campaign_review.digest_of(campaign)), encoding="utf-8"
    )
    git("commit", "-am", "review the amendment")
    assert approve.main(
        [str(campaign), "--identity", "Kirk Richardson", "--date", "2026-09-20"]
    ) == 0
    assert field(read(campaign, "MIGRATION.md"), "plan_revision") == "2"
    assert field(read(campaign, "DECISIONS.md"), "first_approved") == "2026-09-16"


def test_an_amendment_is_not_counted_after_the_campaign_is_renamed(repo):
    root, campaign, git = repo
    assert approve_it(campaign) == 0
    baseline = field(read(campaign, "MIGRATION.md"), "modernization_baseline_sha")
    (campaign / "MIGRATION.md").write_text(plan(baseline=baseline), encoding="utf-8")
    (campaign / "RUN.md").write_text(
        run(phase="planning", result="PROGRESSED"), encoding="utf-8"
    )
    _add_answers(campaign, git, 10, "amend the plan")
    git("mv", CAMPAIGN_RELPATH, CAMPAIGN_RELPATH + "-v2")
    git("commit", "-m", "rename the campaign")

    validator.validate_campaign(root / (CAMPAIGN_RELPATH + "-v2"), root)


def test_reverting_an_approval_brings_the_question_limit_back(repo):
    """Reverting a self-approval is the documented repair, so it must count again."""
    root, campaign, git = repo
    assert approve_it(campaign) == 0
    git("revert", "--no-edit", "HEAD")
    assert field(read(campaign, "DECISIONS.md"), "first_approved") is None

    _add_answers(campaign, git, 10, "ask ten more questions")

    with pytest.raises(
        validator.ValidationError,
        match="11 architectural questions count toward the limit of 10",
    ):
        validator.validate_campaign(campaign, root)


# --------------------------------------------------------------------------- #
# Guided decisions and sending them back
#
# A guided decision came from guidance the team wrote down, so it already has a
# human behind it. Approval must not claim it, and an approver who disagrees
# needs somewhere to go other than approving anyway.
# --------------------------------------------------------------------------- #

def _write_guided(repo, entries=None):
    """Give the campaign a guided decision, and a plan that records its source."""
    root, campaign, git = repo
    baseline = git("rev-parse", "HEAD~1")
    (campaign / "DECISIONS.md").write_text(
        decisions(entries=entries or ANSWERED_DECISION + "\n" + GUIDED_DECISION),
        encoding="utf-8",
    )
    (campaign / "MIGRATION.md").write_text(
        plan(baseline=baseline, guidance=GUIDANCE_TABLE), encoding="utf-8"
    )
    (campaign / "REVIEW.md").write_text(
        review(digest=campaign_review.digest_of(campaign)), encoding="utf-8"
    )
    git("add", "-A")
    git("commit", "-m", "record the guidance this plan was built on")


def reopen_it(campaign, *pairs):
    return approve.main(
        [str(campaign), "--identity", "Kirk Richardson", "--date", "2026-09-16"]
        + [argument for pair in pairs for argument in ("--reopen", pair)]
    )


def test_approval_leaves_a_guided_decision_alone(repo):
    root, campaign, git = repo
    _write_guided(repo)

    assert approve_it(campaign) == 0

    settled = {
        item.identifier: item
        for item in campaign_decisions.read_decisions(campaign).decisions
    }
    assert settled["D4"].status == "guided"
    assert settled["D4"].guidance["path"] == GUIDANCE_FILE
    assert settled["D4"].answered_by is None


def test_reopening_a_guided_decision_refuses_the_approval(repo, capsys):
    root, campaign, git = repo
    _write_guided(repo)

    assert reopen_it(campaign, 'D4="not right for a streaming response"') == 1

    log = campaign_decisions.read_decisions(campaign)
    reopened = {item.identifier: item for item in log.decisions}["D4"]
    assert reopened.status == "open"
    assert reopened.answer == "pending"
    assert reopened.reopened and not reopened.counts_toward_limit
    assert log.open_decisions

    text = read(campaign, "DECISIONS.md")
    assert (
        "- **Reopened:** Kirk Richardson, 2026-09-16 - not right for a "
        "streaming response" in text
    )
    out = capsys.readouterr().out
    assert "Sent D4 back" in out
    assert out.rstrip().endswith("Push the branch now, so the agent sees what you sent back.")
    assert git("log", "-1", "--format=%s") == "dart-to-ts(widgets): reopen D4"
    assert not git("status", "--porcelain")


def test_a_reopened_decision_blocks_the_next_approval(repo, capsys):
    root, campaign, git = repo
    _write_guided(repo)
    reopen_it(campaign, 'D4="out of date"')
    capsys.readouterr()

    assert approve_it(campaign) == 1
    assert "still unanswered: D4" in capsys.readouterr().err


SKILL_DIR = Path(approve.__file__).resolve().parents[1]


def _approval_block(campaign_dir):
    """The commands the approval request gives the person, filled in for this repo."""
    playbook = (SKILL_DIR / "playbooks/human-communication.md").read_text(encoding="utf-8")
    section = playbook.split("### How to approve", 1)[1]
    block = re.search(r"```bash\n(.*?)```", section, re.DOTALL).group(1)
    return (
        block.replace("<branch>", "master")
        .replace("python3 <skill-dir>", "{0} {1}".format(sys.executable, SKILL_DIR))
        .replace("<campaign-dir>", campaign_dir)
        .replace("Their Name", "Kirk Richardson")
    )


def test_the_approval_block_approves_what_the_agent_pushed_last(repo, tmp_path, monkeypatch):
    """Whoever sent a decision back still holds the branch from before its answer."""
    root, campaign, git = repo
    _write_guided(repo)
    origin = tmp_path / "origin.git"
    git("init", "--quiet", "--bare", "--initial-branch=master", str(origin))
    git("remote", "add", "origin", str(origin))
    git("push", "--quiet", "--set-upstream", "origin", "master")
    person = tmp_path / "person"
    git("clone", "--quiet", str(origin), str(person))

    def shell(script):
        return subprocess.run(
            ["bash", "-c", "set -e\n" + script], cwd=person, capture_output=True, text=True
        )

    shell('git config user.name "Kirk Richardson"\ngit config user.email kirk@example.com')
    monkeypatch.setenv("CURSOR_PROJECT_DIR", str(person))
    assert reopen_it(person / CAMPAIGN_RELPATH, 'D4="not for this streaming case"') == 1
    assert shell("git push --quiet").returncode == 0

    git("pull", "--quiet", "--ff-only")
    text = (
        read(campaign, "DECISIONS.md")
        .replace("### D4 — open —", "### D4 — answered —")
        .replace("- **Answer:** pending", "- **Answer:** TanStack Query, with a stream adapter.")
        .replace("- **Answered by:** pending", "- **Answered by:** Kirk Richardson, 2026-09-17")
    )
    (campaign / "DECISIONS.md").write_text(text, encoding="utf-8")
    git("commit", "--quiet", "-am", "record the answer to D4")
    git("push", "--quiet")

    block = _approval_block(CAMPAIGN_RELPATH)
    stale = shell(block.replace("git merge --ff-only origin/master\n", ""))
    assert stale.returncode == 1
    assert "still unanswered: D4" in stale.stderr

    result = shell(block)
    assert result.returncode == 0, result.stderr
    assert git("--git-dir", str(origin), "log", "-1", "--format=%s", "master") == (
        "dart-to-ts(widgets): approve migration plan revision 1"
    )


def test_an_assumed_decision_can_also_be_sent_back(repo):
    root, campaign, git = repo
    _write_decisions(
        campaign, git, mode="draft", entries=ANSWERED_DECISION + "\n" + ASSUMED_DECISION
    )

    assert reopen_it(campaign, 'D2="the cleanup is not finished"') == 1

    log = campaign_decisions.read_decisions(campaign)
    assert [item.identifier for item in log.open_decisions] == ["D2"]


def test_reopening_an_answered_decision_is_refused(repo, capsys):
    root, campaign, git = repo

    assert reopen_it(campaign, 'D1="I changed my mind"') == 1
    assert "a person answered it" in capsys.readouterr().err


def test_reopening_an_unknown_decision_is_refused(repo, capsys):
    root, campaign, git = repo

    assert reopen_it(campaign, 'D9="never existed"') == 1
    assert "no decision called D9" in capsys.readouterr().err


def test_reopening_without_a_reason_is_refused(repo, capsys):
    root, campaign, git = repo
    _write_guided(repo)

    assert reopen_it(campaign, "D4") == 1
    assert "needs a decision and a reason" in capsys.readouterr().err


def test_reopening_and_overriding_in_one_command_is_refused(repo, capsys):
    root, campaign, git = repo
    _write_guided(repo)

    code = approve.main(
        [
            str(campaign),
            "--identity",
            "Kirk Richardson",
            "--reopen",
            'D4="wrong"',
            "--override",
            'F1="accepted"',
        ]
    )

    assert code == 1
    assert "or approve the plan" in capsys.readouterr().err


def test_reopening_does_not_accumulate_two_records(repo, capsys):
    root, campaign, git = repo
    _write_guided(repo)
    reopen_it(campaign, 'D4="first reason"')

    text = read(campaign, "DECISIONS.md").replace("— open —", "— guided —").replace(
        "- **Answer:** pending", "- **Answer:** Cached via TanStack Query.", 1
    )
    # Put the citation back so the entry parses as guided again.
    text = text.replace(
        "- **Answered by:** pending\n- **Reopened:**",
        "- **Answered by:** `{0}`, at `a1b2c3d`\n- **Reopened:**".format(GUIDANCE_FILE),
    )
    (campaign / "DECISIONS.md").write_text(text, encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "answer it again")

    reopen_it(campaign, 'D4="second reason"')

    final = read(campaign, "DECISIONS.md")
    assert final.count("- **Reopened:**") == 1
    assert "second reason" in final


# --------------------------------------------------------------------------- #
# Overrides
# --------------------------------------------------------------------------- #

def _with_open_finding(campaign, git):
    (campaign / "REVIEW.md").write_text(
        review(
            digest=campaign_review.digest_of(campaign),
            outcome="changes-needed",
            findings=OPEN_FINDING,
        ),
        encoding="utf-8",
    )
    git("add", "-A")
    git("commit", "-m", "record an open finding")


def test_override_records_who_when_and_why(repo):
    root, campaign, git = repo
    _with_open_finding(campaign, git)

    assert approve_it(
        campaign, ["--override", 'F1=we accept the paired-native judge']
    ) == 0

    finding = campaign_review.read_review(campaign).findings[0]
    assert finding.status == "overridden"
    assert finding.override == {
        "identity": "Kirk Richardson",
        "date": "2026-09-16",
        "reason": "we accept the paired-native judge",
    }


def test_override_lands_in_the_approval_commit(repo):
    root, campaign, git = repo
    _with_open_finding(campaign, git)
    approve_it(campaign, ["--override", "F1=accepted"])

    committed = git("show", "--name-only", "--format=", "HEAD").split()
    assert any(name.endswith("REVIEW.md") for name in committed)
    assert not git("status", "--porcelain")


def test_override_of_an_unknown_finding_is_refused(repo, capsys):
    root, campaign, git = repo
    _with_open_finding(campaign, git)

    assert approve_it(campaign, ["--override", "F9=nope"]) == 1
    assert "no finding called F9" in capsys.readouterr().err


def test_override_without_a_reason_is_refused(repo, capsys):
    root, campaign, git = repo
    _with_open_finding(campaign, git)

    assert approve_it(campaign, ["--override", "F1="]) == 1
    assert "needs a finding and a reason" in capsys.readouterr().err


def test_override_does_not_accumulate_two_records(repo):
    root, campaign, git = repo
    _with_open_finding(campaign, git)
    approve_it(campaign, ["--override", "F1=first reason"])

    text = read(campaign, "REVIEW.md")
    assert text.count("**Override:**") == 1

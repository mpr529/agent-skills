#!/usr/bin/env python3
"""Approve a Dart-to-TypeScript migration plan.

A named human approving the plan is the safety property this whole methodology
rests on. Before this command existed, approving meant hand-editing three
coordinated YAML fields in a file you had to clone the branch to touch, under
validator rules you had not read. The hard part of approving was the mechanics,
not the judgment, which pushes people toward "looks fine, approve".

**A person runs this, not the agent.** The agent writes the plan and asks for
approval. You author the approval commit, so the record says a human made the
decision, not that an agent recorded one.

The command refuses to approve a plan that is not ready, and says why:

* the working tree is dirty;
* a planning question is still unanswered, or nobody chose how the plan was
  built;
* the plan has not been reviewed, or was edited after it was reviewed;
* a review finding is still open;
* the plan is already approved, holds a ``TODO(`` or ``TBD:``, or records a
  modernization baseline that is not an ancestor of this commit.

The decisions the agent did not ask you about reach you as ``assumed``
decisions. Approving converts each one into an answer in your name, in your
commit, because approving a plan means owning the assumptions it rests on.

``guided`` decisions are left exactly as they are. Those came from guidance your
team wrote down, so they are already owned, and rewriting them in your name
would erase where they came from. If one is wrong, out of date, or stretched to
fit, send it back instead of approving around it::

    --reopen D4="TanStack Query is right generally, not for this streaming case"

That returns the decision to ``open``, records who reopened it and why, and
refuses the approval. Push the branch so the agent sees it. Once somebody
answers, bring your copy of the branch up to date and approve again.

If you disagree with a finding rather than wanting it fixed, override it::

    --override F1="we accept the paired-native judge for this campaign"

The override records your name, today's date, and your reason on the finding, in
the same commit as your approval.

Usage::

    python3 approve_dart_to_ts_plan.py CAMPAIGN_DIR --identity "Your Name"
        [--date YYYY-MM-DD] [--override ID="reason"]... [--reopen ID="reason"]...

Exit codes: ``0`` approved, ``1`` refused, ``2`` the campaign did not validate
after the edit, in which case the approval is rolled back.
"""

from __future__ import annotations

import argparse
import datetime
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

import campaign_config
import campaign_decisions
import campaign_review
from campaign_text import (
    add_field,
    field,
    replace_section,
    set_field,
    set_nested_field,
    write_atomic,
)
import validate_dart_to_ts_campaign as validator

SHA = re.compile(r"^[0-9a-f]{40}$")


class ApprovalError(RuntimeError):
    """The plan is not ready to approve."""


class ValidationAbort(RuntimeError):
    """The edit was made but the campaign did not validate, so nothing committed."""


def git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, timeout=30
    )
    if result.returncode:
        raise ApprovalError(result.stderr.strip() or "git command failed")
    return result.stdout


def parse_overrides(values: List[str]) -> Dict[str, str]:
    """Parse ``--override ID=reason`` pairs."""
    overrides: Dict[str, str] = {}
    for value in values:
        identifier, separator, reason = value.partition("=")
        identifier, reason = identifier.strip(), reason.strip().strip("\"'")
        if not separator or not identifier or not reason:
            raise ApprovalError(
                'an override needs a finding and a reason, as '
                '--override F1="why this is acceptable"'
            )
        if identifier in overrides:
            raise ApprovalError("finding {0} is overridden twice".format(identifier))
        overrides[identifier] = reason
    return overrides


def parse_reopens(values: List[str]) -> Dict[str, str]:
    """Parse ``--reopen ID=reason`` pairs."""
    reopens: Dict[str, str] = {}
    for value in values:
        identifier, separator, reason = value.partition("=")
        identifier, reason = identifier.strip(), reason.strip().strip("\"'")
        if not separator or not identifier or not reason:
            raise ApprovalError(
                "reopening needs a decision and a reason, as "
                '--reopen D4="this does not fit a streaming response"'
            )
        if identifier in reopens:
            raise ApprovalError("decision {0} is reopened twice".format(identifier))
        reopens[identifier] = reason
    return reopens


def reopen_decisions(
    decisions_text: str, reopens: Dict[str, str], identity: str, date: str
) -> str:
    """Return each named decision to ``open``, recording who reopened it and why.

    Only a ``guided`` or an ``assumed`` decision can be reopened. Both are
    answers nobody in this conversation gave: one came from a document, the
    other from the agent. An ``answered`` decision already has a person behind
    it, and disagreeing with them is a conversation, not a command.

    The previous answer is dropped rather than kept alongside, because an open
    decision that still carries an answer is exactly the state the decision log
    refuses. Git history holds what it said.
    """
    for identifier, reason in reopens.items():
        heading = re.search(
            r"^###[ \t]+{0}[ \t]*[-\u2013\u2014][ \t]*(?P<status>[a-z-]+)[ \t]*"
            r"[-\u2013\u2014](?P<title>.*)$".format(re.escape(identifier)),
            decisions_text,
            re.MULTILINE,
        )
        if not heading:
            raise ApprovalError(
                "DECISIONS.md has no decision called {0}".format(identifier)
            )
        status = heading.group("status")
        if status == "open":
            raise ApprovalError(
                "decision {0} is already open, so there is nothing to send "
                "back".format(identifier)
            )
        if status not in {"guided", "assumed"}:
            raise ApprovalError(
                "decision {0} is {1}, which means a person answered it. Reopening "
                "is for an answer nobody gave you: a guided one from the repo's "
                "guidance, or one the agent assumed.".format(identifier, status)
            )

        end = decisions_text.find("\n### ", heading.end())
        end = len(decisions_text) if end == -1 else end
        block = decisions_text[heading.end() : end]
        # Drop any earlier reopening so the record cannot accumulate two.
        block = re.sub(
            r"^-[ \t]+\*\*Reopened:\*\*[ \t]*.*$\n?", "", block, flags=re.MULTILINE
        )
        block = re.sub(
            r"^-[ \t]+\*\*Answer:\*\*[ \t]*.*$",
            "- **Answer:** pending",
            block,
            count=1,
            flags=re.MULTILINE,
        )
        block = re.sub(
            r"^-[ \t]+\*\*Answered by:\*\*[ \t]*.*$",
            "- **Answered by:** pending\n- **Reopened:** {0}, {1} - {2}".format(
                identity, date, reason
            ),
            block,
            count=1,
            flags=re.MULTILINE,
        )
        reopened = "### {0} — open —{1}".format(identifier, heading.group("title"))
        decisions_text = (
            decisions_text[: heading.start()] + reopened + block + decisions_text[end:]
        )
    return decisions_text


def reopen(
    campaign: Path, root: Path, identity: str, date: str, reopens: Dict[str, str]
) -> List[str]:
    """Send decisions back to be answered, and commit that. Never approves."""
    if git(root, "status", "--porcelain").strip():
        raise ApprovalError(
            "the working tree has uncommitted changes. Commit or stash them "
            "first, so sending these back is the only thing in the commit."
        )

    decisions_path = campaign / "DECISIONS.md"
    if not decisions_path.is_file():
        raise ApprovalError(
            "{0} is not a campaign: DECISIONS.md is missing".format(campaign)
        )

    text = decisions_path.read_text(encoding="utf-8")
    write_atomic(decisions_path, reopen_decisions(text, reopens, identity, date))
    identifiers = sorted(reopens)
    git(root, "add", "--", validator.relative(root, decisions_path))
    git(
        root,
        "commit",
        "-m",
        "dart-to-ts({0}): reopen {1}".format(campaign.name, ", ".join(identifiers)),
    )
    return identifiers


def apply_overrides(
    review_text: str, overrides: Dict[str, str], identity: str, date: str
) -> str:
    """Mark findings overridden, recording who, when, and why."""
    for identifier, reason in overrides.items():
        heading = re.search(
            r"^###[ \t]+{0}[ \t]*[-\u2013\u2014].*$".format(re.escape(identifier)),
            review_text,
            re.MULTILINE,
        )
        if not heading:
            raise ApprovalError(
                "REVIEW.md has no finding called {0}".format(identifier)
            )
        end = review_text.find("\n### ", heading.end())
        end = len(review_text) if end == -1 else end
        block = review_text[heading.end() : end]
        if not re.search(r"^-[ \t]+\*\*Status:\*\*", block, re.MULTILINE):
            raise ApprovalError("finding {0} has no Status line".format(identifier))
        # Drop any earlier override so the record cannot accumulate two.
        block = re.sub(
            r"^-[ \t]+\*\*Override:\*\*[ \t]*.*$\n?", "", block, flags=re.MULTILINE
        )
        block = re.sub(
            r"^-[ \t]+\*\*Status:\*\*[ \t]*.*$",
            "- **Status:** overridden\n- **Override:** {0}, {1} - {2}".format(
                identity, date, reason
            ),
            block,
            count=1,
            flags=re.MULTILINE,
        )
        review_text = review_text[: heading.end()] + block + review_text[end:]
    return review_text


def settle_assumptions(decisions_text: str, identity: str, date: str) -> str:
    """Convert every ``assumed`` decision into an answer the approver owns.

    A plan reaches the person carrying the agent's own answers to every
    decision it did not ask about. Approving the plan is the moment those
    answers acquire a human, so the record should say so rather than leaving
    them attributed to nobody.

    ``guided`` decisions are deliberately untouched. Those came from guidance
    the team wrote down, so they already have a human behind them, and putting
    the approver's name on one would hide where the answer actually came from.
    """
    frontmatter = campaign_decisions.FRONTMATTER.match(decisions_text)
    body = decisions_text[frontmatter.end() :] if frontmatter else decisions_text
    for decision in campaign_decisions.parse_decisions(body):
        if decision.status != "assumed":
            continue
        heading = re.search(
            r"^###[ \t]+{0}[ \t]*[-\u2013\u2014][ \t]*assumed[ \t]*"
            r"[-\u2013\u2014](?P<title>.*)$".format(re.escape(decision.identifier)),
            decisions_text,
            re.MULTILINE,
        )
        if not heading:
            continue
        end = decisions_text.find("\n### ", heading.end())
        end = len(decisions_text) if end == -1 else end
        block = re.sub(
            r"^-[ \t]+\*\*Answered by:\*\*[ \t]*.*$",
            "- **Answered by:** {0}, {1} - accepted at plan approval".format(
                identity, date
            ),
            decisions_text[heading.end() : end],
            count=1,
            flags=re.MULTILINE,
        )
        settled = "### {0} — answered —{1}".format(
            decision.identifier, heading.group("title")
        )
        decisions_text = decisions_text[: heading.start()] + settled + block + decisions_text[end:]
    return decisions_text


def next_revision(root: Path, relative_path: str) -> int:
    """Return the revision this approval establishes.

    Each distinct set of approved bytes in history establishes exactly the
    previous approved revision plus one, so the next one is the count of
    distinct approved byte sets plus one.
    """
    previous = 0
    established: Optional[str] = None
    commits = git(root, "log", "--format=%H", "--reverse", "--", relative_path)
    for commit in commits.splitlines():
        text = git(root, "show", "{0}:{1}".format(commit, relative_path))
        if field(text, "plan_status") != "approved":
            continue
        if established is None or text != established:
            previous += 1
            established = text
    return previous + 1


def check_ready(campaign: Path, root: Path, overrides: Dict[str, str]) -> None:
    """Raise if anything about this campaign blocks approval."""
    if git(root, "status", "--porcelain").strip():
        raise ApprovalError(
            "the working tree has uncommitted changes. Commit or stash them "
            "first, so your approval is the only thing in the commit."
        )

    plan_path = campaign / "MIGRATION.md"
    if not plan_path.is_file():
        raise ApprovalError("{0} is not a campaign: MIGRATION.md is missing".format(campaign))
    plan_text = plan_path.read_text(encoding="utf-8")

    try:
        campaign_decisions.check_settled(campaign_decisions.read_decisions(campaign))
    except campaign_decisions.DecisionError as error:
        raise ApprovalError(str(error)) from error

    if field(plan_text, "plan_status") == "approved":
        raise ApprovalError(
            "this plan is already approved. To change an approved plan, edit it, "
            "have it reviewed again, and approve the new revision."
        )
    if validator.PLACEHOLDER.search(plan_text):
        raise ApprovalError(
            "the plan still contains TODO( or TBD:. An approved plan is frozen, "
            "so nothing in it may be undecided."
        )

    baseline = field(plan_text, "modernization_baseline_sha") or "pending"
    if not SHA.fullmatch(baseline):
        raise ApprovalError(
            "the plan records no modernization baseline. It must name the commit "
            "where the Dart cleanup for this package was finished."
        )
    if not validator.ancestor(root, baseline):
        raise ApprovalError(
            "the modernization baseline {0} is not an ancestor of this commit, "
            "so it cannot be the point where the Dart cleanup finished.".format(
                baseline[:12]
            )
        )

    try:
        review = campaign_review.read_review(campaign)
    except campaign_review.ReviewError as error:
        raise ApprovalError(str(error)) from error

    unknown = sorted(
        set(overrides) - {finding.identifier for finding in review.findings}
    )
    if unknown:
        raise ApprovalError(
            "REVIEW.md has no finding called {0}".format(", ".join(unknown))
        )

    if not review.is_fresh_for(campaign):
        raise ApprovalError(
            "the plan changed after it was reviewed, so the review no longer "
            "describes what you would be approving. Ask the agent to review it "
            "again."
        )

    if review.outcome == "blocked":
        raise ApprovalError(
            "the plan review is blocked, which means it hit something only a "
            "human can settle. Read REVIEW.md, settle it, and have the plan "
            "reviewed again before approving."
        )

    still_open = [
        finding for finding in review.open_findings if finding.identifier not in overrides
    ]
    if still_open:
        lines = "\n".join(
            "  {0} ({1}): {2}".format(finding.identifier, finding.severity, finding.title)
            for finding in still_open
        )
        raise ApprovalError(
            "the plan review left these findings open:\n{0}\n\n"
            "Ask the agent to repair them, or accept one with "
            '--override {1}="your reason".'.format(lines, still_open[0].identifier)
        )


def approve(
    campaign: Path,
    root: Path,
    identity: str,
    date: str,
    overrides: Dict[str, str],
) -> int:
    """Approve the plan and commit. Returns the revision established."""
    check_ready(campaign, root, overrides)

    plan_path = campaign / "MIGRATION.md"
    run_path = campaign / "RUN.md"
    review_path = campaign / "REVIEW.md"
    relative = validator.relative(root, plan_path)
    revision = next_revision(root, relative)
    decisions_text = (campaign / "DECISIONS.md").read_text(encoding="utf-8")
    if revision == 1 and field(decisions_text, "first_approved") is not None:
        raise ApprovalError(
            "DECISIONS.md records first_approved, but this plan has never been "
            "approved. Only this command writes that line, because it ends the "
            "question limit. Delete it, have the agent validate the campaign, "
            "and approve again."
        )

    # The tree is clean at this point, so any failure from here on can be undone
    # by returning to this commit. Without that, a failed commit hook would
    # leave half-applied approval state that the next run would refuse to touch.
    previous_head = git(root, "rev-parse", "HEAD").strip()
    try:
        return _write_and_commit(
            campaign, root, identity, date, overrides, revision, relative
        )
    except ValidationAbort:
        git(root, "reset", "--hard", previous_head)
        raise
    except Exception:
        git(root, "reset", "--hard", previous_head)
        raise


def _write_and_commit(
    campaign: Path,
    root: Path,
    identity: str,
    date: str,
    overrides: Dict[str, str],
    revision: int,
    relative: str,
) -> int:
    plan_path = campaign / "MIGRATION.md"
    run_path = campaign / "RUN.md"
    review_path = campaign / "REVIEW.md"
    decisions_path = campaign / "DECISIONS.md"

    decisions_text = decisions_path.read_text(encoding="utf-8")
    settled = settle_assumptions(decisions_text, identity, date)
    # Ends the question limit. A revert of this commit removes it again.
    if field(settled, "first_approved") is None:
        settled = add_field(settled, "first_approved", date)
    if settled != decisions_text:
        write_atomic(decisions_path, settled)

    if overrides:
        review_text = apply_overrides(
            review_path.read_text(encoding="utf-8"), overrides, identity, date
        )
        # Overriding the last open finding settles the review, so its outcome
        # has to move with it or the record contradicts itself.
        remaining = [
            finding
            for finding in campaign_review.parse_findings(review_text)
            if finding.blocks_approval
        ]
        if not remaining:
            review_text = set_field(review_text, "outcome", "pass")
        write_atomic(review_path, review_text)

    plan_text = plan_path.read_text(encoding="utf-8")
    plan_text = set_field(plan_text, "plan_status", "approved")
    plan_text = set_field(plan_text, "plan_revision", str(revision))
    plan_text = set_nested_field(plan_text, "identity", identity)
    plan_text = set_nested_field(plan_text, "date", date)
    write_atomic(plan_path, plan_text)

    run_text = run_path.read_text(encoding="utf-8")
    run_text = set_field(run_text, "phase", "implementation")
    run_text = set_field(run_text, "result", "PROGRESSED")
    run_text = set_field(run_text, "attempt", "1")
    run_text = set_nested_field(run_text, "plan", "approved")
    run_text = replace_section(
        run_text,
        "Next action",
        "\n- Implement the first dependency-ready slice from the approved plan.\n\n",
    )
    write_atomic(run_path, run_text)

    # The validator requires an approved plan to be committed and to match the
    # commit that established its bytes, so the commit has to happen before the
    # check. The caller rolls back if anything below fails.
    git(
        root,
        "add",
        "--",
        relative,
        validator.relative(root, run_path),
        validator.relative(root, review_path),
        validator.relative(root, decisions_path),
    )
    git(
        root,
        "commit",
        "-m",
        "dart-to-ts({0}): approve migration plan revision {1}".format(
            campaign.name, revision
        ),
    )
    try:
        validator.validate_campaign(campaign, root)
    except validator.ValidationError as error:
        raise ValidationAbort(str(error)) from error
    return revision


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Approve a migration plan.")
    parser.add_argument("campaign", type=Path, help="The campaign directory.")
    parser.add_argument(
        "--identity", required=True, help="Your name, recorded as the approver."
    )
    parser.add_argument("--date", help="Approval date, as YYYY-MM-DD. Defaults to today.")
    parser.add_argument(
        "--override",
        action="append",
        default=[],
        metavar='ID="reason"',
        help="Accept a review finding instead of fixing it.",
    )
    parser.add_argument(
        "--reopen",
        action="append",
        default=[],
        metavar='ID="reason"',
        help="Send a guided or assumed decision back to be answered, and refuse "
        "the approval.",
    )
    args = parser.parse_args(argv)

    campaign = args.campaign.resolve()
    root = campaign_config.resolve_root()
    if root is None:
        print("Could not find the repository root.", file=sys.stderr)
        return 1

    identity = args.identity.strip()
    date = args.date or datetime.date.today().isoformat()
    try:
        if not identity or identity.lower() == "pending":
            raise ApprovalError("--identity must be a real name")
        try:
            valid = datetime.date.fromisoformat(date).isoformat() == date
        except ValueError:
            valid = False
        if not valid:
            raise ApprovalError("--date must be a date, as YYYY-MM-DD")
        overrides = parse_overrides(args.override)
        reopens = parse_reopens(args.reopen)
        if reopens:
            if overrides:
                raise ApprovalError(
                    "send decisions back, or approve the plan. Doing both in one "
                    "command would record an approval of a plan that is no longer "
                    "settled."
                )
            identifiers = reopen(campaign, Path(root), identity, date, reopens)
            print(
                "Sent {0} back to be answered, as {1} on {2}.\n"
                "The plan is not approved. Once somebody answers, update the "
                "branch and run this command again.\n"
                "Push the branch now, so the agent sees what you sent "
                "back.".format(", ".join(identifiers), identity, date)
            )
            return 1
        revision = approve(campaign, Path(root), identity, date, overrides)
    except ApprovalError as error:
        print("Cannot approve this plan: {0}".format(error), file=sys.stderr)
        return 1
    except ValidationAbort as error:
        print(
            "The campaign did not validate, so the approval was rolled back and "
            "the repository is as you left it:\n  {0}".format(error),
            file=sys.stderr,
        )
        return 2

    print(
        "Approved revision {0} of {1}, as {2} on {3}.\n"
        "The campaign can now begin TypeScript work. Push the branch to record "
        "the approval.".format(revision, campaign.name, identity, date)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

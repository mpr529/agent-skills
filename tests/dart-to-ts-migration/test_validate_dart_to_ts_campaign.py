#!/usr/bin/env python3
"""Tests for the Dart-to-TypeScript campaign state validator.

Ported into the plugin from an internal Workiva migration PR. Two things changed
during the port:

* **Import by sibling path, not fixed depth.** The validator now lives one
  directory up (``scripts/``) beside ``campaign_config``. The suite imports it
  by adding ``scripts/`` to ``sys.path`` (mirroring ``test_campaign_config.py``)
  instead of loading a module at a hardcoded ``parents[N]`` offset.
* **Every test builds its own temporary ``campaignRoot``.** ``setUp`` creates a
  throwaway git repo and a campaign under the default ``campaignRoot``
  (``.agents/work/items/dart-to-typescript``). Nothing reaches out to the real
  repository tree, so there is no ``MODULE.parents[3]`` assumption anywhere.

The validator's behavior is unchanged: these tests still exercise frontmatter
and section checks, plan-revision monotonicity, semantic-SHA ancestry, and
final-approval coherence.
"""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# The module under test lives one directory up (``scripts/``). Add it to the
# path so ``import validate_dart_to_ts_campaign`` (and its own
# ``import campaign_config``) resolve when pytest runs from the plugin root with
# ``python3 -m pytest scripts/tests/test_validate_dart_to_ts_campaign.py``.
SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import campaign_config  # noqa: E402  (after sys.path edit)
import campaign_review  # noqa: E402  (after sys.path edit)
import check_campaign_contract  # noqa: E402  (after sys.path edit)
import validate_dart_to_ts_campaign as validator  # noqa: E402  (after sys.path edit)

WORK = """# Convert test

**Directed by:** `octocat`

## Goal
Test.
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
ACCEPTANCE = "`git diff --name-only master...<last_verified_sha>`"
GUIDANCE_FILE = "guidance/how-we-migrate.md"
GUIDANCE_TABLE = """| Document | Read at SHA | Role |
|---|---|---|
| `{0}` | `a1b2c3d` | guidance |

**Reconciled against campaign rules:** 2026-07-23, no conflicts""".format(
    GUIDANCE_FILE
)
GUIDED_DECISION = """### D2 — guided — How network responses are cached

- **Question:** How should the TypeScript module hold network responses?
- **Why it matters:** It decides whether the module needs a Redux store.
- **Options:** A Redux store, component state, or TanStack Query.
- **Recommendation:** TanStack Query, which this repo standardised on.
- **Answer:** Network responses are cached via TanStack Query.
- **Answered by:** `{0}`, at `a1b2c3d`
""".format(
    GUIDANCE_FILE
)
# Most repos configure no guidance, so that is the baseline every test starts
# from; the guidance tests override this section.
PLAN_SECTION_BODY = {"Exact acceptance": ACCEPTANCE, "Guidance": "None configured."}
PLAN_BODY = "# Migration: test\n\n" + "\n".join(
    f"## {heading}\n{PLAN_SECTION_BODY.get(heading, 'Ready.')}\n"
    for heading in PLAN_HEADINGS
)
PENDING_FINAL = [
    "Identity: pending",
    "Date: pending",
    "Decision: pending",
    "Approved SHA: pending",
]
ANSWERED_DECISION = """### D1 — answered — How we prove the panels still work

- **Question:** Which browser test proves this feature works for a user?
- **Why it matters:** It decides what acceptance can mean.
- **Options:** Author one case, or rely on the unit tests.
- **Recommendation:** Author one case.
- **Answer:** Author one production-routing case.
- **Answered by:** Kirk Richardson, 2026-07-23
"""


def questions(count, *, status="answered", start=1, extra=""):
    """``count`` minimal decisions, numbered from ``D<start>``."""
    answer, answered_by = {
        "open": ("pending", "pending"),
        "answered": ("Keep it.", "Kirk Richardson, 2026-07-23"),
        "assumed": ("Keep it.", "pending"),
    }[status]
    return "".join(
        f"### D{number} — {status} — Question {number}\n\n"
        f"- **Question:** Question {number}?\n"
        f"{extra}"
        f"- **Answer:** {answer}\n"
        f"- **Answered by:** {answered_by}\n\n"
        for number in range(start, start + count)
    )


def decisions(*, mode="together", entries=None, outstanding="- None.", front=""):
    body = ANSWERED_DECISION if entries is None else entries
    return f"""---
schema_version: 2
planning_mode: {mode}
{front}---

# Decisions: test

## Decisions

{body}
## Still to ask

{outstanding}
"""


def plan(
    revision=0,
    status="draft",
    baseline="pending",
    identity="pending",
    date="pending",
    extra="",
):
    return f"""---
schema_version: 2
plan_revision: {revision}
plan_status: {status}
modernization_baseline_sha: {baseline}
approval:
  identity: {identity}
  date: {date}
---

{PLAN_BODY}{extra}"""


RESOLVED_FINDING = """### F1 — should-fix — Acceptance row lacks a command

- **Where:** MIGRATION.md § Exact acceptance
- **Evidence:** the row reads "TODO(command)"
- **Repair:** name the exact command
- **Status:** resolved
"""


def review(*, digest, outcome="pass", findings=None, reviewed_at="2026-07-23", round_number=1):
    body = RESOLVED_FINDING if findings is None else findings
    return f"""---
schema_version: 2
plan_digest: {digest}
review_round: {round_number}
outcome: {outcome}
reviewed_at: {reviewed_at}
---

# Plan review: test

## Summary

The plan was reviewed against the charter and the source proof.

## Findings

{body}
## Checked

- MIGRATION.md, WORK.md, and the contract.
"""


def run(
    *,
    phase="planning",
    result="PROGRESSED",
    semantic="none",
    plan_gate="pending",
    final_gate="pending",
    action="Finish the source contract.",
    blockers=None,
    evidence=None,
    resolutions=None,
    final_lines=None,
    attempt=1,
    branch="main",
):
    blockers = blockers or ["None."]
    evidence = evidence or ["Planning evidence."]
    resolutions = resolutions or ["None."]
    final_lines = final_lines or PENDING_FINAL
    attempt_line = f"attempt: {attempt}\n" if attempt else ""
    current_slice = "none" if result == "COMPLETE" else "source-contract"
    return f"""---
schema_version: 2
phase: {phase}
branch: {branch}
current_slice: {current_slice}
result: {result}
{attempt_line}last_verified_sha: {semantic}
gates:
  plan: {plan_gate}
  final: {final_gate}
---

# Run: test
## Current state
Current.
## Next action
- {action}
## Blockers
{chr(10).join(f"- {item}" for item in blockers)}
## Evidence
{chr(10).join(f"- {item}" for item in evidence)}
## Final approval
{chr(10).join(f"- {item}" for item in final_lines)}
## Recent resolutions
{chr(10).join(f"- {item}" for item in resolutions)}
"""


class ValidatorTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.campaign = self.root / ".agents/work/items/dart-to-typescript/test"
        self.campaign.mkdir(parents=True)
        self.command("init", "-b", "main")
        self.command("config", "user.email", "validator@example.com")
        self.command("config", "user.name", "Validator")
        self.write("WORK.md", WORK)
        self.write("MIGRATION.md", plan())
        self.write("RUN.md", run())
        self.write("DECISIONS.md", decisions())
        self.baseline = self.commit("modernization baseline")
        self.write(
            "MIGRATION.md",
            plan(1, "approved", self.baseline, "Plan Approver", "2026-07-23"),
        )
        # Review precedes approval, and its digest ignores the approval fields,
        # so one review covers both the draft and the approved bytes.
        self.write_review()
        self.write(
            "RUN.md",
            run(
                phase="implementation",
                plan_gate="approved",
                action="Implement the accepted slice.",
            ),
        )
        self.commit("approve plan")
        (self.root / "candidate.ts").write_text("export const value = 1;\n")
        self.semantic = self.commit("semantic change")
        self.write_complete()
        self.commit("record run approval")

    def tearDown(self):
        self.temp.cleanup()

    def command(self, *args):
        return subprocess.run(
            ["git", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def commit(self, message):
        self.command("add", "-A")
        self.command("commit", "-m", message)
        return self.command("rev-parse", "HEAD")

    def write(self, name, text):
        (self.campaign / name).write_text(text, encoding="utf-8")

    def complete_text(self, **overrides):
        semantic = overrides.pop("semantic", self.semantic)
        values = dict(
            phase="complete",
            result="COMPLETE",
            semantic=semantic,
            plan_gate="approved",
            final_gate="approved",
            action="None.",
            evidence=[f"Acceptance at {semantic}."],
            final_lines=[
                "Identity: Final Approver",
                "Date: 2026-07-23",
                "Decision: approved",
                f"Approved SHA: {semantic}",
            ],
        )
        values.update(overrides)
        return run(**values)

    def write_complete(self, **overrides):
        self.write("RUN.md", self.complete_text(**overrides))

    def reject(self, pattern):
        with self.assertRaisesRegex(validator.ValidationError, pattern):
            validator.validate_campaign(self.campaign, self.root)

    def validate_plan(self):
        validator.validate_migration(
            validator.read(self.campaign / "MIGRATION.md"), self.root, "master"
        )

    def write_review(self, *, outcome="pass", findings=None, digest=None):
        """Write a REVIEW.md bound to the plan as it currently stands."""
        self.write(
            "REVIEW.md",
            review(
                digest=digest or campaign_review.digest_of(self.campaign),
                outcome=outcome,
                findings=findings,
            ),
        )

    def test_durable_run_approval_validates(self):
        validator.validate_campaign(self.campaign, self.root)

    # ------------------------------------------------------------------ #
    # Plan review gate
    #
    # A human reading a 300-line plan approves it and sees how the campaign
    # goes. An adversarial reviewer reads it first, and the validator makes
    # that unskippable from awaiting-plan-approval onward.
    # ------------------------------------------------------------------ #

    def test_missing_review_blocks_awaiting_plan_approval(self):
        (self.campaign / "REVIEW.md").unlink()
        self.write("MIGRATION.md", plan())
        self.write(
            "RUN.md",
            run(
                phase="awaiting-plan-approval",
                result="NEEDS_HUMAN",
                action="Obtain plan approval.",
            ),
        )
        self.commit("seek approval without review")
        self.reject("plan review has not run")

    def test_missing_review_is_allowed_while_planning(self):
        (self.campaign / "REVIEW.md").unlink()
        self.write("MIGRATION.md", plan())
        self.write("RUN.md", run(phase="planning", result="PROGRESSED"))
        self.commit("planning without review yet")
        validator.validate_campaign(self.campaign, self.root)

    def test_stale_review_blocks_approval(self):
        self.write("MIGRATION.md", plan(extra="\nA late plan change.\n"))
        self.write(
            "RUN.md",
            run(
                phase="awaiting-plan-approval",
                result="NEEDS_HUMAN",
                action="Obtain plan approval.",
            ),
        )
        self.commit("edit the plan after review")
        self.reject("plan changed after it was reviewed")

    def test_open_finding_blocks_approval(self):
        self.write("MIGRATION.md", plan())
        self.write_review(
            outcome="changes-needed",
            findings="""### F1 — blocker — Acceptance names the wrong diff base

- **Where:** MIGRATION.md § Exact acceptance
- **Evidence:** the row diffs against integration/dart-to-ts-base
- **Repair:** diff against master
- **Status:** open
""",
        )
        self.write(
            "RUN.md",
            run(
                phase="awaiting-plan-approval",
                result="NEEDS_HUMAN",
                action="Obtain plan approval.",
            ),
        )
        self.commit("seek approval with an open finding")
        self.reject("review findings are still open: F1")

    def test_planning_may_need_a_human_for_an_open_finding(self):
        """The state that escalates a finding only a person can settle.

        Such a plan must not enter awaiting-plan-approval, because it is not
        ready to approve, and it is not BLOCKED, because nothing technical is
        stuck. Planning therefore has to accept NEEDS_HUMAN.
        """
        self.write("MIGRATION.md", plan())
        self.write_review(
            outcome="changes-needed",
            findings="""### F1 — blocker — Scope conflicts with the charter

- **Where:** MIGRATION.md § Boundaries
- **Evidence:** WORK.md excludes the panel the plan migrates
- **Repair:** narrow the plan, or widen the charter
- **Status:** open
""",
        )
        self.write(
            "RUN.md",
            run(
                phase="planning",
                result="NEEDS_HUMAN",
                action="Ask the approver to settle finding F1.",
            ),
        )
        self.commit("escalate an unsettled plan finding")
        validator.validate_campaign(self.campaign, self.root)

    def test_overridden_finding_allows_approval(self):
        self.write("MIGRATION.md", plan())
        self.write_review(
            findings="""### F1 — blocker — No frozen oracle case exists

- **Where:** MIGRATION.md § Source behavior and API dispositions
- **Evidence:** the frozen-case table is empty
- **Repair:** author one production-routing case
- **Status:** overridden
- **Override:** Kirk Richardson, 2026-07-23 - we accept the paired-native judge.
""",
        )
        self.write(
            "RUN.md",
            run(
                phase="awaiting-plan-approval",
                result="NEEDS_HUMAN",
                action="Obtain plan approval.",
            ),
        )
        self.commit("override a finding")
        validator.validate_campaign(self.campaign, self.root)

    def test_override_without_a_named_human_fails(self):
        self.write("MIGRATION.md", plan())
        self.write_review(
            findings="""### F1 — blocker — No frozen oracle case exists

- **Where:** MIGRATION.md § Source behavior
- **Evidence:** the table is empty
- **Repair:** author one case
- **Status:** overridden
""",
        )
        self.write(
            "RUN.md",
            run(
                phase="awaiting-plan-approval",
                result="NEEDS_HUMAN",
                action="Obtain plan approval.",
            ),
        )
        self.commit("override with no record")
        self.reject("overridden but records no override")

    def test_pass_outcome_with_an_open_blocker_fails(self):
        self.write("MIGRATION.md", plan())
        self.write_review(
            findings="""### F1 — blocker — Something is wrong

- **Where:** MIGRATION.md
- **Evidence:** cited
- **Repair:** fix it
- **Status:** open
""",
        )
        self.write(
            "RUN.md",
            run(
                phase="awaiting-plan-approval",
                result="NEEDS_HUMAN",
                action="Obtain plan approval.",
            ),
        )
        self.commit("claim pass with an open blocker")
        self.reject("outcome is pass but these findings are still open")

    # ------------------------------------------------------------------ #
    # Planning decision gate
    #
    # Planning is the interactive half of a campaign. An agent that answers its
    # own question and drafts on freezes a guess into an approved plan, so the
    # log has to be settled before a human is asked to approve anything.
    # ------------------------------------------------------------------ #

    def seek_approval(self, plan_text=None):
        self.write("MIGRATION.md", plan() if plan_text is None else plan_text)
        # Reverting to a draft changes the recorded baseline, which the digest
        # covers, so the review has to be rebound to the plan under test.
        self.write_review()
        self.write(
            "RUN.md",
            run(
                phase="awaiting-plan-approval",
                result="NEEDS_HUMAN",
                action="Obtain plan approval.",
            ),
        )

    def test_missing_decision_log_blocks_awaiting_plan_approval(self):
        (self.campaign / "DECISIONS.md").unlink()
        self.seek_approval()
        self.commit("seek approval with no decision log")
        self.reject("no decision log")

    def test_missing_decision_log_is_allowed_while_planning(self):
        (self.campaign / "DECISIONS.md").unlink()
        self.write("MIGRATION.md", plan())
        self.write("RUN.md", run(phase="planning", result="PROGRESSED"))
        self.commit("planning before the first question")
        validator.validate_campaign(self.campaign, self.root)

    def test_open_question_blocks_awaiting_plan_approval(self):
        self.write(
            "DECISIONS.md",
            decisions(
                entries="""### D1 — open — How we prove the panels still work

- **Question:** Which browser test proves this feature works for a user?
- **Why it matters:** It decides what acceptance can mean.
- **Options:** Author one case, or rely on the unit tests.
- **Recommendation:** Author one case.
- **Answer:** pending
- **Answered by:** pending
"""
            ),
        )
        self.seek_approval()
        self.commit("seek approval with an unanswered question")
        self.reject("still unanswered: D1")

    def test_open_question_is_allowed_while_planning(self):
        self.write(
            "DECISIONS.md",
            decisions(
                entries="""### D1 — open — How we prove the panels still work

- **Question:** Which browser test proves this feature works for a user?
- **Why it matters:** It decides what acceptance can mean.
- **Options:** Author one case, or rely on the unit tests.
- **Recommendation:** Author one case.
- **Answer:** pending
- **Answered by:** pending
"""
            ),
        )
        self.write("MIGRATION.md", plan())
        self.write(
            "RUN.md",
            run(
                phase="planning",
                result="NEEDS_HUMAN",
                action="Ask Kirk which browser test proves this works.",
            ),
        )
        self.commit("wait on an open question")
        validator.validate_campaign(self.campaign, self.root)

    def test_unset_planning_mode_blocks_awaiting_plan_approval(self):
        self.write("DECISIONS.md", decisions(mode="unset"))
        self.seek_approval()
        self.commit("seek approval without choosing a planning mode")
        self.reject("nobody chose how to build this plan")

    def test_unasked_question_blocks_awaiting_plan_approval(self):
        self.write(
            "DECISIONS.md",
            decisions(outstanding="- Which commit finished the Dart cleanup?"),
        )
        self.seek_approval()
        self.commit("seek approval owing a question")
        self.reject("you have not asked")

    ASSUMED_DECISION = """### D1 — assumed — Which commit finished the Dart cleanup

- **Question:** Which commit finished the Dart cleanup for this package?
- **Why it matters:** The plan freezes it as the modernization baseline.
- **Options:** The last cleanup commit, or an earlier tagged one.
- **Recommendation:** The last cleanup commit.
- **Answer:** The last cleanup commit on this package.
- **Answered by:** pending
"""

    def test_an_assumption_is_legal_in_either_mode(self):
        for mode in ("together", "draft"):
            self.write("DECISIONS.md", decisions(mode=mode, entries=self.ASSUMED_DECISION))
            self.seek_approval()
            self.commit_if_dirty(f"assume an answer in {mode} mode")
            validator.validate_campaign(self.campaign, self.root)

    def test_a_stop_the_line_question_cannot_be_assumed(self):
        entries = self.ASSUMED_DECISION.replace(
            "- **Why it matters:**",
            "- **Stop the line:** modernization\n- **Why it matters:**",
        )
        self.write("DECISIONS.md", decisions(mode="draft", entries=entries))
        self.seek_approval()
        self.commit("assume the modernization baseline")
        self.reject("stop-the-line question, so a person must answer it")

    def test_an_amendment_is_not_counted_against_the_question_limit(self):
        """The limit ended at the first approval; an amendment asks what it needs."""
        self.write(
            "DECISIONS.md",
            decisions(entries=questions(11), front="first_approved: 2026-07-23\n"),
        )
        self.seek_approval()
        self.commit("amend the approved plan after eleven answers")
        validator.validate_campaign(self.campaign, self.root)

    def test_an_approved_plan_in_history_does_not_end_the_limit(self):
        """Only the approval command's record does; a revert keeps the old commit."""
        self.write("DECISIONS.md", decisions(entries=questions(11)))
        self.seek_approval()
        self.commit("seek approval again after eleven answers")
        self.reject("11 architectural questions count toward the limit of 10")

    def test_the_question_limit_ends_at_the_first_approval(self):
        """Approval turns accepted assumptions into answers, which must not count."""
        self.write("DECISIONS.md", decisions(entries=questions(11)))
        self.write("RUN.md", self.implementation_run())
        validator.validate_campaign(self.campaign, self.root)

    def test_an_answer_needs_a_named_person(self):
        self.write(
            "DECISIONS.md",
            decisions(
                entries=ANSWERED_DECISION.replace(
                    "- **Answered by:** Kirk Richardson, 2026-07-23",
                    "- **Answered by:** pending",
                )
            ),
        )
        self.seek_approval()
        self.commit("answer with nobody's name on it")
        self.reject("decision D1 names nobody")

    # ------------------------------------------------------------------ #
    # Guidance provenance
    #
    # Guidance leaves no trace of its own. Without these checks a plan
    # cannot say whether the agent read the repo's conventions, compared
    # them against the campaign rules, or invented an answer and pinned it
    # on a file.
    # ------------------------------------------------------------------ #

    @staticmethod
    def plan_recording_guidance(body=GUIDANCE_TABLE):
        return plan().replace("## Guidance\nNone configured.", "## Guidance\n" + body)

    def test_missing_guidance_section_blocks_awaiting_plan_approval(self):
        self.seek_approval(plan().replace("## Guidance\nNone configured.\n\n", ""))
        self.commit("seek approval with no guidance section")
        self.reject("missing sections: Guidance")

    def test_missing_guidance_section_is_allowed_while_planning(self):
        self.write("MIGRATION.md", plan().replace("## Guidance\nNone configured.\n\n", ""))
        self.write_review()
        self.write("RUN.md", run())
        self.commit("plan without a guidance section yet")
        validator.validate_campaign(self.campaign, self.root)

    def test_an_unfilled_guidance_section_blocks_approval(self):
        """A table with no rows is not a recorded result.

        The template's own TODO( row is refused earlier, as a placeholder.
        """
        self.seek_approval(self.plan_recording_guidance("| Document | Read at SHA |\n|---|---|"))
        self.commit("seek approval with the guidance template unfilled")
        self.reject("Guidance section records nothing")

    def test_none_configured_satisfies_the_section(self):
        """Most repos have no guidance, and saying so is a recorded result."""
        self.seek_approval()
        self.commit("seek approval with no guidance configured")
        validator.validate_campaign(self.campaign, self.root)

    def test_recorded_guidance_satisfies_the_section(self):
        self.seek_approval(self.plan_recording_guidance())
        self.commit("seek approval recording the guidance read")
        validator.validate_campaign(self.campaign, self.root)

    def test_a_table_without_the_role_column_is_still_read(self):
        """Plans written before the template had a Role column stay valid."""
        two_columns = GUIDANCE_TABLE.replace(" Role |", "").replace("|---|---|---|", "|---|---|")
        self.seek_approval(self.plan_recording_guidance(two_columns.replace(" guidance |", "")))
        self.write("DECISIONS.md", decisions(entries=ANSWERED_DECISION + "\n" + GUIDED_DECISION))
        self.commit("seek approval with a two-column guidance table")
        validator.validate_campaign(self.campaign, self.root)

    def test_a_guided_decision_must_cite_guidance_the_plan_records(self):
        """The only check that can catch a citation the agent invented."""
        self.write(
            "DECISIONS.md", decisions(entries=ANSWERED_DECISION + "\n" + GUIDED_DECISION)
        )
        self.seek_approval()
        self.commit("cite guidance the plan never recorded")
        self.reject("cite guidance the plan does not record")

    def test_a_guided_decision_citing_recorded_guidance_validates(self):
        self.write(
            "DECISIONS.md", decisions(entries=ANSWERED_DECISION + "\n" + GUIDED_DECISION)
        )
        self.seek_approval(self.plan_recording_guidance())
        self.commit("record the guidance the decision cites")
        validator.validate_campaign(self.campaign, self.root)

    def test_an_invented_citation_fails_even_while_planning(self):
        """A fabricated citation is wrong immediately, not only at the gate."""
        self.write(
            "DECISIONS.md", decisions(entries=ANSWERED_DECISION + "\n" + GUIDED_DECISION)
        )
        self.write("MIGRATION.md", plan())
        self.write_review()
        self.write("RUN.md", run())
        self.commit("cite guidance the plan never recorded, while planning")
        self.reject("cite guidance the plan does not record")

    def commit_if_dirty(self, message):
        if self.command("status", "--porcelain"):
            self.commit(message)

    # ------------------------------------------------------------------ #
    # The attempt rule
    #
    # A slice gets thresholds.continueMaxAttempts cycles. A run that keeps
    # recording progress past that is churning, and only a person can decide
    # what changes.
    # ------------------------------------------------------------------ #

    def implementation_run(self, **overrides):
        values = dict(
            phase="implementation",
            plan_gate="approved",
            action="Implement the accepted slice.",
        )
        values.update(overrides)
        return run(**values)

    def test_the_last_allowed_attempt_validates(self):
        self.write("RUN.md", self.implementation_run(attempt=3))
        validator.validate_campaign(self.campaign, self.root)

    def test_progress_past_the_attempt_limit_fails(self):
        self.write("RUN.md", self.implementation_run(attempt=4))
        self.reject(r"attempt 4 is past thresholds\.continueMaxAttempts \(3\)")

    def test_the_attempt_message_names_both_ways_to_stop(self):
        self.write("RUN.md", self.implementation_run(attempt=4))
        self.reject(
            "record BLOCKED for a technical cause, or return to planning with "
            "NEEDS_HUMAN"
        )

    def test_the_attempt_limit_applies_during_acceptance(self):
        self.write(
            "RUN.md",
            self.implementation_run(
                phase="acceptance",
                semantic=self.semantic,
                evidence=[f"Acceptance at {self.semantic}."],
                attempt=4,
            ),
        )
        self.reject("attempt 4 is past")

    def test_a_stopped_slice_may_record_its_attempts(self):
        self.write(
            "RUN.md",
            self.implementation_run(
                phase="blocked",
                result="BLOCKED",
                blockers=["The generator fails on this slice."],
                action="Ask the escalation reviewer about the generator.",
                attempt=4,
            ),
        )
        validator.validate_campaign(self.campaign, self.root)

    def test_a_slice_stopped_by_its_plan_returns_to_planning(self):
        """NEEDS_HUMAN is not legal during implementation, so the plan is amended."""
        self.write("MIGRATION.md", plan(extra="\nThe judge changes.\n"))
        self.write(
            "RUN.md",
            run(
                result="NEEDS_HUMAN",
                action="Ask the plan approver whether the judge may change.",
                attempt=4,
            ),
        )
        self.commit("return the plan to draft after an attempt stop")
        validator.validate_campaign(self.campaign, self.root)

    def test_planning_turns_are_not_attempts(self):
        self.write("MIGRATION.md", plan())
        self.write("RUN.md", run(attempt=7))
        self.commit("plan at length")
        validator.validate_campaign(self.campaign, self.root)

    def test_the_limit_comes_from_the_contract(self):
        config = campaign_config.deep_merge(
            campaign_config.DEFAULTS, {"thresholds": {"continueMaxAttempts": 5}}
        )
        self.write("RUN.md", self.implementation_run(attempt=5))
        validator.validate_campaign(self.campaign, self.root, config)

    def test_a_limit_that_is_not_a_whole_number_fails(self):
        config = campaign_config.deep_merge(
            campaign_config.DEFAULTS, {"thresholds": {"continueMaxAttempts": "3"}}
        )
        self.write("RUN.md", self.implementation_run(attempt=1))
        with self.assertRaisesRegex(
            validator.ValidationError, r"continueMaxAttempts is '3'"
        ):
            validator.validate_campaign(self.campaign, self.root, config)

    # ------------------------------------------------------------------ #
    # Schema version and acceptance base
    # ------------------------------------------------------------------ #

    def test_schema_version_one_points_at_the_last_plugin_that_upgrades_it(self):
        self.write("MIGRATION.md", plan().replace("schema_version: 2", "schema_version: 1"))
        self.commit("downgrade schema")
        self.reject(r"migrate_dart_to_ts_campaign\.py from plugin 0\.5\.1")

    def test_acceptance_diffing_the_wrong_base_fails(self):
        self.write(
            "MIGRATION.md",
            plan().replace(
                "git diff --name-only master...",
                "git diff --name-only integration/dart-to-ts-base...",
            ),
        )
        self.commit("freeze the wrong diff base")
        self.reject("campaign PR targets master")

    def test_acceptance_base_may_contain_periods(self):
        # A ref such as release/v2.0 must not be truncated at its first period,
        # which would compare it against the wrong base.
        self.write(
            "MIGRATION.md",
            plan().replace(
                "git diff --name-only master...",
                "git diff --name-only release/v2.0...",
            ),
        )
        self.commit("use a dotted release branch")
        with self.assertRaisesRegex(
            validator.ValidationError, r"diffs against release/v2\.0"
        ):
            self.validate_plan()

    def test_a_draft_may_keep_the_template_base(self):
        self.write("MIGRATION.md", plan().replace("master...", "TODO(prBase)..."))
        self.validate_plan()

    def test_an_approved_plan_must_diff_against_the_pr_base(self):
        approved = plan(1, "approved", self.baseline, "Plan Approver", "2026-07-23")
        self.write("MIGRATION.md", approved.replace("master...", "TODO(prBase)..."))
        with self.assertRaisesRegex(
            validator.ValidationError, r"diffs against TODO\(prBase\)"
        ):
            self.validate_plan()

    def test_acceptance_without_a_changed_path_check_fails(self):
        self.write(
            "MIGRATION.md", plan().replace(ACCEPTANCE, "We will look at the diff.")
        )
        self.commit("drop the changed-path check")
        self.reject("must classify changed paths")

    def test_missing_branch_claim_fails(self):
        self.write("RUN.md", run().replace("branch: main\n", ""))
        self.commit("drop the branch claim")
        self.reject("missing RUN fields: branch")

    def test_touched_then_reverted_semantic_path_fails(self):
        product = self.root / "candidate.ts"
        product.write_text("export const value = 2;\n")
        self.commit("touch semantic path")
        product.write_text("export const value = 1;\n")
        self.commit("revert semantic path")
        self.reject("commits after semantic SHA touched candidate.ts")

    def test_dirty_and_staged_semantic_changes_fail(self):
        product = self.root / "candidate.ts"
        for staged in (False, True):
            with self.subTest(staged=staged):
                product.write_text("export const value = 2;\n")
                if staged:
                    self.command("add", "candidate.ts")
                self.reject("dirty semantic changes outside RUN.md")
                self.command("reset", "HEAD", "candidate.ts")
                product.write_text("export const value = 1;\n")

    def test_nonancestor_semantic_sha_fails(self):
        self.write_complete(semantic="b" * 40)
        self.reject("last_verified_sha must be an ancestor")

    def test_same_revision_new_approved_bytes_fail(self):
        self.write(
            "MIGRATION.md",
            plan(1, "approved", self.baseline, "Plan Approver", "2026-07-23", "\nChanged.\n"),
        )
        self.commit("change approved bytes")
        with self.assertRaisesRegex(validator.ValidationError, "must establish revision 2"):
            self.validate_plan()

    def test_unapproved_draft_cannot_bypass_revision_increment(self):
        self.write("MIGRATION.md", plan(extra="\nDraft amendment.\n"))
        self.commit("draft amendment")
        self.write(
            "MIGRATION.md",
            plan(3, "approved", self.baseline, "Approver", "2026-07-24", "\nAmended.\n"),
        )
        self.commit("skip revision two")
        with self.assertRaisesRegex(validator.ValidationError, "must establish revision 2"):
            self.validate_plan()

    def test_revision_two_amendment_with_generics_passes(self):
        self.write("MIGRATION.md", plan(extra="\nDraft amendment.\n"))
        self.commit("draft amendment")
        self.write(
            "MIGRATION.md",
            plan(
                2,
                "approved",
                self.baseline,
                "Amendment Approver",
                "2026-07-24",
                "\nAccepted TypeScript shape: `Map<string, Array<T>>`.\n",
            ),
        )
        self.commit("approve revision two")
        self.validate_plan()

    def test_approved_todo_and_dirty_plan_fail(self):
        self.write(
            "MIGRATION.md",
            plan(2, "approved", self.baseline, "Approver", "2026-07-24", "\nTODO(command)\n"),
        )
        self.commit("approve incomplete plan")
        with self.assertRaisesRegex(validator.ValidationError, "TODO sentinel"):
            self.validate_plan()
        self.write("MIGRATION.md", (self.campaign / "MIGRATION.md").read_text() + "dirty")
        with self.assertRaisesRegex(validator.ValidationError, "committed and clean"):
            self.validate_plan()
        self.command("add", self.campaign / "MIGRATION.md")
        with self.assertRaisesRegex(validator.ValidationError, "committed and clean"):
            self.validate_plan()

    def test_nonancestor_baseline_fails(self):
        self.write(
            "MIGRATION.md",
            plan(2, "approved", "d" * 40, "Approver", "2026-07-24", "\nAmended.\n"),
        )
        self.commit("invalid baseline")
        with self.assertRaisesRegex(validator.ValidationError, "baseline"):
            self.validate_plan()

    def test_blank_final_identity_fails(self):
        self.write_complete(
            final_lines=[
                "Identity:   ",
                "Date: 2026-07-23",
                "Decision: approved",
                f"Approved SHA: {self.semantic}",
            ]
        )
        self.reject("invalid COMPLETE approval")

    def test_final_approval_shape_and_date_fail(self):
        cases = [
            (
                [
                    "Identity: One",
                    "Identity: Two",
                    "Date: 2026-07-23",
                    "Decision: approved",
                    f"Approved SHA: {self.semantic}",
                ],
                "duplicate",
            ),
            (
                [
                    "Identity: One",
                    "Date: 2026-02-30",
                    "Decision: approved",
                    f"Approved SHA: {self.semantic}",
                ],
                "invalid COMPLETE",
            ),
            (
                [
                    "Identity: One",
                    "Date: 2026-07-23",
                    "Decision: approved",
                ],
                "missing final approval",
            ),
        ]
        for final_lines, message in cases:
            with self.subTest(message=message):
                self.write_complete(final_lines=final_lines)
                self.reject(message)

    def test_pending_gate_rejects_body_approval(self):
        self.write(
            "RUN.md",
            run(
                phase="awaiting-final-approval",
                result="NEEDS_HUMAN",
                semantic=self.semantic,
                plan_gate="approved",
                action="Obtain final approval.",
                evidence=[f"Acceptance at {self.semantic}."],
                final_lines=[
                    "Identity: Approver",
                    "Date: 2026-07-23",
                    "Decision: approved",
                    f"Approved SHA: {self.semantic}",
                ],
            ),
        )
        self.reject("pending final gate")

    def test_awaiting_plan_approval_rejects_approved_plan_and_gate(self):
        self.write(
            "RUN.md",
            run(
                phase="awaiting-plan-approval",
                result="NEEDS_HUMAN",
                plan_gate="approved",
                action="Obtain plan approval.",
            ),
        )
        self.reject("gates are incompatible with awaiting-plan-approval")
        self.write("MIGRATION.md", plan())
        # Reverting to a draft changes the recorded baseline, and the digest
        # covers the baseline, so the review must be redone.
        self.write_review()
        self.write(
            "RUN.md",
            run(
                phase="awaiting-plan-approval",
                result="NEEDS_HUMAN",
                action="Obtain plan approval.",
            ),
        )
        validator.validate_campaign(self.campaign, self.root)

    def test_impossible_run_states_fail(self):
        cases = [
            (dict(blockers=["Unresolved."]), "blocker state"),
            (dict(evidence=[str(i) for i in range(6)]), "limits"),
            (dict(resolutions=[str(i) for i in range(4)]), "limits"),
            (dict(action="Keep working."), "next action"),
            (dict(attempt=False), "missing RUN fields"),
            (dict(phase="implementation"), "incompatible"),
            (dict(plan_gate="pending"), "gates are incompatible"),
        ]
        for values, message in cases:
            with self.subTest(message=message):
                self.write_complete(**values)
                self.reject(message)

    def test_run_rejects_duplicate_sections_prose_and_bad_slice(self):
        valid = self.complete_text()
        cases = [
            (
                valid + "\n## Blockers\n- None.\n",
                "duplicate sections: Blockers",
            ),
            (
                valid.replace("## Blockers\n", "## Blockers\nProse.\n"),
                "Blockers must contain bullets only",
            ),
            (
                valid.replace(
                    "- None.\n## Evidence",
                    "- None.\n  Indented prose.\n## Evidence",
                ),
                "Blockers must contain bullets only",
            ),
            (
                valid.replace("- None.\n## Evidence", "- None.\n- Extra.\n## Evidence"),
                "None blocker must stand alone",
            ),
            (
                valid.replace("current_slice: none", "current_slice: ../bad"),
                "invalid current_slice",
            ),
        ]
        for text, message in cases:
            with self.subTest(message=message):
                self.write("RUN.md", text)
                self.reject(message)

    def test_a_complete_campaign_needs_no_directed_by(self):
        """It sends no more requests, so a registration from 0.6.0 still validates."""
        self.write("WORK.md", WORK.replace("**Directed by:** `octocat`\n", ""))
        semantic = self.commit("a registration from before Directed by")
        self.write_complete(semantic=semantic)
        self.commit("record run approval")
        validator.validate_campaign(self.campaign, self.root)

    def test_a_running_campaign_needs_directed_by(self):
        self.write("WORK.md", WORK.replace("**Directed by:** `octocat`\n", ""))
        semantic = self.commit("a registration from before Directed by")
        self.write(
            "RUN.md",
            run(
                phase="implementation",
                plan_gate="approved",
                semantic=semantic,
                action="Implement the next slice.",
                evidence=[f"Slice verified at {semantic}."],
            ),
        )
        self.commit("back to implementation")
        self.reject("Directed by must give the GitHub handle")

    def test_work_only_and_partial_discovery(self):
        parent = self.root / ".agents/work/items/dart-to-typescript"
        work_only = parent / "work-only"
        work_only.mkdir()
        (work_only / "WORK.md").write_text(WORK)
        validator.validate_campaign(work_only, self.root)
        self.assertIn(work_only, validator.campaign_directories(self.root))
        (work_only / "MIGRATION.md").write_text(plan())
        with self.assertRaisesRegex(validator.ValidationError, "WORK.md alone"):
            validator.validate_campaign(work_only, self.root)


class UndecidedPlanTest(unittest.TestCase):
    """A plan may hold TODO( while planning, but not once it waits for approval."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.campaign = self.root / ".agents/work/items/dart-to-typescript/test"
        self.campaign.mkdir(parents=True)
        (self.campaign / "WORK.md").write_text(WORK, encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def validate(self, phase, placeholder="TODO(prBase)..."):
        (self.campaign / "MIGRATION.md").write_text(
            plan().replace("master...", placeholder), encoding="utf-8"
        )
        result = "PROGRESSED" if phase == "planning" else "NEEDS_HUMAN"
        (self.campaign / "RUN.md").write_text(
            run(phase=phase, result=result), encoding="utf-8"
        )
        validator.validate_campaign(self.campaign, self.root)

    def test_a_plan_being_written_may_keep_the_template_base(self):
        self.validate("planning")

    def test_a_plan_waiting_for_approval_may_not(self):
        for placeholder in ("TODO(prBase)...", "master... TBD: which base"):
            with self.subTest(placeholder=placeholder):
                with self.assertRaisesRegex(
                    validator.ValidationError,
                    r"MIGRATION\.md: the plan still contains TODO\( or TBD:, so it "
                    r"is not ready for approval",
                ):
                    self.validate("awaiting-plan-approval", placeholder)


TEMPLATES = Path(validator.__file__).resolve().parents[1] / "templates/campaign"


class TemplateTest(unittest.TestCase):
    """A campaign registered from the templates, as planning step 2 says."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.campaign = self.root / ".agents/work/items/dart-to-typescript/date-picker"
        self.campaign.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "-b", "master"], cwd=self.root, check=True)
        for name in ("WORK.md", "MIGRATION.md", "RUN.md", "DECISIONS.md"):
            text = (TEMPLATES / name).read_text(encoding="utf-8")
            (self.campaign / name).write_text(text, encoding="utf-8")
        self.edit(
            "WORK.md",
            "`<GitHub handle of the person who started this campaign>`",
            "`octocat`",
        )
        self.edit("RUN.md", "<candidate>", "date-picker")
        text = (self.campaign / "DECISIONS.md").read_text(encoding="utf-8")
        head, rest = text.split("### D1", 1)
        self.write_decisions(head + "## Still to ask" + rest.split("## Still to ask", 1)[1])

    def tearDown(self):
        self.temp.cleanup()

    def edit(self, name, old, new):
        path = self.campaign / name
        path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    def write_decisions(self, text):
        (self.campaign / "DECISIONS.md").write_text(text, encoding="utf-8")

    def test_a_new_campaign_validates(self):
        validator.validate_campaign(self.campaign, self.root)

    def test_the_guidance_table_records_each_documents_role(self):
        """planning.md records a path, a commit, and a role for each document."""
        text = (TEMPLATES / "MIGRATION.md").read_text(encoding="utf-8")
        header = next(line for line in text.splitlines() if line.startswith("| Document"))
        self.assertEqual(header, "| Document | Read at SHA | Role |")
        row = "| `docs/architecture.md` | `a1b2c3d` | architecture |"
        self.assertEqual(
            validator.PROVENANCE_ROW.search(row).group("path"), "docs/architecture.md"
        )

    def test_a_new_campaign_still_counts_its_questions(self):
        self.edit("DECISIONS.md", "## Still to ask", questions(11, status="open") + "\n## Still to ask")
        with self.assertRaisesRegex(
            validator.ValidationError,
            "11 architectural questions count toward the limit of 10",
        ):
            validator.validate_campaign(self.campaign, self.root)


class DirectedByTest(unittest.TestCase):
    """A null reviewer key sends the plan to the person in Directed by.

    These campaigns are new, so they are planning and can still send requests.
    """

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.campaign = self.root / ".agents/work/items/dart-to-typescript/test"
        self.campaign.mkdir(parents=True)
        (self.campaign / "MIGRATION.md").write_text(plan(), encoding="utf-8")
        (self.campaign / "RUN.md").write_text(run(), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def validate(self, line, reviewers=None):
        (self.campaign / "WORK.md").write_text(
            WORK.replace("**Directed by:** `octocat`", line), encoding="utf-8"
        )
        config = campaign_config.deep_merge(
            campaign_config.DEFAULTS, {"reviewers": reviewers or {}}
        )
        validator.validate_campaign(self.campaign, self.root, config)

    def test_a_person_handle_passes(self):
        for line in (
            "**Directed by:** `octocat`",
            "**Directed by:** Octo-Cat",
            "- **Directed by:** `a1`",
        ):
            with self.subTest(line=line):
                self.validate(line)

    def test_anything_else_fails_while_a_reviewer_key_is_null(self):
        for line in (
            "**Directed by:** `<GitHub handle of the person who started this campaign>`",
            "**Directed by:**",
            "",
            "**Directed by:** `cursor[bot]`",
            "**Directed by:** `@octocat`",
            "**Directed by:** Kirk Richardson",
            "**Directed by:** pending",
            "**Directed by:** TODO",
            "**Directed by:** `todo`",
            "**Directed by:** octo--cat",
            "**Directed by:** " + "a" * 40,
        ):
            for reviewers in ({}, {"planApproval": "lead-wk"}, {"blocked": "platform-wk"}):
                with self.subTest(line=line, reviewers=reviewers):
                    with self.assertRaisesRegex(
                        validator.ValidationError,
                        "Directed by must give the GitHub handle of the person who "
                        "started the campaign",
                    ):
                        self.validate(line, reviewers)

    def test_the_example_in_the_error_does_not_pass(self):
        """Copying the example out of the message must not satisfy the check."""
        with self.assertRaises(validator.ValidationError) as caught:
            self.validate("")
        example = re.search(r"as (\*\*Directed by:\*\* `[^`]*`)", str(caught.exception))
        with self.assertRaisesRegex(validator.ValidationError, "Directed by must give"):
            self.validate(example.group(1))

    def test_no_handle_is_needed_when_the_contract_names_both_reviewers(self):
        self.validate("", {"planApproval": "lead-wk", "blocked": "platform-wk"})

    def test_a_registration_alone_is_not_checked(self):
        """On the default branch, WORK.md alone is all a campaign leaves.

        Its requests come from its own branch, where the rest of its state is.
        """
        (self.campaign / "MIGRATION.md").unlink()
        (self.campaign / "RUN.md").unlink()
        self.validate("")


class QuestionLimitTest(unittest.TestCase):
    """The architectural question limit, on a plan that was never approved.

    ``ValidatorTest`` starts from an approved plan, where the limit no longer
    applies, so these tests build a campaign that is still in its first
    planning conversation.
    """

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.campaign = self.root / ".agents/work/items/dart-to-typescript/test"
        self.campaign.mkdir(parents=True)
        self.git("init", "-b", "main")
        self.write("WORK.md", WORK)
        self.commit("register the campaign")
        self.write("MIGRATION.md", plan())
        self.write("RUN.md", run())

    def tearDown(self):
        self.temp.cleanup()

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def write(self, name, text):
        (self.campaign / name).write_text(text, encoding="utf-8")

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "--allow-empty", "-m", message)

    def validate(self, entries, *, limit=None, mode="together", front=""):
        self.write("DECISIONS.md", decisions(mode=mode, entries=entries, front=front))
        self.commit("record the planning questions")
        config = None
        if limit is not None:
            config = campaign_config.deep_merge(
                campaign_config.DEFAULTS,
                {"thresholds": {"maxArchitecturalQuestions": limit}},
            )
        validator.validate_campaign(self.campaign, self.root, config)

    def test_the_default_limit_allows_ten_questions(self):
        self.validate(questions(5) + questions(5, status="open", start=6))

    def test_an_eleventh_question_fails_while_planning(self):
        """The agent writes questions down before asking, so this fails in time."""
        with self.assertRaisesRegex(
            validator.ValidationError,
            r"11 architectural questions count toward the limit of 10 in "
            r"thresholds\.maxArchitecturalQuestions: D1, D2, .*, D11\.",
        ):
            self.validate(questions(10) + questions(1, status="open", start=11))

    def test_the_limit_applies_while_awaiting_approval(self):
        self.write(
            "RUN.md",
            run(
                phase="awaiting-plan-approval",
                result="NEEDS_HUMAN",
                action="Obtain plan approval.",
            ),
        )
        with self.assertRaisesRegex(validator.ValidationError, "limit of 10"):
            self.validate(questions(11))

    def test_decisions_the_agent_did_not_choose_to_ask_do_not_count(self):
        self.validate(
            questions(10)
            + questions(3, status="assumed", start=11)
            + questions(1, status="open", start=14, extra="- **Stop the line:** scope\n")
            + questions(1, start=15, extra="- **Raised by:** Kirk Richardson\n")
            + questions(
                1,
                start=16,
                extra="- **Reopened:** Kirk Richardson, 2026-07-23 - check again\n",
            ),
            mode="draft",
        )

    def test_the_limit_comes_from_the_contract(self):
        self.validate(questions(12), limit=12)
        with self.assertRaisesRegex(validator.ValidationError, "limit of 2"):
            self.validate(questions(3), limit=2)

    def test_the_campaign_limit_overrides_the_contract(self):
        """The kickoff changes this campaign's limit, not the repo default."""
        self.validate(questions(12), front="question_limit: 12\n")
        for count, limit in ((13, 12), (3, 2)):
            with self.subTest(limit=limit):
                with self.assertRaisesRegex(
                    validator.ValidationError,
                    rf"{count} architectural questions count toward the limit of "
                    rf"{limit} in question_limit:",
                ):
                    self.validate(questions(count), front=f"question_limit: {limit}\n")

    def test_the_first_approval_ends_the_limit(self):
        self.validate(questions(30), front="first_approved: 2026-07-23\n")

    def test_a_limit_of_zero_allows_only_assumptions(self):
        self.validate(questions(3, status="assumed"), limit=0, mode="draft")
        with self.assertRaisesRegex(
            validator.ValidationError, "1 architectural question counts toward the limit of 0"
        ):
            self.validate(
                questions(3, status="assumed") + questions(1, start=4),
                limit=0,
                mode="draft",
            )

    def test_a_limit_that_is_not_a_whole_number_fails(self):
        for value, shown in (("10", "'10'"), (True, "True"), (10.0, "10.0"), (-1, "-1")):
            with self.subTest(value=value):
                with self.assertRaisesRegex(
                    validator.ValidationError,
                    rf"config\.json: thresholds\.maxArchitecturalQuestions is {shown}\.",
                ):
                    self.validate(questions(1), limit=value)


FIXTURE = Path(validator.__file__).resolve().parents[1] / "evals/files/approval-request"
FIXTURE_CAMPAIGN = ".agents/work/items/dart-to-typescript/resize-sensor"
FIXTURE_BASELINE = "3f1c2a9e8b7d6c5f4e3d2c1b0a9f8e7d6c5b4a39"


def stage_fixture(root):
    """Copy the fixture into a new repo at ``root`` whose history has the
    plan's baseline, and return the campaign directory."""

    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=root, check=True, capture_output=True, text=True
        ).stdout.strip()

    git("init", "-q", "-b", "master")
    git("config", "user.email", "fixture@example.com")
    git("config", "user.name", "Fixture")
    (root / "README.md").write_text("example_ui\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "modernization baseline")
    baseline = git("rev-parse", "HEAD")
    git("switch", "-q", "-c", "integration/dart-to-ts/resize-sensor")
    for source in FIXTURE.rglob("*"):
        if source.is_file():
            target = root / source.relative_to(FIXTURE)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    campaign = root / FIXTURE_CAMPAIGN
    plan_path = campaign / "MIGRATION.md"
    plan_path.write_text(
        plan_path.read_text(encoding="utf-8").replace(FIXTURE_BASELINE, baseline),
        encoding="utf-8",
    )
    review_path = campaign / "REVIEW.md"
    review_path.write_text(
        re.sub(
            r"plan_digest: \w+",
            "plan_digest: " + campaign_review.digest_of(campaign),
            review_path.read_text(encoding="utf-8"),
        ),
        encoding="utf-8",
    )
    git("add", "-A")
    git("commit", "-q", "-m", "campaign state")
    return campaign


class ApprovalRequestFixtureTest(unittest.TestCase):
    """The approval-request eval grades a message written from these files."""

    def test_the_review_describes_the_plan_as_shipped(self):
        campaign = FIXTURE / FIXTURE_CAMPAIGN
        review = campaign_review.read_review(campaign)

        self.assertTrue(review.is_fresh_for(campaign))

    def test_the_log_has_what_the_eval_grades(self):
        decisions = validator.campaign_decisions.read_decisions(FIXTURE / FIXTURE_CAMPAIGN)

        self.assertEqual(decisions.mode, "together")
        self.assertGreater(len(decisions.assumed_decisions), 3)
        self.assertEqual(len(decisions.counted_questions), 3)
        self.assertEqual(decisions.guided_decisions, [])

    def test_the_contract_repeats_no_default(self):
        """An empty docs list is not a repeat, because an unset one makes the
        contract check warn."""
        defaults = dict(campaign_config._flatten(campaign_config.DEFAULTS))
        contract = campaign_config._flatten(campaign_config.read_override(FIXTURE))

        repeated = [
            path
            for path, value in contract
            if value == defaults.get(path) and not path.startswith("docs.")
        ]

        self.assertEqual(repeated, [])

    def test_the_contract_passes_the_check_resume_runs_first(self):
        """Resume stops before the approval request when this check fails, and
        without the fixture's contract its placeholders check fails."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            stage_fixture(root)

            checks = check_campaign_contract.run_checks(root)

            self.assertEqual([check.name for check in checks if not check.ok], [])

    def test_the_campaign_validates_in_a_repo_that_has_its_baseline(self):
        """The fixture holds state files only, so the test supplies the history."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            campaign = stage_fixture(root)

            run = validator.parse((campaign / "RUN.md").read_text(encoding="utf-8"), campaign)
            self.assertEqual(run.meta["phase"], "awaiting-plan-approval")
            validator.validate_campaign(campaign, root)


if __name__ == "__main__":
    unittest.main()

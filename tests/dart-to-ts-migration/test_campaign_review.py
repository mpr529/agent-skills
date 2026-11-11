"""Tests for ``campaign_review``: the plan digest and ``REVIEW.md`` parsing.

The digest tests are the most important in this release. ``REVIEW.md`` binds to
the plan it reviewed so that editing the plan invalidates the review. The
obvious implementation -- hash the whole file -- deadlocks the gate, because
approving a plan edits ``plan_status``, ``plan_revision``, and the approval
identity and date. That would change the hash, so the act of approving would
invalidate the review that permitted it.

If ``test_digest_survives_approval`` ever fails, no plan can be approved.
"""

import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import campaign_review  # noqa: E402  (import after sys.path edit)

BASELINE = "a" * 40


def plan(
    *,
    revision=0,
    status="draft",
    baseline=BASELINE,
    identity="pending",
    date="pending",
    body="## Plan at a glance\n\nMove the widget.\n",
    trailing="\n",
):
    return (
        "---\n"
        f"schema_version: 2\n"
        f"plan_revision: {revision}\n"
        f"plan_status: {status}\n"
        f"modernization_baseline_sha: {baseline}\n"
        "approval:\n"
        f"  identity: {identity}\n"
        f"  date: {date}\n"
        "---\n\n"
        f"{body}{trailing}"
    )


# --------------------------------------------------------------------------- #
# The digest
# --------------------------------------------------------------------------- #

def test_digest_survives_approval():
    """Approving a plan must not invalidate the review that permitted it.

    This is the deadlock guard. Approval writes four frontmatter fields, and the
    digest ignores all four.
    """
    draft = campaign_review.plan_digest(plan())
    approved = campaign_review.plan_digest(
        plan(
            revision=1,
            status="approved",
            identity="Kirk Richardson",
            date="2026-09-16",
        )
    )

    assert draft == approved


def test_digest_survives_later_revisions():
    """A second approved revision of identical content keeps the digest."""
    first = campaign_review.plan_digest(plan(revision=1, status="approved"))
    second = campaign_review.plan_digest(plan(revision=2, status="approved"))

    assert first == second


def test_digest_changes_when_the_plan_body_changes():
    """Any substantive plan edit makes the review stale."""
    before = campaign_review.plan_digest(plan())
    after = campaign_review.plan_digest(
        plan(body="## Plan at a glance\n\nMove the widget and the gadget.\n")
    )

    assert before != after


def test_digest_changes_when_the_baseline_changes():
    """The baseline is part of the plan: it records what was proven."""
    before = campaign_review.plan_digest(plan())
    after = campaign_review.plan_digest(plan(baseline="b" * 40))

    assert before != after


def test_digest_ignores_trailing_whitespace():
    """Editors that add or strip a trailing newline must not invalidate review."""
    digests = {
        campaign_review.plan_digest(plan(trailing=trailing))
        for trailing in ("", "\n", "\n\n", "\n   \n")
    }

    assert len(digests) == 1


def test_digest_is_a_64_character_hex_string():
    assert campaign_review.DIGEST.fullmatch(campaign_review.plan_digest(plan()))


def test_digest_requires_frontmatter():
    with pytest.raises(campaign_review.ReviewError, match="no frontmatter"):
        campaign_review.plan_digest("# Migration\n\nNo frontmatter here.\n")


# --------------------------------------------------------------------------- #
# Finding parsing
# --------------------------------------------------------------------------- #

def findings_body(findings):
    return f"## Summary\n\nReviewed.\n\n## Findings\n\n{findings}\n## Checked\n\n- The plan.\n"


def test_parses_severity_status_and_title():
    parsed = campaign_review.parse_findings(
        findings_body(
            """### F1 — blocker — Acceptance names the wrong diff base

- **Where:** MIGRATION.md
- **Evidence:** cited
- **Repair:** fix it
- **Status:** open
"""
        )
    )

    assert len(parsed) == 1
    assert parsed[0].identifier == "F1"
    assert parsed[0].severity == "blocker"
    assert parsed[0].title == "Acceptance names the wrong diff base"
    assert parsed[0].status == "open"
    assert parsed[0].blocks_approval


def test_notes_never_block_approval():
    parsed = campaign_review.parse_findings(
        findings_body(
            """### F1 — note — Wording could be clearer

- **Status:** open
"""
        )
    )

    assert not parsed[0].blocks_approval


def test_resolved_findings_do_not_block():
    parsed = campaign_review.parse_findings(
        findings_body("### F1 — blocker — Fixed now\n\n- **Status:** resolved\n")
    )

    assert not parsed[0].blocks_approval


def test_override_is_parsed_with_identity_date_and_reason():
    parsed = campaign_review.parse_findings(
        findings_body(
            """### F1 — blocker — No frozen oracle case

- **Status:** overridden
- **Override:** Kirk Richardson, 2026-09-16 - we accept the paired-native judge.
"""
        )
    )

    assert not parsed[0].blocks_approval
    assert parsed[0].override == {
        "identity": "Kirk Richardson",
        "date": "2026-09-16",
        "reason": "we accept the paired-native judge.",
    }


def test_override_without_a_record_is_rejected():
    with pytest.raises(campaign_review.ReviewError, match="records no override"):
        campaign_review.parse_findings(
            findings_body("### F1 — blocker — Nope\n\n- **Status:** overridden\n")
        )


def test_override_with_an_invalid_date_is_rejected():
    with pytest.raises(campaign_review.ReviewError, match="records no override"):
        campaign_review.parse_findings(
            findings_body(
                """### F1 — blocker — Nope

- **Status:** overridden
- **Override:** Someone, 2026-13-45 - reason
"""
            )
        )


def test_unknown_severity_is_rejected():
    with pytest.raises(campaign_review.ReviewError, match="severity"):
        campaign_review.parse_findings(
            findings_body("### F1 — critical — Wrong vocabulary\n\n- **Status:** open\n")
        )


def test_missing_status_is_rejected():
    with pytest.raises(campaign_review.ReviewError, match="Status"):
        campaign_review.parse_findings(
            findings_body("### F1 — blocker — No status\n\n- **Where:** here\n")
        )


def test_duplicate_identifiers_are_rejected():
    with pytest.raises(campaign_review.ReviewError, match="repeats finding F1"):
        campaign_review.parse_findings(
            findings_body(
                "### F1 — note — One\n\n- **Status:** open\n\n"
                "### F1 — note — Two\n\n- **Status:** open\n"
            )
        )


def test_zero_findings_is_valid():
    assert campaign_review.parse_findings(findings_body("- None.\n")) == []


def test_hyphen_and_em_dash_separators_both_parse():
    for dash in ("-", "\u2013", "\u2014"):
        parsed = campaign_review.parse_findings(
            findings_body(f"### F1 {dash} note {dash} Title\n\n- **Status:** open\n")
        )
        assert parsed[0].identifier == "F1"

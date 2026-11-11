"""Tests for the planning decision log.

The log is what makes "ask the person, do not assume" checkable instead of
advisory, so these tests are mostly about what it refuses: an unanswered
question, an answer with nobody's name on it, and an agent answering itself
outside the mode that permits it.
"""

import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import campaign_decisions  # noqa: E402

ANSWERED = """### D1 — answered — How we prove the panels still work

- **Question:** Which browser test proves this feature works for a user?
- **Why it matters:** It decides what acceptance can mean.
- **Options:** Author one case, or rely on the unit tests.
- **Recommendation:** Author one case.
- **Answer:** Author one production-routing case.
- **Answered by:** Kirk Richardson, 2026-09-16
"""

OPEN = """### D2 — open — Should the panel stay in scope

- **Question:** Should the table properties panel stay in scope?
- **Why it matters:** It decides how many seams this campaign carries.
- **Options:** Keep it, or defer it.
- **Recommendation:** Defer it.
- **Answer:** pending
- **Answered by:** pending
"""

ASSUMED = """### D3 — assumed — Which commit finished the Dart cleanup

- **Question:** Which commit finished the Dart cleanup?
- **Why it matters:** The plan freezes it as the modernization baseline.
- **Options:** The last cleanup commit, or an earlier tagged one.
- **Recommendation:** The last cleanup commit.
- **Answer:** The last cleanup commit on this package.
- **Answered by:** pending
"""

GUIDED = """### D4 — guided — How network responses are cached

- **Question:** How should the TypeScript module hold network responses?
- **Why it matters:** It decides whether the module needs a Redux store at all.
- **Options:** A Redux store, component state, or TanStack Query.
- **Recommendation:** TanStack Query, which this repo already standardised on.
- **Answer:** Network responses are stored and cached via TanStack Query.
- **Answered by:** `guidance/how-we-migrate.md`, "Transition to TS", at `a1b2c3d`
"""


def write(tmp_path, *, mode="together", entries=ANSWERED, outstanding="- None."):
    (tmp_path / "DECISIONS.md").write_text(
        "---\nschema_version: 2\nplanning_mode: {0}\n---\n\n"
        "# Decisions: widgets\n\n## Decisions\n\n{1}\n## Still to ask\n\n{2}\n".format(
            mode, entries, outstanding
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_a_settled_log_reads_and_passes(tmp_path):
    log = campaign_decisions.read_decisions(write(tmp_path))

    assert log.mode == "together"
    assert [item.identifier for item in log.decisions] == ["D1"]
    assert log.decisions[0].answered_by == {
        "identity": "Kirk Richardson",
        "date": "2026-09-16",
    }
    campaign_decisions.check_settled(log)


def test_a_missing_log_says_what_to_copy(tmp_path):
    with pytest.raises(campaign_decisions.DecisionError, match="no decision log"):
        campaign_decisions.read_decisions(tmp_path)


def test_an_open_question_reads_but_does_not_settle(tmp_path):
    log = campaign_decisions.read_decisions(write(tmp_path, entries=OPEN))

    assert [item.identifier for item in log.open_decisions] == ["D2"]
    with pytest.raises(campaign_decisions.DecisionError, match="still unanswered: D2"):
        campaign_decisions.check_settled(log)


def test_an_unset_mode_does_not_settle(tmp_path):
    log = campaign_decisions.read_decisions(write(tmp_path, mode="unset"))

    with pytest.raises(campaign_decisions.DecisionError, match="nobody chose"):
        campaign_decisions.check_settled(log)


def test_a_question_still_owed_does_not_settle(tmp_path):
    log = campaign_decisions.read_decisions(
        write(tmp_path, outstanding="- Which commit finished the cleanup?")
    )

    assert log.outstanding == ["Which commit finished the cleanup?"]
    with pytest.raises(campaign_decisions.DecisionError, match="have not asked"):
        campaign_decisions.check_settled(log)


def test_an_assumption_is_legal_only_in_draft_mode(tmp_path):
    with pytest.raises(campaign_decisions.DecisionError, match="Only draft mode"):
        campaign_decisions.read_decisions(write(tmp_path, entries=ASSUMED))

    log = campaign_decisions.read_decisions(
        write(tmp_path, mode="draft", entries=ASSUMED)
    )
    assert [item.identifier for item in log.assumed_decisions] == ["D3"]
    campaign_decisions.check_settled(log)


def test_an_assumption_must_not_name_a_person(tmp_path):
    # The agent answered it, so attributing it to a human would be a lie the
    # approval gate then relies on.
    entries = ASSUMED.replace(
        "- **Answered by:** pending", "- **Answered by:** Kirk Richardson, 2026-09-16"
    )

    with pytest.raises(campaign_decisions.DecisionError, match="must not name a person"):
        campaign_decisions.read_decisions(write(tmp_path, mode="draft", entries=entries))


def test_an_answer_needs_a_named_person_and_a_date(tmp_path):
    for value, message in (
        ("pending", "names nobody"),
        ("Kirk Richardson", "names nobody"),
        ("Kirk Richardson, yesterday", "names nobody"),
        (", 2026-09-16", "names nobody"),
    ):
        entries = ANSWERED.replace(
            "- **Answered by:** Kirk Richardson, 2026-09-16",
            "- **Answered by:** {0}".format(value),
        )
        with pytest.raises(campaign_decisions.DecisionError, match=message):
            campaign_decisions.read_decisions(write(tmp_path, entries=entries))


def test_an_open_question_may_not_carry_an_answer(tmp_path):
    entries = OPEN.replace("- **Answer:** pending", "- **Answer:** Defer it.")

    with pytest.raises(campaign_decisions.DecisionError, match="open but records an answer"):
        campaign_decisions.read_decisions(write(tmp_path, entries=entries))


def test_an_answered_question_needs_an_answer(tmp_path):
    entries = ANSWERED.replace(
        "- **Answer:** Author one production-routing case.", "- **Answer:** pending"
    )

    with pytest.raises(campaign_decisions.DecisionError, match="records no answer"):
        campaign_decisions.read_decisions(write(tmp_path, entries=entries))


def test_structural_problems_are_named(tmp_path):
    cases = [
        (dict(mode="whenever"), "planning_mode must be one of"),
        (dict(entries=ANSWERED + "\n" + ANSWERED), "repeats decision D1"),
        (
            dict(entries=ANSWERED.replace("— answered —", "— maybe —")),
            "use one of",
        ),
        (
            dict(
                entries=ANSWERED.replace(
                    "- **Question:** Which browser test proves this feature "
                    "works for a user?\n",
                    "",
                )
            ),
            "records no Question",
        ),
        (dict(outstanding=""), "Still to ask needs at least one bullet"),
    ]
    for values, message in cases:
        with pytest.raises(campaign_decisions.DecisionError, match=message):
            campaign_decisions.read_decisions(write(tmp_path, **values))


# --------------------------------------------------------------------------- #
# Guided decisions
# --------------------------------------------------------------------------- #

def test_a_guided_decision_reads_in_either_mode(tmp_path):
    """Unlike an assumption, guidance answers questions in a conversation too."""
    for mode in ("together", "draft"):
        log = campaign_decisions.read_decisions(
            write(tmp_path, mode=mode, entries=GUIDED)
        )

        assert [item.identifier for item in log.guided_decisions] == ["D4"]
        campaign_decisions.check_settled(log)


def test_a_guided_decision_records_where_the_answer_came_from(tmp_path):
    log = campaign_decisions.read_decisions(write(tmp_path, entries=GUIDED))

    assert log.decisions[0].guidance == {
        "path": "guidance/how-we-migrate.md",
        "locator": '"Transition to TS"',
        "sha": "a1b2c3d",
    }
    assert log.decisions[0].answered_by is None


def test_a_guided_citation_may_omit_the_section(tmp_path):
    """Guidance is freeform prose and may have no heading to point at."""
    entries = GUIDED.replace(
        '`guidance/how-we-migrate.md`, "Transition to TS", at `a1b2c3d`',
        "`guidance/how-we-migrate.md`, at `a1b2c3d`",
    )

    log = campaign_decisions.read_decisions(write(tmp_path, entries=entries))

    assert log.decisions[0].guidance["path"] == "guidance/how-we-migrate.md"
    assert log.decisions[0].guidance["locator"] == ""


def test_a_guided_decision_must_cite_its_guidance(tmp_path):
    """A citation nobody can check is not a citation."""
    entries = GUIDED.replace(
        '- **Answered by:** `guidance/how-we-migrate.md`, "Transition to TS", '
        "at `a1b2c3d`",
        "- **Answered by:** the guidance",
    )

    with pytest.raises(campaign_decisions.DecisionError, match="must cite the"):
        campaign_decisions.read_decisions(write(tmp_path, entries=entries))


def test_a_guided_decision_naming_a_person_points_at_answered(tmp_path):
    entries = GUIDED.replace(
        '- **Answered by:** `guidance/how-we-migrate.md`, "Transition to TS", '
        "at `a1b2c3d`",
        "- **Answered by:** Kirk Richardson, 2026-09-18",
    )

    with pytest.raises(campaign_decisions.DecisionError, match="mark it answered"):
        campaign_decisions.read_decisions(write(tmp_path, entries=entries))


def test_a_guided_decision_needs_an_answer(tmp_path):
    entries = GUIDED.replace(
        "- **Answer:** Network responses are stored and cached via TanStack Query.",
        "- **Answer:** pending",
    )

    with pytest.raises(campaign_decisions.DecisionError, match="records no answer"):
        campaign_decisions.read_decisions(write(tmp_path, entries=entries))


def test_a_guided_decision_does_not_block_approval(tmp_path):
    log = campaign_decisions.read_decisions(
        write(tmp_path, entries=ANSWERED + "\n" + GUIDED)
    )

    assert log.open_decisions == []
    assert [item.identifier for item in log.guided_decisions] == ["D4"]
    campaign_decisions.check_settled(log)

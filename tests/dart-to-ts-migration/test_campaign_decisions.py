"""Tests for the planning decision log.

The log is what makes "do not answer your own question" checkable instead of
advisory, so these tests are mostly about what it refuses: an unanswered
question, an answer with nobody's name on it, an agent answering a question
only a person may answer, and more questions than the contract allows.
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


def write(
    tmp_path, *, mode="together", entries=ANSWERED, outstanding="- None.", front=""
):
    (tmp_path / "DECISIONS.md").write_text(
        "---\nschema_version: 2\nplanning_mode: {0}\n{3}---\n\n"
        "# Decisions: widgets\n\n## Decisions\n\n{1}\n## Still to ask\n\n{2}\n".format(
            mode, entries, outstanding, front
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


def test_an_assumption_is_legal_in_either_mode(tmp_path):
    """The agent asks only its most valuable questions, so it assumes the rest."""
    for mode in ("together", "draft"):
        log = campaign_decisions.read_decisions(
            write(tmp_path, mode=mode, entries=ASSUMED)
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


# --------------------------------------------------------------------------- #
# Stop-the-line questions
# --------------------------------------------------------------------------- #

def with_field(entry, line):
    """Add a field line to a decision, just below its question."""
    return entry.replace("- **Why it matters:**", line + "\n- **Why it matters:**", 1)


@pytest.mark.parametrize(
    "written, name",
    [
        ("browser test", "browser test"),
        ("`Shared API`", "shared API"),
        ("Review  blocked.", "review blocked"),
    ],
)
def test_a_stop_the_line_name_is_read_loosely(tmp_path, written, name):
    entries = with_field(OPEN, "- **Stop the line:** {0}".format(written))

    log = campaign_decisions.read_decisions(write(tmp_path, entries=entries))

    assert log.decisions[0].stop_the_line == name


def test_an_unknown_stop_the_line_name_lists_the_names(tmp_path):
    entries = with_field(OPEN, "- **Stop the line:** flaky tests")

    with pytest.raises(
        campaign_decisions.DecisionError,
        match="names 'flaky tests' as a stop-the-line condition. Use one of: "
        "browser test, modernization",
    ):
        campaign_decisions.read_decisions(write(tmp_path, entries=entries))


@pytest.mark.parametrize("entry", [ASSUMED, GUIDED])
def test_a_stop_the_line_question_is_never_assumed_or_guided(tmp_path, entry):
    """Neither the agent nor a document may settle what changes the campaign."""
    entries = with_field(entry, "- **Stop the line:** modernization")

    with pytest.raises(campaign_decisions.DecisionError, match="a person must answer"):
        campaign_decisions.read_decisions(write(tmp_path, mode="draft", entries=entries))


def test_an_answered_stop_the_line_question_settles(tmp_path):
    entries = with_field(ANSWERED, "- **Stop the line:** browser test")

    log = campaign_decisions.read_decisions(write(tmp_path, entries=entries))

    assert log.decisions[0].stop_the_line == "browser test"
    campaign_decisions.check_settled(log)


# --------------------------------------------------------------------------- #
# The question limit
# --------------------------------------------------------------------------- #

def question(number, *, status="open", extra=""):
    """A minimal decision numbered ``D<number>``."""
    answer, answered_by = {
        "open": ("pending", "pending"),
        "answered": ("Keep it.", "Kirk Richardson, 2026-09-16"),
        "assumed": ("Keep it.", "pending"),
    }[status]
    return (
        "### D{0} — {1} — Question {0}\n\n"
        "- **Question:** Question {0}?\n"
        "{2}"
        "- **Answer:** {3}\n"
        "- **Answered by:** {4}\n\n"
    ).format(number, status, extra, answer, answered_by)


def test_open_and_answered_decisions_count_as_questions(tmp_path):
    entries = "\n".join([ANSWERED, OPEN, ASSUMED, GUIDED])

    log = campaign_decisions.read_decisions(write(tmp_path, mode="draft", entries=entries))

    assert [item.identifier for item in log.counted_questions] == ["D1", "D2"]


@pytest.mark.parametrize(
    "status, field",
    [
        ("open", "- **Stop the line:** scope\n"),
        ("answered", "- **Raised by:** Kirk Richardson\n"),
        ("answered", "- **Raised by:** `kirk  richardson`\n"),
        ("open", "- **Reopened:** Kirk Richardson, 2026-09-18 - not for the streaming case\n"),
    ],
)
def test_a_question_the_agent_did_not_choose_to_ask_does_not_count(tmp_path, status, field):
    log = campaign_decisions.read_decisions(
        write(tmp_path, entries=question(1, status=status, extra=field))
    )

    assert log.counted_questions == []
    campaign_decisions.check_question_limit(log, 0)


@pytest.mark.parametrize(
    "field", ["- **Raised by:** pending\n", "- **Reopened:** none\n"]
)
def test_an_exemption_left_unset_does_not_exempt_a_question(tmp_path, field):
    log = campaign_decisions.read_decisions(
        write(tmp_path, entries=question(1, extra=field))
    )

    assert log.decisions[0].raised_by is None
    assert not log.decisions[0].reopened
    assert [item.identifier for item in log.counted_questions] == ["D1"]


@pytest.mark.parametrize(
    "status, value",
    [
        ("answered", "agent"),
        ("answered", "N/A"),
        ("answered", "-"),
        ("answered", "Pat Example"),
        ("open", "Kirk Richardson"),
        ("assumed", "Kirk Richardson"),
    ],
)
def test_raised_by_needs_an_answer_from_the_person_it_names(tmp_path, status, value):
    """Otherwise any text would take a question out of the count."""
    entries = question(1, status=status, extra="- **Raised by:** {0}\n".format(value))

    with pytest.raises(
        campaign_decisions.DecisionError,
        match="decision D1 is marked Raised by .* must be answered, and Answered "
        "by must name the same person",
    ):
        campaign_decisions.read_decisions(write(tmp_path, entries=entries))


@pytest.mark.parametrize(
    "value",
    [
        "no",
        "n/a",
        "yes",
        "Kirk Richardson",
        "Kirk Richardson, 2026-09-18",
        "Kirk Richardson, 2026-09-18 -",
        "Kirk Richardson, 2026-13-01 - not a date",
    ],
)
def test_reopened_needs_the_record_the_approval_command_writes(tmp_path, value):
    entries = question(1, extra="- **Reopened:** {0}\n".format(value))

    with pytest.raises(
        campaign_decisions.DecisionError,
        match="decision D1 records Reopened as .* Only the approval command "
        "writes that field",
    ):
        campaign_decisions.read_decisions(write(tmp_path, entries=entries))


def test_the_limit_allows_exactly_that_many_questions(tmp_path):
    entries = "".join(
        question(number, status="answered" if number % 2 else "open")
        for number in range(1, 11)
    )
    log = campaign_decisions.read_decisions(write(tmp_path, entries=entries))

    campaign_decisions.check_question_limit(log, 10)
    with pytest.raises(
        campaign_decisions.DecisionError,
        match="10 architectural questions count toward the limit of 9",
    ):
        campaign_decisions.check_question_limit(log, 9)


def test_an_over_limit_log_names_the_questions_and_the_repair(tmp_path):
    entries = question(1) + question(2, status="answered") + question(3, status="assumed")
    log = campaign_decisions.read_decisions(write(tmp_path, entries=entries))

    with pytest.raises(campaign_decisions.DecisionError) as raised:
        campaign_decisions.check_question_limit(log, 1)

    message = str(raised.value)
    assert "2 architectural questions count toward the limit of 1" in message
    assert ": D1, D2." in message
    assert (
        "Remove the others, or record them as assumed, with your reasons, before "
        "you commit." in message
    )
    assert "Do not mark a question you already asked as assumed" in message
    assert "Only the person can raise the limit." in message
    for exemption in ("Stop the line", "Raised by", "Reopened"):
        assert exemption not in message, exemption


def test_an_over_limit_log_points_a_plan_approved_under_0_6_0_to_its_repair(tmp_path):
    """0.6.0 wrote no first_approved, so amending its plan counts every question."""
    entries = question(1) + question(2, status="answered")
    log = campaign_decisions.read_decisions(write(tmp_path, entries=entries))

    with pytest.raises(campaign_decisions.DecisionError) as raised:
        campaign_decisions.check_question_limit(log, 1)

    assert str(raised.value).endswith(
        'If this plan was approved before plugin 0.7.0, add first_approved as '
        '"From 0.6.0" in reference/overview.md says.'
    )
    overview = (
        Path(campaign_decisions.__file__).resolve().parents[1] / "reference/overview.md"
    ).read_text(encoding="utf-8")
    note = overview.split("### From 0.6.0", 1)[1].split("\n### ", 1)[0]
    assert "first_approved: <YYYY-MM-DD>" in note


def test_the_campaign_limit_wins_over_the_contract(tmp_path):
    entries = "".join(question(number) for number in range(1, 4))

    log = campaign_decisions.read_decisions(
        write(tmp_path, entries=entries, front="question_limit: 3\n")
    )
    assert log.question_limit == 3
    campaign_decisions.check_question_limit(log, 0)

    log = campaign_decisions.read_decisions(
        write(tmp_path, entries=entries, front="question_limit: 2\n")
    )
    with pytest.raises(
        campaign_decisions.DecisionError, match="limit of 2 in question_limit: D1"
    ):
        campaign_decisions.check_question_limit(log, 10)


def test_the_first_approval_ends_the_limit(tmp_path):
    entries = "".join(question(number, status="answered") for number in range(1, 4))

    log = campaign_decisions.read_decisions(
        write(tmp_path, entries=entries, front="first_approved: 2026-09-17\n")
    )

    assert log.first_approved == "2026-09-17"
    campaign_decisions.check_question_limit(log, 0)


@pytest.mark.parametrize(
    "front, error",
    [
        ("question_limit: -1\n", "question_limit is '-1'"),
        ("question_limit: ten\n", "question_limit is 'ten'"),
        ("question_limit: 2.5\n", "question_limit is '2.5'"),
        ("question_limit:\n", "question_limit is ''"),
        ("first_approved: yes\n", "first_approved is 'yes'"),
        ("first_approved: 2026-02-30\n", "first_approved is '2026-02-30'"),
        ("approved: 2026-09-17\n", "unsupported fields: approved. A newer version"),
    ],
)
def test_the_log_refuses_a_limit_or_approval_it_cannot_read(tmp_path, front, error):
    with pytest.raises(campaign_decisions.DecisionError, match=error):
        campaign_decisions.read_decisions(write(tmp_path, front=front))


def test_a_limit_of_zero_leaves_only_assumptions_and_stop_the_line_questions(tmp_path):
    entries = (
        question(1, status="assumed")
        + question(2, extra="- **Stop the line:** source proof\n")
        + GUIDED
    )
    campaign_decisions.check_question_limit(
        campaign_decisions.read_decisions(write(tmp_path, entries=entries)), 0
    )

    log = campaign_decisions.read_decisions(write(tmp_path, entries=entries + question(5)))
    with pytest.raises(
        campaign_decisions.DecisionError,
        match="1 architectural question counts toward the limit of 0",
    ):
        campaign_decisions.check_question_limit(log, 0)

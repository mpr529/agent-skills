#!/usr/bin/env python3
"""The planning decision log: ``DECISIONS.md`` parsing and its approval gate.

Planning is the one part of a campaign that needs a person. Everything after
named plan approval is meant to run for hours without one. The methodology said
so in prose, and prose alone did not hold: an agent that discovered an
unanswered question mid-draft recorded an assumption and kept going, because a
conversation leaves no trace the next session can check.

``DECISIONS.md`` is that trace. Each entry is one decision that changes the
plan, with the options, the recommendation, the answer, and who gave it. The
validator requires every entry to be settled before the campaign may ask a human
to approve the plan, which is what makes "do not answer your own question"
enforceable rather than advisory.

The opposite failure is real too: a planner that asks about everything spends
the person's attention on questions the code could answer. So the agent asks
only its most valuable architectural questions, up to the campaign's
``question_limit`` or the contract's ``thresholds.maxArchitecturalQuestions``,
and records every other decision as an assumption.
:func:`check_question_limit` counts them.

Four statuses, and the difference between them is who answered:

* ``open`` — nobody did. This stops the plan reaching a human.
* ``answered`` — a named person did, on a date.
* ``assumed`` — the agent did, from the evidence, without asking. Either
  planning mode allows it, and the approval command converts every assumption
  into a named answer in the approver's own commit.
* ``guided`` — the repo's own written guidance did, and the entry cites where.
  Asking a person to re-decide something their team already wrote down is the
  interruption guidance exists to prevent, so these are not asked. They are
  legal in both planning modes, and approval leaves them alone: the team
  already owns the answer, and rewriting it in the approver's name would erase
  where it came from.

This module is shared by the validator and the approval command so the two
cannot disagree about what a settled plan is.
"""

from __future__ import annotations

import datetime
import re
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Set, Type

FRONTMATTER = re.compile(r"\A---\r?\n(.*?)^---\r?\n", re.MULTILINE | re.DOTALL)

DECISION_FIELDS = {"schema_version", "planning_mode"}
# ``question_limit`` is this campaign's limit, written at kickoff when the
# person chose one other than the contract's. ``first_approved`` is written by
# the approval command and ends the limit. History cannot carry that: a revert
# keeps the approval commit, and a renamed directory hides it.
OPTIONAL_DECISION_FIELDS = {"question_limit", "first_approved"}
DECISION_SECTIONS = {"Decisions", "Still to ask"}

# How the plan gets built. ``unset`` is the shipped default, so a campaign that
# never asked cannot pass for one that did.
MODES = {"unset", "together", "draft"}
STATUSES = {"open", "answered", "assumed", "guided"}

# Phases that require a settled decision log. Planning is where the questions
# are asked, so open decisions are expected there and nowhere later.
DECIDED_PHASES = {
    "awaiting-plan-approval",
    "implementation",
    "acceptance",
    "awaiting-final-approval",
    "complete",
}

# Phases in which the architectural question limit applies. The limit covers
# the conversation that ends at the first plan approval, so later phases, and
# an amendment after that approval, are not counted.
QUESTION_PHASES = {"planning", "awaiting-plan-approval"}

# The stop-the-line conditions in playbooks/planning.md, by the name a decision
# gives in its "Stop the line" field. A person always answers these, so they do
# not count toward the question limit, and neither guidance nor an assumption
# may settle one.
STOP_THE_LINE = (
    "browser test",
    "modernization",
    "source proof",
    "subsystems",
    "shared API",
    "scope",
    "rule waiver",
    "guidance conflict",
    "review blocked",
)

# "### D1 — open — How we prove the panels still work"
HEADING = re.compile(
    r"^###[ \t]+(?P<id>[A-Za-z][\w-]*)[ \t]*[-\u2013\u2014][ \t]*"
    r"(?P<status>[a-z-]+)[ \t]*[-\u2013\u2014][ \t]*(?P<title>.+?)[ \t]*$",
    re.MULTILINE,
)
FIELD = re.compile(
    r"^-[ \t]+\*\*(?P<key>[A-Za-z ]+):\*\*[ \t]*(?P<value>.+?)[ \t]*$", re.MULTILINE
)
# "Kirk Richardson, 2026-09-16" with optional trailing note, as the approval
# command appends one when it settles an assumption.
ANSWERED_BY = re.compile(
    r"^(?P<identity>[^,]+),[ \t]*(?P<date>\d{4}-\d{2}-\d{2})[ \t]*(?P<note>.*)$"
)
# "Kirk Richardson, 2026-09-18 - not for the streaming case", exactly as the
# approval command's --reopen writes it.
REOPENED = re.compile(
    r"^(?P<identity>.+?),[ \t]*(?P<date>\d{4}-\d{2}-\d{2})[ \t]+-[ \t]+(?P<reason>\S.*)$"
)

# "`guidance/interop.md`, "Transition to TS", at `a1b2c3d`" — the guidance file
# that settled a decision, an optional section or line range, and the commit it
# was read at. The locator is optional because guidance is freeform prose and
# may have no headings to point at. The SHA is not, because guidance gets
# rewritten and a citation nobody can check is not a citation.
GUIDED_BY = re.compile(
    r"^`(?P<path>[^`]+)`"
    r"(?:,[ \t]*(?P<locator>.+?))?"
    r",[ \t]*at[ \t]+`?(?P<sha>[0-9a-f]{7,40})`?$"
)

UNSET_VALUES = {"", "pending", "none", "tbd"}


class DecisionError(ValueError):
    """The decision log is missing, malformed, or has an unanswered question."""


class Decision(NamedTuple):
    identifier: str
    status: str
    title: str
    answer: str
    answered_by: Optional[Dict[str, str]]
    # Set only on a ``guided`` decision: the guidance ``path``, its optional
    # ``locator``, and the ``sha`` it was read at. Kept apart from
    # ``answered_by`` so a caller never has to guess whether it holds a person
    # or a file.
    guidance: Optional[Dict[str, str]] = None
    # The name from :data:`STOP_THE_LINE`, when this is a stop-the-line question.
    stop_the_line: Optional[str] = None
    # Who raised the decision without being asked, such as a person correcting
    # one of the agent's assumptions.
    raised_by: Optional[str] = None
    # Whether the approver sent this decision back with ``--reopen``.
    reopened: bool = False

    @property
    def blocks_approval(self) -> bool:
        """Whether this question stops the plan reaching a human."""
        return self.status == "open"

    @property
    def counts_toward_limit(self) -> bool:
        """Whether this is an architectural question the agent chose to ask.

        One decision is one question, however it was phrased. A stop-the-line
        question had to be asked, and the agent did not choose to ask a
        decision the person raised or the approver reopened.
        """
        return (
            self.status in ("open", "answered")
            and self.stop_the_line is None
            and self.raised_by is None
            and not self.reopened
        )


def _is_unset(value: str) -> bool:
    return value.strip().strip("`").rstrip(".").lower() in UNSET_VALUES


def _person(value: str) -> str:
    return " ".join(value.strip().strip("`").split()).casefold()


def _valid_date(value: Any) -> bool:
    try:
        return datetime.date.fromisoformat(str(value)).isoformat() == str(value)
    except (TypeError, ValueError):
        return False


def _stop_the_line(identifier: str, status: str, value: str) -> Optional[str]:
    if _is_unset(value):
        return None
    wanted = " ".join(value.strip().strip("`").rstrip(".").split()).casefold()
    names = [name for name in STOP_THE_LINE if name.casefold() == wanted]
    if not names:
        raise DecisionError(
            "decision {0} names {1!r} as a stop-the-line condition. Use one "
            "of: {2}".format(identifier, value.strip(), ", ".join(STOP_THE_LINE))
        )
    if status not in ("open", "answered"):
        raise DecisionError(
            "decision {0} is a stop-the-line question, so a person must answer "
            "it. Mark it open and ask.".format(identifier)
        )
    return names[0]


def parse_decisions(body: str) -> List[Decision]:
    """Parse the ``## Decisions`` section into structured decisions.

    Args:
        body: The document below the frontmatter.

    Raises:
        DecisionError: A decision has an unknown status, a duplicate
            identifier, an answer that does not match its status, a
            stop-the-line marker that is unknown or not answered by a person,
            or a Raised by or Reopened value that cannot exempt it.
    """
    section = re.search(
        r"^## Decisions[ \t]*$\n(.*?)(?=^## |\Z)", body, re.MULTILINE | re.DOTALL
    )
    if not section:
        raise DecisionError("DECISIONS.md has no Decisions section")

    text = section.group(1)
    headings = list(HEADING.finditer(text))
    decisions: List[Decision] = []
    seen = set()

    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        block = text[heading.end() : end]
        fields = {
            match.group("key").strip().lower(): match.group("value")
            for match in FIELD.finditer(block)
        }

        identifier = heading.group("id")
        status = heading.group("status")
        if identifier in seen:
            raise DecisionError("DECISIONS.md repeats decision {0}".format(identifier))
        seen.add(identifier)
        if status not in STATUSES:
            raise DecisionError(
                "decision {0} has status {1}; use one of: {2}".format(
                    identifier, status, ", ".join(sorted(STATUSES))
                )
            )
        if not fields.get("question", "").strip():
            raise DecisionError(
                "decision {0} records no Question. Write the question you asked, "
                "in plain words.".format(identifier)
            )

        answer = fields.get("answer", "").strip()
        answered_by: Optional[Dict[str, str]] = None
        guidance: Optional[Dict[str, str]] = None

        if status == "open":
            if not _is_unset(answer):
                raise DecisionError(
                    "decision {0} is open but records an answer. Set its status "
                    "to answered, or to assumed if you answered it "
                    "yourself.".format(identifier)
                )
        elif _is_unset(answer):
            raise DecisionError(
                "decision {0} is {1} but records no answer. Write what was "
                "decided.".format(identifier, status)
            )

        if status == "answered":
            match = ANSWERED_BY.match(fields.get("answered by", "").strip())
            if not match or not _valid_date(match.group("date")):
                raise DecisionError(
                    "decision {0} names nobody. Add: - **Answered by:** <name>, "
                    "<YYYY-MM-DD>".format(identifier)
                )
            identity = match.group("identity").strip()
            if not identity or _is_unset(identity):
                raise DecisionError(
                    "decision {0} needs the name of the person who answered "
                    "it".format(identifier)
                )
            answered_by = {"identity": identity, "date": match.group("date")}

        if status == "assumed":
            if not _is_unset(fields.get("answered by", "pending")):
                raise DecisionError(
                    "decision {0} is assumed, so it must not name a person. Set "
                    "- **Answered by:** pending, or mark it answered.".format(
                        identifier
                    )
                )

        if status == "guided":
            match = GUIDED_BY.match(fields.get("answered by", "").strip())
            if not match:
                raise DecisionError(
                    "decision {0} is guided, so Answered by must cite the "
                    "guidance that settled it, as: - **Answered by:** "
                    "`<path>`, <section or lines>, at `<sha>`. If a person "
                    "answered this, mark it answered instead.".format(identifier)
                )
            guidance = {
                "path": match.group("path").strip(),
                "locator": (match.group("locator") or "").strip(),
                "sha": match.group("sha"),
            }

        # Both fields take a decision out of the question count, so a value
        # that only looks like one must not: "agent", "n/a", or "no" would
        # otherwise exempt the question it was written on.
        raised_by: Optional[str] = fields.get("raised by", "").strip()
        if _is_unset(raised_by):
            raised_by = None
        elif answered_by is None or _person(raised_by) != _person(
            answered_by["identity"]
        ):
            raise DecisionError(
                "decision {0} is marked Raised by {1!r}. That field records a "
                "decision a person made without being asked, so the decision "
                "must be answered, and Answered by must name the same "
                "person.".format(identifier, raised_by)
            )
        reopened = fields.get("reopened", "").strip()
        if not _is_unset(reopened):
            match = REOPENED.match(reopened)
            if not match or not _valid_date(match.group("date")):
                raise DecisionError(
                    "decision {0} records Reopened as {1!r}. Only the approval "
                    "command writes that field, as <name>, <YYYY-MM-DD> - "
                    "<reason>. Delete it if nobody sent this decision "
                    "back.".format(identifier, reopened)
                )
        decisions.append(
            Decision(
                identifier,
                status,
                heading.group("title"),
                answer,
                answered_by,
                guidance,
                _stop_the_line(identifier, status, fields.get("stop the line", "")),
                raised_by,
                not _is_unset(reopened),
            )
        )
    return decisions


def parse_outstanding(body: str) -> List[str]:
    """Parse ``## Still to ask`` into the questions the agent still owes."""
    section = re.search(
        r"^## Still to ask[ \t]*$\n(.*?)(?=^## |\Z)", body, re.MULTILINE | re.DOTALL
    )
    if not section:
        raise DecisionError("DECISIONS.md has no Still to ask section")
    bullets = re.findall(r"^-[ \t]+(.+)$", section.group(1), re.MULTILINE)
    if not bullets:
        raise DecisionError(
            "DECISIONS.md: Still to ask needs at least one bullet. Write "
            "- None. when you owe no questions."
        )
    if len(bullets) == 1 and _is_unset(bullets[0]):
        return []
    return [bullet.strip() for bullet in bullets]


class Decisions(NamedTuple):
    path: Path
    meta: Dict[str, Any]
    decisions: List[Decision]
    outstanding: List[str]

    @property
    def mode(self) -> str:
        return str(self.meta["planning_mode"])

    @property
    def open_decisions(self) -> List[Decision]:
        """Questions that stop the plan reaching a human."""
        return [item for item in self.decisions if item.blocks_approval]

    @property
    def assumed_decisions(self) -> List[Decision]:
        """Questions the agent answered for itself, for the approver to settle."""
        return [item for item in self.decisions if item.status == "assumed"]

    @property
    def guided_decisions(self) -> List[Decision]:
        """Questions the repo's own guidance answered, with the citation."""
        return [item for item in self.decisions if item.status == "guided"]

    @property
    def counted_questions(self) -> List[Decision]:
        """Architectural questions that count toward the question limit."""
        return [item for item in self.decisions if item.counts_toward_limit]

    @property
    def question_limit(self) -> Optional[int]:
        """This campaign's own limit, when its kickoff set one."""
        return self.meta.get("question_limit")

    @property
    def first_approved(self) -> Optional[str]:
        """The date the plan was first approved, as the approval command wrote it."""
        return self.meta.get("first_approved")


def parse_meta(
    text: str,
    path: Path,
    required: Set[str],
    optional: Set[str] = frozenset(),
    error: Type[Exception] = DecisionError,
) -> Dict[str, Any]:
    """Read flat frontmatter that holds the required fields and any optional ones."""
    match = FRONTMATTER.match(text)
    if not match:
        raise error("{0}: missing or invalid YAML frontmatter".format(path))
    meta: Dict[str, Any] = {}
    for line in match.group(1).splitlines():
        field = re.fullmatch(r"([a-z_]+):[ \t]*(.*)", line)
        if not field:
            raise error("{0}: invalid frontmatter line: {1}".format(path, line))
        key, value = field.groups()
        if key in meta:
            raise error("{0}: duplicate field {1}".format(path, key))
        value = value.strip()
        meta[key] = int(value) if value.isdigit() else value

    missing = sorted(required - meta.keys())
    extra = sorted(meta.keys() - required - optional)
    if missing:
        raise error("{0}: missing fields: {1}".format(path, ", ".join(missing)))
    if extra:
        raise error(
            "{0}: unsupported fields: {1}. A newer version of this skill may have "
            "written them. Update the skill at {2}, or run this command from the "
            "agent's copy.".format(
                path, ", ".join(extra), Path(__file__).resolve().parents[1]
            )
        )
    return meta


def read_decisions(campaign: Path) -> Decisions:
    """Read and structurally validate ``DECISIONS.md``.

    Raises:
        DecisionError: The file is missing, malformed, or internally
            inconsistent.
    """
    path = campaign / "DECISIONS.md"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise DecisionError(
            "{0}: this campaign has no decision log. Planning is a conversation, "
            "and it has to leave a record. Copy DECISIONS.md from the campaign "
            "templates and write down what you asked.".format(path)
        ) from None
    except OSError as error:
        raise DecisionError("{0}: {1}".format(path, error)) from error

    meta = parse_meta(text, path, DECISION_FIELDS, OPTIONAL_DECISION_FIELDS)
    if meta["schema_version"] != 2:
        raise DecisionError("{0}: expected schema_version 2".format(path))
    if meta["planning_mode"] not in MODES:
        raise DecisionError(
            "{0}: planning_mode must be one of: {1}".format(
                path, ", ".join(sorted(MODES))
            )
        )
    if not isinstance(meta.get("question_limit", 0), int):
        raise DecisionError(
            "{0}: question_limit is {1!r}. Write the limit the person chose for "
            "this campaign as a whole number of 0 or more, or delete the line "
            "to use thresholds.maxArchitecturalQuestions from the campaign "
            "contract.".format(path, meta["question_limit"])
        )
    if "first_approved" in meta and not _valid_date(meta["first_approved"]):
        raise DecisionError(
            "{0}: first_approved is {1!r}. The approval command writes the date "
            "the plan was first approved, as YYYY-MM-DD.".format(
                path, meta["first_approved"]
            )
        )

    body = text[FRONTMATTER.match(text).end() :]
    found = set(re.findall(r"^## (.+?)[ \t]*$", body, re.MULTILINE))
    missing = sorted(DECISION_SECTIONS - found)
    if missing:
        raise DecisionError(
            "{0}: missing sections: {1}".format(path, ", ".join(missing))
        )

    return Decisions(path, meta, parse_decisions(body), parse_outstanding(body))


def check_settled(decisions: Decisions) -> None:
    """Raise unless every planning question has been settled.

    Raises:
        DecisionError: Nobody chose how to build the plan, a question is
            unanswered, or the agent still owes a question.
    """
    if decisions.mode == "unset":
        raise DecisionError(
            "{0}: nobody chose how to build this plan. Ask the person whether "
            "to build it together or to draft it for review, then record their "
            "choice as planning_mode.".format(decisions.path)
        )
    if decisions.open_decisions:
        listed = ", ".join(item.identifier for item in decisions.open_decisions)
        raise DecisionError(
            "{0}: these questions are still unanswered: {1}. Ask the person "
            "directing the campaign, and record what they say.".format(
                decisions.path, listed
            )
        )
    if decisions.outstanding:
        raise DecisionError(
            "{0}: Still to ask lists {1} question(s) you have not asked. Ask "
            "them, or move them into Decisions with an answer.".format(
                decisions.path, len(decisions.outstanding)
            )
        )


def check_question_limit(decisions: Decisions, contract_limit: int) -> None:
    """Raise when more architectural questions count than the campaign allows.

    The limit is the log's own ``question_limit``, or ``contract_limit`` when
    the log sets none. It covers the conversation that ends at the first plan
    approval, so a log with ``first_approved`` is not counted: approval turns
    assumptions into answers, and an amendment asks only what it needs. The
    agent runs this before it commits or sends its questions, so an over-long
    list can still be cut.

    Raises:
        DecisionError: More decisions count toward the limit than it allows.
    """
    if decisions.first_approved is not None:
        return
    if decisions.question_limit is None:
        limit, source = contract_limit, "thresholds.maxArchitecturalQuestions"
    else:
        limit, source = decisions.question_limit, "question_limit"
    counted = decisions.counted_questions
    if len(counted) <= limit:
        return
    raise DecisionError(
        "{0}: {1} architectural {2} toward the limit of {3} in {4}: {5}. Keep "
        "the questions that would cost the most if you assumed wrong. Remove "
        "the others, or record them as assumed, with your reasons, before you "
        "commit. Do not mark a question you already asked as assumed. Only the "
        "person can raise the limit. If this plan was approved before plugin "
        '0.7.0, add first_approved as "From 0.6.0" in reference/overview.md '
        "says.".format(
            decisions.path,
            len(counted),
            "question counts" if len(counted) == 1 else "questions count",
            limit,
            source,
            ", ".join(item.identifier for item in counted),
        )
    )

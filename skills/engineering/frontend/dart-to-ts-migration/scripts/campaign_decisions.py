#!/usr/bin/env python3
"""The planning decision log: ``DECISIONS.md`` parsing and its approval gate.

Planning is the one part of a campaign that needs a person. Everything after
named plan approval is meant to run for hours without one. The methodology said
so in prose, and prose alone did not hold: an agent that discovered an
unanswered question mid-draft recorded an assumption and kept going, because a
conversation leaves no trace the next session can check.

``DECISIONS.md`` is that trace. Each entry is one question that changes the
plan, with the options, the recommendation, the answer, and who gave it. The
validator requires every entry to be settled before the campaign may ask a human
to approve the plan, which is what makes "ask, do not assume" enforceable rather
than advisory.

Four statuses, and the difference between them is who answered:

* ``open`` — nobody did. This stops the plan reaching a human.
* ``answered`` — a named person did, on a date.
* ``assumed`` — the agent did, from the code. Only ``draft`` planning mode
  allows it, and the approval command converts every assumption into a named
  answer in the approver's own commit.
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
from typing import Any, Dict, List, NamedTuple, Optional

FRONTMATTER = re.compile(r"\A---\r?\n(.*?)^---\r?\n", re.MULTILINE | re.DOTALL)

DECISION_FIELDS = {"schema_version", "planning_mode"}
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

    @property
    def blocks_approval(self) -> bool:
        """Whether this question stops the plan reaching a human."""
        return self.status == "open"


def _is_unset(value: str) -> bool:
    return value.strip().strip("`").rstrip(".").lower() in UNSET_VALUES


def _valid_date(value: Any) -> bool:
    try:
        return datetime.date.fromisoformat(str(value)).isoformat() == str(value)
    except (TypeError, ValueError):
        return False


def parse_decisions(body: str, mode: str) -> List[Decision]:
    """Parse the ``## Decisions`` section into structured decisions.

    Args:
        body: The document below the frontmatter.
        mode: The ``planning_mode``, which decides whether ``assumed`` is legal.

    Raises:
        DecisionError: A decision has an unknown status, a duplicate
            identifier, an answer that does not match its status, or an
            assumption outside ``draft`` mode.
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
            if mode != "draft":
                raise DecisionError(
                    "decision {0} is assumed, but planning_mode is {1}. Only "
                    "draft mode lets you answer your own question. Ask the "
                    "person, or record that they chose draft mode.".format(
                        identifier, mode
                    )
                )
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

        decisions.append(
            Decision(
                identifier,
                status,
                heading.group("title"),
                answer,
                answered_by,
                guidance,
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


def _parse_meta(text: str, path: Path) -> Dict[str, Any]:
    match = FRONTMATTER.match(text)
    if not match:
        raise DecisionError("{0}: missing or invalid YAML frontmatter".format(path))
    meta: Dict[str, Any] = {}
    for line in match.group(1).splitlines():
        field = re.fullmatch(r"([a-z_]+):[ \t]*(.*)", line)
        if not field:
            raise DecisionError("{0}: invalid frontmatter line: {1}".format(path, line))
        key, value = field.groups()
        if key in meta:
            raise DecisionError("{0}: duplicate field {1}".format(path, key))
        value = value.strip()
        meta[key] = int(value) if value.isdigit() else value

    missing = sorted(DECISION_FIELDS - meta.keys())
    extra = sorted(meta.keys() - DECISION_FIELDS)
    if missing:
        raise DecisionError("{0}: missing fields: {1}".format(path, ", ".join(missing)))
    if extra:
        raise DecisionError(
            "{0}: unsupported fields: {1}".format(path, ", ".join(extra))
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

    meta = _parse_meta(text, path)
    if meta["schema_version"] != 2:
        raise DecisionError("{0}: expected schema_version 2".format(path))
    if meta["planning_mode"] not in MODES:
        raise DecisionError(
            "{0}: planning_mode must be one of: {1}".format(
                path, ", ".join(sorted(MODES))
            )
        )

    body = text[FRONTMATTER.match(text).end() :]
    found = set(re.findall(r"^## (.+?)[ \t]*$", body, re.MULTILINE))
    missing = sorted(DECISION_SECTIONS - found)
    if missing:
        raise DecisionError(
            "{0}: missing sections: {1}".format(path, ", ".join(missing))
        )

    return Decisions(
        path,
        meta,
        parse_decisions(body, str(meta["planning_mode"])),
        parse_outstanding(body),
    )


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

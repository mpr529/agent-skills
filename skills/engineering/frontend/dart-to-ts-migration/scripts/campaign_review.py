#!/usr/bin/env python3
"""The plan-review state model: the digest, and ``REVIEW.md`` parsing.

A migration plan is approved by a named human. In practice a human reading a
300-line plan approves it and sees how the campaign goes, so an adversarial
reviewer reads the plan first and records what it found in ``REVIEW.md``.

Review is only meaningful if it describes the plan actually being approved, so
``REVIEW.md`` carries a digest of the plan it reviewed. Editing the plan changes
the digest and makes the review stale, exactly as a later commit invalidates
acceptance evidence bound to ``last_verified_sha``.

**The digest deliberately excludes the fields approval mutates.** Approving a
plan writes ``plan_status``, ``plan_revision``, and the approval identity and
date. If those were part of the digest, the act of approving would invalidate
the review that permitted it, and the gate would deadlock. The digest covers the
modernization baseline and the plan body: the baseline because changing it
changes what was proven, and the body because that is the plan.

This module is shared by the validator and the approval script so the two cannot
disagree about what a fresh review is.
"""

from __future__ import annotations

import datetime
import hashlib
import re
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional

FRONTMATTER = re.compile(r"\A---\r?\n(.*?)^---\r?\n", re.MULTILINE | re.DOTALL)
BASELINE = re.compile(r"^modernization_baseline_sha:[ \t]*(\S+)[ \t]*$", re.MULTILINE)
DIGEST = re.compile(r"^[0-9a-f]{64}$")

REVIEW_FIELDS = {
    "schema_version",
    "plan_digest",
    "review_round",
    "outcome",
    "reviewed_at",
}
REVIEW_SECTIONS = {"Summary", "Findings", "Checked"}
OUTCOMES = {"pass", "changes-needed", "blocked"}
SEVERITIES = {"blocker", "should-fix", "note"}
STATUSES = {"open", "resolved", "overridden"}

# Severities that must be settled before a plan may go to a human.
BLOCKING_SEVERITIES = {"blocker", "should-fix"}

# Phases that require a review to exist. Planning is where review happens, so a
# campaign may legitimately have no review yet.
REVIEWED_PHASES = {
    "awaiting-plan-approval",
    "implementation",
    "acceptance",
    "awaiting-final-approval",
    "complete",
}

# "### F1 — blocker — Exact acceptance names the wrong diff base"
HEADING = re.compile(
    r"^###[ \t]+(?P<id>[A-Za-z][\w-]*)[ \t]*[-\u2013\u2014][ \t]*"
    r"(?P<severity>[a-z-]+)[ \t]*[-\u2013\u2014][ \t]*(?P<title>.+?)[ \t]*$",
    re.MULTILINE,
)
FIELD = re.compile(r"^-[ \t]+\*\*(?P<key>[A-Za-z]+):\*\*[ \t]*(?P<value>.+?)[ \t]*$", re.MULTILINE)
# "Kirk Richardson, 2026-09-16 - we accept the paired-native judge."
OVERRIDE = re.compile(
    r"^(?P<identity>[^,]+),[ \t]*(?P<date>\d{4}-\d{2}-\d{2})[ \t]*"
    r"[-\u2013\u2014][ \t]*(?P<reason>.+)$"
)


class ReviewError(ValueError):
    """A review file is missing, malformed, or stale."""


class Finding(NamedTuple):
    identifier: str
    severity: str
    title: str
    status: str
    override: Optional[Dict[str, str]]

    @property
    def blocks_approval(self) -> bool:
        """Whether this finding stops the plan reaching a human."""
        return self.severity in BLOCKING_SEVERITIES and self.status == "open"


def plan_digest(text: str) -> str:
    """Return the digest of a plan, ignoring the fields approval mutates.

    Args:
        text: The full contents of ``MIGRATION.md``.

    Raises:
        ReviewError: The plan has no YAML frontmatter.
    """
    match = FRONTMATTER.match(text)
    if not match:
        raise ReviewError("MIGRATION.md has no frontmatter, so it cannot be reviewed")
    baseline = BASELINE.search(match.group(1))
    body = text[match.end() :]
    payload = "{0}\n{1}\n".format(baseline.group(1) if baseline else "", body.strip())
    # Change detection, not a security control.
    return hashlib.sha256(payload.encode("utf-8"), usedforsecurity=False).hexdigest()


def digest_of(campaign: Path) -> str:
    """Return the digest of the plan in ``campaign``."""
    return plan_digest((campaign / "MIGRATION.md").read_text(encoding="utf-8"))


def _valid_date(value: Any) -> bool:
    try:
        return datetime.date.fromisoformat(str(value)).isoformat() == str(value)
    except (TypeError, ValueError):
        return False


def parse_findings(body: str) -> List[Finding]:
    """Parse the ``## Findings`` section into structured findings.

    Raises:
        ReviewError: A finding has an unknown severity or status, a duplicate
            identifier, or an ``overridden`` status with no override record.
    """
    section = re.search(r"^## Findings[ \t]*$\n(.*?)(?=^## |\Z)", body, re.MULTILINE | re.DOTALL)
    if not section:
        raise ReviewError("REVIEW.md has no Findings section")

    text = section.group(1)
    headings = list(HEADING.finditer(text))
    findings: List[Finding] = []
    seen = set()

    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        block = text[heading.end() : end]
        fields = {
            match.group("key").lower(): match.group("value")
            for match in FIELD.finditer(block)
        }

        identifier = heading.group("id")
        severity = heading.group("severity")
        if identifier in seen:
            raise ReviewError("REVIEW.md repeats finding {0}".format(identifier))
        seen.add(identifier)
        if severity not in SEVERITIES:
            raise ReviewError(
                "finding {0} has severity {1}; use one of: {2}".format(
                    identifier, severity, ", ".join(sorted(SEVERITIES))
                )
            )

        status = fields.get("status", "").strip().lower()
        if status not in STATUSES:
            raise ReviewError(
                "finding {0} needs a Status of open, resolved, or overridden".format(
                    identifier
                )
            )

        override = None
        if status == "overridden":
            match = OVERRIDE.match(fields.get("override", "").strip())
            if not match or not _valid_date(match.group("date")):
                raise ReviewError(
                    "finding {0} is overridden but records no override. Add: "
                    "- **Override:** <name>, <YYYY-MM-DD> - <reason>".format(identifier)
                )
            override = {
                "identity": match.group("identity").strip(),
                "date": match.group("date"),
                "reason": match.group("reason").strip(),
            }
            if not override["identity"] or not override["reason"]:
                raise ReviewError(
                    "finding {0} needs a named person and a reason to be "
                    "overridden".format(identifier)
                )

        findings.append(
            Finding(identifier, severity, heading.group("title"), status, override)
        )
    return findings


class Review(NamedTuple):
    path: Path
    meta: Dict[str, Any]
    findings: List[Finding]

    @property
    def digest(self) -> str:
        return str(self.meta["plan_digest"])

    @property
    def outcome(self) -> str:
        return str(self.meta["outcome"])

    @property
    def open_findings(self) -> List[Finding]:
        """Findings that stop the plan reaching a human."""
        return [finding for finding in self.findings if finding.blocks_approval]

    def is_fresh_for(self, campaign: Path) -> bool:
        """Whether this review describes the plan as it stands now."""
        return self.digest == digest_of(campaign)


def _parse_meta(text: str, path: Path) -> Dict[str, Any]:
    match = FRONTMATTER.match(text)
    if not match:
        raise ReviewError("{0}: missing or invalid YAML frontmatter".format(path))
    meta: Dict[str, Any] = {}
    for line in match.group(1).splitlines():
        field = re.fullmatch(r"([a-z_]+):[ \t]*(.*)", line)
        if not field:
            raise ReviewError("{0}: invalid frontmatter line: {1}".format(path, line))
        key, value = field.groups()
        if key in meta:
            raise ReviewError("{0}: duplicate field {1}".format(path, key))
        value = value.strip()
        meta[key] = int(value) if value.isdigit() else value

    missing = sorted(REVIEW_FIELDS - meta.keys())
    extra = sorted(meta.keys() - REVIEW_FIELDS)
    if missing:
        raise ReviewError("{0}: missing fields: {1}".format(path, ", ".join(missing)))
    if extra:
        raise ReviewError(
            "{0}: unsupported fields: {1}".format(path, ", ".join(extra))
        )
    return meta


def read_review(campaign: Path) -> Review:
    """Read and structurally validate ``REVIEW.md``.

    Raises:
        ReviewError: The file is missing, malformed, or internally inconsistent.
    """
    path = campaign / "REVIEW.md"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ReviewError(
            "{0}: plan review has not run. Dispatch dart-to-ts-plan-reviewer "
            "before asking a human to approve the plan.".format(path)
        ) from None
    except OSError as error:
        raise ReviewError("{0}: {1}".format(path, error)) from error

    meta = _parse_meta(text, path)
    if meta["schema_version"] != 2:
        raise ReviewError("{0}: expected schema_version 2".format(path))
    if not DIGEST.fullmatch(str(meta["plan_digest"])):
        raise ReviewError("{0}: plan_digest must be a 64-character hex digest".format(path))
    if meta["outcome"] not in OUTCOMES:
        raise ReviewError(
            "{0}: outcome must be one of: {1}".format(path, ", ".join(sorted(OUTCOMES)))
        )
    round_number = meta["review_round"]
    if not isinstance(round_number, int) or round_number < 1:
        raise ReviewError("{0}: review_round must be 1 or more".format(path))
    if not _valid_date(meta["reviewed_at"]):
        raise ReviewError("{0}: reviewed_at must be a date, as YYYY-MM-DD".format(path))

    body = text[FRONTMATTER.match(text).end() :]
    found = set(re.findall(r"^## (.+?)[ \t]*$", body, re.MULTILINE))
    missing = sorted(REVIEW_SECTIONS - found)
    if missing:
        raise ReviewError(
            "{0}: missing sections: {1}".format(path, ", ".join(missing))
        )

    findings = parse_findings(body)
    open_findings = [finding for finding in findings if finding.blocks_approval]
    if meta["outcome"] == "pass" and open_findings:
        raise ReviewError(
            "{0}: outcome is pass but these findings are still open: {1}".format(
                path, ", ".join(finding.identifier for finding in open_findings)
            )
        )
    if meta["outcome"] == "changes-needed" and not open_findings:
        raise ReviewError(
            "{0}: outcome is changes-needed but no finding is open. Set outcome "
            "to pass.".format(path)
        )
    return Review(path, meta, findings)

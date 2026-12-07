#!/usr/bin/env python3
"""Deterministic GitHub review payload tooling for guided-review."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# `\Z`, not `$`: `$` also matches before a trailing newline, so a sha with one
# would pass here and then fail at the GitHub API.
COMMIT_ID_RE = re.compile(r"[0-9a-f]{40}\Z")
VALID_EVENTS = frozenset({"COMMENT", "APPROVE", "REQUEST_CHANGES"})
VALID_MODES = frozenset({"guided", "auto"})
VALID_SIDES = frozenset({"RIGHT", "LEFT"})
WATERMARK_TAG_PREFIX = "<!-- ai-review-watermark:"
WATERMARK_VISIBLE_PREFIX = "🤖 AI-generated"
WATERMARK_VERSION = 1
WATERMARK_IDENTITY_ORDER = (
    "github_user",
    "tool",
    "model_selection",
    "model",
    "skill",
)
# A watermark that names fewer of these varies from run to run, so the stamper
# refuses to stamp without all of them rather than omitting what is missing.
WATERMARK_REQUIRED_IDENTITY = ("github_user", "tool", "model", "skill")
# A login may start with a digit (`@1password-dev`), so only the character
# before the `@` has to be a boundary.
ACCIDENTAL_REF_RE = re.compile(
    r"(^|\n|[^a-zA-Z0-9/])(#[0-9]+|@[A-Za-z0-9][A-Za-z0-9_-]*)",
)
# `owner/repo#12` renders as a live cross-repo reference, also straight after
# `ref:` or `x.`. The lookbehind only refuses a candidate that is the tail of a
# longer name or path (`foo_owner/repo#1`, `a-owner/repo#1`); a URL or `www.`
# host is refused separately by `_inside_url_token`, because a `:` or `.`
# before the candidate is not by itself a reason to read it as part of a link.
CROSS_REPO_REF_RE = re.compile(
    r"(?<![A-Za-z0-9_/@-])([A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+#[0-9]+)",
)
BACKTICK_RUN_RE = re.compile(r"`+")
_URL_TOKEN_BREAKS = " \t\r\n()<>[]\"'`"
BLANK_LINE_RE = re.compile(r"\n[ \t\r]*\n")
# One definition per marker, shared by `verify` and `scan-pr`, and as wide as
# the tools that read them: Rosie splits on any whitespace and Raven matches
# `security\s*\+1`, so a line break, tab or second space is a grant to both.
# `QA +1` must not match inside `QA +10`, which is the combined convention.
QA_MARKER_RE = re.compile(r"QA\s+\+1(?!\d)")
SECURITY_MARKER_RE = re.compile(r"security\s*\+1", re.IGNORECASE)
# InfoSec's own docs offer this form, but Raven matches `security` *then*
# `+1` -- so it reads as granted to a person and is invisible to the tool.
REVERSED_SECURITY_RE = re.compile(r"\+1[ \t]+security\b", re.IGNORECASE)
AUTO_WITHHELD_STATUS = "**WITHHELD — auto mode (informational)**"
# First line of every auto-mode thread reply. No human reads a reply before it
# posts under the invoker's name, and the thread should say so.
AUTO_REPLY_LEAD_IN = "Automated review pass (unattended; not reviewed by the invoker):"
BLOCKS_LINE_RE = re.compile(r"^[ \t]*_Blocks:_", re.IGNORECASE | re.MULTILINE)
WATERMARK_FORBIDDEN_MARKERS = (
    QA_MARKER_RE,
    SECURITY_MARKER_RE,
    re.compile(r"\+10"),
    re.compile(r"_Blocks:_"),
)
TRAILING_WATERMARK_RE = re.compile(
    r"\n\n(<sub>🤖 AI-generated[^\n]*</sub>\n<!-- ai-review-watermark:\{.*?\} -->)\n(?:\n)*\Z",
)
ORPHAN_VISIBLE_WATERMARK_RE = re.compile(
    r"(?m)^<sub>🤖 AI-generated[^\n]*</sub>[ \t]*\n*\Z",
)
IDENTIFIER = re.compile(r"\b[A-Z]+-D?\d+\b")
# A posted finding leads with its label -- `🔴 **TD-001 · Finding(CR,QA):**`.
# Anchoring on that shape is what separates a finding reference from a ticket
# key that happens to sit earlier on the same line.
LABELLED_IDENTIFIER = re.compile(r"\*\*(?P<id>[A-Z]+-D?\d+)\s*·")
MARKDOWN_LINK_RE = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")
HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
# Anchor provenance the orchestrator carries on a comment from step 5 through
# step 7 so one array serves both the anchor check and assembly. It is not a
# GitHub field, so assembly drops it rather than POSTing it.
COMMENT_LOCAL_KEYS = frozenset({"anchor_line"})


def normalize_text(text: str) -> str:
    """Normalize CRLF and bare CR line endings to LF."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _validate_identity_value(value: object) -> None:
    if not isinstance(value, str) or not value or not value.strip():
        raise ValueError("identity values must be non-empty strings")
    if "\n" in value or "\r" in value or "-->" in value or "<" in value:
        raise ValueError("identity values must not contain newlines, -->, or <")
    if WATERMARK_TAG_PREFIX in value:
        raise ValueError("identity values must not contain the watermark tag opener")
    for pattern in WATERMARK_FORBIDDEN_MARKERS:
        if pattern.search(value):
            raise ValueError("identity values must not contain sign-off markers")


def _watermark_identity(
    github_user,
    skill,
    *,
    tool,
    model,
    model_selection=None,
):
    raw_values = {
        "github_user": github_user,
        "skill": skill,
        "tool": tool,
        "model_selection": model_selection,
        "model": model,
    }
    identity: dict[str, str] = {}
    for key in WATERMARK_IDENTITY_ORDER:
        value = raw_values[key]
        if value is None:
            continue
        try:
            _validate_identity_value(value)
        except ValueError as exc:
            raise ValueError(f"{key}: {exc}") from exc
        if key == "github_user":
            value = value.lstrip("@")
            if not value:
                raise ValueError("github_user is required")
        identity[key] = value
    for key in WATERMARK_REQUIRED_IDENTITY:
        if not identity.get(key):
            raise ValueError(f"{key} is required")
    return identity


def _watermark_visible_line(identity: dict[str, str]) -> str:
    parts = [WATERMARK_VISIBLE_PREFIX]
    if "tool" in identity:
        parts.append(f"Tool: {identity['tool']}")
    if "model_selection" in identity:
        parts.append(f"Model selection: {identity['model_selection']}")
    if "model" in identity:
        parts.append(f"Model: {identity['model']}")
    parts.append(f"Skill: {identity['skill']}")
    return f"<sub>{' · '.join(parts)}</sub>"


def _watermark_payload_json(identity: dict[str, str]) -> str:
    payload = {"version": WATERMARK_VERSION, **identity}
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _watermark_suffix(identity: dict[str, str]) -> str:
    visible = _watermark_visible_line(identity)
    hidden = f"{WATERMARK_TAG_PREFIX}{_watermark_payload_json(identity)} -->"
    return f"\n\n{visible}\n{hidden}\n"


UNBALANCED_CODE_FENCE_ERROR = "body has an unbalanced code fence"
BACKTICK_FENCE_LINE_RE = re.compile(
    r"(?m)^ {0,3}(?P<ticks>`{3,})(?P<rest>[^\n]*)$",
)


def _fenced_code_spans(body: str) -> tuple[list[tuple[int, int]], bool]:
    """Return balanced Markdown backtick-fence spans and whether one is open."""
    spans: list[tuple[int, int]] = []
    opener: tuple[int, int] | None = None
    for match in BACKTICK_FENCE_LINE_RE.finditer(body):
        tick_count = len(match.group("ticks"))
        rest = match.group("rest")
        if opener is None:
            # A backtick-fence info string cannot itself contain a backtick.
            # This excludes inline-code examples such as ```` ```suggestion ````.
            if "`" in rest:
                continue
            opener = (match.start(), tick_count)
            continue
        if not rest.strip() and tick_count >= opener[1]:
            end = match.end()
            if end < len(body) and body[end] == "\n":
                end += 1
            spans.append((opener[0], end))
            opener = None
    return spans, opener is not None


def _unbalanced_code_fence_errors(body: str) -> list[str]:
    _spans, unbalanced = _fenced_code_spans(body)
    return [UNBALANCED_CODE_FENCE_ERROR] if unbalanced else []


def _orphan_visible_watermark_errors(body: str) -> list[str]:
    if ORPHAN_VISIBLE_WATERMARK_RE.search(body):
        return ["visible watermark footer has no hidden tag"]
    return []


def _code_protected_spans(body: str) -> list[tuple[int, int]]:
    """Markdown regions where watermark opener text is quoted, not real.

    Intentionally separate from ``_backtick_spans`` (used by accidental-reference
    scanning and identifier linking): that helper returns only the *interior* of
    paired inline code and stops at an unclosed `` ` ``. Here balanced fenced
    blocks are masked before inline pairs are found, so a stray backtick inside
    a fence cannot pair across its delimiter and hide a live watermark.
    """
    fenced_spans, _unbalanced = _fenced_code_spans(body)

    spans = list(fenced_spans)
    index = 0
    while True:
        start = body.find("`", index)
        if start == -1:
            break
        containing_fence = next(
            (span for span in fenced_spans if span[0] <= start < span[1]),
            None,
        )
        if containing_fence is not None:
            index = containing_fence[1]
            continue

        end = body.find("`", start + 1)
        while end != -1 and _span_contains(fenced_spans, end):
            containing_fence = next(
                span for span in fenced_spans if span[0] <= end < span[1]
            )
            end = body.find("`", containing_fence[1])
        if end == -1:
            break
        spans.append((start, end + 1))
        index = end + 1
    return spans


def _count_outside_code(body: str, needle: str) -> int:
    protected = _code_protected_spans(body)
    count = 0
    start = 0
    while True:
        index = body.find(needle, start)
        if index == -1:
            return count
        if not _span_contains(protected, index):
            count += 1
        start = index + 1


def _split_trailing_watermark(text: str) -> tuple[str, str | None]:
    normalized = normalize_text(text)
    if not normalized.endswith("\n"):
        normalized += "\n"
    match = TRAILING_WATERMARK_RE.search(normalized)
    if match is None:
        return normalized.rstrip("\n"), None
    suffix = f"\n\n{match.group(1)}\n"
    body = normalized[:match.start()]
    return body.rstrip("\n"), suffix


def watermark_text(
    text,
    *,
    github_user,
    skill,
    tool,
    model,
    model_selection=None,
) -> str:
    identity = _watermark_identity(
        github_user,
        skill,
        tool=tool,
        model_selection=model_selection,
        model=model,
    )
    normalized = normalize_text(text)
    if not normalized.strip():
        raise ValueError("body is empty")

    fence_errors = _unbalanced_code_fence_errors(normalized)
    if fence_errors:
        raise ValueError(fence_errors[0])
    orphan_errors = _orphan_visible_watermark_errors(normalized)
    if orphan_errors:
        raise ValueError(orphan_errors[0])

    body, _suffix = _split_trailing_watermark(normalized)
    if not body.strip():
        raise ValueError("body is empty")

    return f"{body.rstrip()}{_watermark_suffix(identity)}"


def _parse_watermark_tag(tag_line: str) -> dict[str, object]:
    if not tag_line.startswith(WATERMARK_TAG_PREFIX) or not tag_line.endswith(" -->"):
        raise ValueError("watermark tag is malformed")
    payload_text = tag_line[len(WATERMARK_TAG_PREFIX):-len(" -->")]
    try:
        payload = json.loads(payload_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"watermark JSON is invalid: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("watermark JSON must be an object")
    return payload


def validate_watermark(text: str) -> list[str]:
    """Return location-neutral watermark diagnostics for callers to prefix."""
    normalized = normalize_text(text)
    if not normalized.endswith("\n"):
        normalized += "\n"

    fence_errors = _unbalanced_code_fence_errors(normalized)
    if fence_errors:
        return fence_errors
    orphan_errors = _orphan_visible_watermark_errors(normalized)
    if orphan_errors:
        return orphan_errors

    opener_count = _count_outside_code(normalized, WATERMARK_TAG_PREFIX)
    if opener_count == 0:
        return ["watermark is missing"]
    if opener_count != 1:
        return ["watermark tag must appear exactly once"]

    body, suffix = _split_trailing_watermark(normalized)
    if suffix is None:
        return ["watermark must be a complete two-line suffix at EOF"]

    lines = suffix.strip("\n").split("\n")
    if len(lines) != 2:
        return ["watermark must be a complete two-line suffix at EOF"]

    visible_line, tag_line = lines
    try:
        payload = _parse_watermark_tag(tag_line)
    except ValueError as exc:
        return [f"watermark is malformed: {exc}"]

    actual_keys = set(payload)
    allowed_keys = {"version", *WATERMARK_IDENTITY_ORDER}
    missing_keys = [
        key for key in WATERMARK_REQUIRED_IDENTITY if key not in actual_keys
    ]
    if missing_keys:
        return [
            "watermark JSON is missing required keys: " + ", ".join(missing_keys)
        ]
    if "version" not in actual_keys or not actual_keys <= allowed_keys:
        return ["watermark JSON keys are invalid"]

    if payload.get("version") != WATERMARK_VERSION:
        return ["watermark version must be 1"]

    try:
        identity = _watermark_identity(
            payload["github_user"],
            payload["skill"],
            tool=payload.get("tool"),
            model_selection=payload.get("model_selection"),
            model=payload.get("model"),
        )
    except (ValueError, TypeError, AttributeError):
        return ["watermark identity values are invalid"]

    expected_payload = {"version": WATERMARK_VERSION, **identity}
    if payload != expected_payload:
        return ["watermark JSON does not match identity fields"]

    if visible_line != _watermark_visible_line(identity):
        return ["watermark visible line does not match JSON"]

    if suffix != _watermark_suffix(identity):
        return ["watermark suffix is not canonical"]

    if _count_outside_code(body, WATERMARK_TAG_PREFIX) != 0:
        return ["watermark tag must appear exactly once"]

    return []


def _validated_watermark_span(text: str) -> tuple[int, int] | None:
    normalized = normalize_text(text)
    check_text = normalized if normalized.endswith("\n") else normalized + "\n"
    if validate_watermark(check_text):
        return None
    body, suffix = _split_trailing_watermark(check_text)
    if suffix is None:
        return None
    visible_start = check_text.find("<sub>", len(body))
    if visible_start == -1:
        return None
    return visible_start, len(normalized)


def _inside_url_token(text: str, position: int) -> bool:
    """True when `position` sits in a URL or `www.` host rather than prose."""
    start = position
    while start > 0 and text[start - 1] not in _URL_TOKEN_BREAKS:
        start -= 1
    token = text[start:position]
    return "://" in token or token.lower().startswith("www.")


def find_accidental_references(
    text: str,
    allowed: frozenset[str] = frozenset(),
) -> tuple[list[str], set[str]]:
    """Return diagnostics for bare issue numbers and user mentions, plus the
    subset of `allowed` actually seen in `text`.

    `allowed` licenses specific tokens (e.g. the one intended `@mention`
    crediting another reviewer) declared explicitly by the caller -- every
    other bare reference still fails. The caller uses the second return value
    to detect a licensed token that never appears anywhere in the payload, so
    a stale `--allow-reference` cannot silently pre-authorize some future,
    unrelated reference that happens to reuse the same token.
    """
    errors: list[str] = []
    used: set[str] = set()
    backtick_spans = _backtick_spans(text)
    matches = [(m.start(2), m.group(2)) for m in ACCIDENTAL_REF_RE.finditer(text)]
    matches += [
        (m.start(1), m.group(1))
        for m in CROSS_REPO_REF_RE.finditer(text)
        if not _inside_url_token(text, m.start(1))
    ]
    for position, token in sorted(matches):
        if _span_contains(backtick_spans, position):
            continue
        if token in allowed:
            used.add(token)
        else:
            errors.append(f"accidental reference {token!r}")
    return errors, used


def _validate_comment(comment: object, index: int) -> list[str]:
    prefix = f"comments[{index}]"
    if not isinstance(comment, dict):
        return [f"{prefix} must be an object"]

    errors: list[str] = []
    path = comment.get("path")
    if not isinstance(path, str) or not path.strip():
        errors.append(f"{prefix} path must be a non-empty string")

    body = comment.get("body")
    if not isinstance(body, str) or not body.strip():
        errors.append(f"{prefix} body must be a non-empty string")

    line = comment.get("line")
    if not isinstance(line, int) or isinstance(line, bool):
        errors.append(f"{prefix} line must be an integer")

    side = comment.get("side")
    if side not in VALID_SIDES:
        errors.append(f"{prefix} side must be RIGHT or LEFT")

    if "start_line" in comment or "start_side" in comment:
        start_line = comment.get("start_line")
        if not isinstance(start_line, int) or isinstance(start_line, bool):
            errors.append(f"{prefix} start_line must be an integer")
        start_side = comment.get("start_side")
        if start_side not in VALID_SIDES:
            errors.append(f"{prefix} start_side must be RIGHT or LEFT")

    return errors


def validate_payload(
    payload: object,
    allowed_references: frozenset[str] = frozenset(),
) -> list[str]:
    """Return diagnostics for malformed review payload structure."""
    if not isinstance(payload, dict):
        return ["payload must be a JSON object"]

    errors: list[str] = []
    used_references: set[str] = set()
    event = payload.get("event")
    if not isinstance(event, str) or event not in VALID_EVENTS:
        errors.append(f"invalid event: {event!r}")

    commit_id = payload.get("commit_id")
    if not isinstance(commit_id, str) or not COMMIT_ID_RE.match(commit_id):
        errors.append(f"invalid commit_id: {commit_id!r}")

    body = payload.get("body")
    if not isinstance(body, str) or not body.strip():
        errors.append("body must be a non-empty string")
    elif isinstance(body, str):
        errors.extend(f"body {message}" for message in validate_watermark(body))
        body_errors, body_used = find_accidental_references(body, allowed_references)
        errors.extend(body_errors)
        used_references |= body_used

    comments = payload.get("comments")
    if not isinstance(comments, list):
        errors.append("comments must be a JSON list")
    else:
        for index, comment in enumerate(comments):
            errors.extend(_validate_comment(comment, index))
            if isinstance(comment, dict):
                comment_body = comment.get("body")
                if isinstance(comment_body, str):
                    errors.extend(
                        f"comments[{index}] {message}"
                        for message in validate_watermark(comment_body)
                    )
                    comment_errors, comment_used = find_accidental_references(
                        comment_body, allowed_references,
                    )
                    errors.extend(
                        f"comments[{index}] {message}" for message in comment_errors
                    )
                    used_references |= comment_used

    for unused in sorted(allowed_references - used_references):
        errors.append(
            f"unused --allow-reference: {unused!r} never appears in the body "
            "or any comment -- remove the stale licence",
        )

    return errors


def _row_present(body: str, aspect: str) -> bool:
    return (
        re.search(
            rf"\|[ \t]*{re.escape(aspect)}[ \t]*\|",
            body,
            re.IGNORECASE,
        )
        is not None
    )


def _row_is_granted(body: str, aspect: str) -> bool:
    return (
        re.search(
            rf"\|[ \t]*{re.escape(aspect)}[ \t]*\|[ \t]*\*\*GRANTED",
            body,
            re.IGNORECASE,
        )
        is not None
    )


def _row_is_withheld(body: str, aspect: str) -> bool:
    return (
        re.search(
            rf"\|[ \t]*{re.escape(aspect)}[ \t]*\|[ \t]*\*\*WITHHELD",
            body,
            re.IGNORECASE,
        )
        is not None
    )


def _row_status(body: str, aspect: str) -> str | None:
    match = re.search(
        rf"\|[ \t]*{re.escape(aspect)}[ \t]*\|[ \t]*([^|\n]*)",
        body,
        re.IGNORECASE,
    )
    if match is None:
        return None
    return match.group(1).strip()


# A withheld row must tell the author why, so they know what would earn the
# sign-off. A bare **WITHHELD**, or the retired "not selected at Gate 2"
# wording that says only that a box went unticked, fails closed.
_WITHHELD_REASON_RE = re.compile(r"^\*\*WITHHELD(?:\*\*)?[ \t]*—(?P<reason>.*)$")
# Matched against the whole reason, normalized: these say only that a box went
# unticked, which tells the author nothing about how to earn the sign-off.
_NON_REASON_RE = re.compile(
    r"(?:not (?:selected|ticked|chosen|granted)|unticked|unselected|deselected)"
    r"(?: at gate 2)?",
)
_HOLD_NOTE_RE = re.compile(r"\*Reviewer's note:\*", re.IGNORECASE)


def _withheld_reason_errors(body: str, aspect_label: str) -> list[str]:
    status = _row_status(body, aspect_label) or ""
    match = _WITHHELD_REASON_RE.match(status)
    if match is None or not match.group("reason").strip(" \t*_"):
        return [
            f"{aspect_label} row is WITHHELD with no reason "
            "(expected **WITHHELD** — <reason>)",
        ]
    reason = re.sub(r"\s+", " ", match.group("reason")).strip(" \t*_.").lower()
    if _NON_REASON_RE.fullmatch(reason):
        return [
            f"{aspect_label} row gives no reason the author can act on "
            "('not selected at Gate 2' and its variants are retired: post the reason given at 6f)",
        ]
    return []


def _withheld_reference_errors(
    payload: dict[str, object],
    on_page_ids: frozenset[str],
) -> list[str]:
    """A hold may name only findings the author can find.

    Every identifier in a WITHHELD row's findings sentence (the part before any
    *Reviewer's note:*, which is free text and may cite a ticket) must appear
    elsewhere in this review -- the body outside that row, or an inline comment --
    or be passed as on-page: a finding on an earlier round's thread.
    """
    body = str(payload.get("body", ""))
    comments = payload.get("comments", [])
    comment_text = "\n".join(
        str(c.get("body", "")) for c in comments if isinstance(c, dict)
    ) if isinstance(comments, list) else ""
    errors: list[str] = []
    for aspect_label in ("Code review", "QA", "Security review"):
        row = re.search(
            rf"^[ \t]*\|[ \t]*{re.escape(aspect_label)}[ \t]*\|[ \t]*\*\*WITHHELD[^\n]*$",
            body,
            re.IGNORECASE | re.MULTILINE,
        )
        if row is None:
            continue
        findings_part = _HOLD_NOTE_RE.split(row.group(0), maxsplit=1)[0]
        elsewhere = body[: row.start()] + body[row.end():] + "\n" + comment_text
        for ident in sorted(set(IDENTIFIER.findall(findings_part))):
            if ident in on_page_ids or re.search(rf"\b{re.escape(ident)}\b", elsewhere):
                continue
            errors.append(
                f"{aspect_label} row names {ident}, which this review does not carry "
                "(a finding on an earlier round's thread is passed with --on-page-id)",
            )
    return errors


def _payload_texts(payload):
    texts: list[tuple[str, object]] = [("body", payload.get("body"))]
    comments = payload.get("comments", [])
    if isinstance(comments, list):
        for index, comment in enumerate(comments):
            if isinstance(comment, dict):
                texts.append((f"comments[{index}]", comment.get("body")))
    return texts


def _validate_aspect_presence(
    body: str,
    aspect_label: str,
    aspect_key: str,
    post: bool,
    consent: bool,
) -> list[str]:
    errors: list[str] = []
    present = _row_present(body, aspect_label)

    if post:
        if not present:
            if aspect_label == "Code review":
                errors.append("POST_CODE=yes but no Code review row")
            elif aspect_label == "QA":
                errors.append("POST_QA=yes but no QA row")
            else:
                errors.append("POST_SECURITY=yes but no Security review row")
        elif consent:
            if not _row_is_granted(body, aspect_label):
                errors.append(
                    f"{aspect_key} consent is yes but {aspect_label} row is not GRANTED",
                )
        elif not _row_is_withheld(body, aspect_label):
            errors.append(
                f"{aspect_key} consent is not yes but {aspect_label} row is not WITHHELD",
            )
        else:
            errors.extend(_withheld_reason_errors(body, aspect_label))
    else:
        if present:
            if aspect_label == "Code review":
                errors.append("POST_CODE=no but Code review row is present")
            elif aspect_label == "QA":
                errors.append("POST_QA=no but QA row is present")
            else:
                errors.append("POST_SECURITY=no but Security review row is present")
        if consent:
            if aspect_label == "Code review":
                errors.append("POST_CODE=no but code consent is yes")
            elif aspect_label == "QA":
                errors.append("POST_QA=no but qa consent is yes")
            else:
                errors.append("POST_SECURITY=no but security consent is yes")

    return errors


def validate_consent(
    payload: dict[str, object],
    consent: dict[str, bool],
    present: dict[str, bool],
) -> list[str]:
    """Return diagnostics when payload content disagrees with consent flags."""
    errors: list[str] = []
    body = str(payload.get("body", ""))
    event = str(payload.get("event", ""))

    code_consent = consent["code"]
    qa_consent = consent["qa"]
    security_consent = consent["security"]

    if code_consent and event != "APPROVE":
        errors.append(f"code consent is yes but event is {event} (expected APPROVE)")
    if not code_consent and event == "APPROVE":
        errors.append("code consent is not yes but event is APPROVE")

    # Raven never reads a review body posted with the REQUEST_CHANGES event, so a
    # granted QA or security marker inside one would grant nothing on GitHub while
    # this payload still claimed to carry it -- fail closed on that mismatch too.
    if event == "REQUEST_CHANGES":
        if qa_consent:
            errors.append(
                "qa consent is yes but event is REQUEST_CHANGES "
                "(Raven never reads markers in a REQUEST_CHANGES review body)",
            )
        if security_consent:
            errors.append(
                "security consent is yes but event is REQUEST_CHANGES "
                "(Raven never reads markers in a REQUEST_CHANGES review body)",
            )

    qa_count = len(QA_MARKER_RE.findall(body))
    sec_count = len(SECURITY_MARKER_RE.findall(body))
    plus_ten_count = body.count("+10")

    if plus_ten_count != 0:
        errors.append(
            f"+10 count is {plus_ten_count} (expected 0; this skill never posts +10)",
        )

    # The patterns read a line break as a grant, but a posted marker sits in one
    # table row, so a broken one is a malformed row -- refuse it as before.
    for label, marker_re in (("QA", QA_MARKER_RE), ("security", SECURITY_MARKER_RE)):
        if any("\n" in found.group(0) for found in marker_re.finditer(body)):
            errors.append(f"{label} marker spans a line break -- it must sit in its row")

    if qa_consent and qa_count != 1:
        errors.append(
            f"qa consent is yes but QA +1 count is {qa_count} (expected 1)",
        )
    if not qa_consent and qa_count != 0:
        errors.append(
            f"qa consent is not yes but QA +1 count is {qa_count} (expected 0)",
        )

    if security_consent and sec_count != 1:
        errors.append(
            f"security consent is yes but security +1 count is {sec_count} (expected 1)",
        )
    if not security_consent and sec_count != 0:
        errors.append(
            f"security consent is not yes but security +1 count is {sec_count} (expected 0)",
        )

    # Rosie's token gate is QA's alone: Raven reads security untokenized, and an
    # APPROVE-event review skips the gate for QA too (see `scan_signoffs`).
    if qa_consent and event != "APPROVE" and not _token_pair(
        _tokens(body), "QA", "+1",
    ):
        errors.append(
            "QA marker is not a bare whitespace-delimited token pair -- "
            "Rosie will not read it",
        )

    if not code_consent and _row_is_granted(body, "Code review"):
        errors.append("code consent is not yes but Code review row is GRANTED")
    if not qa_consent and _row_is_granted(body, "QA"):
        errors.append("qa consent is not yes but QA row is GRANTED")
    if not security_consent and _row_is_granted(body, "Security review"):
        errors.append("security consent is not yes but Security review row is GRANTED")

    errors.extend(
        _validate_aspect_presence(
            body,
            "Code review",
            "code",
            present["code"],
            code_consent,
        ),
    )
    errors.extend(
        _validate_aspect_presence(body, "QA", "qa", present["qa"], qa_consent),
    )
    errors.extend(
        _validate_aspect_presence(
            body,
            "Security review",
            "security",
            present["security"],
            security_consent,
        ),
    )

    return errors


def validate_auto_mode(
    payload: dict,
    consent: dict[str, bool],
    present: dict[str, bool],
) -> list[str]:
    errors: list[str] = []
    if payload.get("event") != "COMMENT":
        errors.append("auto mode requires COMMENT event")
    if any(consent.values()):
        errors.append("auto mode requires all consent values to be no")

    for location, text in _payload_texts(payload):
        if not isinstance(text, str):
            continue
        if QA_MARKER_RE.search(text) or SECURITY_MARKER_RE.search(text):
            errors.append(f"{location} forbids sign-off markers")
        if BLOCKS_LINE_RE.search(text):
            errors.append(f"{location} forbids _Blocks:_ line")

    body = str(payload.get("body", ""))
    for aspect_key, aspect_label in (
        ("code", "Code review"),
        ("qa", "QA"),
        ("security", "Security review"),
    ):
        if not present.get(aspect_key):
            continue
        status = _row_status(body, aspect_label)
        if status != AUTO_WITHHELD_STATUS:
            errors.append(
                f"{aspect_label} row must be {AUTO_WITHHELD_STATUS!r} "
                f"(got {status!r})",
            )

    return errors


def _validate_https_urls(links: dict[str, str]) -> list[str]:
    errors: list[str] = []
    for identifier, url in links.items():
        if not isinstance(url, str) or not url.startswith("https://"):
            errors.append(f"link for {identifier!r} must be an HTTPS URL")
    return errors


def _link_spans(body: str) -> list[tuple[int, int]]:
    """Spans covering a whole `[label](destination)` construct.

    Covers the destination as well as the label, so an identifier-shaped
    substring inside a URL is never mistaken for a bare occurrence and
    rewrapped into a nested link.
    """
    return [(match.start(0), match.end(0)) for match in MARKDOWN_LINK_RE.finditer(body)]


def _backtick_spans(body: str) -> list[tuple[int, int]]:
    """Interior of each inline code span, plus every balanced fenced block.

    A span opens with a run of backticks and closes only with a run of the same
    length, so ``a`b`` is one span and a lone backtick before it pairs with
    nothing. Inline code cannot span a blank line or a fenced block, so a run
    with no closer in its own paragraph before the next fence is literal text:
    it protects nothing, and scanning resumes after it.
    """
    fenced, _unbalanced = _fenced_code_spans(body)
    spans = list(fenced)
    index = 0
    while True:
        run = BACKTICK_RUN_RE.search(body, index)
        if run is None:
            return spans
        fence = next((span for span in fenced if span[0] <= run.start() < span[1]), None)
        if fence is not None:
            index = fence[1]
            continue
        opener_start = run.start()
        if _backslash_escaped(body, opener_start):
            # A backslash-escaped backtick is a literal character, so it cannot
            # open a span: `\`@user\`` renders the mention live. Only an opener
            # is escapable -- a backslash inside a span is itself literal, so a
            # closer after one still closes. The rest of a longer run, if any,
            # is a run of its own.
            opener_start += 1
            if opener_start == run.end():
                index = run.end()
                continue
        closer = _inline_code_closer(body, fenced, opener_start, run.end())
        if closer is None:
            index = run.end()
            continue
        spans.append((run.end(), closer.start()))
        index = closer.end()


def _backslash_escaped(body: str, position: int) -> bool:
    """True when an odd number of backslashes immediately precede `position`."""
    count = 0
    while position - count > 0 and body[position - count - 1] == "\\":
        count += 1
    return count % 2 == 1


def _inline_code_closer(body, fenced, opener_start, opener_end):
    """The backtick run that closes the opener, or None when it is lone."""
    length = opener_end - opener_start
    blank = BLANK_LINE_RE.search(body, opener_end)
    limit = blank.start() if blank else len(body)
    for run in BACKTICK_RUN_RE.finditer(body, opener_end):
        if run.start() >= limit or _span_contains(fenced, run.start()):
            return None
        if len(run.group()) == length:
            return run
    return None


def _span_contains(spans: list[tuple[int, int]], position: int) -> bool:
    return any(start <= position < end for start, end in spans)


def link_identifiers(
    body: str,
    links: dict[str, str],
    allowed_unlinked: set[str],
    declared_identifiers: set[str] = frozenset(),
) -> tuple[str, dict[str, int], dict[str, int]]:
    """Link bare live identifiers without touching existing Markdown links.

    Only identifiers explicitly *declared* -- a key in `links`, a value in
    `allowed_unlinked`, or a value in `declared_identifiers` -- are ever linked
    or required to resolve. A token that merely shares an identifier's shape
    but was never declared (a ticket key like `LK-15361`, a technical token
    like `UTF-8`, or a genuinely undeclared finding reference) is left exactly
    as found, bare or backticked -- but every occurrence of it is still
    counted and reported back, so an omission is visible rather than silent.

    Returns the linked body, a per-identifier substitution count for the
    identifiers actually linked (i.e. the keys of `links`), and a
    per-identifier occurrence count for every identifier-shaped token left
    untouched because it was never declared.
    """
    declared = set(links) | set(allowed_unlinked) | set(declared_identifiers)
    normalized = normalize_text(body)
    linked_counts = {identifier: 0 for identifier in links}
    skipped_counts: dict[str, int] = {}
    protected_spans = _link_spans(normalized)
    backtick_spans = _backtick_spans(normalized)
    watermark_span = _validated_watermark_span(normalized)

    pieces: list[str] = []
    last = 0
    for match in IDENTIFIER.finditer(normalized):
        identifier = match.group(0)
        start, end = match.span()

        if watermark_span is not None and watermark_span[0] <= start < watermark_span[1]:
            continue

        if identifier not in declared:
            skipped_counts[identifier] = skipped_counts.get(identifier, 0) + 1
            continue

        pieces.append(normalized[last:start])

        if _span_contains(protected_spans, start):
            pieces.append(identifier)
        elif _span_contains(backtick_spans, start):
            if identifier not in allowed_unlinked:
                raise ValueError(f"unlinked backticked identifier: {identifier}")
            pieces.append(identifier)
        elif identifier in links:
            pieces.append(f"[{identifier}]({links[identifier]})")
            linked_counts[identifier] += 1
        else:
            raise ValueError(f"unlinked bare identifier: {identifier}")

        last = end

    pieces.append(normalized[last:])
    result = "".join(pieces)

    for identifier, count in linked_counts.items():
        if count == 0:
            raise ValueError(f"mapped identifier has no bare occurrence: {identifier}")

    return result, linked_counts, skipped_counts


def has_bare_occurrence(body: str, identifier: str) -> bool:
    """Would `link_identifiers` substitute this identifier in this body?

    True only for an occurrence that is neither already inside a Markdown
    link nor backticked nor inside the watermark -- i.e. exactly the ones a
    URL would be applied to.
    """
    normalized = normalize_text(body)
    protected_spans = _link_spans(normalized)
    backtick_spans = _backtick_spans(normalized)
    watermark_span = _validated_watermark_span(normalized)
    for match in IDENTIFIER.finditer(normalized):
        if match.group(0) != identifier:
            continue
        start = match.start()
        if watermark_span is not None and watermark_span[0] <= start < watermark_span[1]:
            continue
        if _span_contains(protected_spans, start):
            continue
        if _span_contains(backtick_spans, start):
            continue
        return True
    return False


def identifier_links_from_comments(
    comments_text: str,
    review_id: int | None = None,
) -> tuple[dict[str, str], list[str], str | None]:
    """Derive `{identifier: html_url}` from a GitHub inline-comment listing.

    Every posted comment leads with its own identifier, so the map the summary
    body's links need is already in the listing and does not have to be matched
    up by hand. `review_id` restricts the listing to the review just posted --
    without it an earlier round's comment can capture an identifier this pass
    is reusing, and the body would then link at the wrong thread.
    """
    try:
        comments = json.loads(comments_text)
    except json.JSONDecodeError as exc:
        return {}, [f"invalid comments JSON: {exc}"], None

    if not isinstance(comments, list):
        return {}, ["comments must be a JSON list"], None

    links: dict[str, str] = {}
    errors: list[str] = []
    matched = 0
    unlabelled = 0
    for index, comment in enumerate(comments):
        if not isinstance(comment, dict):
            errors.append(f"comments[{index}] must be an object")
            continue
        if review_id is not None:
            if comment.get("pull_request_review_id") != review_id:
                continue
        matched += 1
        url = comment.get("html_url")
        body = comment.get("body")
        if not isinstance(url, str) or not url.strip():
            errors.append(f"comments[{index}] has no html_url")
            continue
        if not isinstance(body, str):
            errors.append(f"comments[{index}] has no body")
            continue
        # A posted finding leads with its label -- `🔴 **TD-001 · Finding…`.
        # Taking the first identifier-shaped token on the line instead would
        # bind a ticket key that happens to precede the identifier.
        first_line = next((ln for ln in body.split("\n") if ln.strip()), "")
        match = LABELLED_IDENTIFIER.search(first_line)
        if match is None:
            unlabelled += 1
            continue
        identifier = match.group("id")
        if identifier in links and links[identifier] != url:
            errors.append(
                f"identifier {identifier} appears on two comments "
                f"({links[identifier]} and {url}) -- a finding identifier is "
                "PR-wide and names one comment",
            )
            continue
        links[identifier] = url

    if errors:
        return {}, errors, None
    # An empty derived map is an empty contribution, not a failure: a
    # summary-only review posts its findings in the non-inline fold and has no
    # inline comment to derive from, and `--links` may carry the whole map on
    # its own. Any identifier the body cites with no URL still fails closed in
    # `link_identifiers`. Say what the filter saw, so a wrong `--review-id`
    # reads as a wrong filter rather than as an unlabelled listing.
    note = None
    if not links:
        scope = f" review {review_id}" if review_id is not None else " the listing"
        note = (
            f"derived no links: {matched} comment(s) matched{scope}, "
            f"{unlabelled} of them carried no leading identifier"
        )
    return links, _validate_https_urls(links), note


def link_body(
    body_path: Path,
    links_path: Path | None,
    output_path: Path,
    allowed_unlinked: set[str],
    declared_identifiers: set[str] = frozenset(),
    from_comments_path: Path | None = None,
    review_id: int | None = None,
) -> tuple[list[str], dict[str, int], dict[str, int], list[str]]:
    """Read a review body and write linked Markdown, returning diagnostics,
    per-identifier substitution counts, per-identifier skipped-undeclared
    counts for the read-back before PUT, and any informational notes."""
    notes: list[str] = []
    string_links: dict[str, str] = {}

    if links_path is not None:
        try:
            links_text = links_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return [f"cannot read links {links_path}: {exc}"], {}, {}, notes

        try:
            links = json.loads(links_text)
        except json.JSONDecodeError as exc:
            return [f"invalid links JSON: {exc}"], {}, {}, notes

        if not isinstance(links, dict):
            return ["links must be a JSON object"], {}, {}, notes

        string_links = {str(key): str(value) for key, value in links.items()}

    try:
        body_text = body_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"cannot read body {body_path}: {exc}"], {}, {}, notes

    if from_comments_path is not None:
        try:
            comments_text = from_comments_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return [
                f"cannot read comments {from_comments_path}: {exc}",
            ], {}, {}, notes
        derived, derive_errors, derive_note = identifier_links_from_comments(
            comments_text, review_id,
        )
        if derive_errors:
            return derive_errors, {}, {}, notes
        if derive_note:
            notes.append(derive_note)
        # A derived map is a lookup table over everything this review posted,
        # not a declaration that the body references all of it -- an inline
        # finding the summary never names is ordinary. Keep only the entries
        # that would actually be substituted, so the unused-mapping guard
        # keeps catching a hand-built map's forgotten reference without
        # firing on a comment that simply is not cited. `--identifier` stays
        # the declaration mechanism, and an identifier declared there with no
        # link still fails closed.
        derived = {
            identifier: url
            for identifier, url in derived.items()
            if has_bare_occurrence(body_text, identifier)
        }
        for identifier, url in derived.items():
            existing = string_links.get(identifier)
            if existing is not None and existing != url:
                return [
                    f"identifier {identifier} maps to {existing} in --links "
                    f"and to {url} in --from-comments -- resolve the conflict "
                    "rather than letting one silently win",
                ], {}, {}, notes
            string_links[identifier] = url

    errors = _validate_https_urls(string_links)
    if errors:
        return errors, {}, {}, notes

    watermark_errors = validate_watermark(body_text)
    if watermark_errors:
        return [f"body {error}" for error in watermark_errors], {}, {}, notes

    try:
        linked_body, counts, skipped = link_identifiers(
            body_text,
            string_links,
            allowed_unlinked,
            declared_identifiers,
        )
    except ValueError as exc:
        return [str(exc)], {}, {}, notes

    try:
        output_path.write_text(linked_body, encoding="utf-8", newline="\n")
    except OSError as exc:
        return [f"cannot write output {output_path}: {exc}"], {}, {}, notes

    return [], counts, skipped, notes


def assemble(
    body_path: Path,
    comments_path: Path,
    event: str,
    commit_id: str,
    output_path: Path,
    mode: str = "guided",
    *,
    github_user: str,
    skill: str,
    tool: str,
    model: str,
    model_selection: str | None = None,
) -> None:
    """Read UTF-8 inputs and write one deterministic review payload."""
    if mode not in VALID_MODES:
        raise ValueError(f"invalid mode: {mode}")
    if mode == "auto" and event != "COMMENT":
        raise ValueError("auto mode requires COMMENT event")
    if event not in VALID_EVENTS:
        raise ValueError(f"invalid event: {event}")
    if not COMMIT_ID_RE.match(commit_id):
        raise ValueError(f"invalid commit id: {commit_id}")

    try:
        body_text = body_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"cannot read body {body_path}: {exc}") from exc

    body = normalize_text(body_text)
    if not body.strip():
        raise ValueError("body is empty")

    try:
        comments_text = comments_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"cannot read comments {comments_path}: {exc}") from exc

    try:
        comments = json.loads(comments_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid comments JSON: {exc}") from exc

    if not isinstance(comments, list):
        raise ValueError("comments must be a JSON list")

    stamped_body = watermark_text(
        body,
        github_user=github_user,
        skill=skill,
        tool=tool,
        model_selection=model_selection,
        model=model,
    )
    stamped_comments = []
    for comment in comments:
        if isinstance(comment, dict):
            # `anchor_line` is the orchestrator's own provenance for the
            # check-anchors pass, not something GitHub accepts -- carrying it
            # into the payload would POST an unknown field.
            stamped_comment = {
                key: value
                for key, value in comment.items()
                if key not in COMMENT_LOCAL_KEYS
            }
            comment_body = stamped_comment.get("body")
            if isinstance(comment_body, str) and comment_body.strip():
                stamped_comment["body"] = watermark_text(
                    comment_body,
                    github_user=github_user,
                    skill=skill,
                    tool=tool,
                    model_selection=model_selection,
                    model=model,
                )
            stamped_comments.append(stamped_comment)
        else:
            stamped_comments.append(comment)

    payload = {
        "event": event,
        "commit_id": commit_id,
        "body": stamped_body,
        "comments": stamped_comments,
    }
    try:
        output_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    except OSError as exc:
        raise ValueError(f"cannot write output {output_path}: {exc}") from exc


def verify(
    payload_path: Path,
    code_consent: bool,
    qa_consent: bool,
    security_consent: bool,
    post_code: bool,
    post_qa: bool,
    post_security: bool,
    allowed_references: frozenset[str] = frozenset(),
    mode: str = "guided",
    on_page_ids: frozenset[str] = frozenset(),
) -> list[str]:
    """Load a payload and return verification diagnostics."""
    if mode not in VALID_MODES:
        return [f"invalid mode: {mode}"]

    try:
        payload_text = payload_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"cannot read payload {payload_path}: {exc}"]

    try:
        payload = json.loads(payload_text)
    except json.JSONDecodeError as exc:
        return [f"invalid payload JSON: {exc}"]

    consent = {
        "code": code_consent,
        "qa": qa_consent,
        "security": security_consent,
    }
    present = {
        "code": post_code,
        "qa": post_qa,
        "security": post_security,
    }

    errors = validate_payload(payload, allowed_references)
    if isinstance(payload, dict):
        errors.extend(validate_consent(payload, consent, present))
        errors.extend(_withheld_reference_errors(payload, on_page_ids))
        if mode == "auto":
            errors.extend(validate_auto_mode(payload, consent, present))
    return errors


def verify_reply(
    body_path: Path,
    mode: str = "guided",
    allowed_references: frozenset[str] = frozenset(),
) -> list[str]:
    """Return diagnostics for one stamped thread-reply body.

    A reply never goes through `assemble` or `verify`, so before this existed it
    reached GitHub with none of their checks -- under the invoker's name, built
    from thread text anyone may have written. This applies the ones that make
    sense for a lone body: a valid watermark, no accidental mention or issue
    reference, and no sign-off marker. Auto mode adds the two it has no human to
    supply: no `_Blocks:_` line, and the unattended lead-in on the first line,
    so a reader of the thread can tell nobody read the reply before it posted.
    """
    if mode not in VALID_MODES:
        return [f"invalid mode: {mode}"]
    try:
        text = body_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"cannot read reply body {body_path}: {exc}"]
    if not text.strip():
        return ["reply body must be non-empty"]

    errors = [f"reply {message}" for message in validate_watermark(text)]
    reference_errors, used = find_accidental_references(text, allowed_references)
    errors.extend(f"reply {message}" for message in reference_errors)
    for unused in sorted(allowed_references - used):
        errors.append(
            f"unused --allow-reference: {unused!r} never appears in the reply "
            "-- remove the stale licence",
        )
    if (
        QA_MARKER_RE.search(text)
        or SECURITY_MARKER_RE.search(text)
        or REVERSED_SECURITY_RE.search(text)
    ):
        errors.append("reply forbids sign-off markers")
    if mode == "auto":
        if BLOCKS_LINE_RE.search(text):
            errors.append("reply forbids _Blocks:_ line in auto mode")
        first_line = next((ln for ln in text.split("\n") if ln.strip()), "")
        if first_line.strip() != AUTO_REPLY_LEAD_IN:
            errors.append(
                f"auto-mode reply must open with {AUTO_REPLY_LEAD_IN!r} "
                f"(got {first_line.strip()!r})",
            )
    return errors


def _strip_diff_path(raw: str) -> str | None:
    """Return the repository path from a `---`/`+++` header, or None.

    `/dev/null` means the file does not exist on that side, which is not a
    path anything can be anchored to. Git quotes paths containing control or
    non-ASCII bytes in C style; unquote those rather than carrying the quotes
    into a comparison that would then never match.
    """
    raw = raw.split("\t", 1)[0].strip()
    if raw == "/dev/null":
        return None
    if raw.startswith('"') and raw.endswith('"') and len(raw) >= 2:
        try:
            raw = raw[1:-1].encode("latin-1", "backslashreplace").decode(
                "unicode_escape",
            ).encode("latin-1").decode("utf-8", "replace")
        except (UnicodeDecodeError, UnicodeEncodeError):
            raw = raw[1:-1]
    if raw.startswith("a/") or raw.startswith("b/"):
        return raw[2:]
    return raw


def parse_unified_diff(diff_text: str) -> dict[tuple[str, str], dict[int, str]]:
    """Map every commentable line in a unified diff to its content.

    Returns `{(path, side): {line_number: content}}`. GitHub accepts an inline
    comment only on a line that appears in a hunk, so the keys here are exactly
    the anchors a review payload may use: on `RIGHT`, added and context lines
    numbered in the new file; on `LEFT`, removed and context lines numbered in
    the old file. A line outside every hunk is absent, which is the `422` this
    exists to catch before the submit rather than after it.
    """
    lines = normalize_text(diff_text).split("\n")
    result: dict[tuple[str, str], dict[int, str]] = {}
    old_path: str | None = None
    new_path: str | None = None
    old_ln = new_ln = 0
    old_left = new_left = 0
    in_hunk = False

    def record(side: str, path: str | None, number: int, content: str) -> None:
        if path is None:
            return
        result.setdefault((path, side), {})[number] = content

    for line in lines:
        # Inside a hunk, the header prefixes are ordinary content: a removed
        # line reading `-- note` arrives as `--- note` and an added one
        # reading `++ x` as `+++ x`. Reading those as file headers truncates
        # the hunk and files later lines under a garbage path -- so the hunk's
        # own declared line counts decide when it ends, not a prefix match.
        if in_hunk and (old_left > 0 or new_left > 0):
            consumed = True
            if line.startswith("\\"):
                # "\ No newline at end of file" annotates the previous line
                # and consumes no line number on either side.
                pass
            elif line.startswith("+"):
                record("RIGHT", new_path, new_ln, line[1:])
                new_ln += 1
                new_left -= 1
            elif line.startswith("-"):
                record("LEFT", old_path, old_ln, line[1:])
                old_ln += 1
                old_left -= 1
            elif line.startswith(" ") or line == "":
                # A context line advances both sides. Git writes an empty
                # context line as a single space, but tools that strip
                # trailing whitespace turn it into an empty string -- treating
                # that as the end of the hunk would silently shorten every
                # later line number in it.
                content = line[1:] if line else ""
                record("RIGHT", new_path, new_ln, content)
                record("LEFT", old_path, old_ln, content)
                old_ln += 1
                new_ln += 1
                old_left -= 1
                new_left -= 1
            else:
                # Every line inside a hunk carries one of those prefixes, so
                # this one is not hunk content however many lines the header
                # still claims. End the hunk and re-read the line as a header
                # rather than swallowing it -- a declared count that disagrees
                # with the body would otherwise drop every later hunk.
                consumed = False
            if consumed:
                continue

        in_hunk = False
        if line.startswith("diff --git "):
            old_path = new_path = None
            continue
        if line.startswith("--- "):
            old_path = _strip_diff_path(line[4:])
            continue
        if line.startswith("+++ "):
            new_path = _strip_diff_path(line[4:])
            continue
        hunk = HUNK_HEADER_RE.match(line)
        if hunk:
            old_ln = int(hunk.group(1))
            old_left = int(hunk.group(2) or "1")
            new_ln = int(hunk.group(3))
            new_left = int(hunk.group(4) or "1")
            in_hunk = True
            continue

        # Anything reaching here is outside every hunk -- a rename or index
        # header, or a combined-diff `@@@` header this deliberately does not
        # parse. Ignore it. Recording it against the previous hunk's stale
        # line numbers would invent anchors at a real path and line, and the
        # empty-map guard would then never fire to catch the unparsed file.

    return result


def _comment_label(comment: dict, index: int) -> str:
    """`comments[i]`, plus the finding identifier when the body carries one."""
    prefix = f"comments[{index}]"
    body = comment.get("body")
    if isinstance(body, str):
        first_line = next((ln for ln in body.split("\n") if ln.strip()), "")
        match = IDENTIFIER.search(first_line)
        if match:
            return f"{prefix} ({match.group(0)})"
    return prefix


def _check_one_anchor(
    comment: object,
    index: int,
    diff: dict[tuple[str, str], dict[int, str]],
) -> list[str]:
    if not isinstance(comment, dict):
        return [f"comments[{index}] must be an object"]

    label = _comment_label(comment, index)
    errors: list[str] = []

    path = comment.get("path")
    if not isinstance(path, str) or not path.strip():
        return [f"{label} path must be a non-empty string"]

    side = comment.get("side")
    if side not in VALID_SIDES:
        return [f"{label} side must be RIGHT or LEFT"]

    line = comment.get("line")
    if not isinstance(line, int) or isinstance(line, bool):
        return [f"{label} line must be an integer"]

    if (path, side) not in diff:
        return [
            f"{label} {path} is not in the diff on side {side} -- "
            "re-anchor to a changed file or move the finding to the "
            "non-inline fold",
        ]

    positions = diff[(path, side)]
    if line not in positions:
        return [
            f"{label} {path}:{line} is not in the diff on side {side} -- "
            "the whole submit fails on one bad anchor, so re-anchor it or "
            "move the finding to the non-inline fold",
        ]

    start_line = comment.get("start_line")
    if isinstance(start_line, int) and not isinstance(start_line, bool):
        start_side = comment.get("start_side", side)
        if start_side not in VALID_SIDES:
            errors.append(f"{label} start_side must be RIGHT or LEFT")
        elif start_line not in diff.get((path, start_side), {}):
            errors.append(
                f"{label} start_line {path}:{start_line} is not in the diff "
                f"on side {start_side}",
            )
        elif start_side == side and start_line >= line:
            # Both ends can be in the diff and the range still be impossible.
            # GitHub rejects it at submit, and one rejection takes every other
            # comment in the payload down with it.
            errors.append(
                f"{label} start_line {start_line} is not before line {line} "
                f"on side {side} -- a multi-line comment runs start_line to "
                "line, and GitHub rejects the reversed or empty range",
            )

    anchor_line = comment.get("anchor_line")
    if anchor_line is None:
        errors.append(
            f"{label} has no anchor_line -- a finding with a location carries "
            "the anchored line quoted verbatim, and without it the quote "
            "cannot be checked against the diff",
        )
    elif not isinstance(anchor_line, str):
        errors.append(f"{label} anchor_line must be a string")
    else:
        actual = positions[line]
        if normalize_text(anchor_line).rstrip() != actual.rstrip():
            errors.append(
                f"{label} anchor_line does not match the diff at "
                f"{path}:{line} ({side})\n"
                f"         quoted: {anchor_line.rstrip()!r}\n"
                f"           diff: {actual.rstrip()!r}",
            )

    return errors


def check_anchors(diff_path: Path, comments_path: Path) -> list[str]:
    """Return diagnostics for inline anchors that the pinned diff does not bear.

    Two checks per located finding, both mechanical and both otherwise done by
    a layer that has never read the code: that the anchor occurs in the diff at
    all, and that the line the aspect quoted is the line the diff actually has
    there. The first failing loudly at submit time is the cheaper one -- a
    wrong-but-in-diff anchor posts onto unrelated code and nothing downstream
    catches it.
    """
    try:
        diff_text = diff_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"cannot read diff {diff_path}: {exc}"]

    try:
        comments_text = comments_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"cannot read comments {comments_path}: {exc}"]

    try:
        comments = json.loads(comments_text)
    except json.JSONDecodeError as exc:
        return [f"invalid comments JSON: {exc}"]

    if not isinstance(comments, list):
        return ["comments must be a JSON list"]

    if not comments:
        # A summary-only review is a legitimate payload -- the findings are in
        # the non-inline fold and there is no anchor to check. Failing it on a
        # hunkless diff would block a post GitHub accepts.
        return []

    diff = parse_unified_diff(diff_text)
    if not diff:
        return [
            f"no hunks found in {diff_path} -- an empty or unparsed diff would "
            "pass every anchor, so this fails instead",
        ]

    errors: list[str] = []
    for index, comment in enumerate(comments):
        errors.extend(_check_one_anchor(comment, index, diff))
    return errors


def _tokens(body: str) -> list[str]:
    """Split a body the way Rosie does, on whitespace.

    Rosie requires a token that is *exactly* an approval word before it runs
    either sign-off pattern, so a marker wrapped in backticks or closed by
    `**` yields tokens that match none of them -- the marker is present to a
    reader and absent to the tool (F12). Matching the same way is what makes
    this a reading of what the tooling sees rather than of what the page says.
    """
    return normalize_text(body).split()


def _token_pair(tokens: list[str], first: str, second: str,
                fold_first: bool = False) -> bool:
    for index in range(len(tokens) - 1):
        left = tokens[index].lower() if fold_first else tokens[index]
        want = first.lower() if fold_first else first
        if left == want and tokens[index + 1] == second:
            return True
    return False


# Two tools read these markers and they do not read them the same way.
#
#   Raven  (security) matches `security\s*\+1` case-insensitively ANYWHERE in
#          the body -- no tokenizing -- and reads reviews only in state
#          APPROVED or COMMENTED, and issue comments only when unedited.
#   Rosie  (QA, merge requirement) splits on whitespace and needs a bare
#          token, EXCEPT on an APPROVE-event review, where the approval path
#          skips the token gate entirely (F12).
#
# Applying one tool's rule to the other's marker is how a scan reports the
# opposite of what the merge tooling did.
RAVEN_REVIEW_STATES = frozenset({"APPROVED", "COMMENTED"})
QA_TOKEN_RE = QA_MARKER_RE
PLUS_TEN_RE = re.compile(r"\+10\b")
# Emphasis and punctuation a person would read through, for the near-miss
# pass only -- a trap is text that reads as a grant and is not one, so a
# wrapper must not hide it.
_DECORATION = str.maketrans("", "", "*`_~")


def _undecorated_tokens(body: str) -> list[str]:
    return [t.strip(".,;:!?)（(").translate(_DECORATION)
            for t in normalize_text(body).split()]


def _undecorated_token_pair(body: str, first: str, second: str) -> bool:
    """The pair as a person reads it, with emphasis and punctuation gone."""
    tokens = _undecorated_tokens(body)
    return any(tokens[i] == first and tokens[i + 1] == second
               for i in range(len(tokens) - 1))


def scan_signoffs(
    body: str,
    *,
    state: str | None = None,
    is_review: bool = True,
    edited: bool = False,
) -> dict[str, object]:
    """Which sign-off conventions one artifact carries, as its tool reads it.

    `state` is the review state (`APPROVED`, `COMMENTED`, `CHANGES_REQUESTED`,
    …) and is ignored for an issue comment; `edited` is that comment's
    `includesCreatedEdit`. The answer depends on both: a body the tooling
    never reads grants nothing however it is written.
    """
    text = normalize_text(body)
    tokens = _tokens(body)
    approved = is_review and state == "APPROVED"
    # A review outside the states the tools read grants nothing, for either
    # marker. The unedited rule is narrower: it is Raven's, so it withholds
    # the security grant on an edited timeline comment and leaves Rosie's
    # QA marker alone -- a typo fix on a QA grant still counts for Rosie.
    if is_review:
        readable = state in RAVEN_REVIEW_STATES
        unreadable_reason = f"a {state} review"
    else:
        readable = True
        unreadable_reason = ""
    security_readable = readable and not (edited and not is_review)

    if not readable:
        qa = security = plus10 = False
    else:
        security = security_readable and bool(SECURITY_MARKER_RE.search(text))
        # On an approval the token gate does not apply -- to either marker.
        # Applying it to one and not the other made the scan disagree with
        # itself, and with SKILL.md, on the same body.
        if approved:
            qa = bool(QA_TOKEN_RE.search(text))
            plus10 = bool(PLUS_TEN_RE.search(text))
        else:
            qa = _token_pair(tokens, "QA", "+1")
            plus10 = False

    result: dict[str, object] = {
        "qa": qa,
        "security": security,
        "plus10": plus10,
        "traps": [],
    }
    traps: list[str] = result["traps"]  # type: ignore[assignment]

    if not readable:
        if (SECURITY_MARKER_RE.search(text) or QA_TOKEN_RE.search(text)
                or PLUS_TEN_RE.search(text)):
            traps.append(
                f"a sign-off marker appears in {unreadable_reason} -- the "
                "merge tooling never reads that body, so nothing here is "
                "granted",
            )
        return result

    if not security_readable and SECURITY_MARKER_RE.search(text):
        traps.append(
            "`security +1` in an edited timeline comment -- Raven takes a "
            "comment marker only when unedited, so security is NOT signed "
            "off. Rosie's markers are unaffected by the edit",
        )
    # Raven matches `security` then `+1`; the reversed form reads as granted
    # to a person and is invisible to the tool.
    if security_readable and not security and REVERSED_SECURITY_RE.search(text):
        traps.append(
            "reversed `+1 security` -- Raven matches `security` then `+1`, so "
            "security is NOT signed off and the label is still live",
        )

    # Rosie's token gate, and only where it applies -- never on an approval,
    # where both markers are read untokenized.
    if not approved:
        # One near-miss per marker, whichever way the decoration falls: a
        # wrapper around the pair and emphasis inside it are the same defect
        # to the reader and must not produce two lines that describe each
        # other's case.
        if not qa and (QA_TOKEN_RE.search(text)
                       or _undecorated_token_pair(text, "QA", "+1")):
            traps.append(
                "`QA +1` present but not a bare token (backticked, bolded, "
                "or emphasised inside the pair) -- Rosie will not read it "
                "outside an approval, so QA is NOT signed off",
            )
        if PLUS_TEN_RE.search(text):
            traps.append(
                "`+10` outside an approval -- the combined convention is an "
                "approval whose body carries it, so nothing is granted here",
            )
    return result


def _scan_artifact(kind: str, who: str, body: str, commit: str | None,
                   when: str | None, head: str | None,
                   state: str | None = None,
                   edited: bool = False) -> list[str]:
    found = scan_signoffs(body, state=state, is_review=(kind == "review"),
                          edited=edited)
    lines: list[str] = []
    where = commit[:8] if commit else "commit-unknown"
    if commit and head:
        where += " current" if commit == head else " STALE"
    stamp = when or "-"

    if found["plus10"]:
        lines.append(f"grant  code+qa  {who}  {kind}  +10  {where}  {stamp}")
    if found["qa"]:
        lines.append(f"grant  qa       {who}  {kind}  QA +1  {where}  {stamp}")
    if found["security"]:
        lines.append(f"grant  security {who}  {kind}  security +1  {where}  {stamp}")
    for trap in found["traps"]:  # type: ignore[union-attr]
        lines.append(f"TRAP   {who}  {kind}  {trap}")
    return lines


def scan_identifiers(bodies: list[str]) -> tuple[dict[str, int], dict[str, int]]:
    """Return (highest suffix per prefix, other identifier-shaped tokens).

    The second return value is not noise to discard: an identifier written in
    a form this does not recognize would otherwise be silently uncounted, and
    the next finding would reuse its number.
    """
    highest: dict[str, int] = {}
    labelled: set[str] = set()
    for body in bodies:
        for match in LABELLED_IDENTIFIER.finditer(normalize_text(body)):
            identifier = match.group("id")
            labelled.add(identifier)
            prefix, _, suffix = identifier.rpartition("-")
            number = int(suffix.lstrip("D"))
            if number > highest.get(prefix, 0):
                highest[prefix] = number

    others: dict[str, int] = {}
    for body in bodies:
        for match in IDENTIFIER.finditer(normalize_text(body)):
            token = match.group(0)
            if token in labelled:
                continue
            others[token] = others.get(token, 0) + 1
    return highest, others


def scan_pr(
    pr_path: Path | None,
    inline_comments_path: Path | None,
    head: str | None = None,
) -> tuple[list[str], list[str]]:
    """Read a PR fetch and report what it already carries. (report, errors)"""
    bodies: list[str] = []
    report: list[str] = []
    artifacts: list[
        tuple[str, str, str, str | None, str | None, str | None, bool]
    ] = []

    if pr_path is not None:
        try:
            pr = json.loads(pr_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as exc:
            return [], [f"cannot read pr {pr_path}: {exc}"]
        except json.JSONDecodeError as exc:
            return [], [f"invalid pr JSON: {exc}"]
        if not isinstance(pr, dict):
            return [], ["pr must be a JSON object"]

        head = head or pr.get("headRefOid")
        for review in pr.get("reviews") or []:
            if not isinstance(review, dict):
                continue
            body = review.get("body") or ""
            who = (review.get("author") or {}).get("login", "?")
            commit = (review.get("commit") or {}).get("oid")
            artifacts.append(("review", who, body, commit,
                              review.get("submittedAt"),
                              review.get("state"), False))
            bodies.append(body)
            if review.get("state") == "APPROVED":
                where = (commit or "")[:8] or "commit-unknown"
                if commit and head:
                    where += " current" if commit == head else " STALE"
                report.append(
                    f"grant  code     {who}  review  APPROVE  {where}  "
                    f"{review.get('submittedAt') or '-'}",
                )
        for comment in pr.get("comments") or []:
            if not isinstance(comment, dict):
                continue
            body = comment.get("body") or ""
            who = (comment.get("author") or {}).get("login", "?")
            # A timeline comment carries no commit, so its coverage is a
            # judgment about timing rather than something to report as fact.
            # Raven takes a comment marker only when the comment is
            # unedited, and the fetch says which.
            artifacts.append(("comment", who, body, None,
                              comment.get("createdAt"), None,
                              bool(comment.get("includesCreatedEdit"))))
            bodies.append(body)

    if inline_comments_path is not None:
        try:
            inline = json.loads(inline_comments_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as exc:
            return [], [f"cannot read inline comments {inline_comments_path}: {exc}"]
        except json.JSONDecodeError as exc:
            return [], [f"invalid inline comments JSON: {exc}"]
        if not isinstance(inline, list):
            return [], ["inline comments must be a JSON list"]
        for comment in inline:
            if isinstance(comment, dict):
                bodies.append(comment.get("body") or "")

    if pr_path is None and inline_comments_path is None:
        return [], ["scan-pr needs --pr, --inline-comments, or both"]

    for kind, who, body, commit, when, state, edited in artifacts:
        report.extend(
            _scan_artifact(kind, who, body, commit, when, head, state, edited),
        )

    report.insert(0, f"head   {head[:8] if head else 'unknown'}")
    if not any(line.startswith("grant") for line in report):
        report.append("grant  none -- no sign-off convention found on this PR")

    highest, others = scan_identifiers(bodies)
    if highest:
        summary = ", ".join(
            f"{prefix}-{number:03d}" for prefix, number in sorted(highest.items())
        )
        report.append(f"ident  highest per prefix: {summary}")
    else:
        report.append("ident  none found in label position")
    if others:
        listed = ", ".join(
            f"{token} ({count})" for token, count in sorted(others.items())
        )
        report.append(f"ident  not counted (not in label position): {listed}")

    return report, []


def _parse_yes_no(value: str) -> bool:
    if value == "yes":
        return True
    if value == "no":
        return False
    raise argparse.ArgumentTypeError("expected yes or no")


def _add_identity_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--github-user", required=True)
    parser.add_argument("--skill", required=True)
    parser.add_argument("--tool", required=True)
    parser.add_argument("--model-selection")
    parser.add_argument("--model", required=True)


class ReviewPayloadArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        if "the following arguments are required:" in message:
            if "--github-user" in message:
                print("STOP: required --github-user", file=sys.stderr)
                raise SystemExit(1)
            if "--skill" in message:
                print("STOP: required --skill", file=sys.stderr)
                raise SystemExit(1)
        print(f"STOP: {message}", file=sys.stderr)
        raise SystemExit(1)


def watermark_body(
    body_path: Path,
    output_path: Path,
    *,
    append_path: Path | None = None,
    github_user: str,
    skill: str,
    tool: str,
    model: str,
    model_selection: str | None = None,
) -> None:
    try:
        body_text = body_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"cannot read body {body_path}: {exc}") from exc

    if append_path is not None:
        try:
            append_text = append_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ValueError(f"cannot read append body {append_path}: {exc}") from exc
        if not append_text.strip():
            raise ValueError("append body is empty")
        plain_body, _ = _split_trailing_watermark(body_text)
        body_text = f"{plain_body.rstrip()}\n\n{normalize_text(append_text).strip()}\n"

    stamped = watermark_text(
        body_text,
        github_user=github_user,
        skill=skill,
        tool=tool,
        model_selection=model_selection,
        model=model,
    )

    try:
        output_path.write_text(stamped, encoding="utf-8", newline="\n")
    except OSError as exc:
        raise ValueError(f"cannot write output {output_path}: {exc}") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = ReviewPayloadArgumentParser(
        description="Prepare guided-review GitHub review payloads locally.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    assemble_parser = subparsers.add_parser(
        "assemble",
        help="Read body and comments files and write a review payload JSON file.",
    )
    assemble_parser.add_argument("--body", type=Path, required=True)
    assemble_parser.add_argument("--comments", type=Path, required=True)
    assemble_parser.add_argument("--event", required=True)
    assemble_parser.add_argument("--commit-id", required=True)
    assemble_parser.add_argument("--output", type=Path, required=True)
    assemble_parser.add_argument(
        "--mode",
        choices=sorted(VALID_MODES),
        default="guided",
    )
    _add_identity_arguments(assemble_parser)

    verify_parser = subparsers.add_parser(
        "verify",
        help="Validate an assembled payload against consent and posting rules.",
    )
    verify_parser.add_argument("--payload", type=Path, required=True)
    verify_parser.add_argument("--code-consent", type=_parse_yes_no, required=True)
    verify_parser.add_argument("--qa-consent", type=_parse_yes_no, required=True)
    verify_parser.add_argument("--security-consent", type=_parse_yes_no, required=True)
    verify_parser.add_argument("--post-code", type=_parse_yes_no, required=True)
    verify_parser.add_argument("--post-qa", type=_parse_yes_no, required=True)
    verify_parser.add_argument("--post-security", type=_parse_yes_no, required=True)
    verify_parser.add_argument(
        "--allow-reference",
        action="append",
        default=[],
        metavar="REF",
        help="License one specific accidental-looking reference (e.g. "
             "'@reviewer-a' or '#42') declared explicitly by the caller. "
             "Repeat the flag for each licensed reference.",
    )
    verify_parser.add_argument(
        "--mode",
        choices=sorted(VALID_MODES),
        default="guided",
    )
    verify_parser.add_argument(
        "--on-page-id",
        action="append",
        default=[],
        metavar="ID",
        help="A finding identifier a WITHHELD row may name although this review "
             "does not carry it: one on an earlier round's thread. Repeat per id.",
    )

    reply_parser = subparsers.add_parser(
        "verify-reply",
        help="Validate one stamped thread-reply body before it is posted.",
    )
    reply_parser.add_argument("--body", type=Path, required=True)
    reply_parser.add_argument(
        "--allow-reference",
        action="append",
        default=[],
        metavar="REF",
        help="License one specific accidental-looking reference, as for verify.",
    )
    reply_parser.add_argument(
        "--mode",
        choices=sorted(VALID_MODES),
        default="guided",
    )

    link_parser = subparsers.add_parser(
        "link",
        help="Link bare finding identifiers in a posted review body.",
    )
    link_parser.add_argument("--body", type=Path, required=True)
    link_parser.add_argument(
        "--links",
        type=Path,
        help="A hand-built {identifier: url} map. Optional when "
             "--from-comments derives the same map from the posted listing; "
             "the two are merged and a conflict fails closed.",
    )
    link_parser.add_argument(
        "--from-comments",
        type=Path,
        dest="from_comments",
        help="A GitHub inline-comment listing to derive the identifier map "
             "from, rather than matching body excerpts up by hand.",
    )
    link_parser.add_argument(
        "--review-id",
        type=int,
        dest="review_id",
        help="Restrict --from-comments to the review just posted. Without it "
             "an earlier round's comment can capture a reused identifier.",
    )
    link_parser.add_argument(
        "--allow-unlinked",
        action="append",
        default=[],
        metavar="ID",
    )
    link_parser.add_argument(
        "--identifier",
        action="append",
        default=[],
        metavar="ID",
        dest="identifiers",
        help="Declare an additional finding identifier this pass must "
             "resolve, beyond the identifiers already implied by --links "
             "and --allow-unlinked. An identifier-shaped token that is "
             "never declared this way is left untouched.",
    )
    link_parser.add_argument("--output", type=Path, required=True)

    scan_parser = subparsers.add_parser(
        "scan-pr",
        help="Report the sign-offs and finding identifiers a PR already carries.",
    )
    scan_parser.add_argument(
        "--pr",
        type=Path,
        help="The setup fetch (`gh pr view --json ...` written to a file).",
    )
    scan_parser.add_argument(
        "--inline-comments",
        type=Path,
        dest="inline_comments",
        help="An inline-comment listing, for identifiers on review threads.",
    )
    scan_parser.add_argument(
        "--head",
        help="Override the head sha. Defaults to the fetch's headRefOid.",
    )

    anchors_parser = subparsers.add_parser(
        "check-anchors",
        help="Check every inline anchor against the diff at the pinned commit.",
    )
    anchors_parser.add_argument(
        "--diff",
        type=Path,
        required=True,
        help="A unified diff of the pinned commit, written to a file by the "
             "caller. This utility never fetches it.",
    )
    anchors_parser.add_argument(
        "--comments",
        type=Path,
        required=True,
        help="The same inline-comment array assemble takes, each entry "
             "optionally carrying anchor_line.",
    )

    watermark_parser = subparsers.add_parser(
        "watermark",
        help="Stamp one review body with the guided-review AI provenance footer.",
    )
    watermark_parser.add_argument("--body", type=Path, required=True)
    watermark_parser.add_argument(
        "--append",
        type=Path,
        help="Append this text before replacing the trailing watermark.",
    )
    watermark_parser.add_argument("--output", type=Path, required=True)
    _add_identity_arguments(watermark_parser)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "assemble":
        try:
            assemble(
                args.body,
                args.comments,
                args.event,
                args.commit_id,
                args.output,
                args.mode,
                github_user=args.github_user,
                skill=args.skill,
                tool=args.tool,
                model_selection=args.model_selection,
                model=args.model,
            )
        except (OSError, ValueError) as exc:
            print(f"STOP: {exc}", file=sys.stderr)
            return 1
        return 0

    if args.command == "watermark":
        try:
            watermark_body(
                args.body,
                args.output,
                append_path=args.append,
                github_user=args.github_user,
                skill=args.skill,
                tool=args.tool,
                model_selection=args.model_selection,
                model=args.model,
            )
        except ValueError as exc:
            print(f"STOP: {exc}", file=sys.stderr)
            return 1
        return 0

    if args.command == "scan-pr":
        if args.head is not None and not COMMIT_ID_RE.match(args.head):
            # Staleness compares full strings and prints eight characters, so
            # an abbreviated sha renders as two identical columns with one
            # marked stale against the other.
            print(
                f"STOP: --head must be a 40-character sha: {args.head!r}",
                file=sys.stderr,
            )
            return 1
        report, errors = scan_pr(args.pr, args.inline_comments, args.head)
        if errors:
            for message in errors:
                print(f"STOP: {message}", file=sys.stderr)
            return 1
        for line in report:
            print(line)
        return 0

    if args.command == "check-anchors":
        errors = check_anchors(args.diff, args.comments)
        if errors:
            for message in errors:
                print(f"STOP: {message}", file=sys.stderr)
            return 1
        print("anchors verified")
        return 0

    if args.command == "verify":
        errors = verify(
            args.payload,
            args.code_consent,
            args.qa_consent,
            args.security_consent,
            args.post_code,
            args.post_qa,
            args.post_security,
            frozenset(args.allow_reference),
            args.mode,
            frozenset(args.on_page_id),
        )
        if errors:
            for message in errors:
                print(f"STOP: {message}", file=sys.stderr)
            return 1
        print("payload verified")
        return 0

    if args.command == "verify-reply":
        errors = verify_reply(
            args.body,
            args.mode,
            frozenset(args.allow_reference),
        )
        if errors:
            for message in errors:
                print(f"STOP: {message}", file=sys.stderr)
            return 1
        print("reply verified")
        return 0

    if args.command == "link":
        if args.links is None and args.from_comments is None:
            print(
                "STOP: link needs --links, --from-comments, or both",
                file=sys.stderr,
            )
            return 1
        if args.review_id is not None and args.from_comments is None:
            print(
                "STOP: --review-id only applies to --from-comments",
                file=sys.stderr,
            )
            return 1
        if args.from_comments is not None and args.review_id is None:
            # The listing is every inline comment on the PR, and a re-review
            # reuses identifiers across rounds -- so without the filter an
            # earlier round's comment can capture an identifier this pass is
            # reusing and the body links at the wrong thread. The duplicate
            # guard only catches the case where both rounds are in the
            # listing; a stale listing carrying only the old comment is not a
            # duplicate and would link silently.
            print(
                "STOP: --from-comments needs --review-id -- without it an "
                "earlier round's comment can capture a reused identifier",
                file=sys.stderr,
            )
            return 1
        errors, counts, skipped, notes = link_body(
            args.body,
            args.links,
            args.output,
            set(args.allow_unlinked),
            set(args.identifiers),
            args.from_comments,
            args.review_id,
        )
        if errors:
            # The notes go out first and on stderr, because the failing path
            # is where they are needed: a wrong `--review-id` derives nothing
            # and then stops on `unlinked bare identifier`, which names the
            # symptom and not the filter that caused it.
            for note in notes:
                print(note, file=sys.stderr)
            for message in errors:
                print(f"STOP: {message}", file=sys.stderr)
            return 1
        # The read-back before PUT: report per-identifier substitution
        # counts on stdout, never inside the linked body itself.
        for identifier in sorted(counts):
            print(f"linked {identifier}: {counts[identifier]}")
        # A wrong --review-id derives nothing and is otherwise indistinguishable
        # from a listing with no inline findings; say which it was.
        for note in notes:
            print(note)
        # An identifier-shaped token nobody declared is never touched or
        # required to resolve -- but leaving it untouched must not also
        # leave it silent, since a forgotten --identifier for a real
        # finding looks identical to a harmless ticket key otherwise.
        for identifier in sorted(skipped):
            print(f"skipped-undeclared {identifier}: {skipped[identifier]}")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())

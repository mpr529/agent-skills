#!/usr/bin/env python3
"""Editing helpers for campaign state files.

Campaign state is Markdown with YAML frontmatter. The plan approval command
makes small, surgical changes to files a human also reads, so these helpers
preserve everything they are not asked to change.

Writes are atomic. An interrupted approval must never leave a half-written plan.
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Optional

FRONTMATTER = re.compile(r"\A---\r?\n(.*?)^---\r?\n", re.MULTILINE | re.DOTALL)


class TextError(ValueError):
    """A state file is not shaped the way an edit requires."""


def write_atomic(path: Path, text: str) -> None:
    """Replace ``path`` atomically, so a failure never leaves a partial file."""
    temporary: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False
        ) as stream:
            temporary = stream.name
            stream.write(text)
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary:
            Path(temporary).unlink(missing_ok=True)


def field(text: str, key: str, nested: bool = False) -> Optional[str]:
    """Return a frontmatter value, or ``None``.

    Set ``nested`` for a value indented under a parent key, such as
    ``approval.identity``.
    """
    match = FRONTMATTER.match(text)
    if not match:
        return None
    indent = "[ \t]+" if nested else ""
    found = re.search(
        r"^{0}{1}:[ \t]*(.*?)[ \t]*$".format(indent, re.escape(key)),
        match.group(1),
        re.MULTILINE,
    )
    return found.group(1) if found else None


def _rewrite_head(text: str, replace) -> str:
    match = FRONTMATTER.match(text)
    if not match:
        raise TextError("file has no frontmatter")
    return "---\n" + replace(match.group(1)) + "---\n" + text[match.end() :]


def set_field(text: str, key: str, value: str) -> str:
    """Replace a top-level frontmatter value in place."""
    return _rewrite_head(
        text,
        lambda head: re.sub(
            r"^({0}:)[ \t]*.*$".format(re.escape(key)),
            r"\g<1> {0}".format(value),
            head,
            count=1,
            flags=re.MULTILINE,
        ),
    )


def add_field(text: str, key: str, value: str) -> str:
    """Append a top-level frontmatter field."""
    return _rewrite_head(text, lambda head: "{0}{1}: {2}\n".format(head, key, value))


def set_nested_field(text: str, key: str, value: str) -> str:
    """Replace a frontmatter value indented under a parent key."""
    return _rewrite_head(
        text,
        lambda head: re.sub(
            r"^(?P<indent>[ \t]+)({0}:)[ \t]*.*$".format(re.escape(key)),
            r"\g<indent>\g<2> {0}".format(value),
            head,
            count=1,
            flags=re.MULTILINE,
        ),
    )


def replace_section(text: str, heading: str, body: str) -> str:
    """Replace the contents of one ``## heading`` section."""
    pattern = re.compile(
        r"(^## {0}[ \t]*$\n)(.*?)(?=^## |\Z)".format(re.escape(heading)),
        re.MULTILINE | re.DOTALL,
    )
    if not pattern.search(text):
        raise TextError("no {0} section to replace".format(heading))
    return pattern.sub(lambda match: match.group(1) + body, text, count=1)

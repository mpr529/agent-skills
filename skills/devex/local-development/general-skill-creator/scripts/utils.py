"""Shared utilities for skill-creator scripts."""

import shlex
from pathlib import Path


def render_command(
    template: str,
    values: dict[str, str],
    list_values: dict[str, list[str]] | None = None,
) -> list[str]:
    """Render a command template into an argv list for subprocess without a shell.

    The template is split with shell-like quoting rules first and placeholders
    are filled in per argument afterwards, so substituted text such as an eval
    query or a path always stays a single argument and is never interpreted by
    a shell. Pipes, redirection and environment assignments are therefore not
    supported; wrap them in a script if a backend needs them.

    A token that is exactly ``{name}`` for a key in ``list_values`` expands to
    zero or more arguments, e.g. ``{model_arg}`` -> ``["--model", "gpt-5"]``.
    A token that is exactly a placeholder and renders empty is dropped.
    """
    list_values = list_values or {}
    string_values = {**values, **{k: " ".join(v) for k, v in list_values.items()}}
    argv: list[str] = []
    for token in shlex.split(template):
        is_placeholder = token.startswith("{") and token.endswith("}") and token.count("{") == 1
        name = token[1:-1] if is_placeholder else None
        if name in list_values:
            argv.extend(list_values[name])
            continue
        rendered = token.format(**string_values)
        if rendered or not is_placeholder:
            argv.append(rendered)
    if not argv:
        raise ValueError(f"Command template rendered to an empty command: {template!r}")
    return argv



def parse_skill_md(skill_path: Path) -> tuple[str, str, str]:
    """Parse a SKILL.md file, returning (name, description, full_content)."""
    content = (skill_path / "SKILL.md").read_text()
    lines = content.split("\n")

    if lines[0].strip() != "---":
        raise ValueError("SKILL.md missing frontmatter (no opening ---)")

    end_idx = None
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            end_idx = i
            break

    if end_idx is None:
        raise ValueError("SKILL.md missing frontmatter (no closing ---)")

    name = ""
    description = ""
    frontmatter_lines = lines[1:end_idx]
    i = 0
    while i < len(frontmatter_lines):
        line = frontmatter_lines[i]
        if line.startswith("name:"):
            name = line[len("name:"):].strip().strip('"').strip("'")
        elif line.startswith("description:"):
            value = line[len("description:"):].strip()
            # Handle YAML multiline indicators (>, |, >-, |-)
            if value in (">", "|", ">-", "|-"):
                continuation_lines: list[str] = []
                i += 1
                while i < len(frontmatter_lines) and (frontmatter_lines[i].startswith("  ") or frontmatter_lines[i].startswith("\t")):
                    continuation_lines.append(frontmatter_lines[i].strip())
                    i += 1
                description = " ".join(continuation_lines)
                continue
            else:
                description = value.strip('"').strip("'")
        i += 1

    return name, description, content

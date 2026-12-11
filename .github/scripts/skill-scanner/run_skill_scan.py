#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyyaml"]
# ///
"""
CI wrapper around the vendored skill-scanner static analyzer.

Determines which skill directories changed in a PR (via git diff against a
base SHA), runs scan_skill.py on each, and produces a markdown report suitable
for posting as a PR comment.

When the PR changes the scanner itself (this directory or the workflow), every
skill is scanned so the new rules are exercised. Findings in skills the PR does
not change are reported as informational and never block.

Usage:
    python3 run_skill_scan.py --base <base-sha>
    python3 run_skill_scan.py --dirs skills/devex/local-development/draft-pr ...

Outputs:
    - skill-scan-report.md (markdown report, starts with a sticky-comment marker)
    - GITHUB_OUTPUT (when set): has_findings=<bool>, blocking=<bool>
    - GITHUB_STEP_SUMMARY (when set): the same markdown report

Always exits 0 so the workflow can post the PR comment before failing the job.
"""
from __future__ import annotations

import argparse
import html
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scan_skill import scan_skill  # noqa: E402

COMMENT_MARKER = "<!-- skill-scanner-report -->"
REPORT_FILENAME = "skill-scan-report.md"
SKILLS_ROOT = "skills"
BLOCKING_SEVERITIES = {"critical", "high"}
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
# Repo convention: skills/<domain>/<area>/<skill-name>/
CONVENTIONAL_SKILL_DEPTH = 4
# Keep in sync with on.pull_request.paths in .github/workflows/skill-scan.yml.
SCANNER_PATHS = (".github/scripts/skill-scanner/", ".github/workflows/skill-scan.yml")


def changed_files(base_sha: str, paths: tuple[str, ...] = (f"{SKILLS_ROOT}/",)) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--name-only", f"{base_sha}...HEAD", "--", *paths],
        capture_output=True,
        text=True,
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line.strip()]


def all_skill_dirs(repo_root: Path) -> list[Path]:
    """Every top-level skill directory under skills/ (nested SKILL.md files are skipped)."""
    dirs: set[Path] = set()
    for path in (repo_root / SKILLS_ROOT).rglob("*"):
        if path.name.lower() != "skill.md" or "node_modules" in path.parts:
            continue
        dirs.add(path.parent.relative_to(repo_root))
    return sorted(d for d in dirs if not any(parent in dirs for parent in d.parents))


def dir_has_skill_md(directory: Path) -> bool:
    """Check for SKILL.md case-insensitively (works on case-sensitive filesystems)."""
    if not directory.is_dir():
        return False
    return any(entry.name.lower() == "skill.md" for entry in directory.iterdir())


def resolve_skill_dirs(files: list[str], repo_root: Path) -> list[Path]:
    """Map changed file paths to their skill directories.

    Walks up from each file to the nearest ancestor containing a SKILL.md.
    Falls back to the conventional skills/<domain>/<area>/<name> depth for
    existing directories missing a SKILL.md (reported by the scanner as a
    finding). Fully deleted skills are skipped.
    """
    skill_dirs: set[Path] = set()
    for file_path in files:
        parts = Path(file_path).parts
        if not parts or parts[0] != SKILLS_ROOT:
            continue

        found = None
        ancestor = Path(file_path).parent
        while len(ancestor.parts) > 1:  # stop before the skills/ root itself
            if dir_has_skill_md(repo_root / ancestor):
                found = ancestor
                break
            ancestor = ancestor.parent

        if found is None and len(parts) > CONVENTIONAL_SKILL_DEPTH:
            conventional = Path(*parts[:CONVENTIONAL_SKILL_DEPTH])
            if (repo_root / conventional).is_dir():
                found = conventional

        if found is not None:
            skill_dirs.add(found)

    return sorted(skill_dirs)


def severity_key(finding: dict[str, Any]) -> int:
    return SEVERITY_ORDER.get(finding.get("severity", "low"), 4)


def md_cell(text: str) -> str:
    """Escape text for use inside a markdown table cell."""
    return html.escape(str(text)).replace("|", "\\|").replace("\n", " ")


def format_skill_section(
    skill_dir: Path, result: dict[str, Any], informational: bool = False
) -> tuple[str, list[dict[str, Any]]]:
    """Render one skill's scan result. Returns (markdown, findings)."""
    lines: list[str] = [f"### `{skill_dir}`", ""]
    if informational:
        lines.extend(["_Not changed in this PR; findings are informational and do not block._", ""])

    if "error" in result:
        finding = {
            "type": "Scanner Error",
            "severity": "high",
            "location": str(skill_dir),
            "description": result["error"],
            "category": "Validation",
        }
        findings = [finding]
    else:
        findings = sorted(result.get("findings", []), key=severity_key)

    if not findings:
        lines.append("No findings.")
    else:
        counts: dict[str, int] = {}
        for f in findings:
            sev = f.get("severity", "unknown")
            counts[sev] = counts.get(sev, 0) + 1
        count_summary = ", ".join(
            f"{counts[s]} {s}" for s in ("critical", "high", "medium", "low") if s in counts
        )
        lines.append(f"**{len(findings)} finding(s)** ({count_summary})")
        lines.append("")
        lines.append("| Severity | Type | Location | Description |")
        lines.append("|---|---|---|---|")
        for f in findings:
            description = f.get("description", "")
            evidence = f.get("evidence")
            desc_cell = md_cell(description)
            if evidence:
                desc_cell += f"<br><code>{md_cell(evidence)}</code>"
            lines.append(
                f"| {md_cell(f.get('severity', ''))} "
                f"| {md_cell(f.get('type', ''))} "
                f"| <code>{md_cell(f.get('location', ''))}</code> "
                f"| {desc_cell} |"
            )

    untrusted = result.get("urls", {}).get("untrusted", []) if "error" not in result else []
    if untrusted:
        lines.append("")
        lines.append("**Untrusted URLs** (domains not on the scanner's trusted list — verify these are expected):")
        lines.append("")
        lines.append("| URL | Location |")
        lines.append("|---|---|")
        for u in untrusted:
            lines.append(f"| {md_cell(u['url'])} | <code>{md_cell(u['location'])}</code> |")

    lines.append("")
    return "\n".join(lines), findings


def build_report(
    scanned: list[tuple[Path, dict[str, Any]]],
    informational_dirs: set[Path] | None = None,
) -> tuple[str, bool, bool]:
    """Build the full markdown report. Returns (markdown, has_findings, blocking).

    Findings in `informational_dirs` are reported but never count as blocking.
    """
    informational_dirs = informational_dirs or set()
    all_findings: list[dict[str, Any]] = []
    blocking_count = 0
    sections: list[str] = []
    for skill_dir, result in scanned:
        informational = skill_dir in informational_dirs
        section, findings = format_skill_section(skill_dir, result, informational)
        sections.append(section)
        all_findings.extend(findings)
        if not informational:
            blocking_count += sum(1 for f in findings if f.get("severity") in BLOCKING_SEVERITIES)

    has_findings = bool(all_findings)
    blocking = blocking_count > 0
    changed_count = len(scanned) - len(informational_dirs)

    if informational_dirs:
        scope = (
            f"The scanner changed, so scanned all **{len(scanned)}** skill(s) "
            f"(**{changed_count}** changed in this PR)"
        )
    else:
        scope = f"Scanned **{len(scanned)}** changed skill(s)"
    lines = [
        COMMENT_MARKER,
        "## Skill Security Scan",
        "",
        f"{scope} with the "
        "[skill-scanner](https://github.com/getsentry/skills/tree/main/skills/skill-scanner) "
        "static analyzer.",
        "",
    ]

    if not scanned:
        lines.append("No skill directories to scan (changes only removed skills or touched non-skill files).")
    elif not has_findings:
        lines.append("**Result: no findings.**")
    elif blocking:
        lines.append(
            f"**Result: {len(all_findings)} finding(s), {blocking_count} blocking (critical/high).** "
            "This check fails until blocking findings are resolved or determined to be "
            "false positives by a maintainer."
        )
    else:
        lines.append(
            f"**Result: {len(all_findings)} finding(s), none blocking.** "
            "Review the findings below; only critical/high severity in changed skills "
            "fails this check."
        )
    lines.append("")
    lines.extend(sections)

    if has_findings:
        lines.append("---")
        lines.append(
            "_Findings come from static pattern matching and may be false positives "
            "(e.g., security-related skills legitimately reference attack patterns). "
            "Review each finding in context before acting on it._"
        )
        lines.append("")

    return "\n".join(lines), has_findings, blocking


def write_github_outputs(has_findings: bool, blocking: bool) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as f:
            f.write(f"has_findings={str(has_findings).lower()}\n")
            f.write(f"blocking={str(blocking).lower()}\n")


def write_step_summary(report: str) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write(report + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan changed skill directories for security issues.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--base", help="Base SHA to diff against (scans skills changed since this commit)")
    group.add_argument("--dirs", nargs="+", help="Explicit skill directories to scan (for local testing)")
    parser.add_argument("--output", default=REPORT_FILENAME, help="Path for the markdown report")
    args = parser.parse_args()

    repo_root = Path.cwd()

    informational_dirs: set[Path] = set()
    if args.dirs:
        skill_dirs = sorted(Path(d) for d in args.dirs)
    else:
        files = changed_files(args.base)
        skill_dirs = resolve_skill_dirs(files, repo_root)
        if changed_files(args.base, SCANNER_PATHS):
            changed = set(skill_dirs)
            skill_dirs = sorted(changed | set(all_skill_dirs(repo_root)))
            informational_dirs = set(skill_dirs) - changed

    print(f"Skill directories to scan: {[str(d) for d in skill_dirs] or 'none'}", file=sys.stderr)

    scanned: list[tuple[Path, dict[str, Any]]] = []
    for skill_dir in skill_dirs:
        result = scan_skill(repo_root / skill_dir)
        scanned.append((skill_dir, result))

    report, has_findings, blocking = build_report(scanned, informational_dirs)

    Path(args.output).write_text(report, encoding="utf-8")
    print(report)

    write_github_outputs(has_findings, blocking)
    write_step_summary(report)

    return 0


if __name__ == "__main__":
    sys.exit(main())

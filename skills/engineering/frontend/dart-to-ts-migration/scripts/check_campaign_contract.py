#!/usr/bin/env python3
"""Check that a Dart-to-TypeScript campaign contract is usable.

The campaign contract (``.agents/work/campaigns/dart-to-typescript/config.json``)
carries every repo-specific value a campaign needs: branch names, build and test
commands, the campaign root, the design system, the behavior oracle, and who to
ask for approval. Every key has a built-in default, but several defaults ship
as ``<placeholder>`` values that no default could know, such as the setup
command. The two reviewer handles default to null, which means the person who
starts each campaign.

Without this check, an unusable contract is invisible until a campaign runs
``pnpm -F <ts-package> run check`` and fails with a confusing shell error, or
until an approval request goes nowhere because a reviewer is not a handle. A
question limit that is not a whole number is caught here too, before the
planner relies on it.

The checks are deliberately cheap: the configured commands are never executed,
because a build command can take minutes and this runs at kickoff.

A check may also warn. A warning means the contract works and something about
it will not age well, such as a list of guidance documents that has grown past
what every campaign can afford to read, or a key that no longer does anything.
Warnings never change the exit code.

Usage::

    python3 check_campaign_contract.py [ROOT] [--json]

``--json`` also lists every setting with its effective value and where that
value came from, which the kickoff reads back to the campaign author.

Exit codes: ``0`` when every check passes, ``1`` when any check fails.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, List, NamedTuple, Optional

import campaign_config

# How many guidance files the always-read design is built for. Above this the
# checker warns; it never fails, because this is a working assumption about
# context budget rather than a correctness rule.
GUIDANCE_SOFT_CAP = 10


class Check(NamedTuple):
    """One contract check and its plain-language result.

    ``detail`` says what was found. ``action`` says what to do about it, and is
    empty for a passing check.

    ``warn`` marks a check that passed but wants attention: the contract works
    today and something about it will not age well. A warning keeps ``ok``
    true, so it never changes the exit code and never blocks a kickoff.
    """

    name: str
    ok: bool
    detail: str
    action: str = ""
    warn: bool = False


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, timeout=10
    )


def ref_exists(root: Path, ref: str) -> bool:
    """Whether ``ref`` resolves locally or as a remote-tracking branch.

    A campaign PR can target a branch that this clone has never checked out, so
    ``origin/<ref>`` counts.
    """
    for candidate in (ref, "refs/heads/{0}".format(ref), "origin/{0}".format(ref)):
        if _git(root, "rev-parse", "--verify", "--quiet", candidate).returncode == 0:
            return True
    return False


def path_in_tree(root: Path, name: str) -> bool:
    """Whether ``name`` exists as a path, or as a directory anywhere in the tree.

    The oracle location may be given as a repo-relative path or as a bare
    package name nested somewhere under it, so both spellings resolve.
    """
    if (root / name).exists():
        return True
    result = _git(
        root, "ls-files", "--", "{0}/*".format(name), "*/{0}/*".format(name)
    )
    return result.returncode == 0 and bool(result.stdout.strip())


def _check_placeholders(config: dict) -> Check:
    unresolved = campaign_config.unresolved_placeholders(config)
    if not unresolved:
        return Check("placeholders", True, "no unresolved placeholder values")
    return Check(
        "placeholders",
        False,
        "these values still hold a placeholder: {0}".format(", ".join(unresolved)),
        "Set each one to the real value for this repo. A placeholder cannot run.",
    )


def _check_reviewers(config: dict) -> Check:
    invalid = campaign_config.invalid_reviewers(config)
    if invalid:
        return Check(
            "reviewers",
            False,
            "these values are not a GitHub handle or null: {0}".format(
                ", ".join(invalid)
            ),
            "Set each one to a GitHub handle, or to null so that the person who "
            "starts each campaign is asked.",
        )
    reviewers = campaign_config.CampaignConfig.from_mapping(config)
    director = "the person who starts each campaign"
    approver = reviewers.plan_approval_reviewer
    blocked = reviewers.blocked_reviewer
    if approver is None and blocked is None:
        return Check("reviewers", True, "plan approval and blockers go to " + director)
    return Check(
        "reviewers",
        True,
        "plan approval goes to {0}; blockers go to {1}".format(
            approver or director, blocked or director
        ),
    )


def _check_question_limit(config: dict) -> Check:
    try:
        limit = campaign_config.question_limit(config)
    except ValueError as error:
        return Check(
            "questionLimit",
            False,
            str(error),
            "Use a whole number such as 10. Zero means the planner asks only "
            "stop-the-line questions and records every other decision as an "
            "assumption.",
        )
    if limit == 0:
        return Check(
            "questionLimit",
            True,
            "the planner asks only stop-the-line questions and records every "
            "other decision as an assumption",
        )
    return Check(
        "questionLimit",
        True,
        "the planner asks at most {0} architectural questions".format(limit),
    )


def _check_ref(root: Path, name: str, key: str, ref: Any) -> Check:
    if isinstance(ref, str) and ref and ref_exists(root, ref):
        return Check(name, True, "{0} is {1}".format(key, ref))
    return Check(
        name,
        False,
        "{0} is set to {1}, which is not a branch in this repo".format(key, ref),
        "Set {0} to a branch that exists. Check the spelling, or fetch it "
        "first.".format(key),
    )


def _check_campaign_root(root: Path, config: dict) -> Check:
    relative = str(config["campaignRoot"])
    if (root / relative).is_dir():
        return Check("campaignRoot", True, "campaignRoot is {0}".format(relative))
    # Planning creates nothing before the person confirms the kickoff, so a
    # repo's first campaign always finds the folder missing.
    return Check(
        "campaignRoot",
        True,
        "campaignRoot is {0}. The folder does not exist yet, and is created at "
        "registration.".format(relative),
    )


def _check_oracle(root: Path, config: dict) -> Check:
    location = config["oracle"]["location"]
    if location is None:
        return Check(
            "oracle",
            True,
            "oracle.location is null, so this repo has no browser tests. "
            "Planning asks how to prove the feature works without them.",
        )
    text = str(location).strip()
    if campaign_config.PLACEHOLDER.search(text):
        return Check(
            "oracle",
            True,
            "skipped: oracle.location still holds a placeholder, which the "
            "placeholders check reports",
        )
    if text and path_in_tree(root, text):
        return Check("oracle", True, "oracle.location is {0}".format(text))
    return Check(
        "oracle",
        False,
        "oracle.location is set to {0!r}, which is not in this repo".format(location),
        "Set oracle.location to the directory holding the browser tests that "
        "prove the feature works for a user, or to null if the repo has none.",
    )


def _check_docs(root: Path, config: dict, override: dict) -> Check:
    """Warn while kickoff still has documents to propose, or one has gone missing.

    A contract that sets both lists, even to empty lists, has settled which
    documents the campaign reads. One that leaves a list unset has not, so the
    next kickoff searches the repo and asks. A missing architecture document
    warns rather than fails, because planning reads what is there and says what
    is not.
    """
    problems: List[str] = []
    actions: List[str] = []

    written = override.get("docs")
    written = written if isinstance(written, dict) else {}
    unset = [
        "docs.{0}".format(name)
        for name in ("architecture", "guidance")
        if name not in written
    ]
    if unset:
        problems.append("the contract does not set {0}".format(" or ".join(unset)))
        actions.append(
            "The next kickoff proposes documents for {0} and asks you to confirm "
            "them. An empty list records that there are none.".format(
                " and ".join(unset)
            )
        )

    architecture = config["docs"]["architecture"]
    if not isinstance(architecture, list):
        problems.append("docs.architecture must be a list of paths")
        actions.append('Write it as a list, for example: ["ARCHITECTURE.md"].')
    else:
        missing = [
            path
            for path in campaign_config.expand_doc_paths(root, architecture)
            if not (root / path).is_file()
        ]
        if missing:
            problems.append(
                "these architecture documents are missing: {0}".format(
                    ", ".join(missing)
                )
            )
            actions.append("Fix each path, or remove it from docs.architecture.")

    if not problems:
        return Check("docs", True, "both document lists are set")
    return Check("docs", True, "; ".join(problems), " ".join(actions), warn=True)


def _check_guidance(root: Path, config: dict) -> Check:
    """Check that every configured guidance document can actually be read.

    Guidance paths resolve exactly, unlike ``oracle.location``. A document is
    configured by path, so matching a same-named directory elsewhere in the
    tree would read the wrong file rather than help.
    """
    guidance = config["docs"]["guidance"]
    if not isinstance(guidance, list):
        return Check(
            "guidance",
            False,
            "docs.guidance must be a list of paths, and the contract sets "
            "{0!r}".format(guidance),
            'Write it as a list, for example: ["docs/how-we-migrate.md"].',
        )
    entries = [
        entry.strip()
        for entry in guidance
        if isinstance(entry, str) and entry.strip()
    ]
    if not entries:
        return Check("guidance", True, "no guidance documents configured")

    missing: List[str] = []
    empty: List[str] = []
    for entry in entries:
        target = root / entry
        if target.is_dir():
            if not campaign_config.expand_doc_paths(root, [entry]):
                empty.append(entry)
        elif not target.is_file():
            missing.append(entry)

    problems = []
    if missing:
        problems.append(
            "not in this repo: {0}".format(", ".join(missing))
        )
    if empty:
        problems.append(
            "no .md files inside: {0}".format(", ".join(empty))
        )
    if problems:
        return Check(
            "guidance",
            False,
            "docs.guidance has entries the campaign cannot read ({0})".format(
                "; ".join(problems)
            ),
            "Fix the path, or remove the entry. A guidance document that "
            "cannot be read is a convention that silently fails to apply, "
            "which produces a plan that looks right and is not.",
        )

    files = campaign_config.expand_doc_paths(root, entries)
    if len(files) > GUIDANCE_SOFT_CAP:
        return Check(
            "guidance",
            True,
            "{0} guidance files configured".format(len(files)),
            "Every campaign reads all of them. Past {0} files that starts to "
            "crowd out the code, the contract, and the conversation. Trim to "
            "the ones every campaign needs.".format(GUIDANCE_SOFT_CAP),
            warn=True,
        )
    return Check(
        "guidance", True, "{0} guidance file(s) configured".format(len(files))
    )


def _check_removed_keys(override: dict) -> Check:
    """Name each key the contract sets that no longer does anything."""
    found = campaign_config.removed_keys(override)
    if not found:
        return Check("removedKeys", True, "the contract sets no removed keys")
    action = "Delete them from the contract."
    if "candidates.architectureDocs" in found:
        action += (
            " Move the list in candidates.architectureDocs to docs.architecture "
            "first, if the campaign should still read it."
        )
    return Check(
        "removedKeys",
        True,
        "these keys have no effect since plugin 0.6.0: {0}".format(", ".join(found)),
        action,
        warn=True,
    )


def run_checks(root: Path) -> List[Check]:
    """Run every contract check against ``root`` and return the results in order."""
    config = campaign_config.load_config(root)
    override = campaign_config.read_override(root)
    branches = config["branches"]
    return [
        _check_placeholders(config),
        _check_reviewers(config),
        _check_question_limit(config),
        _check_ref(root, "defaultBranch", "branches.defaultBranch", branches["defaultBranch"]),
        _check_ref(root, "prBase", "branches.prBase", branches["prBase"]),
        _check_campaign_root(root, config),
        _check_oracle(root, config),
        _check_docs(root, config, override),
        _check_guidance(root, config),
        _check_removed_keys(override),
    ]


def report(root: Path, checks: List[Check]) -> str:
    """Render the checks as a plain-language report."""
    lines = [
        "Campaign contract: {0}".format(campaign_config.config_path(root)),
        "",
    ]
    for check in checks:
        if not check.ok:
            status = "FAIL"
        elif check.warn:
            status = "warn"
        else:
            status = "ok  "
        lines.append("  {0}  {1:<14} {2}".format(status, check.name, check.detail))
        if check.action:
            lines.append("        -> {0}".format(check.action))
    failed = [check for check in checks if not check.ok]
    warned = [check for check in checks if check.ok and check.warn]
    lines.append("")
    if failed:
        lines.append(
            "{0} of {1} checks failed. Fix these before you start a campaign.".format(
                len(failed), len(checks)
            )
        )
    elif warned:
        lines.append(
            "All {0} checks passed, with {1} worth a look. None of them stops a "
            "campaign.".format(len(checks), len(warned))
        )
    else:
        lines.append("All {0} checks passed.".format(len(checks)))
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Check the campaign contract.")
    parser.add_argument(
        "root",
        nargs="?",
        type=Path,
        help="Repository root. Defaults to the resolved project directory.",
    )
    parser.add_argument(
        "--json", action="store_true", help="Emit a machine-readable report."
    )
    args = parser.parse_args(argv)

    root = args.root or campaign_config.resolve_root()
    if root is None:
        print(
            "Could not find the repository root. Run this from inside the repo.",
            file=sys.stderr,
        )
        return 1

    checks = run_checks(Path(root))
    ok = all(check.ok for check in checks)

    if args.json:
        print(
            json.dumps(
                {
                    "ok": ok,
                    "checks": [check._asdict() for check in checks],
                    "effective": [
                        dataclasses.asdict(key)
                        for key in campaign_config.effective(Path(root))
                    ],
                },
                indent=2,
            )
        )
    else:
        print(report(Path(root), checks))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

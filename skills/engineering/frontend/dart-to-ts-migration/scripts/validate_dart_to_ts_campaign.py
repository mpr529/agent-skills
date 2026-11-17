#!/usr/bin/env python3
"""Validate human-owned Dart-to-TypeScript campaign state.

Checks the named campaign directories, or every campaign under the repo
contract's campaignRoot (default .agents/work/items/dart-to-typescript):
frontmatter and sections, the Directed by handle, plan-revision monotonicity,
semantic-SHA ancestry, final-approval coherence, the attempt limit, the
decision log, the question limit, the guidance record, and the plan review.
The repository root is CURSOR_PROJECT_DIR when it is set, and otherwise the git
top level of the working directory.
"""

from __future__ import annotations

import argparse
import datetime
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, NamedTuple

import campaign_config
import campaign_decisions
import campaign_review


SCHEMA_VERSION = 2
SCHEMA_ONE_HINT = (
    "this campaign uses schema_version 1, which plugin 0.6.0 and later cannot "
    "upgrade. Upgrade it first with migrate_dart_to_ts_campaign.py from plugin "
    "0.5.1:\n"
    "  python3 <plugin-0.5.1>/scripts/migrate_dart_to_ts_campaign.py {directory}"
)
# The changed-path classification in the plan must diff against the branch the
# PR targets. A plan that names a different base freezes the wrong comparison
# for the life of the campaign.
# The base is everything up to the three-dot range operator. It may contain
# periods, as in `release/v2.0`, so match lazily up to `...` rather than
# stopping at the first period.
ACCEPTANCE_DIFF = re.compile(r"git diff --name-only\s+(?P<base>[^\s`|]+?)\.\.\.")

SHA = re.compile(r"^[0-9a-f]{40}$")
SLICE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# Something in the plan that nobody has decided yet. The approval command refuses
# the same pattern.
PLACEHOLDER = re.compile(r"\b(?:TODO\(|TBD:)")
# A GitHub login: letters, digits, and single inner hyphens, at most 39
# characters. A bot's name[bot], a <placeholder>, an @mention, and a display
# name all fail it.
GITHUB_LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")
# Words that pass as a login but hold the place of a handle nobody wrote.
UNFILLED_HANDLES = campaign_decisions.UNSET_VALUES | {"todo"}
DIRECTED_BY = re.compile(
    r"^(?:-[ \t]+)?\*\*Directed by:\*\*[ \t]*(?P<handle>.*?)[ \t]*$", re.MULTILINE
)
PLAN_FIELDS = {
    "schema_version",
    "plan_revision",
    "plan_status",
    "modernization_baseline_sha",
    "approval",
}
RUN_FIELDS = {
    "schema_version",
    "phase",
    "branch",
    "current_slice",
    "result",
    "attempt",
    "last_verified_sha",
    "gates",
}
# Git ref-name rules, reduced to what a branch name may contain. A claim is a
# name, not a resolvable ref: a campaign records the branch it owns before that
# branch has been pushed anywhere.
REF_NAME = re.compile(r"^(?!/)(?!.*//)(?!.*\.\.)(?!.*@\{)[\w./-]+(?<![/.])$")
RESULT_PHASES = {
    "PROGRESSED": {"planning", "implementation", "acceptance"},
    # NEEDS_HUMAN is legal while planning because plan review can end with a
    # finding only a person can settle. Such a plan is not ready to approve, so
    # it must not enter awaiting-plan-approval, and it is not BLOCKED either.
    "NEEDS_HUMAN": {"planning", "awaiting-plan-approval", "awaiting-final-approval"},
    "BLOCKED": {"blocked"},
    "COMPLETE": {"complete"},
}
# The phases in which a cycle works on one slice, so ``attempt`` counts toward
# thresholds.continueMaxAttempts.
ATTEMPT_PHASES = {"implementation", "acceptance"}
PHASE_GATES = {
    "planning": ("pending", "pending"),
    "awaiting-plan-approval": ("pending", "pending"),
    "implementation": ("approved", "pending"),
    "acceptance": ("approved", "pending"),
    "awaiting-final-approval": ("approved", "pending"),
    "complete": ("approved", "approved"),
    "blocked": (None, "pending"),
}
PLAN_SECTIONS = {
    "Plan at a glance",
    "Boundaries",
    "Source behavior and API dispositions",
    "Target decisions",
    "Lifecycle ownership",
    "Shared-infrastructure exceptions",
    "Ordered slices",
    "Exact acceptance",
    "Risks",
    "Approval",
    "Amendments",
}
# "| `guidance/interop.md` | `a1b2c3d` |" — one guidance document and the commit
# it was read at. The header row and the TODO row cannot match, because neither
# second cell is a hex SHA.
PROVENANCE_ROW = re.compile(
    r"^\|\s*`?(?P<path>[^|`]+?)`?\s*\|\s*`?(?P<sha>[0-9a-f]{7,40})`?\s*\|",
    re.MULTILINE,
)
GUIDANCE_NONE = re.compile(r"^none configured\.?$", re.IGNORECASE | re.MULTILINE)
RUN_SECTIONS = {
    "Current state",
    "Next action",
    "Blockers",
    "Evidence",
    "Final approval",
    "Recent resolutions",
}


class ValidationError(ValueError):
    pass


class Document(NamedTuple):
    path: Path
    meta: dict[str, Any]
    body: str
    text: str


def git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True
    )
    if result.returncode:
        raise ValidationError(result.stderr.strip() or "git command failed")
    return result.stdout


def relative(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as error:
        raise ValidationError(f"{path}: campaign must be inside repository") from error


def ancestor(root: Path, older: str, newer: str = "HEAD") -> bool:
    return (
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", older, newer],
            cwd=root,
            capture_output=True,
        ).returncode
        == 0
    )


def dirty_paths(root: Path) -> set[str]:
    paths = set(git(root, "diff", "--name-only").splitlines())
    paths.update(git(root, "diff", "--cached", "--name-only").splitlines())
    paths.update(git(root, "ls-files", "--others", "--exclude-standard").splitlines())
    return paths


def scalar(value: str) -> Any:
    value = value.strip()
    if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return int(value) if value.isdigit() else value


def parse(text: str, path: Path) -> Document:
    match = re.match(r"\A---\r?\n(.*?)^---\r?\n", text, re.MULTILINE | re.DOTALL)
    if not match:
        raise ValidationError(f"{path}: missing or invalid YAML frontmatter")
    meta: dict[str, Any] = {}
    parent: dict[str, Any] | None = None
    for number, line in enumerate(match.group(1).splitlines(), 2):
        nested = re.fullmatch(r"  ([a-z_]+):\s*(.+)", line)
        top = re.fullmatch(r"([a-z_]+):(?:\s*(.*))?", line)
        if nested and parent is not None:
            key, value = nested.groups()
            target = parent
        elif top:
            key, value = top.groups()
            target = meta
        else:
            raise ValidationError(f"{path}:{number}: invalid frontmatter field")
        if key in target:
            raise ValidationError(f"{path}:{number}: duplicate field {key}")
        target[key] = scalar(value) if value else {}
        if target is meta:
            parent = target[key] if isinstance(target[key], dict) else None
    return Document(path, meta, text[match.end() :], text)


def read(path: Path) -> Document:
    try:
        return parse(path.read_text(encoding="utf-8"), path)
    except OSError as error:
        raise ValidationError(f"{path}: {error}") from error


def fields(path: Path, values: dict[str, Any], expected: set[str], label: str) -> None:
    missing, extra = sorted(expected - values.keys()), sorted(values.keys() - expected)
    if missing:
        raise ValidationError(f"{path}: missing {label} fields: {', '.join(missing)}")
    if extra:
        raise ValidationError(f"{path}: unsupported {label} fields: {', '.join(extra)}")


def sections(document: Document, expected: set[str]) -> dict[str, str]:
    matches = list(re.finditer(r"^## (.+?)\s*$", document.body, re.MULTILINE))
    names = [match.group(1) for match in matches]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ValidationError(
            f"{document.path}: duplicate sections: {', '.join(duplicates)}"
        )
    found = {
        match.group(1): document.body[
            match.end() : matches[index + 1].start() if index + 1 < len(matches) else None
        ].strip()
        for index, match in enumerate(matches)
    }
    missing = sorted(expected - found.keys())
    if missing:
        raise ValidationError(f"{document.path}: missing sections: {', '.join(missing)}")
    return found


def valid_date(value: Any) -> bool:
    try:
        return datetime.date.fromisoformat(value).isoformat() == value
    except (TypeError, ValueError):
        return False


def bullets(text: str) -> list[str]:
    return re.findall(r"^- (.+)$", text, re.MULTILINE)


def is_none(items: list[str]) -> bool:
    return len(items) == 1 and items[0].strip().rstrip(".").lower() == "none"


def validate_bullet_section(path: Path, label: str, text: str) -> None:
    for line in text.splitlines():
        if not line.strip():
            continue
        if not line.startswith("- "):
            raise ValidationError(f"{path}: {label} must contain bullets only")


def validate_work(path: Path) -> None:
    body = path.read_text(encoding="utf-8")
    required = {"Goal", "Boundaries", "Prerequisite status", "Human completion criteria"}
    found = set(re.findall(r"^## (.+?)\s*$", body, re.MULTILINE))
    if body.startswith("---") or required - found:
        raise ValidationError(f"{path}: invalid WORK.md charter")


def validate_director(path: Path, config: dict[str, Any]) -> None:
    """Require the handle that a null reviewer key sends requests to.

    A wrong handle sends them to nobody. Only a campaign that can still send a
    request needs one, so the caller skips WORK.md alone, which is a
    registration whose state lives on its own branch, and a COMPLETE campaign.
    """
    reviewers = campaign_config.CampaignConfig.from_mapping(config)
    if reviewers.plan_approval_reviewer and reviewers.blocked_reviewer:
        return
    body = path.read_text(encoding="utf-8")
    line = DIRECTED_BY.search(body)
    handle = line.group("handle").strip().strip("`").strip() if line else ""
    if GITHUB_LOGIN.fullmatch(handle) and handle.lower() not in UNFILLED_HANDLES:
        return
    holds = f"It holds {handle!r}." if handle else "It is missing or empty."
    raise ValidationError(
        f"{path}: Directed by must give the GitHub handle of the person who "
        f"started the campaign, as **Directed by:** `<their-handle>`. {holds} A "
        f"reviewer key in the contract is null, so this person approves the "
        f"plan or hears about blockers. If you do not have their handle, ask "
        f"them for it."
    )


def require_schema(document: Document) -> None:
    """Reject state written for an older schema, naming how to upgrade it."""
    version = document.meta.get("schema_version")
    if version == SCHEMA_VERSION:
        return
    if version == 1:
        raise ValidationError(
            f"{document.path}: "
            + SCHEMA_ONE_HINT.format(directory=document.path.parent)
        )
    raise ValidationError(
        f"{document.path}: expected schema_version {SCHEMA_VERSION}, found {version}"
    )


def plan_metadata(document: Document) -> tuple[dict[str, Any], dict[str, str]]:
    # No schema check here: this also reads historic approved bytes from git,
    # which legitimately carry the schema version they were written under.
    fields(document.path, document.meta, PLAN_FIELDS, "MIGRATION")
    approval = document.meta["approval"]
    if not isinstance(approval, dict):
        raise ValidationError(f"{document.path}: invalid plan schema")
    fields(document.path, approval, {"identity", "date"}, "approval")
    revision = document.meta["plan_revision"]
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise ValidationError(f"{document.path}: plan_revision must be a non-negative integer")
    if document.meta["plan_status"] not in {"draft", "approved"}:
        raise ValidationError(f"{document.path}: invalid plan_status")
    return approval, sections(document, PLAN_SECTIONS)


def validate_acceptance_base(
    document: Document, found: dict[str, str], pr_base: str
) -> None:
    """Require the plan's changed-path check to diff against the PR base.

    A plan that names a different base classifies changes against a branch the
    pull request does not target, and that mistake is frozen into the plan at
    approval.
    """
    match = ACCEPTANCE_DIFF.search(found["Exact acceptance"])
    if not match:
        raise ValidationError(
            f"{document.path}: Exact acceptance must classify changed paths with "
            f"`git diff --name-only {pr_base}...<last_verified_sha>`"
        )
    base = match.group("base")
    # A new draft still holds the template's TODO(prBase). From
    # awaiting-plan-approval on, validate_placeholders refuses it.
    if base.startswith("TODO(") and document.meta["plan_status"] == "draft":
        return
    if base not in {pr_base, f"origin/{pr_base}"}:
        raise ValidationError(
            f"{document.path}: Exact acceptance diffs against {base}, but the "
            f"campaign PR targets {pr_base}. Either fix the plan, or set "
            f"branches.prBase in the campaign contract."
        )


def validate_approved(document: Document, root: Path, commit: str) -> int:
    approval, _ = plan_metadata(document)
    revision = document.meta["plan_revision"]
    baseline = str(document.meta["modernization_baseline_sha"])
    identity = str(approval["identity"]).strip()
    if revision < 1:
        raise ValidationError(f"{document.path}: approved plan_revision must be positive")
    if not identity or identity.lower() == "pending" or not valid_date(approval["date"]):
        raise ValidationError(f"{document.path}: approved plan needs named, dated approval")
    if not SHA.fullmatch(baseline) or not ancestor(root, baseline, commit):
        raise ValidationError(
            f"{document.path}: modernization baseline must precede plan approval"
        )
    if PLACEHOLDER.search(document.body):
        raise ValidationError(f"{document.path}: approved plan contains TODO sentinel")
    return revision


def validate_placeholders(migration: Document, phase: str) -> None:
    """Refuse a plan that waits for approval with something still undecided."""
    if phase in campaign_decisions.DECIDED_PHASES and PLACEHOLDER.search(migration.body):
        raise ValidationError(
            f"{migration.path}: the plan still contains TODO( or TBD:, so it is "
            f"not ready for approval. Settle each one, and have the plan reviewed "
            f"again."
        )


def validate_migration(document: Document, root: Path, pr_base: str) -> None:
    require_schema(document)
    approval, found = plan_metadata(document)
    validate_acceptance_base(document, found, pr_base)
    revision = document.meta["plan_revision"]
    baseline = str(document.meta["modernization_baseline_sha"])
    if baseline != "pending" and (
        not SHA.fullmatch(baseline) or not ancestor(root, baseline)
    ):
        raise ValidationError(f"{document.path}: modernization baseline must be an ancestor")
    if document.meta["plan_status"] == "draft":
        if revision != 0 or approval != {"identity": "pending", "date": "pending"}:
            raise ValidationError(f"{document.path}: draft plan must be revision 0 and pending")
        return

    path = relative(root, document.path)
    if path in dirty_paths(root):
        raise ValidationError(f"{document.path}: approved MIGRATION.md must be committed and clean")

    previous_revision = 0
    established: Document | None = None
    commits = git(root, "log", "--format=%H", "--reverse", "--", path).splitlines()
    for commit in commits:
        historic = parse(git(root, "show", f"{commit}:{path}"), document.path)
        if historic.meta.get("plan_status") != "approved":
            if historic.meta.get("plan_status") == "draft" and historic.meta.get(
                "plan_revision"
            ) != 0:
                raise ValidationError(f"{document.path}: historical draft revision must be 0")
            continue
        historic_revision = validate_approved(historic, root, commit)
        if established is None or historic.text != established.text:
            if historic_revision != previous_revision + 1:
                raise ValidationError(
                    f"{document.path}: new approved bytes must establish revision "
                    f"{previous_revision + 1}"
                )
            previous_revision, established = historic_revision, historic
    if established is None or established.text != document.text:
        raise ValidationError(
            f"{document.path}: current approved bytes lack an establishing approval commit"
        )


def final_approval(path: Path, text: str) -> dict[str, str]:
    expected = {"Identity", "Date", "Decision", "Approved SHA"}
    values: dict[str, str] = {}
    for item in bullets(text):
        if ":" not in item:
            raise ValidationError(f"{path}: malformed final approval")
        key, value = (part.strip() for part in item.split(":", 1))
        if key in values or key not in expected:
            raise ValidationError(f"{path}: duplicate or unsupported final approval field {key}")
        values[key] = value
    fields(path, values, expected, "final approval")
    return values


def touched_paths(root: Path, older: str) -> set[str]:
    touched: set[str] = set()
    for commit in git(root, "rev-list", f"{older}..HEAD").splitlines():
        touched.update(
            git(
                root,
                "diff-tree",
                "--root",
                "--no-commit-id",
                "--name-only",
                "-r",
                "-m",
                commit,
            ).splitlines()
        )
    return touched


def validate_semantic_sha(document: Document, root: Path, semantic_sha: str) -> None:
    if not ancestor(root, semantic_sha):
        raise ValidationError(f"{document.path}: last_verified_sha must be an ancestor")
    allowed = {relative(root, document.path)}
    invalid = touched_paths(root, semantic_sha) - allowed
    if invalid:
        raise ValidationError(
            f"{document.path}: commits after semantic SHA touched {', '.join(sorted(invalid))}"
        )
    invalid = dirty_paths(root) - allowed
    if invalid:
        raise ValidationError(
            f"{document.path}: dirty semantic changes outside RUN.md: "
            f"{', '.join(sorted(invalid))}"
        )


def validate_run(document: Document, migration: Document, root: Path) -> None:
    meta = document.meta
    fields(document.path, meta, RUN_FIELDS, "RUN")
    gates = meta["gates"]
    require_schema(document)
    if not isinstance(gates, dict):
        raise ValidationError(f"{document.path}: invalid run schema")
    fields(document.path, gates, {"plan", "final"}, "gate")
    result, phase = meta["result"], meta["phase"]
    if result not in RESULT_PHASES or phase not in RESULT_PHASES[result]:
        raise ValidationError(f"{document.path}: {result} is incompatible with {phase}")
    if gates["plan"] not in {"pending", "approved"} or gates["final"] not in {
        "pending",
        "approved",
    }:
        raise ValidationError(f"{document.path}: invalid gate")
    if not isinstance(meta["attempt"], int) or meta["attempt"] < 1:
        raise ValidationError(f"{document.path}: attempt must be positive")
    branch = meta["branch"]
    if not isinstance(branch, str) or not REF_NAME.fullmatch(branch):
        raise ValidationError(
            f"{document.path}: branch must name the branch this campaign runs "
            f"on, for example: branch: integration/dart-to-ts/my-campaign"
        )
    current_slice = meta["current_slice"]
    if (
        not isinstance(current_slice, str)
        or not SLICE.fullmatch(current_slice)
        or (result == "COMPLETE") != (current_slice == "none")
    ):
        raise ValidationError(f"{document.path}: invalid current_slice")

    body = sections(document, RUN_SECTIONS)
    validate_bullet_section(document.path, "Blockers", body["Blockers"])
    actions, blockers = bullets(body["Next action"]), bullets(body["Blockers"])
    evidence, resolutions = bullets(body["Evidence"]), bullets(body["Recent resolutions"])
    no_blockers = body["Blockers"].strip() == "- None."
    if any(is_none([blocker]) for blocker in blockers) and not no_blockers:
        raise ValidationError(f"{document.path}: None blocker must stand alone")
    if len(actions) != 1 or (result == "COMPLETE") != is_none(actions):
        raise ValidationError(f"{document.path}: invalid next action")
    if not blockers or (phase == "blocked") == no_blockers:
        raise ValidationError(f"{document.path}: blocker state disagrees with phase")
    if not 1 <= len(evidence) <= 5 or not 1 <= len(resolutions) <= 3:
        raise ValidationError(f"{document.path}: evidence/resolution limits exceeded")

    final = final_approval(document.path, body["Final approval"])
    pending = dict.fromkeys(final, "pending")
    if gates["final"] == "pending" and final != pending:
        raise ValidationError(f"{document.path}: pending final gate needs pending approval")
    required_plan, required_final = PHASE_GATES[phase]
    if (required_plan and gates["plan"] != required_plan) or gates[
        "final"
    ] != required_final:
        raise ValidationError(f"{document.path}: gates are incompatible with {phase}")
    plan_approved = migration.meta["plan_status"] == "approved"
    if (gates["plan"] == "approved") != plan_approved:
        raise ValidationError(f"{document.path}: plan gate disagrees with MIGRATION.md")

    semantic_sha = str(meta["last_verified_sha"])
    if semantic_sha != "none":
        if not SHA.fullmatch(semantic_sha):
            raise ValidationError(f"{document.path}: invalid last_verified_sha")
        validate_semantic_sha(document, root, semantic_sha)
    if phase in {"acceptance", "awaiting-final-approval", "complete"}:
        if semantic_sha == "none" or any(semantic_sha not in item for item in evidence):
            raise ValidationError(f"{document.path}: evidence must name current semantic SHA")

    if result == "COMPLETE":
        identity = final["Identity"].strip()
        valid_final = (
            gates == {"plan": "approved", "final": "approved"}
            and current_slice == "none"
            and no_blockers
            and bool(identity)
            and identity.lower() != "pending"
            and valid_date(final["Date"])
            and final["Decision"] == "approved"
            and final["Approved SHA"] == semantic_sha
        )
        if not valid_final:
            raise ValidationError(f"{document.path}: invalid COMPLETE approval")


def validate_attempts(document: Document, limit: Any) -> None:
    """Stop a slice that keeps progressing past the contract's attempt limit."""
    meta = document.meta
    if meta["phase"] not in ATTEMPT_PHASES or meta["result"] != "PROGRESSED":
        return
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValidationError(
            f"{document.path}: thresholds.continueMaxAttempts is {limit!r}. "
            f"Set it to a whole number of at least 1 in the campaign contract."
        )
    if meta["attempt"] > limit:
        raise ValidationError(
            f"{document.path}: attempt {meta['attempt']} is past "
            f"thresholds.continueMaxAttempts ({limit}) for slice "
            f"{meta['current_slice']}. Stop the slice: record BLOCKED for a "
            f"technical cause, or return to planning with NEEDS_HUMAN when the "
            f"plan, a decision, or the judge is the cause."
        )


def validate_review(directory: Path, phase: str) -> None:
    """Require a fresh, settled plan review before a human is asked to approve.

    Review happens during ``planning``, so a campaign may legitimately have no
    review yet. From ``awaiting-plan-approval`` onward the review must exist,
    describe the plan as it stands, and have nothing open.
    """
    reviewed_phase = phase in campaign_review.REVIEWED_PHASES
    if not reviewed_phase and not (directory / "REVIEW.md").is_file():
        return

    try:
        review = campaign_review.read_review(directory)
    except campaign_review.ReviewError as error:
        raise ValidationError(str(error)) from error

    if not reviewed_phase:
        # While planning, a structurally valid review is enough. The plan is
        # still being edited, so staleness is expected.
        return

    if not review.is_fresh_for(directory):
        raise ValidationError(
            f"{review.path}: the plan changed after it was reviewed. Dispatch "
            f"dart-to-ts-plan-reviewer again before asking for approval."
        )
    if review.open_findings:
        listed = ", ".join(finding.identifier for finding in review.open_findings)
        raise ValidationError(
            f"{review.path}: these review findings are still open: {listed}. "
            f"Repair them, or have a named human override them."
        )


def validate_decisions(directory: Path, phase: str) -> None:
    """Require every planning question to be settled before a human is asked.

    Planning is the interactive part of a campaign, so open questions belong
    there. From ``awaiting-plan-approval`` onward the log must exist, name how
    the plan was built, and leave nothing unanswered.
    """
    decided_phase = phase in campaign_decisions.DECIDED_PHASES
    if not decided_phase and not (directory / "DECISIONS.md").is_file():
        return

    try:
        decisions = campaign_decisions.read_decisions(directory)
        if decided_phase:
            campaign_decisions.check_settled(decisions)
    except campaign_decisions.DecisionError as error:
        raise ValidationError(str(error)) from error


def validate_question_limit(
    directory: Path, root: Path, phase: str, config: dict[str, Any]
) -> None:
    """Refuse more architectural questions than the campaign allows.

    The decision log carries both the campaign's own limit and the date its
    plan was first approved, so this reads no history:
    :func:`campaign_decisions.check_question_limit` says how the two apply.
    """
    if phase not in campaign_decisions.QUESTION_PHASES:
        return
    if not (directory / "DECISIONS.md").is_file():
        return
    try:
        limit = campaign_config.question_limit(config)
    except ValueError as error:
        raise ValidationError(f"{campaign_config.config_path(root)}: {error}") from error
    try:
        decisions = campaign_decisions.read_decisions(directory)
        campaign_decisions.check_question_limit(decisions, limit)
    except campaign_decisions.DecisionError as error:
        raise ValidationError(str(error)) from error


def validate_guidance(directory: Path, migration: Document, phase: str) -> None:
    """Require the plan to record the repo guidance it was built on.

    Two things are checked, and both exist because guidance is invisible after
    the fact. A plan says nothing about whether the agent read the repo's
    conventions, compared them against the campaign rules, or made an answer up
    and attributed it to a file.

    From ``awaiting-plan-approval`` onward the section must say something: the
    documents and the commit they were read at, or ``None configured.``. A clean
    result nobody wrote down cannot be told apart from a check nobody ran.

    In every phase, a ``guided`` decision must cite a document the plan records.
    This is the only check that can catch a citation the agent invented, because
    it is the only place the decision log and the plan are read together.

    The section is deliberately not in ``PLAN_SECTIONS``. That set is also
    applied to historic approved bytes read out of git, and a plan approved
    before this section existed is still a valid plan.
    """
    body = sections(migration, set()).get("Guidance")
    decided = phase in campaign_decisions.DECIDED_PHASES

    if body is None:
        if decided:
            raise ValidationError(
                f"{migration.path}: missing sections: Guidance. Record the repo "
                f"guidance this plan was built on and the commit each document "
                f"was read at, or write None configured."
            )
        return

    recorded = {
        match.group("path").strip() for match in PROVENANCE_ROW.finditer(body)
    }
    if decided and not recorded and not GUIDANCE_NONE.search(body):
        raise ValidationError(
            f"{migration.path}: the Guidance section records nothing. List each "
            f"guidance file with the commit you read it at, or write None "
            f"configured."
        )

    if not (directory / "DECISIONS.md").is_file():
        return
    try:
        decisions = campaign_decisions.read_decisions(directory)
    except campaign_decisions.DecisionError:
        return  # validate_decisions reports this, with a better message.

    uncited = sorted(
        {
            decision.guidance["path"]
            for decision in decisions.guided_decisions
            if decision.guidance and decision.guidance["path"] not in recorded
        }
    )
    if uncited:
        raise ValidationError(
            f"{migration.path}: these decisions cite guidance the plan does not "
            f"record: {', '.join(uncited)}. Add each document to the Guidance "
            f"section, or correct the citation."
        )


def validate_campaign(
    directory: Path, root: Path, config: dict[str, Any] | None = None
) -> None:
    if config is None:
        config = campaign_config.load_config(root)
    pr_base = campaign_config.CampaignConfig.from_mapping(config).pr_base

    present = {
        name
        for name in ("WORK.md", "MIGRATION.md", "RUN.md")
        if (directory / name).is_file()
    }
    if present == {"WORK.md"}:
        validate_work(directory / "WORK.md")
        return
    if present != {"WORK.md", "MIGRATION.md", "RUN.md"}:
        raise ValidationError(f"{directory}: require WORK.md alone or all three files")
    validate_work(directory / "WORK.md")
    migration = read(directory / "MIGRATION.md")
    validate_migration(migration, root, pr_base)
    run = read(directory / "RUN.md")
    validate_run(run, migration, root)
    if run.meta["result"] != "COMPLETE":
        validate_director(directory / "WORK.md", config)
    validate_placeholders(migration, str(run.meta["phase"]))
    validate_attempts(run, config["thresholds"]["continueMaxAttempts"])
    validate_decisions(directory, str(run.meta["phase"]))
    validate_question_limit(directory, root, str(run.meta["phase"]), config)
    validate_guidance(directory, migration, str(run.meta["phase"]))
    validate_review(directory, str(run.meta["phase"]))


def campaign_directories(root: Path, config: dict[str, Any] | None = None) -> list[Path]:
    """Discover campaign directories under the contract's ``campaignRoot``.

    The campaign root is read from the repo contract (default
    ``.agents/work/items/dart-to-typescript``). Every immediate child that holds
    at least one campaign file (``WORK.md``/``MIGRATION.md``/``RUN.md``) is
    returned, sorted for determinism. ``config`` may be supplied to avoid a
    redundant load; otherwise it is loaded for ``root``.
    """
    if config is None:
        config = campaign_config.load_config(root)
    parent = root / config["campaignRoot"]
    found: list[Path] = []
    if parent.is_dir():
        found.extend(
            child
            for child in sorted(parent.iterdir())
            if child.is_dir()
            and any(
                (child / name).exists()
                for name in ("WORK.md", "MIGRATION.md", "RUN.md")
            )
        )
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs="*", type=Path)
    args = parser.parse_args(argv)
    try:
        root = campaign_config.resolve_root()
        if root is None:
            raise ValidationError("could not resolve repository root")
        config = campaign_config.load_config(root)
        for directory in args.directories or campaign_directories(root, config):
            validate_campaign(directory.resolve(), root, config)
            print(f"valid: {directory}")
        return 0
    except ValidationError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

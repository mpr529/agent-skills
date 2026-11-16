"""Repo-contract configuration for the Dart-to-TypeScript migration campaign.

This module is the single source of truth for two concerns shared by the
campaign scripts:

* **Root resolution.** Find the target-repo root, trying (in order)
  ``CURSOR_PROJECT_DIR`` -> ``git rev-parse --show-toplevel``.
* **Config load and merge.** Read the repo contract from
  ``<root>/.agents/work/campaigns/dart-to-typescript/config.json`` and deep-merge
  it over the built-in defaults. Values no default could know, such as the
  setup and generate commands, are left as placeholders. A full, copyable
  reference contract ships in ``reference/campaign.config.example.json``.

Documents the campaign reads live in the ``docs`` block, grouped by role:
``docs.architecture`` for the repo's architecture documents and
``docs.guidance`` for repo-written guidance.

Keys that no longer do anything are listed in :data:`REMOVED_KEYS`. The loader
drops them from the merged contract, and the contract checker warns while a
contract still sets one.

The module uses only the Python standard library. A malformed config file is
never fatal: the loader warns on stderr and falls back to the defaults.
"""

import copy
import dataclasses
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Optional, Tuple, Union

__all__ = [
    "DEFAULTS",
    "CONFIG_RELPATH",
    "DERIVED_KEYS",
    "REMOVED_KEYS",
    "REVIEWER_KEYS",
    "CampaignConfig",
    "EffectiveKey",
    "config_path",
    "deep_merge",
    "effective",
    "expand_doc_paths",
    "invalid_reviewers",
    "load_config",
    "question_limit",
    "removed_keys",
    "resolve_root",
    "unresolved_placeholders",
]

# Location of the repo contract, relative to the resolved target-repo root.
CONFIG_RELPATH = Path(".agents/work/campaigns/dart-to-typescript/config.json")

# An unresolved contract placeholder, such as ``<setup-command>``. The
# pattern deliberately allows only lowercase letters, digits, and hyphens with
# no whitespace, so shell syntax (``2>&1``, ``cmd < file``, ``1<2``) is not
# mistaken for a placeholder a human still has to fill in.
PLACEHOLDER = re.compile(r"<[a-z0-9][a-z0-9-]*>")

# Who approves the plan and who hears about blockers. Null means the person who
# starts the campaign, and the campaign records that person's handle in WORK.md.
REVIEWER_KEYS: Tuple[str, ...] = ("reviewers.planApproval", "reviewers.blocked")

# Dotted paths whose value is computed from another key when the contract does
# not set them explicitly.
DERIVED_KEYS: Tuple[str, ...] = ("branches.prBase",)

# Keys a contract written for plugin 0.5.x may still set, and that no longer do
# anything. The loader drops them, and the contract checker names each one so
# a person can delete it.
REMOVED_KEYS: Tuple[str, ...] = (
    "branches.cloudPrefix",
    "branches.cloudPattern",
    "thresholds.loopLimit",
    "gitNamespace",
    "candidates",
)

# Built-in defaults. A value no default could know is a placeholder, which stops
# a campaign until the contract replaces it. Every key is optional in an
# override; missing keys fall back to the value shown here. A full, copyable
# reference contract ships in reference/campaign.config.example.json.
DEFAULTS: Dict[str, Any] = {
    "campaignRoot": ".agents/work/items/dart-to-typescript",
    "branches": {
        # Protected/target branch. Some repos use "main".
        "defaultBranch": "master",
        "campaignPrefix": "integration/dart-to-ts/",
        # Ref the campaign's draft PR opens against. Follows defaultBranch
        # unless the contract sets it explicitly.
        "prBase": "master",
    },
    # GitHub handles to request review from. Null sends each request to the
    # person who started that campaign. A handle sends every campaign's
    # requests to that one person instead.
    "reviewers": {"planApproval": None, "blocked": None},
    # What this environment can do, as opposed to what the methodology wants.
    "capabilities": {"localApplicationRun": False},
    "thresholds": {
        # Cycles one slice may take in implementation or acceptance before the
        # campaign stops and asks.
        "continueMaxAttempts": 3,
        "planReviewRounds": 3,
        # The most architectural questions the planner may put to a person
        # before the plan is first approved. Zero is legal: the planner then
        # asks only stop-the-line questions and records every other decision
        # as an assumption.
        "maxArchitecturalQuestions": 10,
    },
    "commands": {
        "setup": "<setup-command>",
        # Interop-binding generation. Null by default because many repos have
        # no bindings to build, and a placeholder here would hard-stop their
        # kickoff over a command they would never run.
        "jsbindings": None,
        "analyze": "dart run dart_dev analyze",
        "test": "dart run dart_dev test",
        "generate": "<generate-command>",
        "tsCheck": "pnpm -F <ts-package> run check",
    },
    # Documents the campaign reads, grouped by role. Both lists start empty
    # because kickoff proposes them and the campaign author confirms them.
    "docs": {
        # Architecture documents, read while planning and by the plan
        # reviewer. A listed file that is missing draws a warning, not a stop.
        "architecture": [],
        # Repo-written guidance, read by the parent agent and the plan reviewer
        # while planning, and by the worker afterwards. Unlike the architecture
        # list, a configured entry that does not resolve is an error, because a
        # convention that silently fails to apply produces a plan that looks
        # correct and is not.
        "guidance": [],
    },
    "designSystem": {
        "name": "Unify",
        "package": "@workiva/unify",
        # The design system the migration moves away from, if there is one.
        "legacy": None,
    },
    # Where the browser tests that prove the feature works for a user live.
    # Null means the repo has none, which planning raises as a question.
    "oracle": {"kind": "puppeteer", "location": "<browser-test-location>"},
}


def _warn(message: str) -> None:
    """Emit a non-fatal warning to stderr.

    Config problems must never stop a script, and stdout carries each script's
    report, so warnings always go to stderr.
    """
    print("campaign_config: warning: {0}".format(message), file=sys.stderr)


def resolve_root() -> Optional[Path]:
    """Resolve the target-repo root.

    Resolution order:

    1. ``CURSOR_PROJECT_DIR`` (set by Cursor).
    2. ``git rev-parse --show-toplevel`` from the current working directory.

    Returns the resolved path, or ``None`` when neither succeeds (the variable
    is unset and the working directory is not inside a git work tree).
    """
    value = os.environ.get("CURSOR_PROJECT_DIR")
    if value:
        return Path(value).resolve()
    return _git_root()


def _git_root() -> Optional[Path]:
    """Return the git top-level of the current directory, or ``None``."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    top = result.stdout.strip()
    if not top:
        return None
    return Path(top).resolve()


def config_path(root: Union[str, "os.PathLike[str]"]) -> Path:
    """Return the config-file path for a given repo root."""
    return Path(root) / CONFIG_RELPATH


def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> Dict[str, Any]:
    """Deep-merge ``override`` onto ``base`` without mutating either argument.

    Nested mappings merge recursively. Any non-mapping value (including lists)
    is replaced wholesale by the override. The returned structure is a fresh
    deep copy.
    """
    result: Dict[str, Any] = copy.deepcopy(dict(base))
    for key, value in override.items():
        existing = result.get(key)
        if isinstance(existing, Mapping) and isinstance(value, Mapping):
            result[key] = deep_merge(existing, value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def read_override(
    root: Optional[Union[str, "os.PathLike[str]"]] = None,
) -> Dict[str, Any]:
    """Read the raw repo contract, without merging the defaults.

    Returns an empty dict when the root cannot be resolved, no contract file
    exists (normal and silent), or the file is unreadable, malformed, or not a
    JSON object (these warn on stderr). Callers that need the merged result
    should use :func:`load_config`; this exists so :func:`effective` can tell an
    overridden value from a defaulted one.
    """
    if root is None:
        root = resolve_root()
    if root is None:
        return {}

    path = config_path(root)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        # No contract file is the common case; the defaults apply silently.
        return {}
    except OSError as error:
        _warn("could not read {0}: {1}".format(path, error))
        return {}

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as error:
        _warn("ignoring malformed config at {0}: {1}".format(path, error))
        return {}

    if not isinstance(data, Mapping):
        _warn(
            "ignoring config at {0}: expected a JSON object, got {1}".format(
                path, type(data).__name__
            )
        )
        return {}

    return dict(data)


def _apply_derived(config: Dict[str, Any], override: Mapping[str, Any]) -> None:
    """Fill derived values in place for keys the contract did not set.

    ``branches.prBase`` follows ``branches.defaultBranch``. A repo that renames
    its protected branch must not keep targeting the old one, and a repo that
    genuinely stacks campaigns on an integration branch sets ``prBase``
    explicitly, in the contract, where it is reviewable.
    """
    branches = config.get("branches")
    if not isinstance(branches, dict):
        return
    override_branches = override.get("branches")
    if not isinstance(override_branches, Mapping):
        override_branches = {}
    if "prBase" not in override_branches:
        branches["prBase"] = branches.get(
            "defaultBranch", DEFAULTS["branches"]["defaultBranch"]
        )


def _drop_removed(config: Dict[str, Any]) -> None:
    """Delete every key in :data:`REMOVED_KEYS` from a merged contract, in place."""
    for key in REMOVED_KEYS:
        head, _, tail = key.partition(".")
        if not tail:
            config.pop(head, None)
            continue
        block = config.get(head)
        if isinstance(block, dict):
            block.pop(tail, None)


def expand_doc_paths(
    root: Union[str, "os.PathLike[str]"], entries: Any
) -> List[str]:
    """Expand document entries into repo-relative file paths.

    A file entry yields itself. A directory entry yields its ``*.md`` children,
    sorted by name and **not** recursive, so what an agent will read is
    predictable from a directory listing rather than from how deep the tree
    happens to go.

    An entry that resolves to neither a file nor a directory yields itself
    unchanged, so a caller can report it as missing instead of silently losing
    it.

    Expansion is deliberately separate from :func:`load_config`: the contract
    holds what a repo wrote, and baking the filesystem into it would make
    :func:`effective` report paths nobody configured.
    """
    base = Path(root)
    expanded: List[str] = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, str) or not entry.strip():
            continue
        name = entry.strip()
        target = base / name
        if target.is_dir():
            children = sorted(
                child.name for child in target.glob("*.md") if child.is_file()
            )
            expanded.extend("{0}/{1}".format(name.rstrip("/"), child) for child in children)
        else:
            expanded.append(name)
    return expanded


def load_config(root: Optional[Union[str, "os.PathLike[str]"]] = None) -> Dict[str, Any]:
    """Load the repo contract merged over the built-in defaults.

    Args:
        root: The target-repo root. When ``None`` (the default), the root is
            discovered with :func:`resolve_root`.

    Returns:
        A fresh dict of the merged configuration, without removed keys and with
        derived values filled in. The built-in defaults are returned when the
        root cannot be resolved, no config file exists, or the file is unusable
        (see :func:`read_override`).
    """
    override = read_override(root)
    config = deep_merge(DEFAULTS, override)
    _drop_removed(config)
    _apply_derived(config, override)
    return config


def _flatten(value: Mapping[str, Any], prefix: str = "") -> Iterator[Tuple[str, Any]]:
    """Yield ``(dotted_path, leaf_value)`` for every leaf in a mapping.

    Lists are leaves, not branches, because every list in this contract is a
    value rather than a namespace.
    """
    for key, item in value.items():
        path = "{0}{1}".format(prefix, key)
        if isinstance(item, Mapping):
            yield from _flatten(item, path + ".")
        else:
            yield path, item


def unresolved_placeholders(config: Mapping[str, Any]) -> List[str]:
    """Return the dotted paths whose value still holds a ``<placeholder>``.

    The built-in defaults ship several of these, because no default can know a
    repo's commands or where its browser tests live. A campaign that starts with
    one unresolved fails later with a confusing shell error, so kickoff stops on
    a non-empty result.
    """
    found = []
    for path, value in _flatten(config):
        items = value if isinstance(value, list) else [value]
        if any(isinstance(item, str) and PLACEHOLDER.search(item) for item in items):
            found.append(path)
    return found


def invalid_reviewers(config: Mapping[str, Any]) -> List[str]:
    """Return the reviewer keys that hold neither a handle nor null.

    Null, a missing key, and a blank string all mean the person who starts the
    campaign. Anything else, such as a number or a list, cannot be a handle.
    """
    reviewers = config.get("reviewers", {})
    if not isinstance(reviewers, Mapping):
        return ["reviewers"]
    return [
        key
        for key in REVIEWER_KEYS
        if not isinstance(reviewers.get(key.split(".", 1)[1]), (str, type(None)))
    ]


def _handle(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    return value.strip() or None


def question_limit(config: Mapping[str, Any]) -> int:
    """Return ``thresholds.maxArchitecturalQuestions``, or its default if unset.

    Raises:
        ValueError: The value is not a whole number of 0 or more. A boolean or
            a float is refused even though Python would compare ``True`` as 1
            and ``10.0`` as 10, because a contract that writes either did not
            write a count.
    """
    thresholds = config.get("thresholds", {})
    if not isinstance(thresholds, Mapping):
        raise ValueError(
            "thresholds is {0!r}. Write it as an object, such as "
            '{{"maxArchitecturalQuestions": 10}}, in the campaign '
            "contract.".format(thresholds)
        )
    value = thresholds.get(
        "maxArchitecturalQuestions",
        DEFAULTS["thresholds"]["maxArchitecturalQuestions"],
    )
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(
            "thresholds.maxArchitecturalQuestions is {0!r}. Set it to a whole "
            "number of 0 or more in the campaign contract.".format(value)
        )
    return value


def removed_keys(override: Mapping[str, Any]) -> List[str]:
    """Return the dotted paths in a raw contract that no longer do anything.

    A removed block is reported key by key, so a person can find each line to
    delete. An empty removed block is reported by its own name.
    """
    found: List[str] = []
    for key in REMOVED_KEYS:
        head, _, tail = key.partition(".")
        if tail:
            block = override.get(head)
            if isinstance(block, Mapping) and tail in block:
                found.append(key)
        elif head in override:
            value = override[head]
            if isinstance(value, Mapping) and value:
                found.extend(path for path, _ in _flatten(value, head + "."))
            else:
                found.append(head)
    return found


@dataclasses.dataclass(frozen=True)
class EffectiveKey:
    """One contract key, its effective value, and where that value came from.

    ``source`` is ``override`` when the contract file sets the key, ``derived``
    when another key supplies it (see :func:`_apply_derived`), and ``default``
    otherwise.
    """

    path: str
    value: Any
    source: str


def effective(
    root: Optional[Union[str, "os.PathLike[str]"]] = None,
) -> List[EffectiveKey]:
    """Report every contract key with its effective value and its origin.

    This drives the plain-language contract review the agent runs at campaign
    kickoff, so a user can see what the campaign will actually do without
    reading JSON or Python. Removed keys are not listed, even when the contract
    sets them, because they do nothing.
    """
    override = read_override(root)
    config = load_config(root)
    overridden = {path for path, _ in _flatten(override)}

    report = []
    for path, value in _flatten(config):
        if path in overridden:
            source = "override"
        elif path in DERIVED_KEYS:
            source = "derived"
        else:
            source = "default"
        report.append(EffectiveKey(path, value, source))
    return sorted(report, key=lambda key: key.path)


@dataclasses.dataclass(frozen=True)
class CampaignConfig:
    """Typed, read-only accessor over a merged configuration mapping.

    Use :meth:`load` to build one from the resolved (or supplied) repo root, or
    :meth:`from_mapping` to wrap an already-merged dict.
    """

    data: Mapping[str, Any]

    @classmethod
    def load(
        cls, root: Optional[Union[str, "os.PathLike[str]"]] = None
    ) -> "CampaignConfig":
        """Build a ``CampaignConfig`` from a loaded, merged configuration."""
        return cls(load_config(root))

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "CampaignConfig":
        """Wrap an already-merged configuration mapping."""
        return cls(data)

    @property
    def campaign_root(self) -> str:
        return self.data["campaignRoot"]

    @property
    def branches(self) -> Mapping[str, Any]:
        return self.data["branches"]

    @property
    def default_branch(self) -> str:
        return self.data["branches"]["defaultBranch"]

    @property
    def campaign_prefix(self) -> str:
        return self.data["branches"]["campaignPrefix"]

    @property
    def pr_base(self) -> str:
        """Ref the campaign's draft PR opens against."""
        branches = self.data["branches"]
        return branches.get("prBase") or branches["defaultBranch"]

    @property
    def reviewers(self) -> Mapping[str, Any]:
        return self.data["reviewers"]

    @property
    def plan_approval_reviewer(self) -> Optional[str]:
        """The plan approver, or None for the person who starts the campaign."""
        return _handle(self.data["reviewers"]["planApproval"])

    @property
    def blocked_reviewer(self) -> Optional[str]:
        """Who hears about blockers, or None for the person who starts the campaign."""
        return _handle(self.data["reviewers"]["blocked"])

    @property
    def capabilities(self) -> Mapping[str, Any]:
        return self.data["capabilities"]

    @property
    def local_application_run(self) -> bool:
        """Whether this environment can run the application oracle locally."""
        return bool(self.data["capabilities"]["localApplicationRun"])

    @property
    def thresholds(self) -> Mapping[str, Any]:
        return self.data["thresholds"]

    @property
    def plan_review_rounds(self) -> int:
        return self.data["thresholds"]["planReviewRounds"]

    @property
    def continue_max_attempts(self) -> int:
        return self.data["thresholds"]["continueMaxAttempts"]

    @property
    def max_architectural_questions(self) -> int:
        """The architectural question limit. :func:`question_limit` validates it."""
        return self.data["thresholds"]["maxArchitecturalQuestions"]

    @property
    def commands(self) -> Mapping[str, Any]:
        return self.data["commands"]

    @property
    def docs(self) -> Mapping[str, Any]:
        return self.data["docs"]

    @property
    def architecture_docs(self) -> List[str]:
        """Architecture documents, read while planning and by the plan reviewer.

        A listed file that is missing draws a warning, not a stop.
        """
        return list(self.data["docs"]["architecture"])

    @property
    def guidance_docs(self) -> List[str]:
        """Repo guidance for the planner, the worker, and the plan reviewer.

        Empty unless the contract sets it, which is the normal case. A
        configured entry that does not resolve is an error, not a skip.
        """
        return list(self.data["docs"]["guidance"])

    @property
    def design_system(self) -> Mapping[str, Any]:
        return self.data["designSystem"]

    @property
    def oracle(self) -> Mapping[str, Any]:
        return self.data["oracle"]

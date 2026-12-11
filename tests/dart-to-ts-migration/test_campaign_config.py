"""Tests for ``campaign_config`` (the repo-contract config loader).

These tests are written first (TDD). They cover the four behaviors that the
config module must guarantee:

1. Built-in defaults are returned when no config file exists.
2. A partial override file deep-merges over the defaults.
3. Root resolution follows ``CURSOR_PROJECT_DIR`` ->
   ``git rev-parse --show-toplevel``.
4. Malformed JSON falls back to the defaults and emits a warning.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

# The module under test lives one directory up (``scripts/``). Add it to the
# path so ``import campaign_config`` works when pytest is run from the plugin
# root with ``python3 -m pytest scripts/tests/test_campaign_config.py``.
SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import campaign_config  # noqa: E402  (import after sys.path edit)

CONFIG_RELPATH = ".agents/work/campaigns/dart-to-typescript/config.json"


def _write_config(root: Path, data) -> Path:
    """Write ``data`` (a mapping or raw string) to the contract path under root."""
    path = root / CONFIG_RELPATH
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8")
    else:
        path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _clear_root_env(monkeypatch):
    """Remove the project-root env var so resolution is deterministic."""
    monkeypatch.delenv("CURSOR_PROJECT_DIR", raising=False)


# --------------------------------------------------------------------------- #
# 1. Defaults
# --------------------------------------------------------------------------- #

def test_defaults_returned_when_no_config_file(tmp_path):
    """With no config file present, load_config returns the built-in defaults."""
    config = campaign_config.load_config(root=tmp_path)
    assert config == campaign_config.DEFAULTS


def test_defaults_match_reference_contract_values():
    """The built-in defaults match the shipped reference-contract values."""
    defaults = campaign_config.DEFAULTS

    assert sorted(defaults) == [
        "branches",
        "campaignRoot",
        "capabilities",
        "commands",
        "designSystem",
        "docs",
        "oracle",
        "reviewers",
        "thresholds",
    ]
    assert defaults["campaignRoot"] == ".agents/work/items/dart-to-typescript"
    assert defaults["branches"] == {
        "defaultBranch": "master",
        "campaignPrefix": "integration/dart-to-ts/",
        "prBase": "master",
    }
    assert defaults["reviewers"] == {"planApproval": None, "blocked": None}
    assert defaults["capabilities"] == {"localApplicationRun": False}
    assert defaults["thresholds"] == {
        "continueMaxAttempts": 3,
        "planReviewRounds": 3,
        "maxArchitecturalQuestions": 10,
    }
    assert defaults["commands"] == {
        "setup": "<setup-command>",
        "jsbindings": None,
        "analyze": "dart run dart_dev analyze",
        "test": "dart run dart_dev test",
        "generate": "<generate-command>",
        "tsCheck": "pnpm -F <ts-package> run check",
    }
    assert defaults["docs"] == {"architecture": [], "guidance": []}
    assert defaults["designSystem"] == {
        "name": "Unify",
        "package": "@workiva/unify",
        "legacy": None,
    }
    assert defaults["oracle"] == {
        "kind": "puppeteer",
        "location": "<browser-test-location>",
    }


def test_load_config_returns_independent_copy(tmp_path):
    """Mutating a loaded config must not corrupt the shared DEFAULTS."""
    config = campaign_config.load_config(root=tmp_path)
    config["branches"]["defaultBranch"] = "mutated"
    assert campaign_config.DEFAULTS["branches"]["defaultBranch"] == "master"


# --------------------------------------------------------------------------- #
# 2. Deep merge of a partial override
# --------------------------------------------------------------------------- #

def test_partial_override_deep_merges_over_defaults(tmp_path):
    """A partial override file merges recursively; unset keys keep defaults."""
    _write_config(
        tmp_path,
        {
            "campaignRoot": ".agents/work/items/custom",
            "branches": {"defaultBranch": "main"},
            "thresholds": {"planReviewRounds": 9},
        },
    )

    config = campaign_config.load_config(root=tmp_path)

    # Overridden values win.
    assert config["campaignRoot"] == ".agents/work/items/custom"
    assert config["branches"]["defaultBranch"] == "main"
    assert config["thresholds"]["planReviewRounds"] == 9

    # Sibling keys inside an overridden section keep their defaults (deep, not
    # shallow, merge).
    assert config["branches"]["campaignPrefix"] == "integration/dart-to-ts/"
    assert config["thresholds"]["continueMaxAttempts"] == 3

    # Untouched top-level sections are fully preserved.
    assert config["commands"] == campaign_config.DEFAULTS["commands"]
    assert config["designSystem"] == campaign_config.DEFAULTS["designSystem"]
    assert config["oracle"] == campaign_config.DEFAULTS["oracle"]


def test_deep_merge_replaces_lists_and_keeps_siblings():
    """deep_merge replaces list values wholesale but preserves sibling keys."""
    merged = campaign_config.deep_merge(
        {"docs": {"architecture": ["A.md", "B.md"], "guidance": ["x.md"]}},
        {"docs": {"architecture": ["C.md"]}},
    )
    assert merged["docs"]["architecture"] == ["C.md"]
    assert merged["docs"]["guidance"] == ["x.md"]


def test_deep_merge_does_not_mutate_inputs():
    """deep_merge must not mutate either argument."""
    base = {"a": {"b": 1}}
    override = {"a": {"c": 2}}
    campaign_config.deep_merge(base, override)
    assert base == {"a": {"b": 1}}
    assert override == {"a": {"c": 2}}


# --------------------------------------------------------------------------- #
# 3. Root resolution order
# --------------------------------------------------------------------------- #

def test_root_prefers_cursor_env(tmp_path, monkeypatch):
    """CURSOR_PROJECT_DIR takes precedence over the git top-level."""
    cursor_dir = tmp_path / "cursor"
    cursor_dir.mkdir()
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CURSOR_PROJECT_DIR", str(cursor_dir))

    assert campaign_config.resolve_root() == cursor_dir.resolve()


def test_root_ignores_claude_env(tmp_path, monkeypatch):
    """The plugin runs in Cursor only, so Claude Code's variable is not read."""
    _clear_root_env(monkeypatch)
    claude_dir = tmp_path / "claude"
    claude_dir.mkdir()
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(claude_dir))

    assert campaign_config.resolve_root() == tmp_path.resolve()


def test_root_falls_back_to_git_toplevel(tmp_path, monkeypatch):
    """With no env vars, resolution falls back to the git top-level."""
    _clear_root_env(monkeypatch)
    subprocess.run(
        ["git", "init"], cwd=tmp_path, check=True, capture_output=True
    )
    monkeypatch.chdir(tmp_path)

    assert campaign_config.resolve_root() == tmp_path.resolve()


def test_root_is_none_without_env_or_git(tmp_path, monkeypatch):
    """Outside git and without env vars, resolution reports no root."""
    _clear_root_env(monkeypatch)
    # A bare temp dir with no .git and no parent repo.
    monkeypatch.chdir(tmp_path)
    # Guard: ensure this dir is genuinely not inside a git work tree.
    probe = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    if probe.returncode == 0:
        pytest.skip("temp dir unexpectedly inside a git repo")

    assert campaign_config.resolve_root() is None


def test_load_config_uses_resolved_root(tmp_path, monkeypatch):
    """When root is not passed, load_config resolves it (CURSOR_PROJECT_DIR)."""
    _write_config(tmp_path, {"campaignRoot": "resolved/root"})
    monkeypatch.setenv("CURSOR_PROJECT_DIR", str(tmp_path))

    config = campaign_config.load_config()
    assert config["campaignRoot"] == "resolved/root"


# --------------------------------------------------------------------------- #
# 4. Malformed JSON
# --------------------------------------------------------------------------- #

def test_malformed_json_falls_back_to_defaults_with_warning(tmp_path, capsys):
    """Invalid JSON is ignored: defaults are used and a warning is emitted."""
    _write_config(tmp_path, "{ this is not valid json ]")

    config = campaign_config.load_config(root=tmp_path)

    assert config == campaign_config.DEFAULTS
    captured = capsys.readouterr()
    assert "warning" in captured.err.lower()


def test_non_object_json_falls_back_to_defaults_with_warning(tmp_path, capsys):
    """A JSON value that is not an object also falls back to defaults."""
    _write_config(tmp_path, "[1, 2, 3]")

    config = campaign_config.load_config(root=tmp_path)

    assert config == campaign_config.DEFAULTS
    captured = capsys.readouterr()
    assert "warning" in captured.err.lower()


def test_missing_config_file_is_silent(tmp_path, capsys):
    """A missing config file is normal and must NOT emit a warning."""
    config = campaign_config.load_config(root=tmp_path)

    assert config == campaign_config.DEFAULTS
    captured = capsys.readouterr()
    assert captured.err == ""


# --------------------------------------------------------------------------- #
# 5. Typed accessors (CampaignConfig)
# --------------------------------------------------------------------------- #

def test_campaign_config_typed_accessors_expose_defaults(tmp_path):
    """CampaignConfig exposes typed accessors backed by the merged config."""
    config = campaign_config.CampaignConfig.load(root=tmp_path)

    assert config.campaign_root == ".agents/work/items/dart-to-typescript"
    assert config.default_branch == "master"
    assert config.campaign_prefix == "integration/dart-to-ts/"
    assert config.continue_max_attempts == 3


def test_campaign_config_typed_accessors_reflect_overrides(tmp_path):
    """Typed accessors reflect values from an override file."""
    _write_config(tmp_path, {"branches": {"defaultBranch": "main"}})

    config = campaign_config.CampaignConfig.load(root=tmp_path)
    assert config.default_branch == "main"
    # Unset sibling still defaults.
    assert config.campaign_prefix == "integration/dart-to-ts/"


# --------------------------------------------------------------------------- #
# 6. prBase derivation
# --------------------------------------------------------------------------- #

def test_pr_base_defaults_to_default_branch(tmp_path):
    """With no contract file, prBase equals the default branch."""
    config = campaign_config.CampaignConfig.load(root=tmp_path)
    assert config.pr_base == "master"
    assert config.pr_base == config.default_branch


def test_pr_base_follows_overridden_default_branch(tmp_path):
    """Overriding defaultBranch alone moves prBase with it.

    This is the safety property behind the wrong-base defect: a repo that renames
    its protected branch must not silently keep targeting ``master``.
    """
    _write_config(tmp_path, {"branches": {"defaultBranch": "main"}})

    config = campaign_config.CampaignConfig.load(root=tmp_path)
    assert config.pr_base == "main"


def test_pr_base_explicit_override_wins(tmp_path):
    """An explicit prBase is kept even when defaultBranch differs."""
    _write_config(
        tmp_path,
        {"branches": {"defaultBranch": "main", "prBase": "integration/dart-to-ts-base"}},
    )

    config = campaign_config.CampaignConfig.load(root=tmp_path)
    assert config.pr_base == "integration/dart-to-ts-base"
    assert config.default_branch == "main"


def test_reviewer_and_capability_accessors(tmp_path):
    """Reviewer handles default to None; capabilities default to off."""
    config = campaign_config.CampaignConfig.load(root=tmp_path)
    assert config.plan_approval_reviewer is None
    assert config.blocked_reviewer is None
    assert config.local_application_run is False
    assert config.plan_review_rounds == 3

    _write_config(
        tmp_path,
        {
            "reviewers": {"planApproval": "someone-wf", "blocked": "someone-else-wf"},
            "capabilities": {"localApplicationRun": True},
            "thresholds": {"planReviewRounds": 5},
        },
    )
    config = campaign_config.CampaignConfig.load(root=tmp_path)
    assert config.plan_approval_reviewer == "someone-wf"
    assert config.blocked_reviewer == "someone-else-wf"
    assert config.local_application_run is True
    assert config.plan_review_rounds == 5


# --------------------------------------------------------------------------- #
# 6b. The architectural question limit
# --------------------------------------------------------------------------- #

def test_the_question_limit_defaults_to_ten(tmp_path):
    """A contract that never mentions the limit gets the documented default."""
    config = campaign_config.load_config(root=tmp_path)

    assert campaign_config.question_limit(config) == 10
    assert not hasattr(campaign_config.CampaignConfig, "max_architectural_questions")


def test_a_partial_thresholds_block_keeps_the_default_limit(tmp_path):
    _write_config(tmp_path, {"thresholds": {"planReviewRounds": 5}})

    assert campaign_config.question_limit(campaign_config.load_config(root=tmp_path)) == 10


@pytest.mark.parametrize("value", [0, 1, 10, 25])
def test_the_question_limit_accepts_a_whole_number(tmp_path, value):
    """Zero is legal: the planner asks only stop-the-line questions."""
    _write_config(tmp_path, {"thresholds": {"maxArchitecturalQuestions": value}})

    assert campaign_config.question_limit(campaign_config.load_config(root=tmp_path)) == value


@pytest.mark.parametrize("value", [-1, 2.5, 10.0, True, False, "10", None, [10]])
def test_the_question_limit_refuses_anything_but_a_whole_number(tmp_path, value):
    """``True`` would compare as 1 and ``10.0`` as 10, so both are refused."""
    _write_config(tmp_path, {"thresholds": {"maxArchitecturalQuestions": value}})

    with pytest.raises(ValueError, match="maxArchitecturalQuestions is"):
        campaign_config.question_limit(campaign_config.load_config(root=tmp_path))


def test_an_unmerged_contract_without_the_limit_gets_the_default():
    assert campaign_config.question_limit({}) == 10
    assert campaign_config.question_limit({"thresholds": {}}) == 10


def test_the_question_limit_survives_a_thresholds_block_that_is_not_an_object():
    with pytest.raises(ValueError, match="thresholds is 10"):
        campaign_config.question_limit({"thresholds": 10})


# --------------------------------------------------------------------------- #
# 7. Unresolved placeholders
# --------------------------------------------------------------------------- #

# Real values for every placeholder the built-in defaults ship, so a test can
# start from a contract with nothing left to fill in.
FILLED = {
    "commands": {
        "setup": "make bootstrap",
        "generate": "make codegen",
        "tsCheck": "pnpm -F @acme/widgets run check",
    },
    "oracle": {"location": "browser_tests"},
}


def _filled(extra):
    return campaign_config.deep_merge(FILLED, extra)


def test_unresolved_placeholders_finds_shipped_defaults(tmp_path):
    """The built-in defaults ship placeholders for values no default can know.

    A repo that enables the plugin without writing a contract would otherwise run
    ``<setup-command>`` and fail late with a confusing shell error.

    ``commands.jsbindings`` and ``designSystem.legacy`` are not among them. Most
    repos have no bindings to build and no legacy design system to retire, so
    each defaults to nothing rather than to a placeholder that would hard-stop
    their kickoff over a value they never use.
    """
    config = campaign_config.load_config(root=tmp_path)

    assert campaign_config.unresolved_placeholders(config) == [
        "commands.setup",
        "commands.generate",
        "commands.tsCheck",
        "oracle.location",
    ]


def test_unresolved_placeholders_empty_when_contract_is_complete(tmp_path):
    """Overriding every placeholder clears the report."""
    _write_config(tmp_path, FILLED)

    config = campaign_config.load_config(root=tmp_path)
    assert campaign_config.unresolved_placeholders(config) == []


def test_unresolved_placeholders_ignores_shell_syntax(tmp_path):
    """Shell redirects and comparisons are not placeholders."""
    _write_config(
        tmp_path,
        _filled(
            {
                "commands": {
                    "jsbindings": "make jsbindings 2>&1",
                    "tsCheck": "sh -c 'check < input.txt'",
                    "analyze": "test $a -lt $b && echo 1<2",
                }
            }
        ),
    )

    config = campaign_config.load_config(root=tmp_path)
    assert campaign_config.unresolved_placeholders(config) == []


def test_unresolved_placeholders_scans_list_values(tmp_path):
    """List values, such as the document lists, are scanned too."""
    _write_config(
        tmp_path,
        _filled({"docs": {"architecture": ["ARCHITECTURE.md", "<ts-root>/ARCH.md"]}}),
    )

    config = campaign_config.load_config(root=tmp_path)
    assert campaign_config.unresolved_placeholders(config) == ["docs.architecture"]


def test_unresolved_placeholders_scans_guidance(tmp_path):
    """A guidance entry left as a placeholder stops a campaign like any other."""
    _write_config(tmp_path, _filled({"docs": {"guidance": ["<team>/guidance.md"]}}))

    config = campaign_config.load_config(root=tmp_path)
    assert campaign_config.unresolved_placeholders(config) == ["docs.guidance"]


# --------------------------------------------------------------------------- #
# 8. Reviewers
# --------------------------------------------------------------------------- #

def test_reviewers_default_to_the_person_who_starts_the_campaign(tmp_path):
    """Null is a usable value: the campaign asks whoever started it."""
    config = campaign_config.load_config(root=tmp_path)

    assert campaign_config.invalid_reviewers(config) == []
    assert campaign_config.CampaignConfig(config).plan_approval_reviewer is None
    assert campaign_config.CampaignConfig(config).blocked_reviewer is None


def test_reviewer_handles_are_valid(tmp_path):
    _write_config(
        tmp_path,
        {"reviewers": {"planApproval": "someone-wf", "blocked": "someone-else-wf"}},
    )

    config = campaign_config.load_config(root=tmp_path)
    assert campaign_config.invalid_reviewers(config) == []


def test_a_blank_reviewer_means_the_person_who_starts_the_campaign(tmp_path):
    _write_config(
        tmp_path, {"reviewers": {"planApproval": "   ", "blocked": "someone-wf"}}
    )

    config = campaign_config.CampaignConfig.load(root=tmp_path)
    assert campaign_config.invalid_reviewers(config.data) == []
    assert config.plan_approval_reviewer is None
    assert config.blocked_reviewer == "someone-wf"


@pytest.mark.parametrize("value", [5, True, ["someone-wf"], {"login": "someone-wf"}])
def test_a_reviewer_that_cannot_be_a_handle_is_invalid(tmp_path, value):
    _write_config(tmp_path, {"reviewers": {"planApproval": value}})

    config = campaign_config.load_config(root=tmp_path)
    assert campaign_config.invalid_reviewers(config) == ["reviewers.planApproval"]


def test_a_reviewers_block_that_is_not_an_object_is_invalid(tmp_path):
    _write_config(tmp_path, {"reviewers": "someone-wf"})

    config = campaign_config.load_config(root=tmp_path)
    assert campaign_config.invalid_reviewers(config) == ["reviewers"]


# --------------------------------------------------------------------------- #
# 9. Effective-value report
# --------------------------------------------------------------------------- #

def _sources(root):
    return {key.path: key for key in campaign_config.effective(root=root)}


def test_effective_marks_defaults_and_overrides(tmp_path):
    """Every key reports its value and whether it came from the contract."""
    _write_config(tmp_path, {"branches": {"defaultBranch": "main"}})

    keys = _sources(tmp_path)

    assert keys["branches.defaultBranch"].value == "main"
    assert keys["branches.defaultBranch"].source == "override"
    assert keys["branches.campaignPrefix"].value == "integration/dart-to-ts/"
    assert keys["branches.campaignPrefix"].source == "default"


def test_effective_marks_derived_pr_base(tmp_path):
    """An underived prBase reports as derived, not as a default or an override."""
    _write_config(tmp_path, {"branches": {"defaultBranch": "main"}})
    assert _sources(tmp_path)["branches.prBase"].source == "derived"

    _write_config(tmp_path, {"branches": {"prBase": "main"}})
    assert _sources(tmp_path)["branches.prBase"].source == "override"


def test_effective_covers_every_default_key(tmp_path):
    """The report is complete: no contract key is invisible to the user."""
    keys = _sources(tmp_path)

    assert "commands.tsCheck" in keys
    assert "reviewers.planApproval" in keys
    assert "capabilities.localApplicationRun" in keys
    assert "docs.architecture" in keys
    assert keys["docs.architecture"].value == []
    assert "docs.guidance" in keys
    assert keys["docs.guidance"].value == []


# --------------------------------------------------------------------------- #
# 10. The docs block
# --------------------------------------------------------------------------- #

def test_docs_accessors_expose_both_lists(tmp_path):
    """The typed accessors read the docs block."""
    _write_config(
        tmp_path,
        {"docs": {"architecture": ["ARCH.md"], "guidance": ["guidance/how-we-work.md"]}},
    )

    config = campaign_config.CampaignConfig.load(root=tmp_path)
    assert config.architecture_docs == ["ARCH.md"]
    assert config.guidance_docs == ["guidance/how-we-work.md"]


def test_guidance_is_empty_by_default(tmp_path):
    """A repo that configures no guidance gets an empty list, not a guess."""
    config = campaign_config.CampaignConfig.load(root=tmp_path)
    assert config.guidance_docs == []


def test_architecture_is_empty_by_default(tmp_path):
    """Kickoff proposes the list, so the default guesses no file names."""
    config = campaign_config.CampaignConfig.load(root=tmp_path)
    assert config.architecture_docs == []


def test_the_former_architecture_spelling_is_no_longer_read(tmp_path):
    _write_config(tmp_path, {"candidates": {"architectureDocs": ["OLD.md"]}})

    config = campaign_config.load_config(root=tmp_path)

    assert config["docs"]["architecture"] == []
    assert "candidates" not in config


# --------------------------------------------------------------------------- #
# 11. Removed keys
# --------------------------------------------------------------------------- #

# A contract written for plugin 0.5.x, which may still set every key that
# plugin 0.6.0 removed.
REMOVED_CONTRACT = {
    "branches": {
        "defaultBranch": "main",
        "cloudPrefix": "agent/",
        "cloudPattern": "^agent/",
    },
    "thresholds": {"loopLimit": 9, "continueMaxAttempts": 4},
    "gitNamespace": "custom-namespace",
    "candidates": {"enumerate": "find . -name pubspec.yaml", "index": "CANDIDATES.md"},
}


def test_removed_keys_are_dropped_from_the_merged_contract(tmp_path):
    _write_config(tmp_path, REMOVED_CONTRACT)

    config = campaign_config.load_config(root=tmp_path)

    assert config["branches"] == {
        "defaultBranch": "main",
        "campaignPrefix": "integration/dart-to-ts/",
        "prBase": "main",
    }
    assert config["thresholds"] == {
        "continueMaxAttempts": 4,
        "planReviewRounds": 3,
        "maxArchitecturalQuestions": 10,
    }
    assert "gitNamespace" not in config
    assert "candidates" not in config


def test_effective_does_not_list_removed_keys(tmp_path):
    """The kickoff readback must not present a setting that does nothing."""
    _write_config(tmp_path, REMOVED_CONTRACT)

    paths = set(_sources(tmp_path))

    assert "branches.cloudPrefix" not in paths
    assert "branches.cloudPattern" not in paths
    assert "thresholds.loopLimit" not in paths
    assert not any(path.startswith(("gitNamespace", "candidates")) for path in paths)


def test_removed_keys_names_each_one_the_contract_sets():
    assert campaign_config.removed_keys(REMOVED_CONTRACT) == [
        "branches.cloudPrefix",
        "branches.cloudPattern",
        "thresholds.loopLimit",
        "gitNamespace",
        "candidates.enumerate",
        "candidates.index",
    ]


def test_removed_keys_reports_an_empty_removed_block():
    assert campaign_config.removed_keys({"candidates": {}}) == ["candidates"]


def test_removed_keys_is_empty_for_a_current_contract():
    assert campaign_config.removed_keys({"branches": {"defaultBranch": "main"}}) == []


# --------------------------------------------------------------------------- #
# 12. Expanding document entries
# --------------------------------------------------------------------------- #

def test_expand_doc_paths_passes_file_entries_through(tmp_path):
    """A file entry expands to itself."""
    (tmp_path / "ARCHITECTURE.md").write_text("#", encoding="utf-8")

    assert campaign_config.expand_doc_paths(tmp_path, ["ARCHITECTURE.md"]) == [
        "ARCHITECTURE.md"
    ]


def test_expand_doc_paths_expands_a_directory_in_sorted_order(tmp_path):
    """A directory entry expands to its markdown children, sorted."""
    guidance = tmp_path / "guidance"
    guidance.mkdir()
    for name in ("state.md", "interop.md", "ui.md"):
        (guidance / name).write_text("#", encoding="utf-8")
    (guidance / "notes.txt").write_text("ignored", encoding="utf-8")

    assert campaign_config.expand_doc_paths(tmp_path, ["guidance"]) == [
        "guidance/interop.md",
        "guidance/state.md",
        "guidance/ui.md",
    ]


def test_expand_doc_paths_is_not_recursive(tmp_path):
    """What the agent reads stays predictable from a directory listing."""
    nested = tmp_path / "guidance" / "archive"
    nested.mkdir(parents=True)
    (tmp_path / "guidance" / "top.md").write_text("#", encoding="utf-8")
    (nested / "buried.md").write_text("#", encoding="utf-8")

    assert campaign_config.expand_doc_paths(tmp_path, ["guidance"]) == [
        "guidance/top.md"
    ]


def test_expand_doc_paths_keeps_a_missing_entry(tmp_path):
    """A missing entry survives expansion so a caller can report it."""
    assert campaign_config.expand_doc_paths(tmp_path, ["nope.md"]) == ["nope.md"]


def test_expand_doc_paths_tolerates_junk_entries(tmp_path):
    """Blank and non-string entries are dropped rather than crashing a kickoff."""
    assert campaign_config.expand_doc_paths(tmp_path, ["  ", "", 7, None]) == []
    assert campaign_config.expand_doc_paths(tmp_path, "not-a-list") == []


def test_expand_doc_paths_trims_a_trailing_slash(tmp_path):
    """A directory written with a trailing slash does not double it."""
    guidance = tmp_path / "guidance"
    guidance.mkdir()
    (guidance / "a.md").write_text("#", encoding="utf-8")

    assert campaign_config.expand_doc_paths(tmp_path, ["guidance/"]) == [
        "guidance/a.md"
    ]

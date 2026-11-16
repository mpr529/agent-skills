"""Tests for ``check_campaign_contract`` (the cheap contract verifier).

Written first (TDD). The verifier answers one question before a campaign starts:
is this contract usable? It never executes the configured commands, because a
build command can take minutes and the point is a fast gate at kickoff.

The ten checks are:

1. no unresolved ``<placeholder>`` values,
2. each reviewer is a GitHub handle, or null for the person who starts the
   campaign,
3. ``thresholds.maxArchitecturalQuestions`` is a whole number of 0 or more,
4. ``branches.defaultBranch`` resolves as a ref,
5. ``branches.prBase`` resolves as a ref,
6. ``campaignRoot`` exists, or its parent does,
7. ``oracle.location`` exists, or is null for a repo with no browser tests,
8. both document lists are set, and every architecture document exists,
9. every ``docs.guidance`` entry can be read, and
10. the contract sets no key that no longer does anything.

Checks 8, 9, and 10 can also warn. A warning says the contract works and something
about it will not age well, so it never changes the exit code.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import check_campaign_contract  # noqa: E402  (import after sys.path edit)

CONFIG_RELPATH = ".agents/work/campaigns/dart-to-typescript/config.json"

# A contract with every check satisfied, used as the baseline that individual
# tests break one key at a time.
COMPLETE = {
    "branches": {"defaultBranch": "master"},
    "reviewers": {"planApproval": "someone-wf", "blocked": "someone-else-wf"},
    "commands": {
        "setup": "make bootstrap",
        "generate": "make codegen",
        "jsbindings": "make jsbindings",
        "tsCheck": "pnpm -F @acme/widgets run check",
    },
    "docs": {"architecture": [], "guidance": []},
    "oracle": {"kind": "puppeteer", "location": "dart_functional"},
}


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout.strip()


def _repo(tmp_path: Path, config=COMPLETE) -> Path:
    """Build a git repo on ``master`` holding the campaign root and the oracle."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "--initial-branch=master")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")

    (root / ".agents/work/items/dart-to-typescript").mkdir(parents=True)
    (root / ".agents/work/items/dart-to-typescript/.keep").write_text("")
    (root / "dart_functional").mkdir()
    (root / "dart_functional/.keep").write_text("")

    if config is not None:
        path = root / CONFIG_RELPATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(config), encoding="utf-8")

    _git(root, "add", "-A")
    _git(root, "commit", "-m", "init")
    return root


def _merge(overrides) -> dict:
    """Deep-ish merge of ``overrides`` onto COMPLETE, one level of nesting."""
    merged = {key: dict(value) for key, value in COMPLETE.items()}
    for key, value in overrides.items():
        if isinstance(value, dict):
            merged.setdefault(key, {}).update(value)
        else:
            merged[key] = value
    return merged


def _failures(root: Path) -> list:
    return [check for check in check_campaign_contract.run_checks(root) if not check.ok]


def _check(root: Path, name: str):
    return next(c for c in check_campaign_contract.run_checks(root) if c.name == name)


# --------------------------------------------------------------------------- #
# A complete contract
# --------------------------------------------------------------------------- #

def test_complete_contract_passes_every_check(tmp_path):
    root = _repo(tmp_path)
    checks = check_campaign_contract.run_checks(root)

    assert len(checks) == 10
    assert all(check.ok for check in checks), [c.detail for c in checks if not c.ok]
    assert not any(check.warn for check in checks)


def test_complete_contract_exits_zero(tmp_path, capsys):
    root = _repo(tmp_path)
    assert check_campaign_contract.main([str(root)]) == 0


# --------------------------------------------------------------------------- #
# 1. Placeholders
# --------------------------------------------------------------------------- #

def test_no_contract_file_reports_placeholders_but_not_reviewers(tmp_path):
    """The built-in defaults alone are not a usable contract, but who reviews is."""
    root = _repo(tmp_path, config=None)
    names = {check.name for check in _failures(root)}

    assert "placeholders" in names
    assert "reviewers" not in names


def test_placeholder_failure_names_every_key(tmp_path):
    root = _repo(tmp_path, _merge({"commands": {"tsCheck": "pnpm -F <ts-package> run check"}}))
    failure = next(c for c in _failures(root) if c.name == "placeholders")

    assert "commands.tsCheck" in failure.detail
    assert failure.action


# --------------------------------------------------------------------------- #
# 2. Reviewers
# --------------------------------------------------------------------------- #

def test_null_reviewers_pass_and_say_who_is_asked(tmp_path):
    root = _repo(tmp_path, _merge({"reviewers": {"planApproval": None, "blocked": None}}))
    check = _check(root, "reviewers")

    assert check.ok and not check.warn
    assert check.detail == (
        "plan approval and blockers go to the person who starts each campaign"
    )


def test_set_reviewers_pass_and_name_each_destination(tmp_path):
    check = _check(_repo(tmp_path), "reviewers")
    assert check.detail == "plan approval goes to someone-wf; blockers go to someone-else-wf"

    (tmp_path / "one").mkdir()
    root = _repo(tmp_path / "one", _merge({"reviewers": {"planApproval": None}}))
    check = _check(root, "reviewers")
    assert check.ok
    assert check.detail == (
        "plan approval goes to the person who starts each campaign; blockers go "
        "to someone-else-wf"
    )


def test_a_reviewer_that_is_not_a_handle_fails_and_names_the_key(tmp_path):
    root = _repo(tmp_path, _merge({"reviewers": {"planApproval": 42}}))
    failure = next(c for c in _failures(root) if c.name == "reviewers")

    assert "reviewers.planApproval" in failure.detail
    assert "reviewers.blocked" not in failure.detail
    assert "null" in failure.action


# --------------------------------------------------------------------------- #
# 3. The architectural question limit
# --------------------------------------------------------------------------- #

def test_the_default_question_limit_passes_and_says_what_it_means(tmp_path):
    check = _check(_repo(tmp_path), "questionLimit")

    assert check.ok and not check.warn
    assert "at most 10 architectural questions" in check.detail


def test_a_question_limit_of_zero_passes(tmp_path):
    """Zero is a choice, not a mistake: only stop-the-line questions are asked."""
    root = _repo(tmp_path, _merge({"thresholds": {"maxArchitecturalQuestions": 0}}))
    check = _check(root, "questionLimit")

    assert check.ok and not check.warn
    assert "asks only stop-the-line questions" in check.detail


@pytest.mark.parametrize("value", [-1, 2.5, True, "10", None])
def test_a_question_limit_that_is_not_a_whole_number_fails(tmp_path, value):
    root = _repo(tmp_path, _merge({"thresholds": {"maxArchitecturalQuestions": value}}))
    failures = _failures(root)

    assert [check.name for check in failures] == ["questionLimit"]
    assert "maxArchitecturalQuestions" in failures[0].detail
    assert failures[0].action
    assert check_campaign_contract.main([str(root)]) == 1


# --------------------------------------------------------------------------- #
# 4 and 5. Branch refs
# --------------------------------------------------------------------------- #

def test_unknown_default_branch_fails(tmp_path):
    root = _repo(tmp_path, _merge({"branches": {"defaultBranch": "trunk"}}))
    names = {check.name for check in _failures(root)}

    # prBase follows defaultBranch, so an unknown default breaks both.
    assert names == {"defaultBranch", "prBase"}


def test_unknown_pr_base_fails_alone(tmp_path):
    root = _repo(tmp_path, _merge({"branches": {"prBase": "integration/nope"}}))
    failures = _failures(root)

    assert [check.name for check in failures] == ["prBase"]
    assert "integration/nope" in failures[0].detail


def test_remote_tracking_branch_counts_as_resolvable(tmp_path):
    """A base that exists only as origin/<ref> is still a usable target."""
    root = _repo(tmp_path, _merge({"branches": {"prBase": "release"}}))
    head = _git(root, "rev-parse", "HEAD")
    ref = root / ".git/refs/remotes/origin/release"
    ref.parent.mkdir(parents=True, exist_ok=True)
    ref.write_text(head + "\n", encoding="utf-8")

    assert _failures(root) == []


# --------------------------------------------------------------------------- #
# 6 and 7. Paths
# --------------------------------------------------------------------------- #

def test_missing_campaign_root_parent_fails(tmp_path):
    root = _repo(tmp_path, _merge({"campaignRoot": "nowhere/near/here"}))
    failure = next(c for c in _failures(root) if c.name == "campaignRoot")

    assert "nowhere/near/here" in failure.detail


def test_campaign_root_passes_when_only_the_parent_exists(tmp_path):
    """A first campaign has not created the slug directory yet."""
    root = _repo(tmp_path, _merge({"campaignRoot": ".agents/work/items/other"}))
    assert [c.name for c in _failures(root)] == []


def test_missing_oracle_location_fails(tmp_path):
    root = _repo(tmp_path, _merge({"oracle": {"location": "no_such_package"}}))
    failure = next(c for c in _failures(root) if c.name == "oracle")

    assert "no_such_package" in failure.detail


def test_nested_oracle_location_is_found(tmp_path):
    """The oracle may be a package name nested anywhere in the tree."""
    root = _repo(tmp_path, _merge({"oracle": {"location": "nested_functional"}}))
    nested = root / "packages/deep/nested_functional"
    nested.mkdir(parents=True)
    (nested / ".keep").write_text("")
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "add nested oracle")

    assert [c.name for c in _failures(root)] == []


def test_a_null_oracle_passes_with_a_note(tmp_path):
    """A repo with no browser tests says so. Planning asks how to cover the gap."""
    root = _repo(tmp_path, _merge({"oracle": {"location": None}}))
    check = _check(root, "oracle")

    assert check.ok and not check.warn
    assert "no browser tests" in check.detail


def test_a_placeholder_oracle_is_left_to_the_placeholders_check(tmp_path):
    """One unset value is one failure, not two."""
    root = _repo(tmp_path, _merge({"oracle": {"location": "<browser-test-location>"}}))

    assert [check.name for check in _failures(root)] == ["placeholders"]
    assert _check(root, "oracle").detail.startswith("skipped")


@pytest.mark.parametrize("location", ["", "   "])
def test_a_blank_oracle_fails(tmp_path, location):
    root = _repo(tmp_path, _merge({"oracle": {"location": location}}))

    assert [check.name for check in _failures(root)] == ["oracle"]


# --------------------------------------------------------------------------- #
# 8. Document lists
# --------------------------------------------------------------------------- #

def _without_docs() -> dict:
    contract = _merge({})
    del contract["docs"]
    return contract


def test_docs_warns_when_the_contract_sets_neither_list(tmp_path):
    """Kickoff still has documents to propose, which is not a failure."""
    root = _repo(tmp_path, _without_docs())
    check = _check(root, "docs")

    assert check.ok and check.warn
    assert "docs.architecture" in check.detail
    assert "docs.guidance" in check.detail
    assert check_campaign_contract.main([str(root)]) == 0


def test_docs_names_only_the_list_left_unset(tmp_path):
    contract = _without_docs()
    contract["docs"] = {"guidance": []}
    check = _check(_repo(tmp_path, contract), "docs")

    assert check.warn
    assert "docs.architecture" in check.detail
    assert "docs.guidance" not in check.detail


def test_empty_document_lists_pass_quietly(tmp_path):
    """An empty list is a recorded answer: the repo has no such documents."""
    check = _check(_repo(tmp_path), "docs")

    assert check.ok and not check.warn


def test_a_missing_architecture_document_warns(tmp_path):
    root = _repo(tmp_path, _merge({"docs": {"architecture": ["ARCHITECTURE.md"]}}))
    check = _check(root, "docs")

    assert check.ok and check.warn
    assert "ARCHITECTURE.md" in check.detail
    assert check_campaign_contract.main([str(root)]) == 0


def test_a_present_architecture_document_passes_quietly(tmp_path):
    root = _repo(tmp_path, _merge({"docs": {"architecture": ["ARCHITECTURE.md"]}}))
    (root / "ARCHITECTURE.md").write_text("# Architecture\n", encoding="utf-8")

    check = _check(root, "docs")
    assert check.ok and not check.warn


def test_architecture_written_as_a_string_warns(tmp_path):
    root = _repo(tmp_path, _merge({"docs": {"architecture": "ARCHITECTURE.md"}}))
    check = _check(root, "docs")

    assert check.warn
    assert "must be a list" in check.detail


# --------------------------------------------------------------------------- #
# Reporting and exit codes
# --------------------------------------------------------------------------- #

def test_failure_exits_one_and_explains_in_plain_language(tmp_path, capsys):
    root = _repo(tmp_path, _merge({"commands": {"tsCheck": "pnpm -F <ts-package> run check"}}))

    assert check_campaign_contract.main([str(root)]) == 1

    output = capsys.readouterr().out
    assert "commands.tsCheck" in output
    # The report tells the reader what to do, not just what is wrong.
    assert "Add" in output or "Set" in output


def test_json_report_shape(tmp_path, capsys):
    root = _repo(tmp_path, _merge({"reviewers": {"blocked": ["someone-else-wf"]}}))

    assert check_campaign_contract.main([str(root), "--json"]) == 1

    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is False
    assert len(report["checks"]) == 10
    failed = [check for check in report["checks"] if not check["ok"]]
    assert [check["name"] for check in failed] == ["reviewers"]
    assert failed[0]["action"]


def test_json_report_is_ok_for_a_complete_contract(tmp_path, capsys):
    root = _repo(tmp_path)

    assert check_campaign_contract.main([str(root), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


def test_json_report_lists_every_effective_value_and_its_source(tmp_path, capsys):
    """The kickoff reads the contract back to its author from this list."""
    root = _repo(tmp_path)

    check_campaign_contract.main([str(root), "--json"])
    effective = {
        item["path"]: item for item in json.loads(capsys.readouterr().out)["effective"]
    }

    assert effective["branches.defaultBranch"] == {
        "path": "branches.defaultBranch",
        "value": "master",
        "source": "override",
    }
    assert effective["branches.prBase"]["source"] == "derived"
    assert effective["commands.analyze"]["source"] == "default"
    assert "gitNamespace" not in effective


def test_a_contract_that_relied_on_the_old_defaults_stops_on_placeholders(tmp_path):
    """A 0.5.x contract that never set these values fails once, naming each."""
    old = {
        "branches": {"defaultBranch": "master", "cloudPrefix": "cursor/"},
        "reviewers": {"planApproval": "someone-wf", "blocked": "someone-else-wf"},
        "commands": {"tsCheck": "pnpm -F @acme/widgets run check"},
    }
    root = _repo(tmp_path, old)
    failures = _failures(root)

    assert [check.name for check in failures] == ["placeholders"]
    for key in ("commands.setup", "commands.generate", "oracle.location"):
        assert key in failures[0].detail
    assert _check(root, "removedKeys").warn


# --------------------------------------------------------------------------- #
# 9. Guidance documents
# --------------------------------------------------------------------------- #

def _with_guidance(tmp_path: Path, entries, files=()) -> Path:
    """Build a repo whose contract points docs.guidance at ``entries``."""
    root = _repo(tmp_path, _merge({"docs": {"guidance": list(entries)}}))
    for relative in files:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# guidance\n", encoding="utf-8")
    return root


def test_no_guidance_configured_is_normal(tmp_path):
    """The feature is optional, so an empty list must be quiet."""
    check = _check(_repo(tmp_path), "guidance")

    assert check.ok and not check.warn
    assert check.action == ""


def test_configured_guidance_file_passes(tmp_path):
    root = _with_guidance(tmp_path, ["guidance/how-we-migrate.md"], ["guidance/how-we-migrate.md"])
    check = _check(root, "guidance")

    assert check.ok and not check.warn
    assert "1 guidance file" in check.detail


def test_missing_guidance_file_fails_and_names_it(tmp_path):
    """Unlike an architecture doc, a guidance doc is never silently skipped."""
    root = _with_guidance(tmp_path, ["guidance/absent.md"])
    check = _check(root, "guidance")

    assert not check.ok
    assert "guidance/absent.md" in check.detail
    assert check_campaign_contract.main([str(root)]) == 1


def test_guidance_directory_expands(tmp_path):
    root = _with_guidance(
        tmp_path, ["guidance"], ["guidance/interop.md", "guidance/state.md"]
    )
    check = _check(root, "guidance")

    assert check.ok
    assert "2 guidance file" in check.detail


def test_guidance_written_as_a_string_fails(tmp_path):
    """A string would be read one character at a time, as a list of paths."""
    root = _repo(tmp_path, _merge({"docs": {"guidance": "guidance/how-we-migrate.md"}}))
    check = _check(root, "guidance")

    assert not check.ok
    assert "must be a list" in check.detail


def test_empty_guidance_directory_fails(tmp_path):
    root = _with_guidance(tmp_path, ["guidance"], ["guidance/notes.txt"])
    check = _check(root, "guidance")

    assert not check.ok
    assert "no .md files inside" in check.detail


def test_guidance_soft_cap_warns_without_failing(tmp_path):
    """Past the cap the always-read design stops being a good trade."""
    names = ["guidance/doc{0}.md".format(index) for index in range(11)]
    root = _with_guidance(tmp_path, ["guidance"], names)
    check = _check(root, "guidance")

    assert check.ok
    assert check.warn
    assert "11 guidance files" in check.detail
    assert check_campaign_contract.main([str(root)]) == 0


def test_guidance_at_the_cap_does_not_warn(tmp_path):
    names = ["guidance/doc{0}.md".format(index) for index in range(10)]
    root = _with_guidance(tmp_path, ["guidance"], names)

    assert not _check(root, "guidance").warn


# --------------------------------------------------------------------------- #
# 10. Removed keys
# --------------------------------------------------------------------------- #

def test_removed_keys_warn_and_name_each_one(tmp_path):
    """A 0.5.x contract still works, so a key that does nothing only warns."""
    root = _repo(
        tmp_path,
        _merge(
            {
                "branches": {"cloudPrefix": "agent/"},
                "thresholds": {"loopLimit": 9},
                "gitNamespace": "custom-namespace",
            }
        ),
    )
    check = _check(root, "removedKeys")

    assert check.ok and check.warn
    for key in ("branches.cloudPrefix", "thresholds.loopLimit", "gitNamespace"):
        assert key in check.detail
    assert "no effect" in check.detail
    assert check_campaign_contract.main([str(root)]) == 0


def test_the_former_architecture_list_says_where_to_move_it(tmp_path):
    root = _repo(tmp_path, _merge({"candidates": {"architectureDocs": ["OLD.md"]}}))
    check = _check(root, "removedKeys")

    assert check.warn
    assert "candidates.architectureDocs" in check.detail
    assert "docs.architecture" in check.action


def test_a_current_contract_sets_no_removed_keys(tmp_path):
    check = _check(_repo(tmp_path), "removedKeys")

    assert check.ok and not check.warn


# --------------------------------------------------------------------------- #
# Warnings in the report
# --------------------------------------------------------------------------- #

def test_report_marks_a_warning_distinctly(tmp_path, capsys):
    root = _repo(tmp_path, _merge({"candidates": {"architectureDocs": ["OLD.md"]}}))

    assert check_campaign_contract.main([str(root)]) == 0

    output = capsys.readouterr().out
    assert "warn" in output
    assert "None of them stops a campaign." in output

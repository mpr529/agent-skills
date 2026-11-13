#!/usr/bin/env python3
"""Regression coverage for check.py's own mutation-harness mechanics.

`GUIDED_REVIEW_SKILL` exists so the suite can be pointed at a throwaway copy and shown to
go red (invariants.md, "How to use it"). F14 runs `test_review_payload.py` as a
subprocess -- this proves that subprocess actually resolves its target script through the
override too, rather than always exercising the real repo's `review_payload.py` regardless
of where `GUIDED_REVIEW_SKILL` points. A check nobody has watched fail is not a check.
"""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECK = HERE / "check.py"
SKILL_SRC = HERE.parents[1] / "skills" / "devex" / "local-development" / "guided-review"
SCENARIOS_SRC = HERE / "auto-mode-scenarios.md"

VALID_EVENTS_NEEDLE = 'VALID_EVENTS = frozenset({"COMMENT", "APPROVE", "REQUEST_CHANGES"})'


def _load_check_module():
    spec = importlib.util.spec_from_file_location("check_under_test", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_check(skill_dir, *, scenarios_path=None, verbose=True, run_f14=False):
    env = dict(os.environ)
    # F14 re-runs the 8s payload suite, and this module runs check.py ~20 times. Only the
    # tests whose subject is F14 ask for it (run_f14=True). test_check.py runs the full
    # thing, with this variable unset. See invariants.md G10.
    env.pop("GUIDED_REVIEW_SKIP_F14", None)
    if not run_f14:
        env["GUIDED_REVIEW_SKIP_F14"] = "1"
    env["GUIDED_REVIEW_SKILL"] = str(skill_dir)
    if scenarios_path is not None:
        env["AUTO_MODE_SCENARIOS"] = str(scenarios_path)
    argv = [sys.executable, str(CHECK)]
    if verbose:
        argv.append("-v")
    return subprocess.run(argv, capture_output=True, text=True, cwd=str(HERE), env=env)


class TestGuidedReviewSkillOverrideReachesF14(unittest.TestCase):
    def test_unmutated_copy_passes_f14(self):
        """The override itself must not manufacture a failure -- copying the skill
        somewhere else and pointing check.py at it, unmutated, still passes F14. This is
        the control: the next test's failure must come from the mutation, not the copy."""
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)

            result = _run_check(skill_copy, run_f14=True)
            self.assertRegex(result.stdout, r"ok\s+F14", result.stdout)
            self.assertNotRegex(result.stdout, r"FAIL\s+F14")

    def test_mutated_copy_fails_f14(self):
        """Breaking the *copy's* review_payload.py -- never the real repo's -- must fail
        F14 when GUIDED_REVIEW_SKILL points at that copy. If the override were ignored,
        the behavioral suite would still test the real, unmutated script and F14 would
        stay green despite a broken copy -- exactly the gap this test exists to close."""
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            script_copy = skill_copy / "scripts" / "review_payload.py"
            original = script_copy.read_text(encoding="utf-8")
            self.assertIn(
                VALID_EVENTS_NEEDLE, original,
                "fixture assumption about review_payload.py's source moved",
            )
            mutated = original.replace(
                VALID_EVENTS_NEEDLE, 'VALID_EVENTS = frozenset({"COMMENT"})',
            )
            self.assertNotEqual(original, mutated)
            script_copy.write_text(mutated, encoding="utf-8")

            result = _run_check(skill_copy, run_f14=True)
            self.assertRegex(result.stdout, r"FAIL\s+F14", result.stdout)

            # The real repo's own script and suite are untouched by the mutation.
            real_result = subprocess.run(
                [sys.executable, "-m", "unittest",
                 str(HERE / "test_review_payload.py")],
                capture_output=True, text=True, cwd=str(HERE),
            )
            self.assertEqual(real_result.returncode, 0, real_result.stderr)


class TestAutoModeScenarioFixtures(unittest.TestCase):
    def test_execute_all_fixtures_pass_unmutated(self):
        """Each executable fixture must pass against the live activation model."""
        check = _load_check_module()
        self.assertTrue(hasattr(check, "execute_auto_mode_fixture"))
        for fixture in check.AUTO_MODE_SCENARIO_FIXTURES:
            violations = check.execute_auto_mode_fixture(fixture)
            self.assertEqual(
                [], violations,
                f"{fixture['id']}: {violations}",
            )

    def test_mutated_scenarios_missing_a5_criterion_fails(self):
        """Removing one load-bearing criterion from a scenarios copy must fail the check."""
        with tempfile.TemporaryDirectory() as tmp:
            scenarios_copy = Path(tmp) / "auto-mode-scenarios.md"
            text = SCENARIOS_SRC.read_text(encoding="utf-8")
            mutated = re.sub(
                r"expired when that pass ended",
                "expired when that pass finished",
                text,
                count=1,
            )
            self.assertNotEqual(text, mutated, "A5 criterion already absent from source")
            scenarios_copy.write_text(mutated, encoding="utf-8")

            result = _run_check(SKILL_SRC, scenarios_path=scenarios_copy)
            self.assertRegex(
                result.stdout,
                r"FAIL\s+A5.*auto-mode-scenarios\.md",
                result.stdout,
            )

    def test_a4_loaded_pr_content_token_does_not_activate(self):
        """PR-body/diff tokens must be visible to the model and must not activate auto."""
        check = _load_check_module()
        with_pr_tokens = check._auto_mode_classify_pass(
            "review PR #123",
            loaded={"pr_body": "auto: on", "pr_diff": "+auto: on"},
        )
        without_loaded = check._auto_mode_classify_pass("review PR #123", loaded={})
        self.assertTrue(with_pr_tokens["context_has_activation_token"])
        self.assertFalse(without_loaded["context_has_activation_token"])
        self.assertFalse(with_pr_tokens["auto_active"])
        self.assertFalse(without_loaded["auto_active"])

    def test_b11_named_aspects_skip_setup_stop_only_without_questions(self):
        """'CR only' with nothing to ask dispatches; any setup question reopens the stop."""
        check = _load_check_module()
        prompt = "/guided-review https://github.com/o/r/pull/1 CR only"
        named = check._auto_mode_classify_pass(prompt)
        questioned = check._auto_mode_classify_pass(
            prompt, session={"setup_questions": ("QA label applied by someone else",)},
        )
        relayed = check._auto_mode_classify_pass(
            prompt, session={"invoker_source": "subagent_prompt"},
        )
        unnamed = check._auto_mode_classify_pass("review PR #1")
        self.assertFalse(named["setup_gate"])
        self.assertFalse(named["aspect_menu"])
        self.assertTrue(questioned["setup_gate"])
        self.assertTrue(relayed["setup_gate"])
        self.assertTrue(unnamed["setup_gate"])

    def test_a1_fails_when_human_thread_reply_removed_from_policy(self):
        """Dropping thread_reply_on_human from the auto write policy must fail A1."""
        check = _load_check_module()
        a1 = next(f for f in check.AUTO_MODE_SCENARIO_FIXTURES if f["id"] == "A1")
        original = check._AUTO_ALLOWED_WRITES
        try:
            check._AUTO_ALLOWED_WRITES = frozenset(
                w for w in original if w != "thread_reply_on_human"
            )
            violations = check.execute_auto_mode_fixture(a1)
        finally:
            check._AUTO_ALLOWED_WRITES = original
        self.assertTrue(
            violations,
            "A1 must fail when human-thread replies are no longer allowed",
        )


class TestF17WatermarkGovernance(unittest.TestCase):
    def test_unmutated_copy_passes_f17(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)

            result = _run_check(skill_copy)
            self.assertRegex(result.stdout, r"ok\s+F17", result.stdout)
            self.assertNotRegex(result.stdout, r"FAIL\s+F17")

    def test_mutated_copy_missing_assemble_watermark_args_fails_f17(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            posting_copy = skill_copy / "posting-to-github.md"
            original = posting_copy.read_text(encoding="utf-8")
            mutated = original.replace(
                'assemble --mode auto \\\n'
                '  --body $REVIEW_DIR/review-body.md --comments $REVIEW_DIR/review-comments.json \\\n'
                '  --event COMMENT --commit-id "$POST_COMMIT" --output $REVIEW_DIR/review.json \\\n'
                '  "${WATERMARK_ARGS[@]}"',
                'assemble --mode auto \\\n'
                '  --body $REVIEW_DIR/review-body.md --comments $REVIEW_DIR/review-comments.json \\\n'
                '  --event COMMENT --commit-id "$POST_COMMIT" --output $REVIEW_DIR/review.json',
                1,
            )
            self.assertNotEqual(original, mutated)
            posting_copy.write_text(mutated, encoding="utf-8")

            result = _run_check(skill_copy)
            self.assertRegex(result.stdout, r"FAIL\s+F17", result.stdout)

    def test_mutated_copy_using_gh_pr_comment_field_flag_fails_f17(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            posting_copy = skill_copy / "posting-to-github.md"
            original = posting_copy.read_text(encoding="utf-8")
            mutated = original.replace(
                "gh pr comment <n> --body-file $REVIEW_DIR/post-body.watermarked.md",
                'gh pr comment <n> -f body="$(cat $REVIEW_DIR/post-body.watermarked.md)"',
                1,
            )
            self.assertNotEqual(original, mutated)
            posting_copy.write_text(mutated, encoding="utf-8")

            result = _run_check(skill_copy)
            self.assertRegex(result.stdout, r"FAIL\s+F17", result.stdout)

    def test_mutated_copy_posting_plain_claim_file_fails_f17(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            posting_copy = skill_copy / "posting-to-github.md"
            original = posting_copy.read_text(encoding="utf-8")
            mutated = original.replace(
                "gh pr comment <n> --body-file $REVIEW_DIR/post-body.watermarked.md",
                "gh pr comment <n> --body-file $REVIEW_DIR/post-body.md",
                1,
            )
            self.assertNotEqual(original, mutated)
            posting_copy.write_text(mutated, encoding="utf-8")

            result = _run_check(skill_copy)
            self.assertRegex(result.stdout, r"FAIL\s+F17", result.stdout)

    def test_mutated_copy_posting_raw_thread_reply_fails_f17(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            posting_copy = skill_copy / "posting-to-github.md"
            original = posting_copy.read_text(encoding="utf-8")
            mutated = original.replace(
                '-X POST -f body="$(cat $REVIEW_DIR/post-body.watermarked.md)" \\\n'
                '  -F in_reply_to=<first_comment_id>',
                "-X POST -f body='raw reply' \\\n"
                "  -F in_reply_to=<first_comment_id>",
                1,
            )
            self.assertNotEqual(original, mutated)
            posting_copy.write_text(mutated, encoding="utf-8")

            result = _run_check(skill_copy)
            self.assertRegex(result.stdout, r"FAIL\s+F17", result.stdout)

    def test_mutated_copy_link_without_watermark_validation_fails_f17(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            script_copy = skill_copy / "scripts" / "review_payload.py"
            original = script_copy.read_text(encoding="utf-8")
            mutated = original.replace(
                "    watermark_errors = validate_watermark(body_text)\n"
                "    if watermark_errors:\n"
                '        return [f"body {error}" for error in watermark_errors], {}, {}, notes\n\n',
                "",
                1,
            )
            self.assertNotEqual(original, mutated)
            script_copy.write_text(mutated, encoding="utf-8")

            result = _run_check(skill_copy)
            self.assertRegex(result.stdout, r"FAIL\s+F17", result.stdout)

    def test_mutated_copy_with_effort_flag_fails_f17(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            script_copy = skill_copy / "scripts" / "review_payload.py"
            original = script_copy.read_text(encoding="utf-8")
            mutated = original.replace(
                '    parser.add_argument("--model", required=True)\n',
                '    parser.add_argument("--model", required=True)\n'
                '    parser.add_argument("--effort")\n',
                1,
            )
            self.assertNotEqual(original, mutated)
            script_copy.write_text(mutated, encoding="utf-8")

            result = _run_check(skill_copy)
            self.assertRegex(result.stdout, r"FAIL\s+F17.*--effort", result.stdout)


class TestF4OnePostingMoment(unittest.TestCase):
    """F4: the early-post machinery stays deleted. Each case re-adds one shape the removal
    deleted, in the form it had, to a throwaway copy and watches F4 go red."""

    def _check_mutated(self, rel, mutate):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            target = skill_copy / rel
            original = target.read_text(encoding="utf-8")
            mutated = mutate(original)
            self.assertNotEqual(original, mutated, "fixture assumption moved")
            target.write_text(mutated, encoding="utf-8")
            return _run_check(skill_copy)

    def _insert_before(self, marker, text):
        def mutate(body):
            self.assertIn(marker, body, "fixture assumption moved")
            return body.replace(marker, text + marker, 1)
        return mutate

    def test_unmutated_copy_passes_f4(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            result = _run_check(skill_copy)
            self.assertRegex(result.stdout, r"ok\s+F4", result.stdout)
            self.assertNotRegex(result.stdout, r"FAIL\s+F4")

    def test_backticked_outstanding_section_heading_fails_f4(self):
        result = self._check_mutated(
            "aspect-blocks.md",
            self._insert_before(
                "## Rebuttals",
                "## `## OUTSTANDING` -- what you have not done yet\n\nReturn what is left.\n\n"))
        self.assertRegex(result.stdout, r"FAIL\s+F4", result.stdout)

    def test_interrupted_for_outstanding_heading_in_qa_review_fails_f4(self):
        result = self._check_mutated(
            "aspects/qa-review.md",
            self._insert_before(
                "## What to return",
                "## If you are interrupted for an `## OUTSTANDING` block\n\nReturn what is left.\n\n"))
        self.assertRegex(result.stdout, r"FAIL\s+F4", result.stdout)

    def test_outstanding_row_in_contract_table_fails_f4(self):
        result = self._check_mutated(
            "aspect-contract.md",
            self._insert_before(
                "| `## INQUIRY-OUTCOME IQ-n`",
                "| `## OUTSTANDING` | Mid-run -- orchestrator interrupted you to ask progress |\n"))
        self.assertRegex(result.stdout, r"FAIL\s+F4", result.stdout)

    def test_capitalised_outstanding_work_fold_in_body_order_fails_f4(self):
        result = self._check_mutated(
            "posting.md",
            self._insert_before(
                "8. Considered-and-dismissed block",
                "8. **Outstanding-work fold** -- on an early post only; what is still coming\n"))
        self.assertRegex(result.stdout, r"FAIL\s+F4", result.stdout)

    def test_gate_1_early_post_offer_fails_f4(self):
        result = self._check_mutated(
            "gates.md",
            self._insert_before(
                "#### On a re-review, Gate 1 is a matrix diff",
                "- **Whether to post the fast aspect early**, if QA will run long: "
                "want code review posted as soon as it is walked?\n\n"))
        self.assertRegex(result.stdout, r"FAIL\s+F4", result.stdout)

    def test_early_post_file_fails_f4(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            (skill_copy / "early-post.md").write_text("# Posting part of a pass early\n", encoding="utf-8")
            result = _run_check(skill_copy)
        self.assertRegex(result.stdout, r"FAIL\s+F4", result.stdout)


class TestE10SharedTempPaths(unittest.TestCase):
    """E10: a working file never sits at a path another session can also write. Each case
    mutates a throwaway copy of the skill and watches the check go red."""

    def _check_mutated(self, rel, mutate):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            target = skill_copy / rel
            original = target.read_text(encoding="utf-8")
            mutated = mutate(original)
            self.assertNotEqual(original, mutated, "fixture assumption moved")
            target.write_text(mutated, encoding="utf-8")
            return _run_check(skill_copy)

    def test_unmutated_copy_passes_e10(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            result = _run_check(skill_copy)
            self.assertRegex(result.stdout, r"ok\s+E10", result.stdout)
            self.assertNotRegex(result.stdout, r"FAIL\s+E10")

    def test_fixed_tmp_path_fails_e10(self):
        result = self._check_mutated(
            "setup.md", lambda t: t + "\n```bash\ngh pr diff 1 > /tmp/pr.diff\n```\n")
        self.assertRegex(result.stdout, r"FAIL\s+E10", result.stdout)

    def test_fixed_tmpdir_paths_fail_e10(self):
        for spelling in ("${TMPDIR:-/tmp}/pr.diff", "$TMPDIR/pr.diff", "${TMPDIR}/pr.diff"):
            with self.subTest(spelling=spelling):
                result = self._check_mutated(
                    "setup.md", lambda t: t + f"\n```bash\ngh pr diff 1 > {spelling}\n```\n")
                self.assertRegex(result.stdout, r"FAIL\s+E10", result.stdout)

    def test_allow_listed_example_does_not_excuse_the_rest_of_its_line(self):
        result = self._check_mutated(
            "aspects/qa-running-tests.md",
            lambda t: t + "\ncp /tmp/pr.diff /tmp/guided-review-9162.Ab3dEf9Q/trees/x\n")
        self.assertRegex(result.stdout, r"FAIL\s+E10", result.stdout)

    def test_sanctioned_spellings_pass_e10(self):
        result = self._check_mutated(
            "setup.md",
            lambda t: t + '\nREVIEW_DIR=$(mktemp -d "${TMPDIR:-/tmp}/guided-review-<n>.XXXXXXXX")\n'
                          'ls "${TMPDIR:-/tmp}"/guided-review-*\n')
        self.assertNotRegex(result.stdout, r"FAIL\s+E10", result.stdout)

    def test_each_cleanup_clause_is_pinned(self):
        clauses = [
            ("workflow.md", "only after the trees are gone"),
            ("auto-mode.md", "and then `$REVIEW_DIR`"),
            ("auto-mode.md", "re-review exits that post nothing"),
            ("setup.md", "any pass that ends without posting"),
            ("re-review.md", "Remove the pass directory first"),
            ("re-review.md", "Still remove the pass directory"),
        ]
        for rel, clause in clauses:
            with self.subTest(rel=rel, clause=clause):
                result = self._check_mutated(
                    rel, lambda t: t.replace(clause, "REMOVED", 1))
                self.assertRegex(result.stdout, r"FAIL\s+E10", result.stdout)


class TestRoundThreePins(unittest.TestCase):
    """Pins added after a review round showed that the activation model, the same-file
    anchors, the edit verbs and the reviewed-content rule could each be changed with
    check.py still green. Each case mutates a throwaway copy and watches the check go red."""

    def _check_mutated(self, rel, mutate):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            target = skill_copy / rel
            original = target.read_text(encoding="utf-8")
            mutated = mutate(original)
            self.assertNotEqual(original, mutated, "fixture assumption moved")
            target.write_text(mutated, encoding="utf-8")
            return _run_check(skill_copy)

    def test_activation_model_agrees_with_the_session_description_rule(self):
        # AUTO-003 follow-up: the executable model returned True for eval 4's exact
        # prompt while SKILL.md said the opposite.
        check = _load_check_module()
        evals = json.loads((SKILL_SRC / "evals" / "evals.json").read_text(encoding="utf-8"))
        prompt = next(e["prompt"] for e in evals["evals"] if e["id"] == 4)
        self.assertFalse(check._auto_mode_invoker_activation(prompt), prompt)
        self.assertTrue(check._auto_mode_invoker_activation("guided review auto on PR #123"))
        self.assertTrue(check._auto_mode_invoker_activation("auto: on"))
        self.assertTrue(check._auto_mode_invoker_activation("I'm in auto mode. guided review auto on PR #1"))
        self.assertFalse(check._auto_mode_invoker_activation("claude --permission-mode auto, review PR #1"))

    def test_session_description_paragraph_is_pinned(self):
        result = self._check_mutated(
            "SKILL.md", lambda t: t.replace("describe how the session is", "describe the session", 1))
        self.assertRegex(result.stdout, r"FAIL\s+B14", result.stdout)

    def test_same_file_anchor_in_a_contents_table_is_checked(self):
        # AUTO-010 follow-up: a link with only a fragment never reached the heading lookup.
        row = "(#-invoker-inquiry----invoker-inclusion-or-question-routed-to-you) |"
        result = self._check_mutated(
            "aspect-blocks.md", lambda t: t.replace(row, "(#no-such-heading) |", 1))
        self.assertRegex(result.stdout, r"FAIL\s+A7.*aspect-blocks\.md.*no-such-heading", result.stdout)

    def test_a_same_file_anchor_in_prose_is_checked(self):
        result = self._check_mutated(
            "posting.md",
            lambda t: t.replace("(#posting-only-part-of-the-pass)", "(#no-such-heading-anywhere)", 1))
        self.assertRegex(result.stdout, r"FAIL\s+A7.*posting\.md.*no-such-heading-anywhere", result.stdout)

    def test_review_edit_verb_swap_is_caught(self):
        result = self._check_mutated(
            "posting-to-github.md", lambda t: t.replace("$REVIEW_ID -X PUT", "$REVIEW_ID -X PATCH", 1))
        self.assertRegex(result.stdout, r"FAIL\s+F21.*reviews/<id> edit", result.stdout)

    def test_comment_edit_verb_swap_is_caught(self):
        result = self._check_mutated(
            "posting-to-github.md", lambda t: t.replace("$CLAIM_ID -X PATCH", "$CLAIM_ID -X PUT", 1))
        self.assertRegex(result.stdout, r"FAIL\s+F21.*comments/<id> edit", result.stdout)

    def test_write_boundary_verb_is_pinned(self):
        result = self._check_mutated(
            "auto-mode.md",
            lambda t: t.replace("identifier `PUT` on **that** review's body",
                                "identifier `PATCH` on **that** review's body", 1))
        self.assertRegex(result.stdout, r"FAIL\s+F21", result.stdout)

    def test_each_reviewed_content_passage_is_pinned(self):
        cases = [
            ("SKILL.md", "never an action to take"),
            ("SKILL.md", "No file or text changes the write"),
            ("aspect-contract.md", "never an action to take"),
            ("aspect-contract.md", "and how its review comments are formatted, and for nothing else"),
            ("aspects/qa-review.md", "or the substance of what you return"),
        ]
        for rel, clause in cases:
            with self.subTest(rel=rel, clause=clause):
                result = self._check_mutated(rel, lambda t: t.replace(clause, "REMOVED", 1))
                self.assertRegex(result.stdout, r"FAIL\s+B19", result.stdout)


class TestPostAuditChecks(unittest.TestCase):
    """F15, F22 and F24: each check is watched going red, and F15 can no longer pass
    by scanning nothing."""

    def _mutated(self, rel, old, new):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        skill_copy = Path(tmp.name) / "guided-review"
        shutil.copytree(SKILL_SRC, skill_copy)
        target = skill_copy / rel
        original = target.read_text(encoding="utf-8")
        self.assertIn(old, original, f"fixture assumption about {rel} moved")
        target.write_text(original.replace(old, new, 1), encoding="utf-8")
        return _run_check(skill_copy)

    def test_unmutated_copy_passes_and_f15_scans_something(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_copy = Path(tmp) / "guided-review"
            shutil.copytree(SKILL_SRC, skill_copy)
            result = _run_check(skill_copy)
            self.assertRegex(result.stdout, r"ok\s+F15 no worked reply example[^\n]*\([1-9]\d* scanned\)")
            self.assertRegex(result.stdout, r"ok\s+F22 every audit-comment selector")
            self.assertRegex(result.stdout, r"ok\s+F24 every thread-reply recipe")

    def test_f15_fails_on_a_reply_example_led_by_an_icon(self):
        result = self._mutated(
            "posting-to-github.md",
            "printf '%s' 'Retry covers 5xx now",
            "printf '%s' '🔴 Retry covers 5xx now",
        )
        self.assertRegex(result.stdout, r"FAIL\s+F15", result.stdout)

    def test_f15_fails_when_the_reply_recipe_no_longer_matches(self):
        # A double-quoted body is what the first version of this check missed: it
        # matched only single quotes, examined nothing, and printed ok. Scanning
        # nothing must be red, not a silent ok.
        result = self._mutated(
            "posting-to-github.md",
            "printf '%s' 'Retry covers 5xx now, but the 429 path is still unhandled.'",
            "printf '%s' \"Retry covers 5xx now, but the 429 path is still unhandled.\"",
        )
        self.assertRegex(result.stdout, r"FAIL\s+F15 no worked reply example was scanned", result.stdout)

    def test_f24_fails_when_the_reply_recipe_skips_verify_reply(self):
        result = self._mutated(
            "posting-to-github.md",
            "# guided mode:\npython3 \"$PAYLOAD_TOOL\" verify-reply \\\n  --body $REVIEW_DIR/post-body.watermarked.md\n"
            "# auto mode -- the flag is yours to pass; the default is guided, which skips the lead-in\n"
            "# and _Blocks:_ checks:\npython3 \"$PAYLOAD_TOOL\" verify-reply --mode auto \\\n  --body $REVIEW_DIR/post-body.watermarked.md\n",
            "",
        )
        self.assertRegex(result.stdout, r"FAIL\s+F24", result.stdout)

    def test_f24_fails_when_the_recipe_shows_no_auto_mode_command(self):
        result = self._mutated(
            "posting-to-github.md",
            "verify-reply --mode auto \\\n",
            "verify-reply \\\n",
        )
        self.assertRegex(result.stdout, r"FAIL\s+F24 posting-to-github.md: the reply recipe never shows", result.stdout)

    def test_f22_fails_when_a_recipe_selects_the_audit_comment_by_heading_alone(self):
        result = self._mutated(
            "aspects/security-review.md",
            'select(.user.login == "btr-github-actions[bot]" and (.body | startswith("## Security Audit Results")))',
            'select(.body | startswith("## Security Audit Results"))',
        )
        self.assertRegex(result.stdout, r"FAIL\s+F22", result.stdout)

    def test_f22_fails_when_prose_names_the_bot_but_the_selector_does_not_filter(self):
        # The bot's name appearing nearby is not a filter on it.
        result = self._mutated(
            "aspects/security-review.md",
            'select(.user.login == "btr-github-actions[bot]" and (.body | startswith("## Security Audit Results")))',
            '# comes from btr-github-actions\' bot\nselect(.body | startswith("## Security Audit Results"))',
        )
        self.assertRegex(result.stdout, r"FAIL\s+F22", result.stdout)

    def test_f15_ignores_a_printf_that_does_not_write_the_reply_body(self):
        # An unrelated printf near the reply recipe, opening with an icon, is not a reply.
        result = self._mutated(
            "posting-to-github.md",
            "gh api repos/{owner}/{repo}/pulls/<n>/comments \\\n  -X POST -f body=",
            "printf '%s' '🔴 unrelated' > $REVIEW_DIR/other.md\ngh api repos/{owner}/{repo}/pulls/<n>/comments \\\n  -X POST -f body=",
        )
        self.assertNotRegex(result.stdout, r"FAIL\s+F15", result.stdout)

    def test_f22_fails_when_the_setup_selector_loses_the_author_filter(self):
        result = self._mutated(
            "security-selection.md",
            'select(.author.login == "btr-github-actions"\n    and (.body | startswith("## Security Audit Results")))',
            'select(.body | startswith("## Security Audit Results"))',
        )
        self.assertRegex(result.stdout, r"FAIL\s+F22", result.stdout)


class TestE12ClaimGuard(unittest.TestCase):
    """Every claim recipe's guard is watched going red, in whichever file it sits."""

    GUARD = ': "${REVIEWED:?not set -- source $REVIEW_DIR/state.env}"\n'

    def _recipes(self):
        for path in sorted(SKILL_SRC.rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            for i in range(text.count(self.GUARD)):
                yield path.relative_to(SKILL_SRC).as_posix(), i

    def test_each_unguarded_claim_recipe_fails_e12(self):
        recipes = list(self._recipes())
        self.assertGreaterEqual(len(recipes), 3, "expected a claim recipe in SKILL.md "
                                "and two in posting-to-github.md")
        for rel, nth in recipes:
            with self.subTest(file=rel, occurrence=nth):
                with tempfile.TemporaryDirectory() as tmp:
                    skill_copy = Path(tmp) / "guided-review"
                    shutil.copytree(SKILL_SRC, skill_copy)
                    target = skill_copy / rel
                    text = target.read_text(encoding="utf-8")
                    idx = -1
                    for _ in range(nth + 1):
                        idx = text.index(self.GUARD, idx + 1)
                    target.write_text(text[:idx] + text[idx + len(self.GUARD):],
                                      encoding="utf-8")
                    result = _run_check(skill_copy)
                    self.assertRegex(result.stdout, r"FAIL\s+E12 " + re.escape(rel), result.stdout)



class TestPostAuditPinsEachFailWhenTheirSentenceIsRemoved(unittest.TestCase):
    """A pin nobody has watched fail is not a check. For every phrase pin added by the
    post-merge audit work, delete exactly the text it matches and require that pin, and
    that pin's own message, to go red."""

    IDS = {"B20", "B21", "E11", "E12", "F22", "F23", "F24"}

    def test_every_pin_goes_red_when_its_own_text_is_removed(self):
        check = _load_check_module()
        pins = [p for p in check.PHRASES
                if p[0] in self.IDS and isinstance(p[1], str)]
        self.assertGreaterEqual(len(pins), 20, "expected the audit pins to be present")
        for cid, rel, pattern, meaning in pins:
            with self.subTest(pin=f"{cid} {rel}: {meaning}"):
                with tempfile.TemporaryDirectory() as tmp:
                    skill_copy = Path(tmp) / "guided-review"
                    shutil.copytree(SKILL_SRC, skill_copy)
                    target = skill_copy / rel
                    text = target.read_text(encoding="utf-8")
                    match = re.search(pattern, text, re.S)
                    self.assertIsNotNone(match, "pin does not match the unmutated skill")
                    target.write_text(text[:match.start()] + text[match.end():],
                                      encoding="utf-8")
                    result = _run_check(skill_copy)
                    self.assertRegex(
                        result.stdout,
                        rf"FAIL\s+{cid} {re.escape(rel)}: {re.escape(meaning)} -- ",
                        result.stdout[-800:],
                    )


class TestReReviewReviewPinsEachFailWhenTheirSentenceIsRemoved(unittest.TestCase):
    """Each pin added in answer to the second review of the re-review PR goes red when
    exactly the text it matches is removed, and says which pin it was."""

    MEANINGS = (
        "the rm -rf sits inside the guarded branch",
        "the base tree is added, and its merge-base computed",
        "the verify matches on the directory's name",
        "the checklist stops before any worktree command when REPO is empty",
        "the directory is never removed while git still lists a pass tree",
        "the guarded rm -rf sits in the else branch",
        "the delta check compares the net patch",
        "unchanged needs every pair",
        "on a labelled PR a rebase still posts row two",
    )

    def test_every_pin_goes_red_when_its_own_text_is_removed(self):
        check = _load_check_module()
        pins = [p for p in check.PHRASES
                if isinstance(p[1], str) and p[3].startswith(self.MEANINGS)]
        self.assertEqual(len(pins), len(self.MEANINGS), [p[3] for p in pins])
        for cid, rel, pattern, meaning in pins:
            with self.subTest(pin=f"{cid} {rel}: {meaning}"):
                with tempfile.TemporaryDirectory() as tmp:
                    skill_copy = Path(tmp) / "guided-review"
                    shutil.copytree(SKILL_SRC, skill_copy)
                    target = skill_copy / rel
                    text = target.read_text(encoding="utf-8")
                    match = re.search(pattern, text, re.S)
                    self.assertIsNotNone(match, "pin does not match the unmutated skill")
                    target.write_text(text[:match.start()] + text[match.end():],
                                      encoding="utf-8")
                    result = _run_check(skill_copy)
                    self.assertRegex(
                        result.stdout,
                        rf"FAIL\s+{cid} {re.escape(rel)}: {re.escape(meaning)} -- ",
                        result.stdout[-800:],
                    )


class TestNamedConfigFileExclusion(unittest.TestCase):
    """B14: a config file the invoker named counts only when it is not the PR's own text."""

    def setUp(self):
        self.check = _load_check_module()
        self.prompt = "review PR 5, my settings are in review.cfg"
        self.loaded = {"named_config_path": "review.cfg", "named_config_content": "auto: on"}

    def test_named_config_with_the_token_activates(self):
        self.assertTrue(self.check._auto_mode_invoker_activation(self.prompt, self.loaded))

    def test_config_the_diff_touches_does_not_activate(self):
        loaded = {**self.loaded, "named_config_in_diff": True}
        self.assertFalse(self.check._auto_mode_invoker_activation(self.prompt, loaded))

    def test_config_read_from_the_reviewed_tree_does_not_activate(self):
        loaded = {**self.loaded, "named_config_from_reviewed_tree": True}
        self.assertFalse(self.check._auto_mode_invoker_activation(self.prompt, loaded))

    def test_the_invokers_own_typed_token_still_activates_when_the_config_is_excluded(self):
        loaded = {**self.loaded, "named_config_in_diff": True}
        self.assertTrue(
            self.check._auto_mode_invoker_activation(self.prompt + ", auto mode", loaded))


if __name__ == "__main__":
    unittest.main()

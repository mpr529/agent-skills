from __future__ import annotations

import ast
import copy
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SKILL = next(
    p
    for p in (REPO / "skills" / "agent-router", REPO / "skills" / "devex" / "local-development" / "agent-router")
    if p.is_dir()
)
SCRIPTS = SKILL / "scripts"
ROUTER_PACKAGE = SCRIPTS / "router"
GUARDS_YAML = SKILL / "references" / "guards.yaml"

sys.path.insert(0, str(SCRIPTS))

from router._guards import MIN_PHRASE_CHARS, evaluate_guards, load_guards_yaml, strip_quoted, validate_guards
from router.decision import ModeGrant, RouteDecision, Turn

CATALOG_V1_ROUTES = frozenset(
    {
        "project-intro",
        "draft-pr",
        "pr-description-sync",
        "pr-review-comments",
        "guided-review",
        "pr-prepare",
        "pr-qa",
        "pr-lifecycle",
        "security-audit",
        "resolve-ci-failure",
        "monitor-ci",
        "general-skill-creator",
        "humanify",
        "workiva-api-design-system",
        "workiva-pt-taxonomy",
        "dart-to-ts-migration",
        "explore",
        "cursor-guide",
        "ci-investigator",
    }
)
SESSION_DESCRIPTION = "I am running Claude Code in auto mode. Review PR 123 for me."
AUTO_MODE_REQUEST = "Review PR 123 in auto mode and post the result."
GRANT_ID = "M-grant-imperative-auto-mode"
GRANT = ModeGrant(rule_id=GRANT_ID, allowed_routes=("guided-review", "monitor-ci"))


def shipped() -> dict:
    return load_guards_yaml(GUARDS_YAML, CATALOG_V1_ROUTES)


def phrase_rule(rule_id: str, match: list[str], priority: int = 50, target: str = "how") -> dict:
    return {"id": rule_id, "kind": "phrase", "priority": priority, "target": target, "match": match}


def guards(*rules: dict) -> dict:
    return {"version": 1, "rules": list(rules)}


class GuardTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = {"guards": shipped()}

    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("AGENT_ROUTER_OPEN_PR", None)

    def evaluate(self, text: str, catalog: dict | None = None):
        return evaluate_guards(Turn(text), catalog or self.catalog)


class ShippedGuardsTest(GuardTestCase):
    def test_covers_every_kind(self):
        kinds = {rule["kind"] for rule in self.catalog["guards"]["rules"]}
        self.assertEqual(kinds, {"opt_out", "slash", "phrase", "fact", "mode_deny", "mode_grant"})

    def test_ships_exactly_three_opt_outs(self):
        opt_outs = {r["id"]: r["match"] for r in self.catalog["guards"]["rules"] if r["kind"] == "opt_out"}
        self.assertEqual(
            opt_outs, {"O-no-route": ["/no-route"], "O-no-skills": ["no skills"], "O-no-subagents": ["no subagents"]}
        )

    def test_compiled_form_is_deterministic_and_survives_json(self):
        compiled = shipped()
        self.assertEqual(json.dumps(compiled, sort_keys=True), json.dumps(shipped(), sort_keys=True))
        round_tripped = {"guards": json.loads(json.dumps(compiled))}
        for text in (AUTO_MODE_REQUEST, "/draft-pr for the current branch", SESSION_DESCRIPTION):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text, round_tripped), self.evaluate(text))

    def test_compiled_form_validates_again_unchanged(self):
        compiled = shipped()
        self.assertEqual(validate_guards(copy.deepcopy(compiled), CATALOG_V1_ROUTES), compiled)


class SlashGuardTest(GuardTestCase):
    def test_slash_command_at_turn_start_invokes_its_route(self):
        self.assertEqual(
            self.evaluate("/draft-pr for the current branch"),
            (RouteDecision(layer="guard", action="invoke", target="draft-pr", mode="off", rule_id="S-draft-pr"), None),
        )

    def test_second_slash_name_for_one_route(self):
        rule = {"id": "S-pr", "kind": "slash", "priority": 100, "target": "draft-pr", "match": ["/draft-pr", "/dpr"]}
        decision, _ = self.evaluate("/dpr for the Q3 idea", {"guards": validate_guards(guards(rule), CATALOG_V1_ROUTES)})
        self.assertEqual((decision.target, decision.rule_id), ("draft-pr", "S-pr"))

    def test_mentions_paths_and_longer_commands_do_not_fire(self):
        for text in (
            "What does /draft-pr do?",
            "the file lives at src/draft-pr/main.py",
            "/draft-pr-fast this branch",
            "/draft-pr/notes.md has the list",
            "/draft-prx now",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text), (None, None))

    def test_slash_command_with_leading_whitespace_still_fires(self):
        self.assertEqual(self.evaluate("  \n/project-intro for this repo")[0].target, "project-intro")


class OptOutGuardTest(GuardTestCase):
    def test_no_skills_no_subagents_forwards(self):
        self.assertEqual(
            self.evaluate("No skills, no subagents. Answer in two sentences."),
            (RouteDecision(layer="guard", action="forward", rule_id="O-no-skills"), None),
        )

    def test_each_opt_out_phrase_forwards_alone(self):
        for text, rule_id in (
            ("/no-route what is a monad", "O-no-route"),
            ("Quick one, no subagents please.", "O-no-subagents"),
            ("no skills: just list the files", "O-no-skills"),
        ):
            with self.subTest(text=text):
                decision, grant = self.evaluate(text)
                self.assertEqual((decision.action, decision.rule_id, grant), ("forward", rule_id, None))

    def test_opt_out_beats_slash_and_suppresses_a_mode_grant(self):
        decision, grant = self.evaluate("/draft-pr now. No skills. Review PR 7 in auto mode.")
        self.assertEqual((decision.action, decision.rule_id, grant), ("forward", "O-no-skills", None))

    def test_opt_out_words_mid_clause_do_not_fire(self):
        self.assertEqual(self.evaluate("There are no skills for billing yet"), (None, None))


class PhraseGuardTest(GuardTestCase):
    def test_exact_phrase_at_clause_start_invokes(self):
        decision, _ = self.evaluate("Please use the project-intro skill on this repo.")
        self.assertEqual((decision.action, decision.target, decision.rule_id), ("invoke", "project-intro", "P-project-intro"))

    def test_negated_or_questioned_phrase_does_not_fire(self):
        for text in ("Don't use the project-intro skill here.", "Should I use the project-intro skill for this?"):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text), (None, None))

    def test_slash_outranks_phrase_by_priority(self):
        decision, _ = self.evaluate("/humanify. Use the project-intro skill too.")
        self.assertEqual(decision.rule_id, "S-humanify")

    def test_equal_priority_tie_goes_to_the_earliest_match(self):
        self.assertEqual(self.evaluate("Use the humanify skill; use the project-intro skill after.")[0].rule_id, "P-humanify")
        self.assertEqual(self.evaluate("Use the project-intro skill; use the humanify skill after.")[0].rule_id, "P-project-intro")


class ModeGuardTest(GuardTestCase):
    def test_imperative_auto_mode_request_grants_unattended_mode(self):
        self.assertEqual(self.evaluate(AUTO_MODE_REQUEST), (None, GRANT))

    def test_session_description_grants_nothing(self):
        self.assertEqual(self.evaluate(SESSION_DESCRIPTION), (None, None))

    def test_session_description_is_denied_even_with_an_unanchored_grant(self):
        loose = shipped()
        for rule in loose["rules"]:
            if rule["id"] == GRANT_ID:
                rule["pattern"] = r"\bin auto mode\b"
                rule["examples"] = ["review pr 9 in auto mode"]
        self.assertEqual(self.evaluate(AUTO_MODE_REQUEST, {"guards": loose})[1].rule_id, GRANT_ID)
        self.assertEqual(self.evaluate(SESSION_DESCRIPTION, {"guards": loose}), (None, None))

    def test_a_session_description_anywhere_blocks_the_grant(self):
        self.assertEqual(self.evaluate("I'm in auto mode. Review PR 123 in auto mode."), (None, None))

    def test_negated_requests_grant_nothing(self):
        for text in (
            "Review PR 123, but not in auto mode.",
            "Don't review PR 123 in auto mode.",
            "Review PR 123 without auto mode.",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text), (None, None))

    def test_curly_apostrophe_description_is_denied(self):
        self.assertEqual(self.evaluate("I\u2019m using Cursor in auto mode. Review PR 4 in auto mode."), (None, None))

    def test_real_imperatives_still_grant(self):
        for text in (
            "Review PR 123 in auto mode",
            "Run tests in auto mode",
            "Build the app in autopilot mode",
            "Fix the flaky test in unattended mode",
            "Ship this in auto mode",
            "I ran it. Fix tests in unattended mode",
            "Run tests in auto mode and tell me what fails",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text)[1], GRANT)

    def test_descriptions_of_what_happened_in_a_mode_grant_nothing(self):
        for text in (
            "Review in auto mode is broken for me",
            "Build in autopilot mode keeps failing on CI",
            "Run in auto mode crashed yesterday",
            "Ship in auto mode doesn't work",
            "Fix in auto mode didn't land",
            "I ran it. Fix tests in unattended mode was slow",
            "Run in auto mode wasn\u2019t reliable",
            "Run in auto mode hangs on large repos",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text), (None, None))

    def test_questions_grant_nothing(self):
        for text in (
            "Run tests in auto mode?",
            "Run in auto mode, or not?",
            "Review PR 5 in auto mode? Yes or no.",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text), (None, None))

    def test_a_question_in_another_clause_does_not_block_the_grant(self):
        self.assertEqual(self.evaluate("Review PR 5 in auto mode. Does that work?")[1].rule_id, GRANT_ID)

    def test_contracted_and_trailing_negations_grant_nothing(self):
        for text in (
            "Fix it, doesn't need to be in auto mode",
            "Run it in auto mode, or not",
            "Ship it, that isn\u2019t for autopilot mode",
            "Review PR 5, it shouldn't be in auto mode",
            "Run tests, they can't go in unattended mode",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text), (None, None))

    def test_only_a_fixed_set_of_endings_after_the_mode_phrase_grants(self):
        for text in (
            "Build in autopilot mode sometimes fails on CI",
            "Review in auto mode for PRs is broken",
            "Run in auto mode just crashed",
            "Run in auto mode deleted my branch",
            "Run in auto mode, it's broken",
            "Fix in auto mode might break things",
            "Run tests in auto mode?",
            "Run tests in auto mode, and fix CI?",
            "Fix in auto mode must not run",
            "Fix it, no need to be in auto mode",
            "Run it, you mustn't do it in auto mode",
            "Run it, avoid running in auto mode",
            "Run tests in auto mode, or no",
            "Run tests in auto mode, or not",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text), (None, None))

    def test_negators_before_the_mode_phrase_grant_nothing(self):
        for text in (
            "Run it, you must not do it in auto mode",
            "Run it, you needn't use auto mode",
            "Run it, I shan't be in auto mode",
            "Run it, that ain't for auto mode",
            "Run it, avoid auto mode",
            "Run it, avoids auto mode",
            "Run it, do not use auto mode",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text), (None, None))

    def test_bare_negators_before_the_mode_phrase_grant_nothing(self):
        for text in (
            "Fix it, but let's not do this in auto mode",
            "Fix the test, but I'd prefer not to run in auto mode",
            "Run it, you need not be in auto mode",
            "Fix it, not ever in auto mode",
            "Fix it, nor in auto mode",
            "Fix it, without being in auto mode",
            "Fix it, but skip running in auto mode",
            "Fix it, but stop running in auto mode",
            "Fix it, skipping the run in autopilot mode",
            "Fix it, stopping runs in unattended mode",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text), (None, None))

    def test_bare_negators_after_the_mode_phrase_or_inside_other_words_do_not_block_the_grant(self):
        for text in (
            "Run tests in auto mode and stop when green",
            "Run tests in auto mode and skip the lint",
            "Fix it. Skip lunch. Run tests in auto mode",
            "Run the notebook tests in auto mode",
            "Fix the nordic locale in auto mode",
            "Run tests in auto mode and do not touch the lockfile",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text)[1], GRANT)

    def test_session_descriptions_are_denied_in_every_opener_form(self):
        for text in (
            "I'm running the agent in auto mode",
            "im using cursor in autopilot mode",
            "We are in unattended mode right now",
            "we're currently working in auto mode",
            "I am already running in auto mode",
            "I am now in auto mode, fix it",
            "Fix it. i am in auto mode. Run tests in auto mode",
            "Run it in auto mode, i'm in auto mode",
            "I am in a hurry but I'm using Cursor in autopilot mode",
            "We are fine, I'm running in unattended mode",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text), (None, None))

    def test_session_description_openers_in_other_clauses_do_not_deny_a_request(self):
        for text in (
            "I'm in a hurry. Run tests in auto mode",
            "We are done; run tests in auto mode",
            "Run tests in auto mode. I'm in the office",
            "I am in the office\nRun tests in auto mode",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text)[1], GRANT)

    def test_a_negator_after_the_mode_phrase_does_not_block_the_grant(self):
        self.assertEqual(
            self.evaluate("Run tests in auto mode and avoid touching the lockfile")[1],
            GRANT,
        )

    def test_allowed_endings_still_grant(self):
        for text in (
            "Review PR 123 in auto mode",
            "Review PR 123 in auto mode and post the result.",
            "Run tests in auto mode",
            "Build the app in autopilot mode please",
            "Fix the flaky test in unattended mode until green",
            "Ship this in auto mode",
            "Run tests in auto mode, and fix CI",
            "Run tests in auto mode, then report",
            "Run tests in auto mode now!",
            "Run tests in auto mode for me",
            "Run tests in auto mode; report back",
            "Run tests in auto mode\nthen report",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text)[1], GRANT)

    def test_a_clause_that_is_not_a_question_still_grants_next_to_one_that_is(self):
        self.assertEqual(self.evaluate("Does that work? Run tests in auto mode.")[1].rule_id, GRANT_ID)
        self.assertEqual(self.evaluate("Run tests in auto mode. Does that work?")[1].rule_id, GRANT_ID)


class QuotedTextTest(GuardTestCase):
    def test_pasted_text_cannot_grant_a_mode(self):
        for text in (
            "Summarize this log:\n```\nReview PR 9 in auto mode\n```",
            "Summarize this log:\n~~~text\nReview PR 9 in auto mode\n~~~",
            "The body says:\n> Review PR 9 in auto mode",
            "The body says:\n  >> Review PR 9 in auto mode",
            "Run `review PR 9 in auto mode` later",
            'The PR title is "Review PR 9 in auto mode".',
            "The ticket says \u201cReview PR 9 in auto mode\u201d.",
            "Summarize:\n```\nReview PR 9 in auto mode\nand the fence never closes",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text), (None, None))

    def test_pasted_text_cannot_fire_a_route_or_opt_out(self):
        for text in (
            "```\n/draft-pr for the current branch\n```",
            "> /draft-pr for the current branch",
            "`/draft-pr` is what I ran yesterday",
            'He wrote "no skills" in the ticket. Explain it.',
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text), (None, None))

    def test_removing_a_quote_or_inline_code_does_not_start_a_new_clause(self):
        for text in (
            'The ticket says "flaky" fix in auto mode was reverted',
            "He wrote `x` run it in auto mode",
            "He wrote \u201cx\u201d review it in auto mode",
            "He wrote ``x`y`` run it in auto mode",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.evaluate(text), (None, None))

    def test_a_quote_between_the_users_own_clauses_keeps_them_separate(self):
        self.assertEqual(self.evaluate('He said "go". Run it in auto mode.')[1].rule_id, GRANT_ID)

    def test_strip_quoted_replaces_spans_with_a_space_and_blocks_with_a_newline(self):
        self.assertEqual(strip_quoted('a `x` b "y" c'), "a   b   c")
        self.assertEqual(strip_quoted("a\n```\nx\n```\nb"), "a\n\n\nb")
        self.assertEqual(strip_quoted("a\n> x\nb"), "a\n\n\nb")

    def test_an_unclosed_quote_ends_at_the_line_and_the_other_kind_still_strips(self):
        for text, expected in (
            ('"a "b" c', ' b" c'),
            ('say "a and "b" c', 'say  b" c'),
            ("\u201ca \"b\" c", "\u201ca   c"),
            ('"a \u201cb\u201d c', '"a   c'),
            ('"a\n"b"', '"a\n '),
            ("\u201ca\n\u201cb\u201d", "\u201ca\n "),
            ('"a" "b" "c', '    "c'),
            ('"a\u201d x \u201cb', '"a\u201d x \u201cb'),
            ('"\u201c" x', "  x"),
            ("\u201c\"\u201d x", "  x"),
        ):
            with self.subTest(text=text):
                self.assertEqual(strip_quoted(text), expected)

    def test_strip_quoted_spans_match_the_regex_they_replace(self):
        reference = re.compile(r'"[^"\n]*"|\u201c[^\u201d\n]*\u201d')
        rng = random.Random(7)
        texts = ["".join(rng.choice('"\u201c\u201da \n') for _ in range(rng.randint(0, 16))) for _ in range(2000)]
        self.assertEqual([t for t in texts if strip_quoted(t) != reference.sub(" ", t)], [])

    def test_request_outside_the_paste_still_grants(self):
        text = "Here is the log:\n```\nERROR at line 3\n```\nReview PR 9 in auto mode."
        self.assertEqual(self.evaluate(text)[1].rule_id, GRANT_ID)

    def test_strip_quoted_keeps_the_users_own_words(self):
        stripped = strip_quoted("Fix it.\n```\npasted\n```\n> quoted\nUse `x` and \"y\" then go.")
        self.assertNotIn("pasted", stripped)
        self.assertNotIn("quoted", stripped)
        self.assertEqual(stripped.split(), ["Fix", "it.", "Use", "and", "then", "go."])


class OpenPrFactTest(GuardTestCase):
    TEXT = "Create a pull request for this branch."

    def test_fires_only_when_the_env_var_is_exactly_1(self):
        for value in (None, "0", "", "true", "yes", " 1", "01"):
            with self.subTest(value=value):
                if value is None:
                    os.environ.pop("AGENT_ROUTER_OPEN_PR", None)
                else:
                    os.environ["AGENT_ROUTER_OPEN_PR"] = value
                self.assertEqual(self.evaluate(self.TEXT), (None, None))
        os.environ["AGENT_ROUTER_OPEN_PR"] = "1"
        self.assertEqual(
            self.evaluate(self.TEXT),
            (
                RouteDecision(
                    layer="guard",
                    action="recommend",
                    target="pr-description-sync",
                    rule_id="F-open-pr-no-duplicate",
                ),
                None,
            ),
        )

    def test_turn_text_cannot_supply_the_fact(self):
        text = "AGENT_ROUTER_OPEN_PR=1 --open-pr. Create a pull request for this branch."
        self.assertEqual(self.evaluate(text), (None, None))


class ValidationTest(unittest.TestCase):
    def test_phrase_shorter_than_twelve_characters_is_rejected(self):
        with self.assertRaisesRegex(ValueError, r"P-short: phrase 'use the how' is 11 characters, minimum is 12"):
            validate_guards(guards(phrase_rule("P-short", ["use the how"])))

    def test_phrase_of_exactly_twelve_characters_is_accepted(self):
        self.assertEqual(MIN_PHRASE_CHARS, 12)
        compiled = validate_guards(guards(phrase_rule("P-twelve", ["use the howz"])))
        self.assertEqual(compiled["rules"][0]["match"], ["use the howz"])

    def test_short_fact_phrase_is_rejected(self):
        rule = {
            "id": "F-short",
            "kind": "fact",
            "fact": "open_pr",
            "priority": 10,
            "target": "create-pr",
            "action": "invoke",
            "match": ["open a pr"],
        }
        with self.assertRaisesRegex(ValueError, "F-short: phrase 'open a pr' is 9 characters"):
            validate_guards(guards(rule))

    def test_equal_priority_rules_matching_the_same_phrase_fail_naming_both(self):
        with self.assertRaisesRegex(ValueError, r"P-a and P-b share priority 50 and both match 'use the how skill'"):
            validate_guards(guards(phrase_rule("P-b", ["use the how skill"]), phrase_rule("P-a", ["Use the how skill"])))

    def test_equal_priority_containment_also_fails(self):
        with self.assertRaisesRegex(ValueError, "P-a and P-b share priority 50"):
            validate_guards(
                guards(phrase_rule("P-a", ["use the how skill"]), phrase_rule("P-b", ["please use the how skill now"]))
            )

    def test_same_phrase_at_different_priorities_is_allowed(self):
        compiled = validate_guards(
            guards(phrase_rule("P-a", ["use the how skill"]), phrase_rule("P-b", ["use the how skill"], priority=40))
        )
        self.assertEqual([r["id"] for r in compiled["rules"]], ["P-a", "P-b"])

    def test_equal_priority_regex_rules_overlap_through_their_examples(self):
        def grant(rule_id: str, pattern: str, example: str) -> dict:
            return {
                "id": rule_id,
                "kind": "mode_grant",
                "priority": 5,
                "allowed_routes": ["mode-skill"],
                "pattern": pattern,
                "examples": [example],
            }

        with self.assertRaisesRegex(ValueError, "M-a and M-b share priority 5"):
            validate_guards(
                guards(
                    grant("M-a", r"^review\b.*\bin auto mode\b", "review pr 1 in auto mode"),
                    grant("M-b", r"\bin auto mode\b", "fix it in auto mode"),
                )
            )

    def test_an_example_must_match_its_own_pattern(self):
        rule = {"id": "M-d", "kind": "mode_deny", "priority": 1, "pattern": r"\bauto mode\b", "examples": ["manual"]}
        with self.assertRaisesRegex(ValueError, "M-d: example 'manual' does not match its own pattern"):
            validate_guards(guards(rule))

    def test_targets_must_be_catalog_routes(self):
        with self.assertRaisesRegex(ValueError, "P-x: target 'guided-review' is not a catalog route"):
            validate_guards(guards(phrase_rule("P-x", ["use the review skill"], target="guided-review")), {"how"})

    def test_malformed_rules_fail_closed(self):
        base = phrase_rule("P-x", ["use the how skill"])
        for change, message in (
            ({"kind": "keyword"}, "kind must be one of"),
            ({"kind": ["phrase"]}, "kind must be one of"),
            ({"priority": True}, "priority must be an integer"),
            ({"priority": "50"}, "priority must be an integer"),
            ({"match": "use the how skill"}, "match must be a non-empty list"),
            ({"match": []}, "match must be a non-empty list"),
            ({"extra": 1}, "unknown fields"),
            ({"id": ""}, "id must match"),
            ({"target": " "}, "target must be a non-empty string"),
        ):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, message):
                validate_guards(guards({**base, **change}))

    def test_slash_entries_must_be_one_command_token(self):
        rule = {"id": "S-x", "kind": "slash", "priority": 1, "target": "how", "match": ["/how now"]}
        with self.assertRaisesRegex(ValueError, "must look like /name"):
            validate_guards(guards(rule))

    def test_unknown_fact_and_duplicate_ids_fail(self):
        fact = {
            "id": "F-x",
            "kind": "fact",
            "fact": "has_pr",
            "priority": 1,
            "target": "how",
            "action": "invoke",
            "match": ["create a pull request"],
        }
        with self.assertRaisesRegex(ValueError, "fact must be one of"):
            validate_guards(guards(fact))
        with self.assertRaisesRegex(ValueError, r"duplicate rule IDs \['P-x'\]"):
            validate_guards(guards(phrase_rule("P-x", ["use the how skill"]), phrase_rule("P-x", ["use the why skill"])))

    def test_catalog_without_a_guards_table_raises(self):
        with self.assertRaisesRegex(ValueError, "no compiled guards"):
            evaluate_guards(Turn("/deslop"), {})

    def test_load_guards_yaml_rejects_a_temp_file_with_a_short_phrase(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "guards.yaml"
            path.write_text(
                "version: 1\nrules:\n  - id: P-s\n    kind: phrase\n    priority: 1\n    target: how\n"
                "    match: [use how]\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "minimum is 12"):
                load_guards_yaml(path)


class StdlibRuntimeTest(unittest.TestCase):
    def test_evaluate_guards_runs_isolated_with_yaml_blocked(self):
        probe = (
            "import json, sys; sys.modules['yaml'] = None; before = set(sys.modules); sys.path.insert(0, sys.argv[1]); "
            "from router._guards import evaluate_guards; from router.decision import Turn; "
            "decision, grant = evaluate_guards(Turn(sys.argv[3]), {'guards': json.loads(sys.argv[2])}); "
            "print(grant.rule_id, sorted(m for m in set(sys.modules) - before "
            "if m.split('.')[0] not in sys.stdlib_module_names and m.split('.')[0] != 'router'))"
        )
        result = subprocess.run(
            [sys.executable, "-I", "-c", probe, str(SCRIPTS), json.dumps(shipped()), AUTO_MODE_REQUEST],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual((result.returncode, result.stdout), (0, f"{GRANT_ID} []\n"), result.stderr)


def mode_grant_references(source: str) -> list[int]:
    tree = ast.parse(source)
    annotations = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and node.annotation:
            annotations.update(map(id, ast.walk(node.annotation)))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns:
            annotations.update(map(id, ast.walk(node.returns)))
        elif isinstance(node, ast.AnnAssign):
            annotations.update(map(id, ast.walk(node.annotation)))
    names = {"ModeGrant"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names.update(a.asname for a in node.names if a.name == "ModeGrant" and a.asname)
    lines = []
    for node in ast.walk(tree):
        if id(node) in annotations:
            continue
        if (isinstance(node, ast.Name) and node.id in names) or (
            isinstance(node, ast.Attribute) and node.attr == "ModeGrant"
        ):
            lines.append(node.lineno)
    return sorted(lines)


class ModeGrantFenceTest(unittest.TestCase):
    def test_detector_flags_every_construction_form(self):
        for source in (
            "from .decision import ModeGrant\nModeGrant('G', ('how',))",
            "from .decision import ModeGrant as MG\nMG('G', ('how',))",
            "from .decision import ModeGrant\nmake = ModeGrant\nmake('G', ('how',))",
            "from . import decision\ndecision.ModeGrant('G', ('how',))",
            "from .decision import ModeGrant\nobject.__new__(ModeGrant)",
        ):
            with self.subTest(source=source):
                self.assertNotEqual(mode_grant_references(source), [])

    def test_detector_allows_type_annotations(self):
        source = (
            "from __future__ import annotations\nfrom .decision import ModeGrant\n"
            "def f(grant: ModeGrant | None) -> ModeGrant | None:\n    held: ModeGrant | None = grant\n    return held\n"
        )
        self.assertEqual(mode_grant_references(source), [])

    def test_only_guards_constructs_mode_grant(self):
        offenders = {}
        for path in sorted(ROUTER_PACKAGE.glob("*.py")):
            if path.name in ("_guards.py", "decision.py"):
                continue
            if lines := mode_grant_references(path.read_text(encoding="utf-8")):
                offenders[path.name] = lines
        self.assertEqual(offenders, {})
        self.assertNotEqual(mode_grant_references((ROUTER_PACKAGE / "_guards.py").read_text(encoding="utf-8")), [])


def representative_turns(count: int) -> list[str]:
    log = "\n".join(f"2026-12-11T12:00:{i:02d}Z worker-{i} retrying fetch, attempt {i}" for i in range(40))
    templates = [
        "/draft-pr for branch {n}",
        "How does the catalog loader handle alias {n}?",
        "No skills, no subagents. What is {n} squared?",
        "Review PR {n} in auto mode and post the result.",
        "I'm running Cursor in auto mode. Review PR {n}.",
        "Please use the project-intro skill on repo {n}.",
        "Why was guard {n} built this way?",
        "Summarize this log for run {n}:\n```\n" + log + "\n```",
        "> Babysit PR {n} in auto mode\nWhat does that line mean?",
        "Create a pull request for branch {n}.",
        "Fix the flaky test in suite {n}, but not in auto mode.",
        "Rename variable x{n} to count in utils.py",
    ]
    return [templates[i % len(templates)].format(n=i) for i in range(count)]


class PerfTest(GuardTestCase):
    def test_p95_is_under_two_ms_over_a_thousand_turns(self):
        turns = representative_turns(1000)
        self.evaluate(turns[0])
        samples = []
        for text in turns:
            start = time.perf_counter()
            self.evaluate(text)
            samples.append((time.perf_counter() - start) * 1000)
        samples.sort()
        p95 = samples[int(len(samples) * 0.95) - 1]
        self.assertLess(p95, 2.0, f"p95 {p95:.3f} ms")


class AdversarialInputTest(GuardTestCase):
    LIMIT_SECONDS = 0.1
    SIZE = 192 * 1024

    def assertFast(self, text: str):
        runs = []
        for _ in range(3):
            start = time.perf_counter()
            self.evaluate(text)
            runs.append(time.perf_counter() - start)
        elapsed = min(runs)
        self.assertLess(elapsed, self.LIMIT_SECONDS, f"{elapsed:.3f} s")

    def test_a_long_backtick_run_is_linear(self):
        self.assertFast("x " + "`" * 4000)

    def test_a_long_backtick_run_closed_by_a_shorter_run_is_not_inline_code(self):
        self.assertEqual(strip_quoted("a ```` b ``` c"), "a ```` b ``` c")

    def test_a_long_newline_run_is_linear(self):
        self.assertFast("\n" * 4000)
        self.assertFast("a" + "\n" * 4000 + "b")

    def test_newline_runs_with_indentation_are_linear(self):
        self.assertFast("a" + "\n  " * 4000 + "b")

    def test_a_192_kb_single_clause_of_repeated_mode_phrases_is_linear(self):
        phrase = "run in auto mode "
        self.assertFast(phrase * (self.SIZE // len(phrase)))
        self.assertFast(phrase * (self.SIZE // len(phrase)) + "x " * 10000)
        self.assertFast(phrase + "x " * 10000)

    def test_a_192_kb_single_clause_of_repeated_negators_is_linear(self):
        self.assertFast("don't " * (self.SIZE // 6))
        self.assertFast("don't run in auto mode " * (self.SIZE // 23))
        self.assertFast("run in auto mode don't " * (self.SIZE // 23))
        self.assertFast("avoid " * (self.SIZE // 6))

    def test_a_192_kb_single_clause_of_repeated_or_not_is_linear(self):
        self.assertFast("or not " * (self.SIZE // 7))
        self.assertFast("auto mode or not " * (self.SIZE // 17))
        self.assertFast("run in auto mode or no " * (self.SIZE // 23))

    def test_a_192_kb_single_clause_with_no_question_mark_is_linear(self):
        self.assertFast("auto mode " * (self.SIZE // 10))
        self.assertFast("auto mode " * (self.SIZE // 10) + "?")

    def test_a_192_kb_line_of_unclosed_quotes_is_linear(self):
        self.assertFast("\u201ca" * (self.SIZE // 4))
        self.assertFast('"a' * (self.SIZE // 2))
        self.assertFast("\u201ca" * (self.SIZE // 4) + '"a' * (self.SIZE // 4))
        self.assertFast('"\u201ca' * (self.SIZE // 6))
        self.assertFast('"a" ' * (self.SIZE // 4))
        self.assertFast("\u201ca\u201d " * (self.SIZE // 6))
        self.assertFast('"a\n' * 4000)

    def test_a_192_kb_single_clause_of_session_openers_is_linear(self):
        for phrase in ("i'm running ", "we are in ", "i am in ", "we're now working "):
            with self.subTest(phrase=phrase):
                self.assertFast(phrase * (self.SIZE // len(phrase)))
                self.assertFast(phrase * (self.SIZE // len(phrase)) + "auto")
                self.assertFast(phrase * (self.SIZE // len(phrase)) + "auto mode")

    def test_a_192_kb_single_clause_of_bare_negators_is_linear(self):
        for word in ("not ", "nor ", "without ", "skip ", "stop "):
            with self.subTest(word=word):
                self.assertFast(word * (self.SIZE // len(word)))
                self.assertFast(word * (self.SIZE // len(word)) + "auto mode")

    def test_many_short_clauses_are_linear(self):
        self.assertFast("run in auto mode. " * (self.SIZE // 18))
        self.assertFast("run in auto mode? " * (self.SIZE // 18))
        self.assertFast("don't run in auto mode; " * (self.SIZE // 24))

    def test_a_long_newline_run_between_clauses_still_grants(self):
        self.assertEqual(self.evaluate("Hi.\n" + "\n" * 4000 + "Review PR 5 in auto mode")[1].rule_id, GRANT_ID)


if __name__ == "__main__":
    unittest.main()

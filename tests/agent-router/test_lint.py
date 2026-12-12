from __future__ import annotations

import dataclasses
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = next(
    p
    for p in (
        HERE.parents[1] / "skills" / "agent-router" / "scripts",
        HERE.parents[1] / "skills" / "devex" / "local-development" / "agent-router" / "scripts",
    )
    if p.is_dir()
)
sys.path.insert(0, str(SCRIPTS))

from router._lint import STOP_WORDS, CollisionFinding, check_collisions, content_words

PERF_BUDGET_SECONDS = 0.100


def route(route_id: str, intent: str, not_for: str | list[str] | None = None) -> dict:
    row = {"id": route_id, "intent": intent}
    if not_for is not None:
        row["not_for"] = not_for
    return row


def token_route(route_id: str, shared: range, own: str, own_count: int) -> dict:
    words = [f"shared{n}" for n in shared] + [f"{own}{n}" for n in range(own_count)]
    return route(route_id, " ".join(words))


def pair_with_overlap(shared: int, only_a: int, only_b: int) -> list[dict]:
    return [
        token_route("route-a", range(shared), "alpha", only_a),
        token_route("route-b", range(shared), "beta", only_b),
    ]


MONITOR_CI = route(
    "monitor-ci",
    "Watch the CI run on a pull request, poll its status until it settles, patch each failure as it appears, "
    "and report back when the run is green.",
)
RESOLVE_CI_FAILURE = route(
    "resolve-ci-failure",
    "Fix a CI job failure on a branch after the build finished, by reading its logs closely.",
)
PR_REVIEW_COMMENTS = route(
    "pr-review-comments",
    "Read the review comments on a pull request, fix the code, and reply to each one.",
    "Starting a new review.",
)
PR_ADD_REVIEW = route(
    "pr-add-review",
    "Read the pull request diff, write review comments on changed lines, and submit the review.",
    "Fixing review comments.",
)
ASK_BAYMAX = route(
    "ask-baymax",
    "Ask the Baymax assistant a question for the user and relay its answer.",
    "Checking a review channel for posted pull requests.",
)
AGENT_REVIEW_READY = route(
    "agent-review-ready",
    "Confirm an agent change is ready for review: tests pass, the description is filled in, and nobody has "
    "posted a blocking comment.",
    "Asking Baymax.",
)


def grouped_catalog(groups: int, per_group: int) -> list[dict]:
    rows = []
    for index in range(groups * per_group):
        group = index // per_group
        rows.append(route(f"r{index:02d}", f"grp{group}a grp{group}b grp{group}c own{index}"))
    return rows


class TokenizerTest(unittest.TestCase):
    def test_strips_stop_words_and_keeps_content_words(self):
        self.assertEqual(
            content_words("Use the CI logs when a build is failing and it is not for the user"),
            frozenset({"use", "ci", "logs", "build", "failing", "user"}),
        )

    def test_text_made_only_of_stop_words_has_no_tokens(self):
        self.assertEqual(content_words("It is not for the other of them, and so on."), frozenset())

    def test_every_stop_word_is_lowercase_letters(self):
        self.assertTrue(all(word.isalpha() and word == word.casefold() for word in STOP_WORDS))

    def test_case_and_punctuation_do_not_change_tokens(self):
        plain = content_words("Monitor CI status and fix failures")
        noisy = content_words("  MONITOR, ci -- STATUS; and (fix) Failures!!! ")
        self.assertEqual(plain, noisy)
        self.assertEqual(plain, frozenset({"monitor", "ci", "status", "fix", "failures"}))

    def test_hyphens_and_underscores_split_words(self):
        self.assertEqual(content_words("monitor-ci resolve_ci_failure"), frozenset({"monitor", "ci", "resolve", "failure"}))

    def test_apostrophes_join_instead_of_splitting(self):
        self.assertEqual(content_words("Don't fix pull request's \u2019tidy\u2019 logs"), frozenset({"fix", "pull", "requests", "tidy", "logs"}))

    def test_duplicate_words_count_once(self):
        self.assertEqual(content_words("review review REVIEW"), frozenset({"review"}))


class BandTest(unittest.TestCase):
    def only_finding(self, routes: list[dict]) -> CollisionFinding:
        findings = check_collisions(routes)
        self.assertEqual(len(findings), 1, findings)
        return findings[0]

    def test_exactly_one_quarter_fails(self):
        finding = self.only_finding(pair_with_overlap(shared=2, only_a=3, only_b=3))
        self.assertEqual((finding.route_a, finding.route_b, finding.score, finding.severity), ("route-a", "route-b", 0.25, "fail"))

    def test_just_under_one_quarter_warns_only(self):
        finding = self.only_finding(pair_with_overlap(shared=249, only_a=375, only_b=376))
        self.assertEqual((finding.score, finding.severity), (0.249, "warn"))

    def test_nine_of_thirty_seven_warns_not_fails(self):
        finding = self.only_finding(pair_with_overlap(shared=9, only_a=14, only_b=14))
        self.assertEqual((finding.score, finding.severity), (9 / 37, "warn"))

    def test_exactly_eight_hundredths_warns(self):
        finding = self.only_finding(pair_with_overlap(shared=2, only_a=11, only_b=12))
        self.assertEqual((finding.score, finding.severity), (0.08, "warn"))

    def test_just_under_eight_hundredths_is_clean(self):
        self.assertEqual(check_collisions(pair_with_overlap(shared=79, only_a=460, only_b=461)), [])

    def test_identical_descriptions_score_one_and_fail(self):
        finding = self.only_finding([route("a", "alpha beta gamma"), route("b", "gamma beta alpha")])
        self.assertEqual((finding.score, finding.severity), (1.0, "fail"))

    def test_disjoint_descriptions_are_clean(self):
        self.assertEqual(check_collisions([route("a", "alpha beta"), route("b", "gamma delta")]), [])

    def test_stop_words_alone_never_collide(self):
        self.assertEqual(check_collisions([route("a", "alpha for the other"), route("b", "beta for the other")]), [])

    def test_not_for_text_counts_toward_overlap(self):
        routes = [route("a", "alpha", "gamma delta epsilon"), route("b", "beta", "gamma delta epsilon")]
        finding = self.only_finding(routes)
        self.assertEqual((finding.score, finding.severity), (3 / 5, "fail"))

    def test_not_for_accepts_a_list_of_phrases(self):
        listed = [route("a", "alpha", ["gamma", "delta"]), route("b", "beta", ["delta", "epsilon"])]
        joined = [route("a", "alpha", "gamma delta"), route("b", "beta", "delta epsilon")]
        self.assertEqual(check_collisions(listed), check_collisions(joined))
        self.assertEqual(self.only_finding(listed).score, 1 / 5)

    def test_routes_without_content_words_do_not_divide_by_zero(self):
        self.assertEqual(check_collisions([route("a", "for the"), route("b", "of it")]), [])


class NormalizationTest(unittest.TestCase):
    def test_score_is_invariant_to_case_and_punctuation(self):
        base = check_collisions([PR_REVIEW_COMMENTS, PR_ADD_REVIEW])
        noisy = check_collisions(
            [
                route(
                    "pr-review-comments",
                    "READ the review comments on a PULL request; fix the code... and reply to EACH one!!!",
                    "starting a NEW review?",
                ),
                route(
                    "pr-add-review",
                    "read, the pull-request diff, write REVIEW comments on changed lines, and submit the review.",
                    "FIXING review comments",
                ),
            ]
        )
        self.assertEqual(len(base), 1)
        self.assertEqual(base, noisy)


class FixtureTest(unittest.TestCase):
    def test_c1_near_identical_review_routes_fail(self):
        [finding] = check_collisions([PR_REVIEW_COMMENTS, PR_ADD_REVIEW])
        self.assertEqual(
            finding,
            CollisionFinding("pr-add-review", "pr-review-comments", 5 / 17, "fail"),
        )

    def test_c2_c3_ci_pair_lands_in_the_warn_band(self):
        [finding] = check_collisions([MONITOR_CI, RESOLVE_CI_FAILURE])
        self.assertEqual(finding, CollisionFinding("monitor-ci", "resolve-ci-failure", 2 / 22, "warn"))
        self.assertEqual(round(finding.score, 2), 0.09)

    def test_lexical_blind_spot_monitor_ci_vs_resolve_ci_failure_stays_below_fail(self):
        [finding] = check_collisions([MONITOR_CI, RESOLVE_CI_FAILURE])
        self.assertEqual(finding.severity, "warn")
        self.assertLess(finding.score, 0.25)
        self.assertEqual(content_words(MONITOR_CI["intent"]) & content_words(RESOLVE_CI_FAILURE["intent"]), {"ci", "failure"})

    def test_c2_c3_pair_with_no_shared_words_reports_nothing(self):
        silent = route("resolve-ci-failure", "Diagnose a red build after it finished and patch the cause.")
        self.assertEqual(check_collisions([MONITOR_CI, silent]), [])

    def test_c11_baymax_versus_review_ready_scores_deterministically(self):
        runs = [check_collisions([ASK_BAYMAX, AGENT_REVIEW_READY]) for _ in range(3)]
        self.assertEqual(runs[0], runs[1])
        self.assertEqual(runs[1], runs[2])
        self.assertEqual(runs[0], [CollisionFinding("agent-review-ready", "ask-baymax", 3 / 25, "warn")])
        self.assertEqual(
            content_words(ASK_BAYMAX["intent"] + " " + ASK_BAYMAX["not_for"])
            & content_words(AGENT_REVIEW_READY["intent"] + " " + AGENT_REVIEW_READY["not_for"]),
            {"baymax", "posted", "review"},
        )

    def test_the_four_fixtures_together_report_each_pair_once_worst_first(self):
        catalog = [MONITOR_CI, RESOLVE_CI_FAILURE, PR_REVIEW_COMMENTS, PR_ADD_REVIEW, ASK_BAYMAX, AGENT_REVIEW_READY]
        pairs = {(f.route_a, f.route_b): f for f in check_collisions(catalog)}
        self.assertEqual(pairs[("pr-add-review", "pr-review-comments")].severity, "fail")
        self.assertEqual(pairs[("monitor-ci", "resolve-ci-failure")].severity, "warn")
        self.assertEqual(pairs[("agent-review-ready", "ask-baymax")].severity, "warn")
        self.assertEqual(check_collisions(catalog)[0].route_a, "pr-add-review")


class CatalogTest(unittest.TestCase):
    def test_fifteen_disjoint_routes_pass_clean(self):
        routes = [route(f"route-{n:02d}", f"topic{n}one topic{n}two topic{n}three", f"avoid{n}") for n in range(15)]
        self.assertEqual(check_collisions(routes), [])

    def test_empty_and_single_route_catalogs_are_clean(self):
        self.assertEqual(check_collisions([]), [])
        self.assertEqual(check_collisions([route("only", "alpha beta")]), [])

    def test_sixty_four_routes_come_back_in_one_fixed_order(self):
        catalog = grouped_catalog(groups=8, per_group=8)
        expected = [
            CollisionFinding(f"r{a:02d}", f"r{b:02d}", 3 / 5, "fail")
            for group in range(8)
            for a, b in combinations(range(group * 8, group * 8 + 8), 2)
        ]
        self.assertEqual(len(expected), 224)
        self.assertEqual(check_collisions(catalog), expected)
        shuffled = list(catalog)
        random.Random(7).shuffle(shuffled)
        self.assertEqual(check_collisions(shuffled), expected)
        self.assertEqual(check_collisions(list(reversed(catalog))), expected)

    def test_score_ties_break_on_route_names(self):
        catalog = [route("c", "x1 x2"), route("b", "x1 x2"), route("a", "x1 x2")]
        self.assertEqual([(f.route_a, f.route_b) for f in check_collisions(catalog)], [("a", "b"), ("a", "c"), ("b", "c")])

    def test_higher_scores_sort_first(self):
        catalog = [route("a", "x1 x2 x3 x4"), route("b", "x1 x2 y1 y2"), route("c", "x1 x2 x3 x4 z1")]
        scores = [f.score for f in check_collisions(catalog)]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertGreater(len(set(scores)), 1)

    def test_route_a_is_the_smaller_id_whatever_the_input_order(self):
        forward = check_collisions([route("alpha", "x1 x2"), route("zulu", "x1 x2")])
        backward = check_collisions([route("zulu", "x1 x2"), route("alpha", "x1 x2")])
        self.assertEqual(forward, backward)
        self.assertEqual((forward[0].route_a, forward[0].route_b), ("alpha", "zulu"))

    def test_finding_is_frozen(self):
        [finding] = check_collisions([route("a", "x1 x2"), route("b", "x1 x2")])
        with self.assertRaises(dataclasses.FrozenInstanceError):
            finding.score = 0.0

    def test_extra_route_fields_are_ignored(self):
        extra = {**route("a", "x1 x2"), "aliases": ["x1"], "kind": "skill"}
        self.assertEqual(len(check_collisions([extra, route("b", "x1 x2")])), 1)


class MalformedInputTest(unittest.TestCase):
    def test_duplicate_ids_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate route id 'a'"):
            check_collisions([route("a", "x1"), route("a", "y1")])

    def test_missing_or_blank_id_is_rejected(self):
        for bad in ({"intent": "x1"}, {"id": "", "intent": "x1"}, {"id": "  ", "intent": "x1"}, {"id": 7, "intent": "x1"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check_collisions([bad])

    def test_missing_or_non_text_intent_is_rejected(self):
        for bad in ({"id": "a"}, {"id": "a", "intent": None}, {"id": "a", "intent": ["x1"]}):
            with self.subTest(bad=bad), self.assertRaisesRegex(TypeError, "intent must be text"):
                check_collisions([bad])

    def test_non_text_not_for_is_rejected(self):
        for bad in (7, ["ok", 3], {"x": "y"}):
            with self.subTest(bad=bad), self.assertRaisesRegex(TypeError, "not_for must be text"):
                check_collisions([route("a", "x1", bad)])


class IsolatedModeTest(unittest.TestCase):
    PROBE = (
        "import json, sys; sys.path.insert(0, sys.argv[1]); before = set(sys.modules); "
        "from router._lint import check_collisions; "
        "rows = check_collisions(json.loads(sys.argv[2])); "
        "print(json.dumps([[f.route_a, f.route_b, f.score, f.severity] for f in rows])); "
        "print(sorted(m for m in set(sys.modules) - before "
        "if m.split('.')[0] not in sys.stdlib_module_names and m.split('.')[0] != 'router'))"
    )

    def run_probe(self, routes: list[dict]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", "-S", "-c", self.PROBE, str(SCRIPTS), json.dumps(routes)],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_runs_under_isolated_mode_with_stdlib_only(self):
        result = self.run_probe([PR_REVIEW_COMMENTS, PR_ADD_REVIEW])
        self.assertEqual(result.returncode, 0, result.stderr)
        findings, extra_modules = result.stdout.splitlines()
        self.assertEqual(json.loads(findings), [["pr-add-review", "pr-review-comments", 5 / 17, "fail"]])
        self.assertEqual(extra_modules, "[]")

    def test_two_isolated_runs_print_the_same_bytes(self):
        catalog = grouped_catalog(groups=8, per_group=8)
        first, second = self.run_probe(catalog), self.run_probe(catalog)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout)


def catalog_routes(*rows: dict) -> list[dict]:
    return [
        {
            "not_for": f"Work for {row['id']}.",
            **row,
            "kind": "skill",
            "invocation": "model",
            "aliases": [],
            "playbooks": [],
            "realizations": {"cursor": row["id"], "claude": row["id"]},
        }
        for row in rows
    ]


class RouterCheckTest(unittest.TestCase):
    def skill_root(self, routes: list[dict]) -> Path:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        refs = root / "references"
        refs.mkdir()
        (refs / "catalog.yaml").write_text(json.dumps({"routes": routes}), encoding="utf-8")
        built = subprocess.run(
            [sys.executable, "-m", "router", "build", "--root", str(root)],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONPATH": str(SCRIPTS), "PYTHONDONTWRITEBYTECODE": "1"},
            check=False,
        )
        self.assertEqual(built.returncode, 0, built.stderr)
        return root

    def run_check(self, root: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "router", "check", "--root", str(root)],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONPATH": str(SCRIPTS), "PYTHONDONTWRITEBYTECODE": "1"},
            check=False,
        )

    def test_a_fresh_bundle_with_a_fail_band_pair_fails_naming_both_routes(self):
        result = self.run_check(self.skill_root(catalog_routes(PR_REVIEW_COMMENTS, PR_ADD_REVIEW)))
        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stderr, r"\A\S+catalog\.json: routes pr-add-review and pr-review-comments share 0\.29 ")
        self.assertEqual(len(result.stderr.splitlines()), 1)

    def test_a_warn_band_pair_passes_silently(self):
        routes = catalog_routes(MONITOR_CI, RESOLVE_CI_FAILURE)
        self.assertEqual([f.severity for f in check_collisions(routes)], ["warn"])
        result = self.run_check(self.skill_root(routes))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))


class PerformanceTest(unittest.TestCase):
    def test_sixty_four_routes_lint_under_the_p95_budget(self):
        rng = random.Random(11)
        vocabulary = [f"word{n}" for n in range(400)]
        catalog = [route(f"route-{n:02d}", " ".join(rng.sample(vocabulary, 14)), " ".join(rng.sample(vocabulary, 6))) for n in range(64)]
        self.assertEqual(len(list(combinations(catalog, 2))), 2016)
        samples = []
        for _ in range(20):
            start = time.perf_counter()
            check_collisions(catalog)
            samples.append(time.perf_counter() - start)
        samples.sort()
        self.assertLess(samples[18], PERF_BUDGET_SECONDS)


if __name__ == "__main__":
    unittest.main()

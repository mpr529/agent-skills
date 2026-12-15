from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SKILL = REPO / "skills" / "devex" / "local-development" / "agent-router"
TABLE = SKILL / "references" / "model-table.json"
sys.path.insert(0, str(SKILL / "scripts"))

import router
from router._table import TableError, load_table, validate


def _shipped() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8"))


class ShippedTableTest(unittest.TestCase):
    def test_the_committed_table_passes_check(self):
        self.assertEqual(router.check(SKILL), [])

    def test_loads_four_classes_and_the_unclassified_fallback(self):
        table = load_table(TABLE)
        self.assertEqual(sorted(table.classes), ["bulk-subagent", "everyday-edit", "hard-multi-file", "long-autonomous"])
        self.assertEqual(table.fallback_class, "unclassified")

    def test_first_candidate_per_class_is_the_pick_from_the_findings(self):
        table = load_table(TABLE)
        picks = {
            "everyday-edit": ("gemini-4-neon-medium", "medium"),
            "hard-multi-file": ("gemini-4-neon-high", "high"),
            "bulk-subagent": ("claude-haiku-5-5-thinking-xhigh", "xhigh"),
            "long-autonomous": ("claude-opus-5-5-max", "max"),
        }
        for class_id, (model, effort) in picks.items():
            with self.subTest(class_id=class_id):
                candidate = table.first_candidate(class_id)
                self.assertEqual((candidate.model, candidate.effort), (model, effort))

    def test_sha256_is_the_digest_of_the_file_bytes(self):
        self.assertEqual(load_table(TABLE).sha256, hashlib.sha256(TABLE.read_bytes()).hexdigest())

    def test_no_candidate_is_auto_or_inherit(self):
        for entry in _shipped()["classes"]:
            for candidate in entry["candidates"]:
                with self.subTest(model=candidate["model"]):
                    self.assertNotIn(candidate["model"].casefold(), ("auto", "inherit", "default"))


class ValidateTest(unittest.TestCase):
    def assertProblem(self, data: dict, fragment: str) -> None:
        problems = validate(data)
        self.assertTrue(any(fragment in p for p in problems), f"no problem mentions {fragment!r}: {problems}")

    def edit_candidate(self, **changes) -> dict:
        data = copy.deepcopy(_shipped())
        data["classes"][0]["candidates"][0].update(changes)
        return data

    def test_class_with_no_cleared_candidates_is_refused(self):
        data = copy.deepcopy(_shipped())
        for candidate in data["classes"][0]["candidates"]:
            candidate["clearance"] = "pending"
        self.assertProblem(data, "needs at least one 'cleared' candidate")

    def test_blank_clearance_is_refused(self):
        self.assertProblem(self.edit_candidate(clearance=""), "clearance must be a non-empty string")

    def test_auto_is_never_a_pinnable_model(self):
        self.assertProblem(self.edit_candidate(model="auto"), "not a pinnable model slug")
        for model in ("Auto", "AUTO"):
            with self.subTest(model=model):
                self.assertProblem(self.edit_candidate(model=model), "must be a lowercase slug")

    def test_inherit_is_not_a_candidate_model(self):
        self.assertProblem(self.edit_candidate(model="inherit", effort="medium"), "not a pinnable model slug")

    def test_default_is_not_a_candidate_model(self):
        self.assertProblem(self.edit_candidate(model="default", effort="medium"), "not a pinnable model slug")

    def test_model_must_end_in_its_effort_tier(self):
        for label, changes in (
            ("wrong-tier", {"effort": "high"}),
            ("xhigh-labelled-high", {"model": "gemini-4-neon-xhigh", "effort": "high"}),
            ("tier-in-middle", {"model": "gemini-4-high-medium", "effort": "high"}),
        ):
            with self.subTest(case=label):
                self.assertProblem(self.edit_candidate(**changes), "must end in -high")

    def test_unknown_effort_is_refused(self):
        self.assertProblem(self.edit_candidate(effort="ultra"), "effort 'ultra'")

    def test_family_must_be_on_the_approved_list(self):
        self.assertProblem(self.edit_candidate(family="gpt-6"), "family 'gpt-6' is not on approved_families")

    def test_snapshot_must_be_a_real_date(self):
        self.assertProblem(self.edit_candidate(snapshot="2026-13-01"), "not a real date")
        self.assertProblem(self.edit_candidate(snapshot="Dec 15 2026"), "must be a YYYY-MM-DD date")

    def test_candidate_keys_are_exact(self):
        data = copy.deepcopy(_shipped())
        data["classes"][0]["candidates"][0]["note"] = "extra"
        self.assertProblem(data, "a candidate needs exactly the keys")

    def test_top_level_keys_are_exact(self):
        data = copy.deepcopy(_shipped())
        data["owner"] = "someone"
        self.assertProblem(data, "the table keys must be exactly")

    def test_duplicate_class_id_is_refused(self):
        data = copy.deepcopy(_shipped())
        data["classes"].append(copy.deepcopy(data["classes"][0]))
        self.assertProblem(data, "appears twice")

    def test_unclassified_cannot_be_a_class_row(self):
        data = copy.deepcopy(_shipped())
        data["classes"][0]["id"] = "unclassified"
        self.assertProblem(data, "is the fallback and cannot be a class row")

    def test_class_id_must_be_lowercase_words_joined_by_hyphens(self):
        data = copy.deepcopy(_shipped())
        data["classes"][0]["id"] = "Everyday_Edit"
        self.assertProblem(data, "must be lowercase words joined by hyphens")

    def test_a_class_needs_a_candidate(self):
        data = copy.deepcopy(_shipped())
        data["classes"][0]["candidates"] = []
        self.assertProblem(data, "needs at least one candidate")

    def test_fallback_must_be_unclassified_on_inherit(self):
        data = copy.deepcopy(_shipped())
        data["fallback"]["model"] = "gemini-4-neon-medium"
        self.assertProblem(data, "fallback must name class 'unclassified' with model 'inherit'")

    def test_schema_and_tool_are_pinned(self):
        data = copy.deepcopy(_shipped())
        data["schema"] = "model-table/2"
        data["tool"] = "claude"
        problems = validate(data)
        self.assertTrue(any("schema must be" in p for p in problems))
        self.assertTrue(any("tool must be" in p for p in problems))

    def test_the_shipped_data_has_no_problems(self):
        self.assertEqual(validate(_shipped()), [])


class LoadTableTest(unittest.TestCase):
    def write(self, text: str) -> Path:
        path = Path(tempfile.mkdtemp()) / "model-table.json"
        path.write_text(text, encoding="utf-8")
        self.addCleanup(path.parent.joinpath(path.name).unlink, missing_ok=True)
        return path

    def test_invalid_json_is_a_table_error(self):
        with self.assertRaises(TableError) as raised:
            load_table(self.write("{not json"))
        self.assertIn("not valid JSON", str(raised.exception))

    def test_a_missing_file_is_a_table_error(self):
        with self.assertRaises(TableError):
            load_table(Path(tempfile.mkdtemp()) / "absent.json")

    def test_skips_uncleared_candidate_and_picks_first_cleared(self):
        data = _shipped()
        data["classes"][0]["candidates"][0]["clearance"] = "pending"
        table = load_table(self.write(json.dumps(data)))
        candidate = table.first_candidate("everyday-edit")
        self.assertEqual((candidate.model, candidate.effort), ("claude-opus-5-5-medium", "medium"))

    def test_revoking_a_secondary_candidate_does_not_break_other_classes(self):
        data = _shipped()
        bulk = next(c for c in data["classes"] if c["id"] == "bulk-subagent")
        bulk["candidates"][1]["clearance"] = "revoked"
        table = load_table(self.write(json.dumps(data)))
        self.assertEqual(table.first_candidate("everyday-edit").model, "gemini-4-neon-medium")
        self.assertEqual(table.first_candidate("bulk-subagent").model, "claude-haiku-5-5-thinking-xhigh")

    def test_a_bad_table_reports_every_problem_in_one_error(self):
        data = _shipped()
        for candidate in data["classes"][0]["candidates"]:
            candidate["clearance"] = "pending"
        data["classes"][1]["candidates"][0]["model"] = "auto"
        with self.assertRaises(TableError) as raised:
            load_table(self.write(json.dumps(data)))
        self.assertIn("needs at least one 'cleared' candidate", str(raised.exception))
        self.assertIn("not a pinnable model slug", str(raised.exception))


if __name__ == "__main__":
    unittest.main()

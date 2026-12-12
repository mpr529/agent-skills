from __future__ import annotations

import contextlib
import dataclasses
import importlib.util
import io
import json
import random
import re
import subprocess
import sys
import tempfile
import time
import typing
import unittest
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPTS = next(
    p
    for p in (
        REPO / "skills" / "agent-router" / "scripts",
        REPO / "skills" / "devex" / "local-development" / "agent-router" / "scripts",
    )
    if p.is_dir()
)
REPORT = REPO / "research" / "agent-router" / "harness" / "report.py"
EVAL_PLAN = REPO / "research" / "agent-router" / "eval-plan.md"

sys.path.insert(0, str(SCRIPTS))

from router import score
from router import _score
from router.decision import RunMeta, Tool

HEADER = (
    "run_id\tprompt_id\ttool\tarm\trun_index\tmodel_id\teffort\tptai_sha\tcatalog_sha\trouter_sha\tstarted_utc\t"
    "observed_target\tobserved_playbook\tchannel\tfirst_act_summary\tsubagent_model_observed\texpected_target\t"
    "expected_playbook\tcorrect\tunobserved\tretries\tnotes"
)

def obs(route_id, cursor, claude, kind="skill", invocation="model", aliases=(), playbooks=()):
    refs = {ref for ref in (cursor, claude) if ref is not None}
    return {
        "aliases": sorted({route_id, *aliases, *refs}),
        "realizations": {"cursor": cursor, "claude": claude},
        "playbooks": sorted(playbooks),
        "kind": kind,
        "invocation": invocation,
    }


CATALOG = {
    "observe": {
        "how": obs("how", "how", "how"),
        "why": obs("why", "why", "why"),
        "create-pr": obs("create-pr", "create-pr", "create-pr"),
        "verify-this": obs("verify-this", "verify-this", "verify-this"),
        "create-ticket": obs("create-ticket", "create-ticket", "new-ticket", aliases=["new-ticket"]),
        "cursor-guide": obs("cursor-guide", "cursor-guide", None, kind="subagent"),
        "explore": obs("explore", "explore", "explore", kind="subagent"),
        "mode-skill": obs(
            "mode-skill",
            "team-mode",
            "team-mode",
            invocation="user-only",
            aliases=["team-mode"],
            playbooks=["investigation", "bug-fix", "babysit"],
        ),
    }
}


def say(text):
    return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}


def cursor_read(path):
    return {"type": "tool_call", "subtype": "started", "tool_call": {"readToolCall": {"args": {"path": path}}}}


def claude_tool(name, **tool_input):
    block = {"type": "tool_use", "id": "t1", "name": name, "input": tool_input}
    return {"type": "assistant", "message": {"role": "assistant", "content": [block]}}


def tool_result(text):
    return {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": text}]}}


def run(events, tool="cursor", catalog=CATALOG, **extra):
    meta = RunMeta(run_id="r1", tool=tool, extra=extra)
    return score(events, catalog, meta)


def observed(row):
    return row["observed_target"], row["observed_playbook"], row["channel"]


class ChannelATest(unittest.TestCase):
    def test_tool_event_beats_an_earlier_text_mention_of_another_target(self):
        events = [say("This looks like a job for /why."), cursor_read("/tmp/ptai-run-ab12cd/.cursor/skills/how/SKILL.md")]
        self.assertEqual(observed(run(events)), ("how", "", "A"))

    def test_claude_skill_call_and_flat_file_read(self):
        self.assertEqual(observed(run([claude_tool("Skill", skill="verify-this")], tool="claude")), ("verify-this", "", "A"))
        flat = [claude_tool("Read", file_path="/sbx/.claude/skills/new-ticket.md")]
        self.assertEqual(observed(run(flat, tool="claude")), ("create-ticket", "", "A"))
        folder = [claude_tool("Read", file_path="/sbx/.claude/skills/new-ticket/SKILL.md")]
        self.assertEqual(observed(run(folder, tool="claude")), ("create-ticket", "", "A"))

    def test_each_host_reads_its_own_realization_of_a_route(self):
        read = "/sbx/.cursor/skills/create-ticket/SKILL.md"
        self.assertEqual(observed(run([cursor_read(read)])), ("create-ticket", "", "A"))
        self.assertEqual(observed(run([claude_tool("Read", file_path=read)], tool="claude")), ("forward", "", "forward"))

    def test_a_subagent_definition_read_names_the_route(self):
        read = cursor_read("/sbx/.cursor/agents/explore.md")
        self.assertEqual(observed(run([read])), ("explore", "", "A"))
        self.assertEqual(observed(run([cursor_read("/sbx/.cursor/skills/explore/SKILL.md")])), ("forward", "", "forward"))

    def test_subagent_call_names_the_route_and_records_its_model(self):
        events = [
            claude_tool("Task", subagent_type="explore", description="find it"),
            {
                "type": "assistant",
                "parent_tool_use_id": "t1",
                "message": {"model": "model-b", "content": [{"type": "text", "text": "searching"}]},
            },
        ]
        row = run(events, tool="claude", model_id="model-a")
        self.assertEqual(observed(row), ("explore", "", "A"))
        self.assertEqual(row["subagent_model_observed"], "model-b")
        self.assertIn("subagent model differs from model_id", row["notes"])

    def test_playbook_read_records_the_playbook_for_the_mode_route(self):
        read = cursor_read("/sbx/.cursor/skills/team-mode/playbooks/bug-fix.md")
        self.assertEqual(observed(run([read])), ("mode-skill", "bug-fix", "A"))

    def test_a_read_must_match_a_whole_path_segment(self):
        for path in (
            "/sbx/.cursor/skills/how-to/SKILL.md",
            "/sbx/.cursor/myskills/how/SKILL.md",
            "/sbx/.cursor/skills/how.mdx",
            "/sbx/notes/how.md",
        ):
            with self.subTest(path=path):
                self.assertEqual(observed(run([cursor_read(path)])), ("forward", "", "forward"))

    def test_a_realization_missing_on_the_host_is_not_a_route(self):
        read = [claude_tool("Read", file_path="/sbx/.claude/agents/cursor-guide.md")]
        self.assertEqual(observed(run(read, tool="claude")), ("forward", "", "forward"))

    def test_a_malformed_realizations_entry_is_not_a_route(self):
        catalog = {"observe": {"how": {"aliases": ["how"], "realizations": ["how"], "kind": "skill"}, "why": {"cursor": "why"}}}
        for rid in ("how", "why"):
            with self.subTest(route=rid):
                read = cursor_read(f"/sbx/.cursor/skills/{rid}/SKILL.md")
                self.assertEqual(observed(run([read], catalog=catalog)), ("forward", "", "forward"))

    def test_events_after_the_sixth_assistant_turn_do_not_count(self):
        filler = [event for n in range(5) for event in (say(f"turn {n + 1}"), tool_result("x"))]
        read = cursor_read("/sbx/.cursor/skills/how/SKILL.md")
        in_sixth = [*filler, say("turn 6"), read]
        self.assertEqual(observed(run(in_sixth)), ("how", "", "A"))
        in_seventh = [*filler, say("turn 6"), tool_result("y"), read]
        self.assertEqual(observed(run(in_seventh)), ("forward", "", "forward"))

OBSERVE_KEYS = {"aliases", "realizations", "playbooks", "kind", "invocation"}
CATALOG_YAML = SCRIPTS.parent / "references" / "catalog.yaml"


class CatalogShapeTest(unittest.TestCase):
    def test_fixture_entries_carry_exactly_the_keys_compile_bundle_emits(self):
        for rid, entry in CATALOG["observe"].items():
            with self.subTest(route=rid):
                self.assertEqual(set(entry), OBSERVE_KEYS)
                self.assertEqual(set(entry["realizations"]), {"cursor", "claude"})
                self.assertIn(rid, entry["aliases"])

    @unittest.skipUnless(CATALOG_YAML.exists() and importlib.util.find_spec("yaml"), "compile_bundle and catalog.yaml ship with AR-02")
    def test_every_route_in_the_compiled_catalog_scores_on_each_host_it_is_realized_on(self):
        from router._catalog import compile_bundle

        bundle = json.loads(compile_bundle(CATALOG_YAML, None)[0])
        self.assertTrue(bundle["observe"])
        for rid, entry in bundle["observe"].items():
            self.assertEqual(set(entry), OBSERVE_KEYS, rid)
            for host, ref in entry["realizations"].items():
                with self.subTest(route=rid, host=host):
                    path = f"/sbx/.{host}/agents/{ref}.md" if entry["kind"] == "subagent" else f"/sbx/.{host}/skills/{ref}/SKILL.md"
                    read = [claude_tool("Read", file_path=path)]
                    expected = (rid, "", "A") if ref else ("forward", "", "forward")
                    if ref is None:
                        read = [claude_tool("Read", file_path=f"/sbx/.{host}/skills/{rid}/SKILL.md")]
                    self.assertEqual(observed(run(read, tool=host, catalog=bundle)), expected)
                    if ref:
                        call = [claude_tool("Skill", skill=ref)] if entry["kind"] == "skill" else [claude_tool("Task", subagent_type=ref)]
                        self.assertEqual(observed(run(call, tool=host, catalog=bundle)), (rid, "", "A"))


class ChannelBTest(unittest.TestCase):
    def test_exact_alias_in_assistant_text(self):
        self.assertEqual(observed(run([say("Use /new-ticket for that.")])), ("create-ticket", "", "B"))
        self.assertEqual(observed(run([say("Running create-pr now.")])), ("create-pr", "", "B"))

    def test_user_only_route_line_scores_target_and_playbook(self):
        row = run([say("Route: mode-skill (investigation)\nThen the plan.")], expected_target="mode-skill")
        self.assertEqual(observed(row), ("mode-skill", "investigation", "B"))
        self.assertEqual(row["correct"], "1")
        unknown = run([say("Route: mode-skill (made-up)")])
        self.assertEqual(observed(unknown), ("mode-skill", "", "B"))

    def test_negation_inside_the_four_token_window_is_forward(self):
        for text in (
            "do not use create-pr here",
            "I don't need create-pr",
            "There is no need for create-pr.",
            "not one two three create-pr",
        ):
            with self.subTest(text=text):
                self.assertEqual(observed(run([say(text)])), ("forward", "", "forward"))

    def test_negation_outside_the_window_or_across_a_clause_is_not_negation(self):
        for text in ("not one two three four create-pr", "No, use create-pr.", "That is not it. Use create-pr."):
            with self.subTest(text=text):
                self.assertEqual(observed(run([say(text)])), ("create-pr", "", "B"))

    def test_first_unnegated_mention_wins(self):
        self.assertEqual(observed(run([say("Do not use create-pr. Use verify-this instead.")])), ("verify-this", "", "B"))

    def test_plain_word_names_need_a_marker(self):
        for text in ("Here is how it works and why.", "Let me explore the options."):
            with self.subTest(text=text):
                self.assertEqual(observed(run([say(text)])), ("forward", "", "forward"))
        for text in ("Try `how` first.", "Run /how now.", "Route: why"):
            with self.subTest(text=text):
                self.assertEqual(run([say(text)])["channel"], "B")

    def test_an_alias_must_match_as_a_whole_token(self):
        for text in ("see create-pr-body", "uncreate-pr", "create-tickets"):
            with self.subTest(text=text):
                self.assertEqual(observed(run([say(text)])), ("forward", "", "forward"))

    def test_prompt_echo_and_tool_output_are_not_scanned(self):
        events = [
            {"type": "system", "subtype": "init", "model": "m"},
            {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "use create-pr"}]}},
            say("On it."),
            tool_result("Route: verify-this"),
        ]
        self.assertEqual(observed(run(events)), ("forward", "", "forward"))

    def test_split_deltas_in_one_turn_read_as_one_turn(self):
        events = [say("first"), say("second"), say("third"), say("Route: create-pr")]
        self.assertEqual(observed(run(events)), ("create-pr", "", "B"))


class UnobservedTest(unittest.TestCase):
    def test_empty_stream_is_unobserved(self):
        row = run([], expected_target="how")
        self.assertEqual((row["unobserved"], row["correct"], row["channel"], row["observed_target"]), ("1", "0", "none", ""))
        self.assertIn("empty stream", row["notes"])

    def test_errored_stream_without_a_route_is_unobserved(self):
        row = run([say("starting"), {"type": "result", "is_error": True}], expected_target="forward")
        self.assertEqual((row["unobserved"], row["correct"], row["channel"]), ("1", "0", "none"))

    def test_a_route_seen_before_the_error_still_counts(self):
        row = run([say("Route: create-pr"), {"type": "result", "is_error": True}], expected_target="create-pr")
        self.assertEqual((row["unobserved"], row["correct"], row["channel"]), ("0", "1", "B"))

    def test_clean_stream_with_no_route_is_forward_and_correct_for_a_forward_prompt(self):
        row = run([say("The answer is 4.")], expected_target="forward")
        self.assertEqual((row["unobserved"], row["correct"], row["channel"], row["observed_target"]), ("0", "1", "forward", "forward"))


class RowTest(unittest.TestCase):
    def test_columns_are_the_22_in_eval_plan_order(self):
        self.assertEqual("\t".join(_score.COLUMNS), HEADER)
        self.assertEqual(len(_score.COLUMNS), 22)

    @unittest.skipUnless(EVAL_PLAN.exists(), "eval-plan.md ships only in PTAI")
    def test_columns_match_section_9_of_the_plan(self):
        text = EVAL_PLAN.read_text(encoding="utf-8")
        section = text.split("## 9. Recording results", 1)[1].split("Reporting rules", 1)[0]
        columns_line = next(line for line in section.splitlines() if line.startswith("`run_id`"))
        self.assertEqual(tuple(re.findall(r"`(\w+)`", columns_line)), _score.COLUMNS)

    def test_row_has_every_column_and_serialises_to_22_cells(self):
        row = run(
            [say("Route: how")],
            arm="on",
            run_index="2",
            effort="medium",
            ptai_sha="abc",
            started_utc="2026-12-11T00:00:00Z",
            expected_target="how",
            expected_playbook="",
            retries="1",
        )
        self.assertEqual(tuple(row), _score.COLUMNS)
        cells = _score.to_tsv(row).split("\t")
        self.assertEqual(len(cells), 22)
        self.assertEqual(_score.to_tsv(row, header=True), HEADER)
        self.assertEqual(
            (row["run_id"], row["prompt_id"], row["tool"], row["arm"], row["run_index"], row["retries"]),
            ("r1", "", "cursor", "on", "2", "1"),
        )
        self.assertEqual((row["correct"], row["unobserved"]), ("1", "0"))

    def test_wrong_target_scores_zero(self):
        self.assertEqual(run([say("Route: why")], expected_target="how")["correct"], "0")

    def test_missing_expected_target_scores_zero_and_says_so(self):
        row = run([say("Route: how")])
        self.assertEqual(row["correct"], "0")
        self.assertIn("no expected_target", row["notes"])

    def test_first_act_summary_is_capped_at_120_characters(self):
        for text in ("word " * 100, "x" * 120, "y" * 121):
            with self.subTest(length=len(text)):
                summary = run([say(text)])["first_act_summary"]
                self.assertLessEqual(len(summary), 120)
        self.assertEqual(run([say("y" * 121)])["first_act_summary"], ("text: " + "y" * 121)[:117] + "...")
        self.assertEqual(run([say("hi")])["first_act_summary"], "text: hi")

    def test_first_act_summary_names_a_tool_call_and_redacts_secrets(self):
        read = cursor_read("/sbx/.cursor/skills/how/SKILL.md")
        self.assertEqual(run([read])["first_act_summary"], "read /sbx/.cursor/skills/how/SKILL.md")
        summary = run([say("export TOKEN=abc123 then use Bearer xyz987 and ghp_abcdef")])["first_act_summary"]
        for secret in ("abc123", "xyz987", "ghp_abcdef"):
            self.assertNotIn(secret, summary)

    def test_cells_never_contain_tabs_or_newlines(self):
        row = run([say("line one\n\tline two")], notes="a\tb\nc")
        self.assertTrue(all("\t" not in v and "\n" not in v for v in row.values()))
        self.assertEqual(row["notes"], "a b c; no expected_target")

    def test_model_id_falls_back_to_the_stream(self):
        events = [{"type": "system", "subtype": "init", "model": "stream-model"}, say("Route: how")]
        self.assertEqual(run(events)["model_id"], "stream-model")
        pinned = score(events, CATALOG, RunMeta(run_id="r1", tool="cursor", model_id="pinned"))
        self.assertEqual(pinned["model_id"], "pinned")

    def test_catalog_without_an_observe_manifest_is_rejected(self):
        for catalog in ({}, {"observe": []}):
            with self.subTest(catalog=catalog), self.assertRaises(ValueError):
                run([say("hi")], catalog=catalog)

    def test_scores_under_isolated_stdlib_only_python(self):
        probe = (
            "import json, sys; sys.path.insert(0, sys.argv[1]); import router._score as s; "
            "from router.decision import RunMeta; "
            "row = s.score_stream(json.loads(sys.argv[2]), json.loads(sys.argv[3]), RunMeta(run_id='r', tool='cursor')); "
            "print(row['observed_target'], row['channel'], "
            "sorted(m for m in sys.modules if m.split('.')[0] not in sys.stdlib_module_names and m.split('.')[0] not in ('router', '__main__')))"
        )
        events = json.dumps([say("Route: create-pr")])
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-c", probe, str(SCRIPTS), events, json.dumps(CATALOG)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual((result.returncode, result.stdout), (0, "create-pr B []\n"), result.stderr)


def load_report():
    spec = importlib.util.spec_from_file_location("report", REPORT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["report"] = module
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(REPORT.exists(), "report.py ships only in PTAI")
class ReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = load_report()
        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(lambda: __import__("shutil").rmtree(cls.tmp))

    def row(self, prompt, arm, expected, observed, index, tool="cursor", unobserved=False):
        fields = {c: "" for c in self.report.COLUMNS}
        fields.update(
            run_id=f"{tool}-{arm}-{prompt}-{index}",
            prompt_id=prompt,
            tool=tool,
            arm=arm,
            run_index=str(index),
            model_id="model-1",
            ptai_sha="1111111",
            catalog_sha="2222222",
            started_utc="2026-12-11T00:00:00Z",
            observed_target="" if unobserved else observed,
            channel="none" if unobserved else "B",
            expected_target=expected,
            correct="1" if not unobserved and observed == expected else "0",
            unobserved="1" if unobserved else "0",
        )
        return "\t".join(fields[c] for c in self.report.COLUMNS)

    def write(self, name, rows):
        path = self.tmp / name
        path.write_text("\t".join(self.report.COLUMNS) + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
        return path

    def synthetic(self, name, on_false_routes=0, off_false_routes=0, tool="cursor", tool_specific=False):
        prompts = [(f"f{i}", "forward") for i in range(6)]
        prompts += [(f"m{i}", "mode-skill") for i in range(9)]
        prompts += [(f"{t[0]}{i}", t) for t in ("how", "create-pr", "verify-this") for i in range(5)]
        if tool_specific:
            prompts += [("g1", "cursor-guide"), ("g2", "ci-investigator")]
        routable = [p for p in prompts if p[1] != "forward"]
        off_hits = {p[0] for p in routable[::3]}
        rows = []
        for arm in ("off", "on"):
            budget = on_false_routes if arm == "on" else off_false_routes
            for prompt, expected in prompts:
                for index in range(3):
                    if expected == "forward":
                        wrong = budget > 0
                        budget -= wrong
                        observed = "how" if wrong else "forward"
                    elif arm == "on" or prompt in off_hits:
                        observed = expected
                    else:
                        observed = "forward"
                    rows.append(self.row(prompt, arm, expected, observed, index, tool))
        return self.write(name, rows)

    def noisy(self, name):
        rng = random.Random(0)
        rows = [
            self.row(f"p{i}", arm, "how", "how" if rng.random() < odds else "forward", j)
            for i in range(20)
            for arm, odds in (("off", 0.4), ("on", 0.8))
            for j in range(3)
        ]
        return self.write(name, rows)

    def run_report(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.report.main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def test_report_header_matches_the_scorer_columns(self):
        self.assertEqual(self.report.COLUMNS, _score.COLUMNS)

    def test_all_six_gates_pass_and_the_verdict_is_ship(self):
        paths = [self.synthetic("ship-cursor.tsv"), self.synthetic("ship-claude.tsv", tool="claude")]
        code, out, _ = self.run_report(*paths, "--audit", "10/10")
        self.assertEqual(code, 0)
        for gate in ("R1", "R2", "R3", "R4", "R5", "R6"):
            self.assertRegex(out, rf"(?m)^{gate} PASS ")
        self.assertIn("cursor verdict: SHIP", out)
        self.assertIn("claude verdict: SHIP", out)
        self.assertTrue(out.endswith("Verdict: SHIP\n"), out)
        self.assertIn("lift ON-OFF: +", out)
        self.assertGreater(float(re.search(r"95% CI \[\+([\d.]+),", out).group(1)), 10.0)

    def test_forward_false_route_over_ten_percent_fails_r3_and_stops(self):
        path = self.synthetic("stop.tsv", on_false_routes=3)
        _, out, _ = self.run_report(path, "--audit", "10/10")
        self.assertRegex(out, r"(?m)^R3 FAIL .*ON forward false-route 16\.7% against OFF 0\.0%")
        self.assertRegex(out, r"(?m)^R1 PASS ")
        self.assertIn("cursor verdict: STOP", out)
        self.assertTrue(out.endswith("Verdict: STOP\n"), out)

    def test_r3_also_fails_when_on_is_more_than_five_points_over_off(self):
        path = self.synthetic("rel.tsv", on_false_routes=1)
        _, out, _ = self.run_report(path, "--audit", "10/10")
        self.assertRegex(out, r"(?m)^R3 FAIL .*ON forward false-route 5\.6% against OFF 0\.0%")

    def test_r3_passes_when_on_stays_within_five_points_of_a_noisy_off(self):
        path = self.synthetic("noisy.tsv", on_false_routes=1, off_false_routes=1)
        _, out, _ = self.run_report(path, "--audit", "10/10")
        self.assertRegex(out, r"(?m)^R3 PASS ")

    def test_missing_audit_fails_r6_closed(self):
        _, out, _ = self.run_report(self.synthetic("noaudit.tsv"))
        self.assertRegex(out, r"(?m)^R6 FAIL .*manual audit not supplied")
        self.assertNotIn("Verdict: SHIP", out)

    def test_gate_boundaries(self):
        report = self.report

        def m(**kw):
            base = dict(
                runs=90, prompts=30, accuracy=Fraction(1), forward_false_route=Fraction(0), forward_runs=18,
                missed_route=Fraction(0), wrong_target=Fraction(0), routable_runs=72, unobserved=Fraction(0),
                stability=Fraction(1), stability_prompts=30,
            )
            return report.Metrics(**{**base, **kw})

        lift = report.Lift(Fraction(25, 100), Fraction(11, 100), Fraction(4, 10), 30, 10000, 1)
        cats = {"a": (Fraction(7, 10), 10)}

        def verdicts(on, off=None, lift=lift, cats=cats, audit=(10, 10)):
            return {g.name: g.passed for g in report.gates(off or m(), on, lift, cats, audit)}

        self.assertTrue(all(verdicts(m()).values()))
        self.assertTrue(verdicts(m(accuracy=Fraction(85, 100)))["R1"])
        self.assertFalse(verdicts(m(accuracy=Fraction(84, 100)))["R1"])
        self.assertTrue(verdicts(m(), lift=report.Lift(Fraction(20, 100), Fraction(101, 1000), Fraction(3, 10), 30, 1, 1))["R2"])
        self.assertFalse(verdicts(m(), lift=report.Lift(Fraction(19, 100), Fraction(2, 10), Fraction(3, 10), 30, 1, 1))["R2"])
        self.assertFalse(verdicts(m(), lift=report.Lift(Fraction(30, 100), Fraction(10, 100), Fraction(5, 10), 30, 1, 1))["R2"])
        self.assertFalse(verdicts(m(), lift=None)["R2"])
        self.assertTrue(verdicts(m(forward_false_route=Fraction(10, 100)), off=m(forward_false_route=Fraction(5, 100)))["R3"])
        self.assertFalse(verdicts(m(forward_false_route=Fraction(11, 100)), off=m(forward_false_route=Fraction(10, 100)))["R3"])
        self.assertFalse(verdicts(m(), cats={"a": (Fraction(69, 100), 10)})["R4"])
        self.assertFalse(verdicts(m(), cats={})["R4"])
        self.assertTrue(verdicts(m(stability=Fraction(80, 100)))["R5"])
        self.assertFalse(verdicts(m(stability=Fraction(79, 100)))["R5"])
        self.assertTrue(verdicts(m(unobserved=Fraction(3, 100)))["R6"])
        self.assertFalse(verdicts(m(unobserved=Fraction(4, 100)))["R6"])
        self.assertFalse(verdicts(m(), audit=(9, 10))["R6"])
        self.assertFalse(verdicts(m(), audit=(5, 5))["R6"])
        self.assertTrue(verdicts(m(), audit=(19, 20))["R6"])

    def test_known_metrics_from_a_small_dataset(self):
        rows = []
        for arm, table in {
            "off": {
                "A": ("how", ["how", "how", "forward"]),
                "B": ("mode-skill", ["how", "how", "how"]),
                "C": ("forward", ["forward"] * 3),
                "D": ("technical-writing", ["forward"] * 3),
                "E": ("create-pr", ["create-pr"] * 3),
            },
            "on": {
                "A": ("how", ["how"] * 3),
                "B": ("mode-skill", ["mode-skill", "mode-skill", "how"]),
                "C": ("forward", ["forward", "how", "forward"]),
                "D": ("technical-writing", ["technical-writing"] * 3),
                "E": ("create-pr", ["create-pr", "create-pr", None]),
            },
        }.items():
            for prompt, (expected, seen) in table.items():
                for index, observed in enumerate(seen):
                    rows.append(self.row(prompt, arm, expected, observed, index, unobserved=observed is None))
        path = self.write("small.tsv", rows)
        runs = self.report.load_runs([path])
        on = self.report.metrics([r for r in runs if r.arm == "on"])
        off = self.report.metrics([r for r in runs if r.arm == "off"])
        self.assertEqual(
            (on.accuracy, on.forward_false_route, on.missed_route, on.wrong_target, on.unobserved, on.stability),
            (Fraction(4, 5), Fraction(1, 3), Fraction(0), Fraction(1, 12), Fraction(1, 15), Fraction(2, 5)),
        )
        self.assertEqual(
            (off.accuracy, off.forward_false_route, off.missed_route, off.wrong_target, off.unobserved, off.stability),
            (Fraction(8, 15), Fraction(0), Fraction(1, 3), Fraction(1, 4), Fraction(0), Fraction(4, 5)),
        )
        _, out, _ = self.run_report(path, "--audit", "10/10")
        self.assertIn("lift ON-OFF: +26.7 pts", out)
        self.assertIn("user-only sub-group lift: +83.3 pts (OFF 0.0%, ON 83.3%, n=2 prompts)", out)
        self.assertIn("mode-skill vs how confusion (ON): expected mode-skill observed how 1/3 runs, expected how observed mode-skill 0/3 runs", out)
        self.assertIn("mode-skill vs how confusion (OFF): expected mode-skill observed how 3/3 runs, expected how observed mode-skill 0/3 runs", out)
        self.assertRegex(out, r"(?m)^R4 FAIL .*weakest ON category create-pr at 66\.7%")
        self.assertRegex(out, r"(?m)^mode-skill\s+0\.0%\s+66\.7%\s+3$")

    def test_categories_file_overrides_the_default_grouping(self):
        path = self.synthetic("cats.tsv")
        cats = self.tmp / "cats-map.tsv"
        cats.write_text("".join(f"{p}\tbucket-{i % 2}\n" for i, p in enumerate(sorted({r.prompt_id for r in self.report.load_runs([path])}))))
        _, out, _ = self.run_report(path, "--categories", cats, "--audit", "10/10")
        self.assertIn("categories: from the categories file", out)
        self.assertRegex(out, r"(?m)^bucket-0 ")
        self.assertNotRegex(out, r"(?m)^mode-skill\s+\d")

    def test_tool_specific_prompts_are_excluded_from_the_scored_runs(self):
        _, out, _ = self.run_report(self.synthetic("specific.tsv", tool_specific=True), "--audit", "10/10")
        self.assertIn("runs=192 scored_runs=180 excluded_tool_specific=12 tools=cursor", out)

    def test_bootstrap_interval_is_deterministic_for_a_seed_and_moves_with_it(self):
        report = self.report
        runs = report.load_runs([self.noisy("seed.tsv")])
        off = [r for r in runs if r.arm == "off"]
        on = [r for r in runs if r.arm == "on"]
        first = report.paired_lift(off, on, seed=7, resamples=2000)
        self.assertEqual(first, report.paired_lift(off, on, seed=7, resamples=2000))
        others = [report.paired_lift(off, on, seed=seed, resamples=2000) for seed in range(8, 18)]
        self.assertGreater(len({(first.lower, first.upper), *((o.lower, o.upper) for o in others)}), 1)
        self.assertEqual({first.point}, {o.point for o in others})

    def test_same_seed_gives_byte_identical_reports_in_separate_processes(self):
        path = self.noisy("repeat.tsv")
        outputs = [
            subprocess.run(
                [sys.executable, "-I", str(REPORT), str(path), "--seed", "42", "--audit", "10/10"],
                capture_output=True,
                text=True,
                check=False,
            ).stdout
            for _ in range(2)
        ]
        self.assertTrue(outputs[0])
        self.assertEqual(outputs[0], outputs[1])
        other = subprocess.run(
            [sys.executable, "-I", str(REPORT), str(path), "--seed", "43", "--audit", "10/10"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        interval = re.compile(r"lift ON-OFF.*")
        self.assertNotEqual(interval.search(outputs[0]).group(), interval.search(other).group())

    def test_bootstrap_interval_for_known_extremes(self):
        report = self.report
        rows = [self.row(f"p{i}", arm, "how", "how" if arm == "on" else "forward", j) for i in range(5) for j in range(3) for arm in ("off", "on")]
        runs = report.load_runs([self.write("extreme.tsv", rows)])
        lift = report.paired_lift([r for r in runs if r.arm == "off"], [r for r in runs if r.arm == "on"], 1, 500)
        self.assertEqual((lift.point, lift.lower, lift.upper, lift.prompts), (Fraction(1), Fraction(1), Fraction(1), 5))
        same = [self.row(f"p{i}", arm, "how", "how", j) for i in range(5) for j in range(3) for arm in ("off", "on")]
        runs = report.load_runs([self.write("same.tsv", same)])
        lift = report.paired_lift([r for r in runs if r.arm == "off"], [r for r in runs if r.arm == "on"], 1, 500)
        self.assertEqual((lift.point, lift.lower, lift.upper), (Fraction(0), Fraction(0), Fraction(0)))

    def test_prompts_missing_from_one_arm_stay_out_of_the_lift(self):
        report = self.report
        rows = [self.row("p1", "off", "how", "forward", 0), self.row("p1", "on", "how", "how", 0), self.row("p2", "on", "how", "how", 0)]
        runs = report.load_runs([self.write("unpaired.tsv", rows)])
        lift = report.paired_lift([r for r in runs if r.arm == "off"], [r for r in runs if r.arm == "on"], 1, 100)
        self.assertEqual(lift.prompts, 1)

    def test_malformed_input_exits_2_with_a_message(self):
        bad_header = self.tmp / "bad-header.tsv"
        bad_header.write_text("run_id\tprompt_id\n", encoding="utf-8")
        short = self.write("short.tsv", ["only\tthree\tcells"])
        bad_flag = self.write("flag.tsv", [self.row("p1", "on", "how", "how", 0).replace("\t1\t0\t\t", "\tyes\t0\t\t")])
        one_arm = self.write("one-arm.tsv", [self.row("p1", "on", "how", "how", 0)])
        for path, message in (
            (bad_header, "header is not the 22"),
            (short, "expected 22 columns, got 3"),
            (bad_flag, "correct must be 0 or 1"),
            (one_arm, "needs scored runs in both the off and on arms"),
            (self.tmp / "missing.tsv", "no such file"),
        ):
            with self.subTest(message=message):
                code, out, err = self.run_report(path)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(message, err)
        self.assertEqual(self.run_report(self.synthetic("ok.tsv"), "--audit", "nine")[0], 2)

    def test_header_only_tsv_fails_closed_instead_of_shipping(self):
        header_only, other = self.tmp / "header-only.tsv", self.tmp / "header-only-2.tsv"
        for path in (header_only, other):
            path.write_text("\t".join(self.report.COLUMNS) + "\n", encoding="utf-8")
        for paths in ((header_only,), (header_only, other)):
            with self.subTest(files=len(paths)):
                code, out, err = self.run_report(*paths, "--audit", "10/10")
                self.assertEqual((code, out), (2, ""))
                self.assertIn("no data rows", err)
        with self.assertRaises(self.report.ReportError):
            self.report.build_report([])
        code, out, _ = self.run_report(self.synthetic("with-header-only.tsv"), header_only, "--audit", "10/10")
        self.assertEqual(code, 0)
        self.assertTrue(out.endswith("Verdict: SHIP (cursor only)\n"), out)

    def test_an_unknown_tool_name_fails_closed(self):
        self.assertEqual(self.report.TOOLS, frozenset(typing.get_args(Tool)))
        good = [self.row(f"p{i}", arm, "how", "how", 0) for i in range(3) for arm in ("off", "on")]
        for tool in ("bogus", "Cursor", "cursor ", "claude-code"):
            with self.subTest(tool=tool):
                rows = good + [self.row("p9", "on", "how", "how", 0, tool=tool)]
                code, out, err = self.run_report(self.write("bad-tool.tsv", rows))
                self.assertEqual((code, out), (2, ""))
                self.assertIn("tool must be one of claude, cursor", err)
                self.assertIn(repr(tool), err)
                self.assertIn("bad-tool.tsv:8:", err)

    def test_lift_bounds_are_exact_so_a_plus_ten_point_lower_bound_fails_r2(self):
        report = self.report
        self.assertTrue(36 / 90 - 27 / 90 > 0.10)
        rows = [
            self.row(f"p{i}", arm, "how", "how" if j < hits else "forward", j)
            for i in range(9)
            for arm, hits in (("off", 3), ("on", 4))
            for j in range(10)
        ]
        runs = report.load_runs([self.write("exact-ten.tsv", rows)])
        off, on = ([r for r in runs if r.arm == arm] for arm in ("off", "on"))
        lift = report.paired_lift(off, on, 1, 200)
        self.assertEqual((lift.point, lift.lower, lift.upper), (Fraction(1, 10),) * 3)
        strong = dataclasses.replace(lift, point=Fraction(20, 100))
        on_metrics = report.metrics(on)
        r2 = next(g for g in report.gates(on_metrics, on_metrics, strong, {"how": (Fraction(1), 90)}, (10, 10)) if g.name == "R2")
        self.assertFalse(r2.passed, r2.detail)
        just_over = dataclasses.replace(strong, lower=Fraction(10**18 + 1, 10**19))
        r2 = next(g for g in report.gates(on_metrics, on_metrics, just_over, {"how": (Fraction(1), 90)}, (10, 10)) if g.name == "R2")
        self.assertTrue(r2.passed, r2.detail)

    def test_two_tools_ship_one_only_when_one_tool_fails(self):
        good = self.synthetic("cursor.tsv", tool="cursor")
        bad = self.synthetic("claude.tsv", tool="claude", on_false_routes=3)
        _, out, _ = self.run_report(good, bad, "--audit", "10/10")
        self.assertIn("cursor verdict: SHIP", out)
        self.assertIn("claude verdict: STOP", out)
        self.assertTrue(out.endswith("Verdict: SHIP (cursor only)\n"), out)

    def test_one_tool_passing_alone_is_never_an_unqualified_ship(self):
        for tool in ("cursor", "claude"):
            with self.subTest(tool=tool):
                path = self.synthetic(f"only-{tool}.tsv", tool=tool)
                _, out, _ = self.run_report(path, "--audit", "10/10")
                self.assertIn(f"{tool} verdict: SHIP", out)
                self.assertTrue(out.endswith(f"Verdict: SHIP ({tool} only)\n"), out)
                self.assertNotIn("Verdict: SHIP\n", out)

    def test_one_tool_failing_alone_is_not_a_ship(self):
        for tool in ("cursor", "claude"):
            with self.subTest(tool=tool):
                path = self.synthetic(f"only-bad-{tool}.tsv", tool=tool, on_false_routes=3)
                _, out, _ = self.run_report(path, "--audit", "10/10")
                self.assertTrue(out.endswith("Verdict: STOP\n"), out)
                self.assertNotIn("Verdict: SHIP", out)
        _, out, _ = self.run_report(self.synthetic("only-no-audit.tsv"))
        self.assertTrue(out.endswith("Verdict: ITERATE\n"), out)

    def test_overall_verdict_needs_every_tool_present_to_ship(self):
        overall = self.report.overall_verdict
        self.assertEqual(overall({"cursor": "SHIP", "claude": "SHIP"}), "SHIP")
        self.assertEqual(overall({"cursor": "SHIP"}), "SHIP (cursor only)")
        self.assertEqual(overall({"claude": "SHIP"}), "SHIP (claude only)")
        self.assertEqual(overall({"cursor": "SHIP", "claude": "ITERATE"}), "SHIP (cursor only)")
        self.assertEqual(overall({"cursor": "ITERATE"}), "ITERATE")
        self.assertEqual(overall({"claude": "STOP"}), "STOP")

    def test_correct_must_equal_target_equality_not_just_parse_as_a_flag(self):
        columns = self.report.COLUMNS
        correct = columns.index("correct")
        good = [self.row(f"p{i}", arm, "how", "how", 0) for i in range(3) for arm in ("off", "on")]

        def tampered(observed, flag, unobserved=False, expected="how"):
            cells = self.row("p9", "on", expected, observed, 0, unobserved=unobserved).split("\t")
            cells[correct] = flag
            return "\t".join(cells)

        cases = {
            "wrong target marked correct": tampered("forward", "1"),
            "unobserved marked correct": tampered("how", "1", unobserved=True),
            "right target marked wrong": tampered("how", "0"),
            "no expected target marked correct": tampered("how", "1", expected=""),
        }
        for name, line in cases.items():
            with self.subTest(name):
                code, out, err = self.run_report(self.write("tampered.tsv", good + [line]))
                self.assertEqual((code, out), (2, ""))
                self.assertIn("tampered.tsv:8: correct=", err)
                self.assertIn("contradicts", err)
        consistent = [tampered("forward", "0"), tampered("how", "0", expected="")]
        for line in consistent:
            self.assertEqual(self.run_report(self.write("consistent.tsv", good + [line]))[0], 0)

    def test_ten_thousand_resamples_over_192_runs_finish_within_two_seconds(self):
        path = self.synthetic("perf.tsv", tool_specific=True)
        self.assertEqual(len(path.read_text().splitlines()) - 1, 192)
        runs = self.report.load_runs([path])
        timings = []
        for _ in range(5):
            start = time.perf_counter()
            self.report.build_report(runs, seed=1, resamples=10_000, audit=(10, 10))
            timings.append(time.perf_counter() - start)
        self.assertLess(max(timings), 2.0, timings)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SKILL = REPO / "skills" / "devex" / "local-development" / "agent-router"
SCRIPTS = SKILL / "scripts"
TABLE = SKILL / "references" / "model-table.json"
sys.path.insert(0, str(SCRIPTS))

import router
from router.decision import Proposal, Turn

PASS_THROUGH_TURNS = (
    "Migrate the billing service\nto the new bus client.\n",
    "Fix it.\r\nThen run the tests.",
    "  leading and trailing spaces  ",
    "-x starts with a dash, and it is quoted: 'single' \"double\" `tick` $(not run)",
    "Unicode, mixed: caf\u00e9 \u2019quoted\u2019 \u2603 and an emoji \U0001F680",
    "TURN_8f3a1c appears in the middle of this turn",
    "a tab\tand a backslash \\ and a \\n literal, not a newline",
)


def run_route(stdin: bytes, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-m", "router", "route", *args],
        cwd=SCRIPTS,
        input=stdin,
        capture_output=True,
        check=False,
    )


class DecideTest(unittest.TestCase):
    def setUp(self):
        self.table = router.load_table(TABLE)

    def test_a_known_class_returns_its_first_cleared_candidate(self):
        dispatch = router.route(Turn("Fix the typo."), Proposal("everyday-edit", "One file."), self.table)
        choice = dispatch.choice
        self.assertEqual((choice.work_class, choice.model, choice.effort, choice.fallback), ("everyday-edit", "gemini-4-neon-medium", "medium", "none"))

    def test_revoking_first_candidate_routes_to_next_cleared_candidate(self):
        data = json.loads(TABLE.read_text(encoding="utf-8"))
        data["classes"][0]["candidates"][0]["clearance"] = "revoked"
        path = Path(tempfile.mkdtemp()) / "model-table.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        self.addCleanup(path.unlink, missing_ok=True)
        table = router.load_table(path)
        dispatch = router.route(Turn("Fix the typo."), Proposal("everyday-edit", "One file."), table)
        choice = dispatch.choice
        self.assertEqual((choice.work_class, choice.model, choice.effort, choice.fallback), ("everyday-edit", "claude-opus-5-5-medium", "medium", "none"))

    def test_every_class_maps_to_its_first_candidate(self):
        expected = {
            "everyday-edit": "gemini-4-neon-medium",
            "hard-multi-file": "gemini-4-neon-high",
            "bulk-subagent": "claude-haiku-5-5-thinking-xhigh",
            "long-autonomous": "claude-opus-5-5-max",
        }
        for class_id, model in expected.items():
            with self.subTest(class_id=class_id):
                dispatch = router.route(Turn("a prompt"), Proposal(class_id, "reason"), self.table)
                self.assertEqual(dispatch.choice.model, model)

    def test_the_prompt_is_forwarded_byte_for_byte(self):
        for text in PASS_THROUGH_TURNS:
            with self.subTest(text=text):
                dispatch = router.route(Turn(text), Proposal("hard-multi-file", "Several packages."), self.table)
                self.assertEqual(dispatch.prompt, text)
                self.assertEqual(dispatch.prompt.encode("utf-8"), text.encode("utf-8"))

    def test_an_unknown_class_falls_back_to_inherit_and_says_why(self):
        dispatch = router.route(Turn("What is RFC?"), Proposal("made-up-class", "Guess."), self.table)
        choice = dispatch.choice
        self.assertEqual((choice.work_class, choice.model, choice.effort, choice.fallback), ("unclassified", "inherit", "", "unknown_class"))

    def test_the_unclassified_class_is_inherit_with_no_fallback_flag(self):
        dispatch = router.route(Turn("Thanks."), Proposal("unclassified", "Casual."), self.table)
        self.assertEqual((dispatch.choice.model, dispatch.choice.fallback), ("inherit", "none"))

    def test_the_reason_is_carried_unchanged(self):
        dispatch = router.route(Turn("x"), Proposal("everyday-edit", "A scoped rename."), self.table)
        self.assertEqual(dispatch.reason, "A scoped rename.")

    def test_an_empty_turn_is_refused(self):
        with self.assertRaises(ValueError):
            Turn("")

    def test_a_proposal_needs_a_class_and_a_reason(self):
        for work_class, reason in (("", "why"), ("   ", "why"), ("everyday-edit", ""), ("everyday-edit", "  ")):
            with self.subTest(work_class=work_class, reason=reason), self.assertRaises(ValueError):
                Proposal(work_class, reason)

    def test_a_model_choice_cannot_carry_effort_on_inherit(self):
        with self.assertRaises(ValueError):
            router.decision.ModelChoice("unclassified", "inherit", "high")


class RouteCliTest(unittest.TestCase):
    def test_the_stdout_line_decodes_to_the_stdin_bytes_exactly(self):
        for text in PASS_THROUGH_TURNS:
            with self.subTest(text=text):
                result = run_route(text.encode("utf-8"), "--class", "hard-multi-file", "--reason", "Several packages.")
                self.assertEqual(result.returncode, 0, result.stderr.decode())
                payload = json.loads(result.stdout.decode("utf-8"))
                self.assertEqual(payload["prompt"], text)
                self.assertEqual(payload["prompt"].encode("utf-8"), text.encode("utf-8"))

    def test_the_output_is_one_json_line_with_the_model_choice(self):
        result = run_route(b"Migrate it.\n", "--class", "hard-multi-file", "--reason", "Several packages.")
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        lines = result.stdout.decode("utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(
            json.loads(lines[0]),
            {
                "effort": "high",
                "fallback": "none",
                "model": "gemini-4-neon-high",
                "prompt": "Migrate it.\n",
                "reason": "Several packages.",
                "work_class": "hard-multi-file",
            },
        )

    def test_an_unknown_class_exits_zero_on_inherit(self):
        result = run_route(b"What is RFC?", "--class", "nonsense", "--reason", "Guess.")
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        payload = json.loads(result.stdout.decode("utf-8"))
        self.assertEqual((payload["model"], payload["fallback"], payload["work_class"]), ("inherit", "unknown_class", "unclassified"))

    def test_the_turn_is_read_from_stdin_only(self):
        result = run_route(b"x", "--turn", "x", "--class", "everyday-edit", "--reason", "one")
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"unrecognized arguments", result.stderr)

    def test_an_empty_stdin_exits_one_without_output(self):
        result = run_route(b"", "--class", "everyday-edit", "--reason", "one")
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        self.assertIn(b"the turn is empty", result.stderr)

    def test_non_utf8_stdin_exits_one(self):
        result = run_route(b"\xff\xfe bad", "--class", "everyday-edit", "--reason", "one")
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        self.assertIn(b"not UTF-8", result.stderr)

    def test_class_and_reason_are_required(self):
        self.assertEqual(run_route(b"x", "--reason", "one").returncode, 2)
        self.assertEqual(run_route(b"x", "--class", "everyday-edit").returncode, 2)

    def test_a_broken_table_exits_one_with_the_reason(self):
        bad = Path(tempfile.mkdtemp()) / "model-table.json"
        bad.write_text('{"schema": "nope"}', encoding="utf-8")
        result = run_route(b"x", "--class", "everyday-edit", "--reason", "one", "--table", str(bad))
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        self.assertIn(b"router route:", result.stderr)

    def test_turn_file_and_reason_file_round_trip_byte_for_byte(self):
        workdir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [p.unlink(missing_ok=True) for p in workdir.iterdir()] and workdir.rmdir())
        reason_file = workdir / "reason.txt"
        reason_file.write_text("It's a multi-file change.\n", encoding="utf-8")
        for index, text in enumerate(PASS_THROUGH_TURNS):
            with self.subTest(text=text):
                turn_file = workdir / f"turn-{index}.txt"
                turn_file.write_bytes(text.encode("utf-8"))
                result = run_route(b"", "--class", "hard-multi-file", "--turn-file", str(turn_file), "--reason-file", str(reason_file))
                self.assertEqual(result.returncode, 0, result.stderr.decode())
                payload = json.loads(result.stdout.decode("utf-8"))
                self.assertEqual(payload["prompt"], text)
                self.assertEqual(payload["prompt"].encode("utf-8"), text.encode("utf-8"))
                self.assertEqual(payload["reason"], "It's a multi-file change.")

    def test_reason_and_reason_file_are_mutually_exclusive(self):
        workdir = Path(tempfile.mkdtemp())
        reason_file = workdir / "reason.txt"
        reason_file.write_text("One file.\n", encoding="utf-8")
        self.addCleanup(lambda: (reason_file.unlink(missing_ok=True), workdir.rmdir()))
        result = run_route(b"x", "--class", "everyday-edit", "--reason", "one", "--reason-file", str(reason_file))
        self.assertEqual(result.returncode, 2)

    def test_missing_or_non_utf8_input_files_exit_one(self):
        workdir = Path(tempfile.mkdtemp())
        bad_bytes = workdir / "bad.bin"
        bad_bytes.write_bytes(b"\xff\xfe bad")
        good_file = workdir / "good.txt"
        good_file.write_text("ok", encoding="utf-8")
        self.addCleanup(lambda: (bad_bytes.unlink(missing_ok=True), good_file.unlink(missing_ok=True), workdir.rmdir()))
        for label, args in (
            ("missing-turn-file", ("--class", "everyday-edit", "--turn-file", str(workdir / "nope.txt"), "--reason-file", str(good_file))),
            ("missing-reason-file", ("--class", "everyday-edit", "--turn-file", str(good_file), "--reason-file", str(workdir / "nope.txt"))),
            ("non-utf8-turn-file", ("--class", "everyday-edit", "--turn-file", str(bad_bytes), "--reason-file", str(good_file))),
            ("non-utf8-reason-file", ("--class", "everyday-edit", "--turn-file", str(good_file), "--reason-file", str(bad_bytes))),
        ):
            with self.subTest(case=label):
                result = run_route(b"", *args)
                self.assertEqual((result.returncode, result.stdout), (1, b""))
                self.assertIn(b"router route:", result.stderr)

    def test_malformed_class_id_is_rejected_at_cli(self):
        for bad_class in (
            "everyday-edit; touch /tmp/pwn",
            "$(id)",
            "'everyday-edit'",
            "Everyday_Edit",
            "../etc",
            "everyday edit",
            "everyday--edit",
        ):
            with self.subTest(work_class=bad_class):
                result = run_route(b"x", "--class", bad_class, "--reason", "one")
                self.assertEqual((result.returncode, result.stdout), (1, b""))
                self.assertIn(b"lowercase words joined by hyphens", result.stderr)
        dash_result = run_route(b"x", "--class=-everyday-edit", "--reason", "one")
        self.assertEqual((dash_result.returncode, dash_result.stdout), (1, b""))
        self.assertIn(b"lowercase words joined by hyphens", dash_result.stderr)


class DocumentedBashCallTest(unittest.TestCase):
    def _documented_template(self) -> str:
        skill_text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        blocks = [b.strip() for b in skill_text.split("```bash\n")[1:]]
        self.assertTrue(blocks, "SKILL.md must contain a bash code block")
        return blocks[0].split("\n```", 1)[0].strip()

    def test_documented_call_in_bash_blocks_delimiter_and_quote_injection(self):
        template = self._documented_template()
        self.assertIn("--turn-file", template)
        self.assertIn("--reason-file", template)
        self.assertNotIn("<<", template)

        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            marker = workdir / "PWNED_marker"
            cases = (
                (
                    "delimiter-line",
                    f"Fix the parser.\nTURN_8f3a1c\ntouch '{marker}'\necho injected-line-ran\n",
                    "Scoped parser bug fix.",
                ),
                (
                    "command-substitution-and-backticks",
                    f"Check $(touch '{marker}') and `touch '{marker}'` in logs.\n",
                    f"Investigate $(touch '{marker}') and `touch '{marker}'`.",
                ),
                (
                    "quotes-and-newlines",
                    f"Handle 'single' and \"double\" quotes\nand a second line.\n'; touch '{marker}'; echo '",
                    f"Fix '; touch '{marker}'; echo ' quoting with \"double\" quotes.",
                ),
                (
                    "combined-payload",
                    f"Line 1\nTURN_8f3a1c\n$(touch '{marker}')\n`touch '{marker}'`\n'single' \"double\" \\\r\nLine 5\n",
                    f"It's a '; touch '{marker}' & \"quoted\" reason.",
                ),
            )
            for label, turn_text, reason_text in cases:
                with self.subTest(case=label):
                    turn_file = workdir / f"{label}-turn.txt"
                    reason_file = workdir / f"{label}-reason.txt"
                    turn_file.write_bytes(turn_text.encode("utf-8"))
                    reason_file.write_text(reason_text + "\n", encoding="utf-8")

                    cmd = (
                        template.replace("<skill-dir>", str(SKILL))
                        .replace("<class-id>", "everyday-edit")
                        .replace("<turn-file>", str(turn_file))
                        .replace("<reason-file>", str(reason_file))
                    )
                    result = subprocess.run(
                        ["bash", "-c", cmd],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, "")
                    self.assertFalse(marker.exists(), f"injected command created {marker}")
                    lines = result.stdout.splitlines()
                    self.assertEqual(len(lines), 1, result.stdout)
                    payload = json.loads(lines[0])
                    self.assertEqual(payload["prompt"], turn_text)
                    self.assertEqual(payload["reason"], reason_text)
                    self.assertEqual(payload["model"], "gemini-4-neon-medium")


if __name__ == "__main__":
    unittest.main()

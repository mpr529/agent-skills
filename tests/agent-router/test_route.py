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


def run_route(*args: str, stdin: bytes = b"") -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-m", "router", "route", *args],
        cwd=SCRIPTS,
        input=stdin,
        capture_output=True,
        check=False,
    )


def write_inputs(workdir: Path, turn_bytes: bytes, proposal: dict[str, object] | bytes) -> tuple[Path, Path]:
    turn_file = workdir / "turn.txt"
    proposal_file = workdir / "proposal.json"
    turn_file.write_bytes(turn_bytes)
    if isinstance(proposal, bytes):
        proposal_file.write_bytes(proposal)
    else:
        proposal_file.write_text(json.dumps(proposal), encoding="utf-8")
    return turn_file, proposal_file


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
    def test_turn_file_and_proposal_file_round_trip_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            for text in PASS_THROUGH_TURNS:
                with self.subTest(text=text):
                    turn_file, proposal_file = write_inputs(
                        workdir,
                        text.encode("utf-8"),
                        {"class": "hard-multi-file", "reason": "It's a multi-file change.\n"},
                    )
                    result = run_route("--turn-file", str(turn_file), "--proposal-file", str(proposal_file))
                    self.assertEqual(result.returncode, 0, result.stderr.decode())
                    payload = json.loads(result.stdout.decode("utf-8"))
                    self.assertEqual(payload["prompt"], text)
                    self.assertEqual(payload["prompt"].encode("utf-8"), text.encode("utf-8"))
                    self.assertEqual(payload["reason"], "It's a multi-file change.")

    def test_the_output_is_one_json_line_with_the_model_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            turn_file, proposal_file = write_inputs(
                Path(tmp),
                b"Migrate it.\n",
                {"class": "hard-multi-file", "reason": "Several packages."},
            )
            result = run_route("--turn-file", str(turn_file), "--proposal-file", str(proposal_file))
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
        with tempfile.TemporaryDirectory() as tmp:
            turn_file, proposal_file = write_inputs(
                Path(tmp),
                b"What is RFC?",
                {"class": "nonsense", "reason": "Guess."},
            )
            result = run_route("--turn-file", str(turn_file), "--proposal-file", str(proposal_file))
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            payload = json.loads(result.stdout.decode("utf-8"))
            self.assertEqual((payload["model"], payload["fallback"], payload["work_class"]), ("inherit", "unknown_class", "unclassified"))

    def test_inline_flags_and_stdin_fallback_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            turn_file, proposal_file = write_inputs(
                Path(tmp),
                b"x",
                {"class": "everyday-edit", "reason": "one"},
            )
            for label, args in (
                ("turn-flag", ("--turn", "x", "--turn-file", str(turn_file), "--proposal-file", str(proposal_file))),
                ("class-flag", ("--class", "everyday-edit", "--turn-file", str(turn_file), "--proposal-file", str(proposal_file))),
                ("reason-flag", ("--reason", "one", "--turn-file", str(turn_file), "--proposal-file", str(proposal_file))),
                ("reason-file-flag", ("--reason-file", str(proposal_file), "--turn-file", str(turn_file), "--proposal-file", str(proposal_file))),
            ):
                with self.subTest(case=label):
                    result = run_route(*args)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("unrecognized arguments", result.stderr.decode())
            for label, args, stdin in (
                ("stdin-without-turn-file", ("--proposal-file", str(proposal_file)), b"x"),
                ("missing-proposal-file", ("--turn-file", str(turn_file)), b""),
            ):
                with self.subTest(case=label):
                    result = run_route(*args, stdin=stdin)
                    self.assertEqual(result.returncode, 2)

    def test_an_empty_turn_file_exits_one_without_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            turn_file, proposal_file = write_inputs(
                Path(tmp),
                b"",
                {"class": "everyday-edit", "reason": "one"},
            )
            result = run_route("--turn-file", str(turn_file), "--proposal-file", str(proposal_file))
            self.assertEqual((result.returncode, result.stdout), (1, b""))
            self.assertIn(b"the turn is empty", result.stderr)

    def test_a_broken_table_exits_one_with_the_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            turn_file, proposal_file = write_inputs(
                workdir,
                b"x",
                {"class": "everyday-edit", "reason": "one"},
            )
            bad = workdir / "model-table.json"
            bad.write_text('{"schema": "nope"}', encoding="utf-8")
            result = run_route("--turn-file", str(turn_file), "--proposal-file", str(proposal_file), "--table", str(bad))
            self.assertEqual((result.returncode, result.stdout), (1, b""))
            self.assertIn(b"router route:", result.stderr)

    def test_missing_or_malformed_input_files_exit_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            bad_bytes = workdir / "bad.bin"
            bad_bytes.write_bytes(b"\xff\xfe bad")
            good_turn, good_proposal = write_inputs(
                workdir,
                b"ok",
                {"class": "everyday-edit", "reason": "one"},
            )
            bad_json = workdir / "bad.json"
            bad_json.write_text("{not json", encoding="utf-8")
            extra_keys = workdir / "extra.json"
            extra_keys.write_text(json.dumps({"class": "everyday-edit", "reason": "one", "extra": "x"}), encoding="utf-8")
            non_str_reason = workdir / "non-str.json"
            non_str_reason.write_text(json.dumps({"class": "everyday-edit", "reason": 42}), encoding="utf-8")
            for label, args in (
                ("missing-turn-file", ("--turn-file", str(workdir / "nope.txt"), "--proposal-file", str(good_proposal))),
                ("missing-proposal-file", ("--turn-file", str(good_turn), "--proposal-file", str(workdir / "nope.json"))),
                ("non-utf8-turn-file", ("--turn-file", str(bad_bytes), "--proposal-file", str(good_proposal))),
                ("non-utf8-proposal-file", ("--turn-file", str(good_turn), "--proposal-file", str(bad_bytes))),
                ("invalid-proposal-json", ("--turn-file", str(good_turn), "--proposal-file", str(bad_json))),
                ("extra-proposal-keys", ("--turn-file", str(good_turn), "--proposal-file", str(extra_keys))),
                ("non-string-reason", ("--turn-file", str(good_turn), "--proposal-file", str(non_str_reason))),
            ):
                with self.subTest(case=label):
                    result = run_route(*args)
                    self.assertEqual((result.returncode, result.stdout), (1, b""))
                    self.assertIn(b"router route:", result.stderr)

    def test_malformed_class_id_in_proposal_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            for bad_class in (
                "everyday-edit'; touch /tmp/pwn; echo '",
                "everyday-edit; touch /tmp/pwn",
                "$(id)",
                "'everyday-edit'",
                "Everyday_Edit",
                "../etc",
                "everyday edit",
                "everyday--edit",
                "-everyday-edit",
            ):
                with self.subTest(work_class=bad_class):
                    turn_file, proposal_file = write_inputs(
                        workdir,
                        b"x",
                        {"class": bad_class, "reason": "one"},
                    )
                    result = run_route("--turn-file", str(turn_file), "--proposal-file", str(proposal_file))
                    self.assertEqual((result.returncode, result.stdout), (1, b""))
                    self.assertIn(b"lowercase words joined by hyphens", result.stderr)


class DocumentedBashCallTest(unittest.TestCase):
    def _documented_template(self) -> str:
        skill_text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        blocks = [b.strip() for b in skill_text.split("```bash\n")[1:]]
        self.assertTrue(blocks, "SKILL.md must contain a bash code block")
        return blocks[0].split("\n```", 1)[0].strip()

    def test_documented_call_in_bash_blocks_delimiter_and_quote_injection(self):
        template = self._documented_template()
        self.assertIn("--turn-file", template)
        self.assertIn("--proposal-file", template)
        self.assertNotIn("--class", template)
        self.assertNotIn("--reason", template)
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
                    call_dir = workdir / label
                    call_dir.mkdir()
                    (call_dir / "turn.txt").write_bytes(turn_text.encode("utf-8"))
                    (call_dir / "proposal.json").write_text(
                        json.dumps({"class": "everyday-edit", "reason": reason_text}),
                        encoding="utf-8",
                    )

                    cmd = template.replace("<skill-dir>", str(SKILL)).replace("<tmp-dir>", str(call_dir))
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

    def test_documented_call_in_bash_blocks_hostile_class_value(self):
        template = self._documented_template()
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            marker = workdir / "PWNED_class_marker"
            hostile_classes = (
                f"everyday-edit'; touch '{marker}'; echo '",
                f"$(touch '{marker}')",
                f"`touch '{marker}'`",
            )
            for index, bad_class in enumerate(hostile_classes):
                with self.subTest(work_class=bad_class):
                    call_dir = workdir / f"hostile-class-{index}"
                    call_dir.mkdir()
                    (call_dir / "turn.txt").write_bytes(f"'; touch '{marker}'; echo '\n$(touch '{marker}')\n".encode("utf-8"))
                    (call_dir / "proposal.json").write_text(
                        json.dumps({"class": bad_class, "reason": f"'; touch '{marker}'; echo '"}),
                        encoding="utf-8",
                    )
                    cmd = template.replace("<skill-dir>", str(SKILL)).replace("<tmp-dir>", str(call_dir))
                    result = subprocess.run(
                        ["bash", "-c", cmd],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("lowercase words joined by hyphens", result.stderr)
                    self.assertFalse(marker.exists(), f"hostile class created {marker}")


if __name__ == "__main__":
    unittest.main()

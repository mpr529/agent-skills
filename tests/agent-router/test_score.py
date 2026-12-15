from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SKILL = REPO / "skills" / "devex" / "local-development" / "agent-router"
sys.path.insert(0, str(SKILL / "scripts"))

import router
from router._score import COLUMNS, score_stream, to_tsv
from router.decision import RunMeta

ROUTE_COMMAND = "(cd '/tmp/agent-run/skills/devex/local-development/agent-router/scripts' && python3 -m router route --class everyday-edit --reason 'One file.') <<'TURN_8f3a1c'"
ROUTE_OUTPUT = json.dumps(
    {"effort": "medium", "fallback": "none", "model": "gemini-4-neon-medium", "prompt": "Fix it.\n", "reason": "One file.", "work_class": "everyday-edit"},
    sort_keys=True,
)


def shell(call_id: str, command: str, stdout: str | None = None, subtype: str = "started") -> dict:
    payload: dict = {"args": {"command": command}}
    if subtype == "completed":
        payload["result"] = {"success": {"stdout": stdout or "", "exitCode": 0}}
    return {"type": "tool_call", "subtype": subtype, "call_id": call_id, "tool_call": {"shellToolCall": payload}}


def route_stream(stdout: str = ROUTE_OUTPUT) -> list[dict]:
    return [
        {"type": "system", "model": "gemini-4-neon-medium"},
        shell("c1", ROUTE_COMMAND),
        shell("c1", ROUTE_COMMAND, stdout, subtype="completed"),
        {"type": "result", "is_error": False},
    ]


def meta(**extra: str) -> RunMeta:
    base = {
        "arm": "on",
        "run_index": "1",
        "effort": "medium",
        "ptai_sha": "a" * 40,
        "started_utc": "2026-12-15T00:00:00Z",
        "expected_class": "everyday-edit",
        "expected_model": "gemini-4-neon-medium",
        "retries": "0",
    }
    base.update(extra)
    return RunMeta(run_id="D01-on-r1-deadbeef", tool="cursor", model_id="claude-opus-5-5-medium", extra=tuple(base.items()))


class ObservationTest(unittest.TestCase):
    def test_a_correct_route_scores_one(self):
        row = score_stream(route_stream(), meta())
        self.assertEqual((row["observed_class"], row["observed_model"], row["channel"]), ("everyday-edit", "gemini-4-neon-medium", "route"))
        self.assertEqual((row["correct"], row["unobserved"]), ("1", "0"))

    def test_the_wrong_model_scores_zero_even_with_the_right_class(self):
        stdout = ROUTE_OUTPUT.replace("gemini-4-neon-medium", "claude-opus-5-5-medium")
        row = score_stream(route_stream(stdout), meta())
        self.assertEqual((row["observed_class"], row["observed_model"], row["correct"]), ("everyday-edit", "claude-opus-5-5-medium", "0"))

    def test_the_wrong_class_scores_zero(self):
        stdout = ROUTE_OUTPUT.replace('"everyday-edit"', '"hard-multi-file"')
        row = score_stream(route_stream(stdout), meta())
        self.assertEqual(row["correct"], "0")
        self.assertEqual(row["observed_class"], "hard-multi-file")

    def test_the_first_route_output_is_the_observation(self):
        second = ROUTE_OUTPUT.replace("gemini-4-neon-medium", "claude-opus-5-5-medium")
        events = route_stream() + [shell("c2", ROUTE_COMMAND, second, subtype="completed")]
        row = score_stream(events, meta())
        self.assertEqual(row["observed_model"], "gemini-4-neon-medium")

    def test_a_stream_with_no_route_call_is_observed_as_none(self):
        events = [{"type": "system", "model": "x"}, {"type": "assistant", "message": {"content": [{"type": "text", "text": "Hi."}]}}, {"type": "result", "is_error": False}]
        row = score_stream(events, meta())
        self.assertEqual((row["channel"], row["observed_class"], row["observed_model"]), ("none", "", ""))
        self.assertEqual((row["correct"], row["unobserved"]), ("0", "0"))
        self.assertIn("no router route output in the stream", row["notes"])

    def test_a_check_command_is_not_a_route(self):
        events = [shell("c1", "python3 -m router check", '{"work_class": "x", "model": "y"}', subtype="completed")]
        row = score_stream(events, meta())
        self.assertEqual(row["channel"], "none")

    def test_a_route_call_that_printed_no_json_is_not_an_observation(self):
        row = score_stream(route_stream(stdout="router route: the turn is empty\n"), meta())
        self.assertEqual(row["channel"], "none")
        self.assertEqual(row["correct"], "0")

    def test_a_route_call_that_is_only_started_is_not_an_observation(self):
        events = [shell("c1", ROUTE_COMMAND), {"type": "result", "is_error": False}]
        row = score_stream(events, meta())
        self.assertEqual(row["channel"], "none")
        self.assertEqual(row["unobserved"], "0")

    def test_an_empty_stream_is_unobserved(self):
        row = score_stream([], meta())
        self.assertEqual((row["unobserved"], row["correct"], row["channel"]), ("1", "0", "none"))
        self.assertIn("empty stream", row["notes"])

    def test_an_errored_stream_without_a_route_is_unobserved(self):
        events = [{"type": "system", "model": "x"}, {"type": "result", "is_error": True}]
        row = score_stream(events, meta())
        self.assertEqual(row["unobserved"], "1")
        self.assertIn("errored stream", row["notes"])

    def test_an_errored_stream_that_routed_is_still_observed(self):
        events = route_stream() + [{"type": "error"}]
        row = score_stream(events, meta())
        self.assertEqual((row["observed_model"], row["unobserved"]), ("gemini-4-neon-medium", "0"))

    def test_a_missing_expected_class_is_noted_and_never_correct(self):
        row = score_stream(route_stream(), meta(expected_class="", expected_model=""))
        self.assertEqual(row["correct"], "0")
        self.assertIn("no expected class or model", row["notes"])


class RowTest(unittest.TestCase):
    def test_the_row_has_every_column_and_leaves_prompt_id_for_the_harness(self):
        row = score_stream(route_stream(), meta())
        self.assertEqual(tuple(row), COLUMNS)
        self.assertEqual(row["prompt_id"], "")
        self.assertEqual(row["model_id"], "claude-opus-5-5-medium")

    def test_the_summary_names_the_tool_and_never_the_command(self):
        command = "(cd x && python3 -m router route --class everyday-edit --reason 'token=abc123secret') <<'TURN_8f3a1c'"
        row = score_stream([shell("c1", command)], meta())
        self.assertEqual(row["first_act_summary"], "tool: shell")
        self.assertNotIn("abc123secret", json.dumps(row))

    def test_the_summary_is_capped(self):
        long_name = "shell" + "x" * 300
        row = score_stream([{"type": "tool_call", "subtype": "started", "call_id": "c", "tool_call": {f"{long_name}ToolCall": {"args": {}}}}], meta())
        self.assertLessEqual(len(row["first_act_summary"]), router._score.SUMMARY_MAX)

    def test_to_tsv_writes_the_header_and_one_line(self):
        header = to_tsv({c: "" for c in COLUMNS}, header=True)
        self.assertEqual(header, "\t".join(COLUMNS))
        line = to_tsv(score_stream(route_stream(), meta()))
        self.assertEqual(len(line.split("\t")), len(COLUMNS))


if __name__ == "__main__":
    unittest.main()

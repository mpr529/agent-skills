from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SKILL_DIR = REPO / "skills" / "devex" / "local-development" / "agent-router"
SKILL_MD = SKILL_DIR / "SKILL.md"
README_MD = SKILL_DIR / "README.md"
RULE_MDC = SKILL_DIR / "assets" / "agent-router.mdc"
EVALS_JSON = SKILL_DIR / "evals" / "evals.json"

MAX_BYTES = 4000
MAX_LINES = 100
MAX_DESCRIPTION_CHARS = 1024
REQUIRED_PATHS = ("references/model-table.json", "<skill-dir>/scripts")
PATH_REF = re.compile(r"`((?:references|scripts|evals)/[\w./-]+?)/?`")
KEY_LINE = re.compile(r"^([A-Za-z0-9_-]+):[ \t]*(.*)$")
ROUTE_CALL = re.compile(r"\(cd '<skill-dir>/scripts' && python3 -m router route (?P<args>[^)]*)\)")


def split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    lines = text.split("\n")
    if lines[0] != "---":
        raise ValueError("SKILL.md must start with a --- frontmatter fence")
    try:
        end = lines.index("---", 1)
    except ValueError:
        raise ValueError("SKILL.md frontmatter is never closed") from None
    fields: dict[str, str] = {}
    key = None
    for line in lines[1:end]:
        match = KEY_LINE.match(line)
        if match:
            key = match.group(1)
            fields[key] = match.group(2).strip()
        elif key and line.startswith((" ", "\t")):
            fields[key] = f"{fields[key]} {line.strip()}".strip()
        elif line.strip():
            raise ValueError(f"unparseable frontmatter line: {line!r}")
    return fields, "\n".join(lines[end + 1 :])


def shell_problems(text: str) -> list[str]:
    problems = []
    try:
        fields, body = split_frontmatter(text)
    except ValueError as exc:
        return [str(exc)]
    if fields.get("name") != "agent-router":
        problems.append(f"name must be agent-router, got {fields.get('name')!r}")
    description = fields.get("description", "")
    if not description or description in (">", ">-", "|", "|-"):
        problems.append("description must be non-empty single-line text")
    if len(description) >= MAX_DESCRIPTION_CHARS:
        problems.append(f"description is {len(description)} chars, limit is under {MAX_DESCRIPTION_CHARS}")
    if "disable-model-invocation" in fields:
        problems.append("disable-model-invocation must be absent so the model can match the skill")
    size = len(text.encode("utf-8"))
    if size > MAX_BYTES:
        problems.append(f"{size} bytes exceeds {MAX_BYTES}")
    line_count = len(text.splitlines())
    if line_count > MAX_LINES:
        problems.append(f"{line_count} lines exceeds {MAX_LINES}")
    for path in REQUIRED_PATHS:
        if path not in body:
            problems.append(f"body never references {path}")
    if "`unclassified`" not in body:
        problems.append("body never names the unclassified fallback")
    return problems


def eval_problems(raw: str) -> list[str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return [f"evals.json is not valid JSON: {exc}"]
    problems = []
    if not isinstance(data, dict) or data.get("skill_name") != "agent-router":
        problems.append("skill_name must be agent-router")
    evals = data.get("evals") if isinstance(data, dict) else None
    if not isinstance(evals, list) or not 2 <= len(evals) <= 4:
        return problems + ["evals must be a list of 2 to 4 prompts"]
    ids = [e.get("id") if isinstance(e, dict) else None for e in evals]
    if len(set(ids)) != len(ids):
        problems.append("eval ids must be unique")
    for i, entry in enumerate(evals):
        if not isinstance(entry, dict):
            problems.append(f"eval {i} is not an object")
            continue
        for key in ("prompt", "expected_output"):
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                problems.append(f"eval {i} needs a non-empty {key}")
        if not isinstance(entry.get("files"), list):
            problems.append(f"eval {i} needs a files list")
        assertions = entry.get("assertions")
        if not isinstance(assertions, list) or not assertions or not all(isinstance(a, str) and a.strip() for a in assertions):
            problems.append(f"eval {i} needs a non-empty list of string assertions")
    return problems


def missing_path_refs(text: str, skill_dir: Path) -> list[str]:
    return [ref for ref in sorted(set(PATH_REF.findall(text))) if not (skill_dir / ref).exists()]


class SkillShellTest(unittest.TestCase):
    def setUp(self):
        self.text = SKILL_MD.read_text(encoding="utf-8")

    def test_the_committed_skill_has_no_shell_problems(self):
        self.assertEqual(shell_problems(self.text), [])

    def test_every_path_the_skill_names_exists(self):
        self.assertEqual(missing_path_refs(self.text, SKILL_DIR), [])

    def test_the_committed_evals_are_valid(self):
        self.assertEqual(eval_problems(EVALS_JSON.read_text(encoding="utf-8")), [])

    def test_the_evals_hold_four_prompts_including_opt_out(self):
        evals = json.loads(EVALS_JSON.read_text(encoding="utf-8"))["evals"]
        self.assertEqual(len(evals), 4)
        eval4 = next(e for e in evals if e["id"] == 4)
        self.assertIn("/no-route", eval4["prompt"])
        self.assertTrue(any("does not call" in a and "router route" in a for a in eval4["assertions"]))

    def test_skill_and_rule_skip_routing_on_user_opt_outs(self):
        rules_section = self.text.split("## Rules\n", 1)[1]
        opt_out_bullets = [
            line for line in rules_section.splitlines() if line.startswith("- Skip routing")
        ]
        self.assertEqual(len(opt_out_bullets), 1, opt_out_bullets)
        rule = RULE_MDC.read_text(encoding="utf-8")
        skip_lines = [line for line in rule.splitlines() if line.startswith("Skip the router")]
        self.assertEqual(len(skip_lines), 1, skip_lines)
        for opt_out in ("/no-route", "no subagents"):
            with self.subTest(opt_out=opt_out):
                self.assertIn(opt_out, opt_out_bullets[0])
                self.assertIn(opt_out, skip_lines[0])

    def test_rule_routes_factual_questions_to_unclassified_for_eval_3(self):
        evals = json.loads(EVALS_JSON.read_text(encoding="utf-8"))["evals"]
        eval3 = next(e for e in evals if e["id"] == 3)
        self.assertTrue(any("unclassified" in a for a in eval3["assertions"]))
        rule = RULE_MDC.read_text(encoding="utf-8")
        factual_lines = [
            line
            for line in rule.splitlines()
            if "factual question" in line.casefold() and "router route" in line and "`unclassified`" in line
        ]
        self.assertEqual(len(factual_lines), 1, rule)
        self.assertIn("`inherit`", factual_lines[0])


SHELL_WRITE_CMD = re.compile(r"\bprintf\b|\bcat\s+<<|<<|\becho\b[^\n]*\s>\s")
NO_SHELL_TURN_RULE = re.compile(r"never put the turn\b[^.\n]*in a shell command", re.IGNORECASE)
FIXED_TMP_FILE = re.compile(r"/tmp/agent-router-[^\s`'\"]+")


def route_call_safety_problems(text: str) -> list[str]:
    problems = []
    calls = list(ROUTE_CALL.finditer(text))
    if len(calls) != 1:
        problems.append(f"expected 1 route call, found {len(calls)}")
    else:
        args = calls[0].group("args")
        if not re.search(r"--turn-file '<tmp-dir>/turn\.txt'", args):
            problems.append("route call must pass --turn-file '<tmp-dir>/turn.txt'")
        if not re.search(r"--proposal-file '<tmp-dir>/proposal\.json'", args):
            problems.append("route call must pass --proposal-file '<tmp-dir>/proposal.json'")
        for forbidden in ("--class", "--reason", "--turn ", "--proposal "):
            if forbidden in args:
                problems.append(f"route call must not pass {forbidden.strip()} on the shell line")
        if '"' in args:
            problems.append("route call arguments must be single-quoted, never double-quoted")
    if "mktemp -d" not in text:
        problems.append("SKILL.md must create a per-call temp directory with mktemp -d")
    if FIXED_TMP_FILE.search(text):
        problems.append("SKILL.md must not hardcode fixed /tmp/agent-router-* filenames")
    if "file-write tool" not in text:
        problems.append("SKILL.md must instruct writing input files with the file-write tool")
    if SHELL_WRITE_CMD.search(text):
        problems.append("SKILL.md must not write input files with printf, echo redirection, or heredocs")
    if not NO_SHELL_TURN_RULE.search(text):
        problems.append("SKILL.md must forbid putting the turn in a shell command")
    if "rm -rf '<tmp-dir>'" not in text:
        problems.append("SKILL.md must remove '<tmp-dir>' after the call")
    return problems


class RouteCallSafetyTest(unittest.TestCase):
    def setUp(self):
        self.text = SKILL_MD.read_text(encoding="utf-8")

    def test_the_committed_skill_passes_route_call_safety(self):
        self.assertEqual(route_call_safety_problems(self.text), [])

    def test_no_heredoc_or_example_delimiter_in_skill_rule_or_readme(self):
        self.assertNotIn("<<", self.text)
        rule_text = RULE_MDC.read_text(encoding="utf-8")
        readme_text = README_MD.read_text(encoding="utf-8")
        self.assertNotIn("<<", rule_text)
        for label, content in (("SKILL.md", self.text), ("agent-router.mdc", rule_text), ("README.md", readme_text)):
            with self.subTest(file=label):
                self.assertNotIn("TURN_8f3a1c", content)

    def test_readme_does_not_document_removed_reason_flag(self):
        readme_text = README_MD.read_text(encoding="utf-8")
        self.assertNotIn("--reason", readme_text)
        self.assertNotIn("--class", readme_text)

    def test_no_raw_inline_flags_in_skill(self):
        self.assertNotIn("--turn ", self.text)
        self.assertNotIn("--class", self.text)
        self.assertNotIn("--reason", self.text)
        self.assertNotIn("--proposal ", self.text)
        self.assertNotIn("--playbook", self.text)


class RouteCallSafetyMutantsTest(unittest.TestCase):
    def setUp(self):
        self.good = SKILL_MD.read_text(encoding="utf-8")

    def test_kills_printf_shell_write_mutant(self):
        mutated = self.good.replace(
            "Using the file-write tool (never a shell command, heredoc, or `echo`), write the user's turn verbatim to `<tmp-dir>/turn.txt`",
            "Run `printf '%s' '<turn>' > '<tmp-dir>/turn.txt'` to write the user's turn to `<tmp-dir>/turn.txt`",
        )
        self.assertNotEqual(mutated, self.good)
        self.assertTrue(route_call_safety_problems(mutated))

    def test_kills_deleted_no_shell_turn_rule_mutant(self):
        mutated = self.good.replace(" Never put the turn, class, or reason in a shell command.", "")
        self.assertNotEqual(mutated, self.good)
        self.assertTrue(route_call_safety_problems(mutated))

    def test_kills_class_flag_on_shell_line_mutant(self):
        mutated = self.good.replace(
            "--turn-file '<tmp-dir>/turn.txt' --proposal-file '<tmp-dir>/proposal.json'",
            "--class '<class-id>' --turn-file '<tmp-dir>/turn.txt' --proposal-file '<tmp-dir>/proposal.json'",
        )
        self.assertNotEqual(mutated, self.good)
        self.assertTrue(route_call_safety_problems(mutated))

    def test_kills_fixed_tmp_filename_mutant(self):
        mutated = self.good.replace("`<tmp-dir>/turn.txt`", "`/tmp/agent-router-turn.txt`")
        self.assertNotEqual(mutated, self.good)
        self.assertTrue(route_call_safety_problems(mutated))


class ShellRejectsNearMissesTest(unittest.TestCase):
    GOOD = "---\nname: agent-router\ndescription: Picks a model.\n---\n# Agent router\n" + (
        "Read `references/model-table.json`. Pick `unclassified` when nothing fits. Run the CLI from `<skill-dir>/scripts`.\n"
    )

    def test_the_good_fixture_passes(self):
        self.assertEqual(shell_problems(self.GOOD), [])

    def test_wrong_name(self):
        self.assertTrue(any("name must be" in p for p in shell_problems(self.GOOD.replace("name: agent-router", "name: router"))))

    def test_description_at_the_limit_is_refused(self):
        text = self.GOOD.replace("Picks a model.", "x" * MAX_DESCRIPTION_CHARS)
        self.assertTrue(any("limit is under" in p for p in shell_problems(text)))

    def test_disable_model_invocation_is_refused(self):
        text = self.GOOD.replace("description: Picks a model.", "description: Picks a model.\ndisable-model-invocation: true")
        self.assertTrue(any("disable-model-invocation" in p for p in shell_problems(text)))

    def test_bytes_count_not_characters(self):
        text = self.GOOD + "\u00e9" * (MAX_BYTES // 2 + 10)
        self.assertTrue(any("bytes exceeds" in p for p in shell_problems(text)))

    def test_a_missing_required_path_is_reported(self):
        text = self.GOOD.replace("`references/model-table.json`", "a table")
        self.assertTrue(any("references/model-table.json" in p for p in shell_problems(text)))

    def test_no_unclassified_fallback_is_reported(self):
        text = self.GOOD.replace("`unclassified`", "the fallback")
        self.assertTrue(any("unclassified" in p for p in shell_problems(text)))

    def test_unclosed_frontmatter(self):
        self.assertTrue(shell_problems("---\nname: agent-router\n"))


class EvalsRejectNearMissesTest(unittest.TestCase):
    @staticmethod
    def evals(count: int = 2, **override) -> str:
        entry = {"id": 1, "prompt": "p", "expected_output": "o", "files": [], "assertions": ["a"]}
        items = [{**entry, "id": i + 1} for i in range(count)]
        if override:
            items[0].update(override)
        return json.dumps({"skill_name": "agent-router", "evals": items})

    def test_two_good_evals_pass(self):
        self.assertEqual(eval_problems(self.evals(2)), [])

    def test_one_eval_is_too_few(self):
        self.assertTrue(eval_problems(self.evals(1)))

    def test_five_evals_are_too_many(self):
        self.assertTrue(eval_problems(self.evals(5)))

    def test_invalid_json(self):
        self.assertTrue(eval_problems("{"))

    def test_empty_assertions_are_refused(self):
        self.assertTrue(any("assertions" in p for p in eval_problems(self.evals(2, assertions=[]))))



if __name__ == "__main__":
    unittest.main()

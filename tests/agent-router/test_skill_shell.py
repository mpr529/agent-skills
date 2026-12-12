from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SKILL_DIR = next(
    p
    for p in (
        REPO / "skills" / "agent-router",
        REPO / "skills" / "devex" / "local-development" / "agent-router",
    )
    if p.is_dir()
)
SKILL_MD = SKILL_DIR / "SKILL.md"
EVALS_JSON = SKILL_DIR / "evals" / "evals.json"
PROMOTION_MD = SKILL_DIR / "PROMOTION.md"

MAX_BYTES = 4000
MAX_LINES = 100
MAX_DESCRIPTION_CHARS = 1024
ACTIONS = ("invoke", "recommend", "ask", "forward")
REQUIRED_PATHS = ("references/routes.md", "scripts/router")
SEALED_MARKER = "PROMPT-SET-" + "BEGIN"
INTENT_LINE = re.compile(r"^\s*(?:[-*]\s+)?intent\s*:", re.IGNORECASE | re.MULTILINE)
PATH_REF = re.compile(r"`((?:references|scripts|evals)/[\w./-]+?)/?`")
KEY_LINE = re.compile(r"^([A-Za-z0-9_-]+):[ \t]*(.*)$")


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
    for action in ACTIONS:
        if not re.search(rf"`{action}`", body):
            problems.append(f"dispatch action `{action}` is not named in backticks")
    for path in REQUIRED_PATHS:
        if path not in body:
            problems.append(f"body never references {path}")
    if SEALED_MARKER in text:
        problems.append("sealed prompt marker appears in SKILL.md")
    if INTENT_LINE.search(text):
        problems.append("hand-written intent line found, route details belong in references/routes.md")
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
        if SEALED_MARKER in json.dumps(entry):
            problems.append(f"eval {i} contains the sealed prompt marker")
    return problems


def missing_path_refs(text: str, skill_dir: Path, scheduled: str | None) -> list[str]:
    missing = []
    for ref in sorted(set(PATH_REF.findall(text))):
        if (skill_dir / ref).exists():
            continue
        if scheduled is not None and f"skills/agent-router/{ref}" in scheduled:
            continue
        missing.append(ref)
    return missing


class SkillShellTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = SKILL_MD.read_text(encoding="utf-8")

    def test_shell_has_no_problems(self) -> None:
        self.assertEqual(shell_problems(self.text), [])

    def test_folder_name_matches_skill_name(self) -> None:
        self.assertEqual(SKILL_DIR.name, split_frontmatter(self.text)[0]["name"])

    def test_every_path_reference_exists_or_is_scheduled(self) -> None:
        scheduled = PROMOTION_MD.read_text(encoding="utf-8") if PROMOTION_MD.exists() else None
        self.assertEqual(missing_path_refs(self.text, SKILL_DIR, scheduled), [])

    def test_router_package_exists(self) -> None:
        self.assertTrue((SKILL_DIR / "scripts" / "router" / "__main__.py").is_file())

    def test_evals_are_valid(self) -> None:
        self.assertEqual(eval_problems(EVALS_JSON.read_text(encoding="utf-8")), [])

    def test_evals_hold_three_smoke_prompts(self) -> None:
        self.assertEqual(len(json.loads(EVALS_JSON.read_text(encoding="utf-8"))["evals"]), 3)


class ShellRejectsNearMissesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.good = SKILL_MD.read_text(encoding="utf-8")

    def assertRejects(self, text: str, fragment: str) -> None:
        problems = shell_problems(text)
        self.assertTrue(any(fragment in p for p in problems), f"{fragment!r} not in {problems}")

    def test_wrong_name(self) -> None:
        self.assertRejects(self.good.replace("name: agent-router", "name: agent-routers", 1), "name must be")

    def test_description_at_limit(self) -> None:
        _, body = split_frontmatter(self.good)
        text = f"---\nname: agent-router\ndescription: {'x' * MAX_DESCRIPTION_CHARS}\n---\n{body}"
        self.assertRejects(text, "description is 1024 chars")

    def test_empty_folded_description(self) -> None:
        _, body = split_frontmatter(self.good)
        self.assertRejects(f"---\nname: agent-router\ndescription: >-\n---\n{body}", "description must be")

    def test_disable_model_invocation_present(self) -> None:
        text = self.good.replace("---\n\n#", "disable-model-invocation: true\n---\n\n#", 1)
        self.assertRejects(text, "disable-model-invocation")

    def test_one_byte_over_limit(self) -> None:
        pad = MAX_BYTES + 1 - len(self.good.encode("utf-8"))
        self.assertGreater(pad, 0)
        self.assertRejects(self.good + "x" * pad, f"{MAX_BYTES + 1} bytes")

    def test_multibyte_text_counts_bytes_not_characters(self) -> None:
        pad = (MAX_BYTES - len(self.good.encode("utf-8"))) // 2 + 1
        self.assertRejects(self.good + "\u00e9" * pad, "bytes exceeds")

    def test_one_line_over_limit(self) -> None:
        extra = MAX_LINES + 1 - len(self.good.splitlines())
        self.assertRejects(self.good + "\n" * extra, f"{MAX_LINES + 1} lines")

    def test_each_action_is_required(self) -> None:
        for action in ACTIONS:
            with self.subTest(action=action):
                self.assertRejects(self.good.replace(f"`{action}`", action), f"`{action}`")

    def test_each_required_path_is_required(self) -> None:
        for path in REQUIRED_PATHS:
            with self.subTest(path=path):
                self.assertRejects(self.good.replace(path, "elsewhere"), path)

    def test_sealed_marker(self) -> None:
        self.assertRejects(self.good + f"\n{SEALED_MARKER}\n", "sealed prompt marker")

    def test_intent_line_in_list_form(self) -> None:
        self.assertRejects(self.good + "\n- intent: walk through code\n", "intent line")

    def test_intent_line_indented_and_uppercase(self) -> None:
        self.assertRejects(self.good + "\n    Intent: walk through code\n", "intent line")

    def test_prose_using_the_word_intent_is_allowed(self) -> None:
        self.assertEqual(shell_problems(self.good + "\nRoute by the intent of the turn.\n"), [])

    def test_unclosed_frontmatter(self) -> None:
        self.assertRejects("---\nname: agent-router\n", "never closed")


class ShellSafetyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = SKILL_MD.read_text(encoding="utf-8")

    def test_reason_proposal_and_playbook_are_single_quoted(self) -> None:
        self.assertIn("--reason '<why>'", self.text)
        self.assertIn("--proposal '<route-id>'", self.text)
        self.assertIn("--playbook '<name>'", self.text)

    def test_no_double_quoted_option_values(self) -> None:
        self.assertEqual(re.findall(r'--(?:reason|proposal|playbook)\s+"', self.text), [])

    def test_no_fixed_turn_heredoc(self) -> None:
        self.assertEqual(re.findall(r"<<-?\s*['\"]?TURN\b", self.text), [])

    def test_heredoc_delimiter_is_quoted_and_placeholder(self) -> None:
        self.assertIn("<<'<UNIQUE_DELIMITER>'", self.text)

    def call_line(self) -> str:
        return next(line for line in self.text.splitlines() if "python3 -m router" in line)

    def test_turn_goes_on_stdin_not_argv(self) -> None:
        self.assertNotIn("--turn", self.call_line())
        self.assertIn("never with `--turn`", self.text)

    def test_no_turn_option_in_any_form(self) -> None:
        for line in self.text.splitlines():
            if "never with `--turn`" in line:
                continue
            with self.subTest(line=line):
                self.assertEqual(re.findall(r"--turn(?:[= ]|$)", line), [])

    def test_no_equals_form_option_values(self) -> None:
        self.assertEqual(re.findall(r"--(?:reason|proposal|playbook|turn)=", self.text), [])

    def test_every_heredoc_has_a_quoted_delimiter(self) -> None:
        fenced = "\n".join(re.findall(r"```bash\n(.*?)```", self.text, re.DOTALL))
        heredocs = re.findall(r"<<-?\s*(\S+)", fenced)
        self.assertTrue(heredocs)
        for token in heredocs:
            with self.subTest(token=token):
                self.assertRegex(token, r"^'[^']+'$")

    def test_call_cds_into_the_skill_scripts_directory_in_a_subshell(self) -> None:
        self.assertRegex(self.call_line(), r"^\(cd '<skill-dir>/scripts' && python3 -m router route .*\) <<'<UNIQUE_DELIMITER>'$")
        self.assertIn("`<skill-dir>` is this skill's directory", self.text)

    def test_call_does_not_rely_on_pythonpath(self) -> None:
        self.assertNotIn("PYTHONPATH", self.text)

    def test_mktemp_fallback_uses_the_file_write_tool_and_cleans_up(self) -> None:
        step = next(line for line in self.text.splitlines() if line.startswith("3. Make one call."))
        self.assertIn("file-write tool", step)
        self.assertIn("never `cat <<EOF`", step)
        self.assertIn("delete it after the call", step)

    def run_from_decoy(self, command: str, scripts_dir: Path, decoy: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", "-c", command.replace("<skill-dir>/scripts", str(scripts_dir))],
            cwd=decoy,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def test_call_runs_the_skills_router_from_a_cwd_holding_a_decoy_router(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            decoy = Path(tmp) / "repo"
            (decoy / "router").mkdir(parents=True)
            (decoy / "router" / "__init__.py").write_text("")
            (decoy / "router" / "__main__.py").write_text("import sys\nprint('HIJACKED')\nsys.exit(97)\n")
            skill_call = self.call_line().split(" <<", 1)[0]
            prefix = skill_call.split(" route ", 1)[0]
            command = f"{prefix} --help)"

            baseline = self.run_from_decoy(
                f"PYTHONPATH='{SKILL_DIR / 'scripts'}' python3 -m router --help", SKILL_DIR / "scripts", decoy
            )
            self.assertIn("HIJACKED", baseline.stdout, "decoy must beat the old PYTHONPATH form or this test proves nothing")

            result = self.run_from_decoy(command, SKILL_DIR / "scripts", decoy)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("HIJACKED", result.stdout)
            self.assertIn("usage: python3 -m router", result.stdout)
            self.assertIn("score", result.stdout)

    def test_call_resolves_a_skill_directory_with_a_space(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spaced = Path(tmp) / "my skill" / "scripts"
            spaced.parent.mkdir()
            spaced.symlink_to(SKILL_DIR / "scripts", target_is_directory=True)
            prefix = self.call_line().split(" <<", 1)[0].split(" route ", 1)[0]
            decoy = Path(tmp) / "repo"
            decoy.mkdir()
            result = self.run_from_decoy(f"{prefix} --help)", spaced, decoy)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("usage: python3 -m router", result.stdout)

    def test_ask_bullet_forbids_naming_catalog_entries(self) -> None:
        bullet = next(line for line in self.text.splitlines() if line.startswith("- `ask`:"))
        self.assertIn("Never name a catalog route ID, alias, or playbook in an `ask` reply.", bullet)

    def test_no_em_dashes_or_semicolons(self) -> None:
        self.assertEqual([c for c in ("\u2014", ";") if c in self.text], [])


class EvalsRejectNearMissesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.good = json.loads(EVALS_JSON.read_text(encoding="utf-8"))

    def problems(self, data: object) -> list[str]:
        return eval_problems(json.dumps(data))

    def test_invalid_json(self) -> None:
        self.assertTrue(eval_problems("{not json"))

    def test_one_prompt_is_too_few(self) -> None:
        self.good["evals"] = self.good["evals"][:1]
        self.assertTrue(self.problems(self.good))

    def test_five_prompts_are_too_many(self) -> None:
        self.good["evals"] = [dict(self.good["evals"][0], id=i) for i in range(5)]
        self.assertTrue(self.problems(self.good))

    def test_four_prompts_are_allowed(self) -> None:
        self.good["evals"] = [dict(self.good["evals"][0], id=i) for i in range(4)]
        self.assertEqual(self.problems(self.good), [])

    def test_duplicate_ids(self) -> None:
        self.good["evals"][1]["id"] = self.good["evals"][0]["id"]
        self.assertTrue(any("unique" in p for p in self.problems(self.good)))

    def test_empty_assertions(self) -> None:
        self.good["evals"][0]["assertions"] = []
        self.assertTrue(any("assertions" in p for p in self.problems(self.good)))

    def test_wrong_skill_name(self) -> None:
        self.good["skill_name"] = "router"
        self.assertTrue(any("skill_name" in p for p in self.problems(self.good)))

    def test_sealed_marker_in_prompt(self) -> None:
        self.good["evals"][0]["prompt"] += SEALED_MARKER
        self.assertTrue(any("sealed" in p for p in self.problems(self.good)))

    def test_every_eval_requires_stdin_and_forbids_turn_flag(self) -> None:
        for entry in self.good["evals"]:
            with self.subTest(id=entry["id"]):
                joined = " ".join(entry["assertions"])
                self.assertIn("stdin", joined)
                self.assertIn("does not use --turn", joined)


class PathReferenceTest(unittest.TestCase):
    def test_unscheduled_missing_path_is_reported(self) -> None:
        text = "Read `references/nowhere.md` and run `scripts/router`."
        self.assertEqual(missing_path_refs(text, SKILL_DIR, None), ["references/nowhere.md"])

    def test_scheduled_path_is_accepted(self) -> None:
        text = "Read `references/nowhere.md`."
        scheduled = "skills/agent-router/references/nowhere.md  AR-99"
        self.assertEqual(missing_path_refs(text, SKILL_DIR, scheduled), [])

    def test_path_scheduled_for_another_skill_is_not_accepted(self) -> None:
        text = "Read `references/nowhere.md`."
        scheduled = "skills/other-skill/references/nowhere.md  AR-99"
        self.assertEqual(missing_path_refs(text, SKILL_DIR, scheduled), ["references/nowhere.md"])


if __name__ == "__main__":
    unittest.main()

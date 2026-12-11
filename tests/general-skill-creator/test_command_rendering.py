"""Tests for shell-free command rendering in general-skill-creator (stdlib unittest).

Run: python3 -m unittest discover -s tests/general-skill-creator   (from the repo root)
"""
import json
import os
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent.parent / "skills" / "devex" / "local-development" / "general-skill-creator"
sys.path.insert(0, str(SKILL))

from scripts import improve_description, run_eval  # noqa: E402
from scripts.utils import render_command  # noqa: E402

HOSTILE = "it's \"quoted\"; rm -rf ~ && $(whoami) `id` | cat > /tmp/x"

RECORDER = textwrap.dedent(
    """\
    import json, os, sys
    with open(os.environ["ARGV_LOG"], "w") as f:
        json.dump({"argv": sys.argv[1:], "stdin": sys.stdin.read() if not sys.stdin.isatty() else ""}, f)
    print("TRIGGERED")
    """
)


class RenderCommandTest(unittest.TestCase):
    def test_substituted_value_stays_one_argument(self):
        argv = render_command("tool -p {query} --flag", {"query": HOSTILE})
        self.assertEqual(argv, ["tool", "-p", HOSTILE, "--flag"])

    def test_template_quoting_is_honoured(self):
        argv = render_command("tool 'two words' {x}", {"x": "y"})
        self.assertEqual(argv, ["tool", "two words", "y"])

    def test_list_placeholder_expands_to_zero_or_more_arguments(self):
        template = "tool {model_arg} {trust_arg} end"
        self.assertEqual(
            render_command(template, {}, {"model_arg": ["--model", "m 1"], "trust_arg": []}),
            ["tool", "--model", "m 1", "end"],
        )

    def test_empty_placeholder_is_dropped_but_literal_text_kept(self):
        self.assertEqual(render_command("tool {model} x{model}", {"model": ""}), ["tool", "x"])

    def test_placeholder_inside_token_is_formatted_in_place(self):
        self.assertEqual(
            render_command("tool --root={project_root}", {"project_root": "/a b"}),
            ["tool", "--root=/a b"],
        )

    def test_empty_command_is_rejected(self):
        with self.assertRaises(ValueError):
            render_command("{model}", {"model": ""})

    def test_value_cannot_inject_placeholders(self):
        argv = render_command("tool {query}", {"query": "{project_root}", "project_root": "/secret"})
        self.assertEqual(argv, ["tool", "{project_root}"])


class RunEvalArgvTest(unittest.TestCase):
    def _values(self, query="hello"):
        return run_eval._template_values(
            query=query,
            model="gpt-5",
            skill_name="s",
            skill_file_path=Path("/ws/.cursor/skills/s/SKILL.md"),
            project_root=Path("/ws"),
        )

    def test_quoted_aliases_carry_raw_values(self):
        values = self._values(HOSTILE)
        self.assertEqual(values["query_quoted"], HOSTILE)
        self.assertEqual(values["project_root_quoted"], "/ws")

    def test_trust_is_opt_in(self):
        self.assertEqual(run_eval._template_list_values(None, False), {"model_arg": [], "trust_arg": []})
        self.assertEqual(
            run_eval._template_list_values("m", True),
            {"model_arg": ["--model", "m"], "trust_arg": ["--trust"]},
        )

    def test_default_cursor_command_without_trust(self):
        argv = render_command(
            run_eval.DEFAULT_CURSOR_COMMAND,
            {**self._values(), "query": HOSTILE},
            run_eval._template_list_values("gpt-5", False),
        )
        self.assertEqual(argv[0], "cursor-agent")
        self.assertNotIn("--trust", argv)
        self.assertEqual(argv[-1], HOSTILE)
        self.assertEqual(argv[argv.index("--workspace") + 1], "/ws")
        self.assertEqual(argv[argv.index("--model") + 1], "gpt-5")

    def test_default_cursor_command_with_trust(self):
        argv = render_command(
            run_eval.DEFAULT_CURSOR_COMMAND, self._values(), run_eval._template_list_values(None, True)
        )
        self.assertIn("--trust", argv)
        self.assertNotIn("--model", argv)

    def test_default_claude_command(self):
        argv = render_command(
            run_eval.DEFAULT_CLAUDE_COMMAND,
            {**self._values(), "query": HOSTILE},
            run_eval._template_list_values(None, False),
        )
        self.assertEqual(argv[:3], ["claude", "-p", HOSTILE])
        self.assertNotIn("--model", argv)

    def test_prompt_starting_with_dash_is_not_an_option(self):
        self.assertEqual(run_eval._prompt_argument("--help"), " --help")
        self.assertEqual(run_eval._prompt_argument("ok"), "ok")


class StubCommandTest(unittest.TestCase):
    """Run real subprocesses against a recorder script to check the exact argv."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.recorder = self.root / "recorder.py"
        self.recorder.write_text(RECORDER)
        self.log = self.root / "argv.json"
        self.canary = self.root / "pwned"
        self._old_env = os.environ.get("ARGV_LOG")
        os.environ["ARGV_LOG"] = str(self.log)

    def tearDown(self):
        if self._old_env is None:
            os.environ.pop("ARGV_LOG", None)
        else:
            os.environ["ARGV_LOG"] = self._old_env
        self.tmp.cleanup()

    def _recorded(self):
        return json.loads(self.log.read_text())

    def test_run_single_query_passes_query_literally(self):
        query = f"$(touch {self.canary}); touch {self.canary} `touch {self.canary}`"
        config = run_eval.resolve_backend_config(
            "generic",
            skills_dir="skills",
            eval_command=f"{sys.executable} {self.recorder} {{trust_arg}} {{model_arg}} {{query}}",
            trigger_substring="TRIGGERED",
        )
        triggered = run_eval.run_single_query(
            query, "demo", "desc", timeout=30, project_root=str(self.root), backend_config=config
        )
        self.assertTrue(triggered)
        self.assertEqual(self._recorded()["argv"], [query])
        self.assertFalse(self.canary.exists())
        self.assertEqual(list((self.root / "skills").iterdir()), [])

    def test_run_single_query_trust_and_model_flags(self):
        config = run_eval.resolve_backend_config(
            "generic",
            skills_dir="skills",
            eval_command=f"{sys.executable} {self.recorder} {{trust_arg}} {{model_arg}} {{query}}",
            trigger_substring="TRIGGERED",
            trust_workspace=True,
        )
        run_eval.run_single_query(
            "-x", "demo", "desc", timeout=30, project_root=str(self.root), backend_config=config, model="m"
        )
        self.assertEqual(self._recorded()["argv"], ["--trust", "--model", "m", " -x"])

    def test_improver_gets_prompt_on_stdin_without_shell(self):
        prompt = f"$(touch {self.canary})"
        out = improve_description._call_improver(
            prompt,
            model=None,
            improver_command=f"{sys.executable} {self.recorder} {{trust_arg}} --root {{project_root}} {{model_arg}}",
            project_root=self.root,
            unset_env_vars=[],
        )
        self.assertIn("TRIGGERED", out)
        self.assertEqual(self._recorded(), {"argv": ["--root", str(self.root)], "stdin": prompt})
        self.assertFalse(self.canary.exists())

    def test_improver_trust_flag(self):
        improve_description._call_improver(
            "p",
            model="m",
            improver_command=f"{sys.executable} {self.recorder} {{trust_arg}} {{model_arg}}",
            project_root=self.root,
            unset_env_vars=[],
            trust_workspace=True,
        )
        self.assertEqual(self._recorded()["argv"], ["--trust", "--model", "m"])


if __name__ == "__main__":
    unittest.main()

"""Skills find their own and each other's directories with an inline `for ... break` loop.

The loop sets a variable directly, with no shell function and no `${x/...}` or `${x:-$(...)}`
expansion, because the agent shell guard on macOS (bash 3.2) refuses those forms. These tests:

* lint every SKILL.md under `skills/` for the banned forms,
* extract each lookup loop from the 8 skills that use one and run it under `/bin/bash`
  (bash 3.2 on macOS, bash 5 in CI) against fixture skill dirs,
* run the pr-lifecycle pr-plan guard, the Step 4 scope-facts chain and the `~` expansion lines
  exactly as written in SKILL.md.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LD = ROOT / "skills" / "devex" / "local-development"
BASH = "/bin/bash" if os.path.exists("/bin/bash") else (shutil.which("bash") or "bash")

LINT = {
    "find_skill_dir": re.compile(r"find_skill_dir"),
    "${x/...}": re.compile(r"\$\{\w+/"),
    "${x:-$(...)}": re.compile(r"\$\{[^}]*\$\("),
}

LOOP = re.compile(r"^\s*(\w+)=; for b in .*; done; true$")
TILDE = re.compile(r'^\s*case "\$(\w+)" in "~"\).*esac$')
GUARD = '[ -f "$PR_PLAN_DIR/scripts/scope_facts.py" ] || { echo "error: pr-plan not installed" >&2; (exit 3); }'

# SKILL.md directory -> (expected loop count, allowed (variable, skill name) pairs).
SKILLS = {
    "pr-lifecycle": (6, {("SKILL_DIR", "pr-lifecycle"), ("PR_PLAN_DIR", "pr-plan")}),
    "pr-prepare": (3, {("SKILL_DIR", "pr-prepare"), ("PL_DIR", "pr-lifecycle")}),
    "pr-qa": (2, {("SKILL_DIR", "pr-qa"), ("PL_DIR", "pr-lifecycle")}),
    "pr-plan": (1, {("SKILL_DIR", "pr-plan")}),
    "pr-browser-qa": (1, {("SKILL_DIR", "pr-browser-qa")}),
    "ask-baymax": (1, {("SKILL_DIR", "ask-baymax")}),
    # Reads pr-lifecycle's config but names the variable SKILL_DIR.
    "pr-description-sync": (1, {("SKILL_DIR", "pr-lifecycle")}),
    "pr-add-review": (1, {("LIFECYCLE_DIR", "pr-lifecycle")}),
}
TILDE_FILES = ["pr-lifecycle", "pr-prepare", "pr-description-sync", "pr-add-review"]


def skill_md(name):
    return LD / name / "SKILL.md"


def lint_hits(text):
    return [label for label, rx in LINT.items() if rx.search(text)]


def fenced_lines(path):
    """(line_no, line) for every line inside a ``` fence."""
    inside = False
    for no, line in enumerate(path.read_text().splitlines(), 1):
        if line.lstrip().startswith("```"):
            inside = not inside
        elif inside:
            yield no, line


def loops(name):
    """[(line_no, var, skill, line)] for each lookup loop in the skill's SKILL.md."""
    found = []
    for no, line in fenced_lines(skill_md(name)):
        m = LOOP.match(line)
        if m:
            var = m.group(1)
            n = re.search(r'-d "\$b/([\w-]+)"', line)
            a = re.search(r'%s="\$b/([\w-]+)"; break' % var, line)
            found.append((no, var, (n.group(1), a.group(1) if a else None), line.strip()))
    return found


@lru_cache(maxsize=None)
def all_loops():
    return [(name, no, var, names, line) for name in SKILLS for no, var, names, line in loops(name)]


@lru_cache(maxsize=None)
def tilde_lines():
    found = {}
    for name in TILDE_FILES:
        for no, line in fenced_lines(skill_md(name)):
            if TILDE.match(line):
                found.setdefault(name, []).append(line.strip())
    return found


def run(script, cwd, home, env=None):
    e = {k: v for k, v in os.environ.items() if k != "CLAUDE_SKILL_DIR"}
    e["HOME"] = str(home)
    e.update(env or {})
    return subprocess.run([BASH, "-c", script], cwd=cwd, env=e, capture_output=True, text=True)


class Lint(unittest.TestCase):
    def test_every_skill_md_is_clean(self):
        bad = {}
        for md in sorted((ROOT / "skills").rglob("SKILL.md")):
            hits = lint_hits(md.read_text())
            if hits:
                bad[str(md.relative_to(ROOT))] = hits
        self.assertEqual(bad, {})

    def test_lint_catches_banned_forms(self):
        self.assertEqual(lint_hits('SKILL_DIR=$(find_skill_dir pr-qa)'), ["find_skill_dir"])
        self.assertEqual(lint_hits('K="${src/#\\~/$HOME}"'), ["${x/...}"])
        for form in ('${CLAUDE_SKILL_DIR:-$(pwd)}', '${x-$(pwd)}', '${x:=$(pwd)}', '${x:+$(pwd)}'):
            self.assertEqual(lint_hits('D="%s"' % form), ["${x:-$(...)}"], form)
        self.assertEqual(lint_hits('P="${F#??}" Q="${price:-us-east-1}"'), [])


class Extraction(unittest.TestCase):
    def test_loop_count_and_names(self):
        for name, (count, allowed) in SKILLS.items():
            found = loops(name)
            self.assertEqual(len(found), count, name)
            for no, var, (checked, assigned), line in found:
                self.assertEqual(checked, assigned, f"{name}:{no}")
                self.assertIn((var, checked), allowed, f"{name}:{no}")

    def test_loops_stand_alone_with_no_comment(self):
        for name, no, var, _, line in all_loops():
            self.assertNotIn("#", line, f"{name}:{no}")
            self.assertNotIn("$(find", line)

    def test_loops_and_tilde_lines_parse(self):
        lines = [l for *_, l in all_loops()] + [l for ls in tilde_lines().values() for l in ls]
        r = subprocess.run([BASH, "-n", "-c", "\n".join(lines)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class LoopBehavior(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.cwd = self.tmp / "work" / "sub"
        self.home.mkdir()
        self.cwd.mkdir(parents=True)

    def candidates(self, line, skill):
        """Directories the loop should search, highest priority first."""
        user = [self.home / d / "skills" / skill for d in (".claude", ".cursor", ".agents")]
        project = [self.cwd / d / "skills" / skill for d in (".claude", ".cursor", ".agents")]
        if "rev-parse" in line:
            top = self.tmp / "work"
            subprocess.run(["git", "init", "-q", str(top)], check=True)
            return [top / ".claude" / "skills" / skill, top / ".agents" / "skills" / skill] + project + user
        return project + user

    def test_not_installed_gives_empty_and_ignores_environment(self):
        for name, no, var, (skill, _), line in all_loops():
            r = run(f'{line}\n[ -z "${var}" ] || echo FOUND:${var}', self.cwd, self.home, {var: "/bogus"})
            self.assertEqual((r.returncode, r.stdout), (0, ""), f"{name}:{no}")

    def test_search_order(self):
        for name, no, var, (skill, _), line in all_loops():
            order = self.candidates(line, skill)
            for d in order:
                d.mkdir(parents=True)
            for i, expected in enumerate(order):
                r = run(f'{line}\nprintf %s "${var}"', self.cwd, self.home)
                self.assertEqual(r.returncode, 0, f"{name}:{no}: {r.stderr}")
                want = os.path.relpath(expected, self.cwd) if expected.is_relative_to(self.cwd) else str(expected)
                self.assertEqual(r.stdout, want, f"{name}:{no} #{i}")
                shutil.rmtree(expected)
            for leftover in (".git", ".claude", ".agents"):
                shutil.rmtree(self.tmp / "work" / leftover, True)

    def test_symlinked_skill_dir_counts(self):
        _, _, var, (skill, _), line = next(l for l in all_loops() if l[0] == "pr-plan")
        real = self.tmp / "real"
        real.mkdir()
        link = self.home / ".claude" / "skills" / skill
        link.parent.mkdir(parents=True)
        link.symlink_to(real)
        r = run(f'{line}\nprintf %s "${var}"', self.cwd, self.home)
        self.assertEqual(r.stdout, str(link))

    def test_browser_qa_override(self):
        lines = {no: line for no, line in fenced_lines(skill_md("pr-browser-qa"))}
        (no, _, _, loop_line), = loops("pr-browser-qa")
        override = lines[no + 1].strip()
        self.assertEqual(override, '[ -z "$CLAUDE_SKILL_DIR" ] || SKILL_DIR=$CLAUDE_SKILL_DIR')
        found = self.home / ".claude" / "skills" / "pr-browser-qa"
        found.mkdir(parents=True)
        script = f'{loop_line}\n{override}\nprintf %s "$SKILL_DIR"'
        r = run(script, self.cwd, self.home, {"CLAUDE_SKILL_DIR": "/set/by/claude"})
        self.assertEqual((r.returncode, r.stdout), (0, "/set/by/claude"))
        r = run(script, self.cwd, self.home)
        self.assertEqual((r.returncode, r.stdout), (0, str(found)))
        r = run(script, self.cwd, self.home, {"CLAUDE_SKILL_DIR": ""})
        self.assertEqual((r.returncode, r.stdout), (0, str(found)))


class LifecyclePrPlanChecks(unittest.TestCase):
    """The pr-lifecycle pr-plan guard and the chains built on it, as written in SKILL.md."""

    @classmethod
    def setUpClass(cls):
        text = skill_md("pr-lifecycle").read_text()
        cls.step3 = re.search(r"```bash\n(PR_PLAN_DIR=; for b in [^\n]*; done; true)\n(\[ -f [^\n]*)\n```", text)
        cls.chain = re.search(r"```bash\nPR_PLAN_DIR=; for b in [^\n]*; done; true\n(\[ -f [^\n]*?; \(exit 3\); \}) (&& python3 \"\$PR_PLAN_DIR/scripts/scope_facts\.py\" --plan \"<path>\" --base \{default_branch\} --check)\n```", text)
        cls.step4 = re.search(r"```bash\n(PR_PLAN_DIR=; for b in [^\n]*; done; true)\n(PLAN_TMP=\$\(mktemp -d\)(?:[^\n]*\\\n)+[^\n]*)\n```", text)

    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.cwd = self.tmp / "work"
        self.home.mkdir()
        self.cwd.mkdir()

    def install_pr_plan(self, exit_code):
        d = self.cwd / ".claude" / "skills" / "pr-plan" / "scripts"
        d.mkdir(parents=True)
        (d / "scope_facts.py").write_text(f"import sys\nsys.exit({exit_code})\n")

    def test_blocks_found(self):
        self.assertIsNotNone(self.step3)
        self.assertEqual(self.step3.group(2), GUARD)
        self.assertIsNotNone(self.chain)
        self.assertEqual(self.chain.group(1), GUARD)
        self.assertIsNotNone(self.step4)

    def test_step3_block_exits_3_without_pr_plan_and_stops_before_post(self):
        block = self.step3.group(1) + "\n" + self.step3.group(2)
        r = run(block, self.cwd, self.home)
        self.assertEqual(r.returncode, 3)
        self.assertIn("pr-plan not installed", r.stderr)
        r = run(block + " && echo RAN", self.cwd, self.home)
        self.assertEqual(r.returncode, 3)
        self.assertNotIn("RAN", r.stdout)

    def test_step3_block_passes_when_installed(self):
        self.install_pr_plan(0)
        r = run(self.step3.group(1) + "\n" + self.step3.group(2), self.cwd, self.home)
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_check_chain_exit_codes(self):
        chain = self.chain.group(2).replace("<path>", "plan.md").replace("{default_branch}", "master")
        script = lambda: self.step3.group(1) + "\n" + self.chain.group(1) + " " + chain
        self.assertEqual(run(script(), self.cwd, self.home).returncode, 3)
        for code in (0, 1, 2):
            shutil.rmtree(self.cwd / ".claude", True)
            self.install_pr_plan(code)
            self.assertEqual(run(script(), self.cwd, self.home).returncode, code)

    def test_step4_failed_fetch_never_reports_missing_pr_plan(self):
        script = 'get_artifact() { echo "fetch failed" >&2; return 1; }\n' + self.step4.group(1) + "\n" + self.step4.group(2)
        r = run(script, self.cwd, self.home)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("fetch failed", r.stderr)
        self.assertNotIn("pr-plan not installed", r.stderr)

    def test_step4_missing_pr_plan_reports_it(self):
        script = 'get_artifact() { echo "## Files to change"; }\n' + self.step4.group(1) + "\n" + self.step4.group(2)
        r = run(script, self.cwd, self.home)
        self.assertEqual(r.returncode, 3)
        self.assertIn("pr-plan not installed", r.stderr)


class Tilde(unittest.TestCase):
    def test_four_lines_found(self):
        self.assertEqual(sorted(tilde_lines()), sorted(TILDE_FILES))

    def test_expansion(self):
        cases = (("~/k.env", "/h/k.env"), ("~", "/h"), ("a/~/b", "a/~/b"), ("/abs/k.env", "/abs/k.env"),
                 ("~otheruser/k.env", "~otheruser/k.env"), ("~/my keys/k.env", "/h/my keys/k.env"))
        for name, lines in tilde_lines().items():
            for line in lines:
                var = re.match(r'case "\$(\w+)"', line).group(1)
                for given, want in cases:
                    r = run(f"{var}='{given}'\n{line}\nprintf %s \"${var}\"", "/", "/h")
                    self.assertEqual((r.returncode, r.stdout), (0, want), f"{name}: {given}")


if __name__ == "__main__":
    unittest.main()

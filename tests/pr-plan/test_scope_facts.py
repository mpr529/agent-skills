"""Offline tests for pr-plan's scope_facts.py, run against throwaway git repos.

Run: python3 -m unittest discover -s tests/pr-plan   (from the repo root)
"""
import importlib.util, io, os, shutil, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(ROOT, "skills", "devex", "local-development", "pr-plan", "scripts", "scope_facts.py")

spec = importlib.util.spec_from_file_location("scope_facts", SCRIPT)
sf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sf)

GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@e", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")


def plan(*paths, table=None, files_heading="## [CHECK] Files to change"):
    bullets = "".join("- `%s`: why.\n" % p for p in paths)
    facts = "<!-- scope-facts:begin -->\n%s<!-- scope-facts:end -->\n" % (table or "") if table is not False else ""
    return ("# Plan\n\n**Model:** m\n\n## Review these first\nNone; approve to proceed\n\n## Scope facts\n%s\n"
            "%s\n%s\n## [CHECK] Out of scope\n- x\n" % (facts, files_heading, bullets))


class Repo:
    """A temp git repo whose master is also origin/master and origin/HEAD, checked out on branch `feat`.

    Lives at <root>/repo; the plan file is written to <root>, outside the repo. `cleanup` removes <root>.
    """

    def __init__(self, template=None):
        self.root = tempfile.mkdtemp()
        self.dir = os.path.join(self.root, "repo")
        if template:
            shutil.copytree(template, self.dir, symlinks=True)
        else:
            os.mkdir(self.dir)

    @classmethod
    def create(cls, files):
        r = cls()
        r.git("init", "-q", "-b", "master")
        r.put(files)
        r.commit("base")
        r.git("update-ref", "refs/remotes/origin/master", "master")
        r.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/master")
        r.git("checkout", "-q", "-b", "feat")
        return r

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.dir, env=GIT_ENV, check=True, capture_output=True, text=True).stdout

    def put(self, files):
        for path, text in files.items():
            full = os.path.join(self.dir, path)
            if text is None:
                os.remove(full)
                continue
            os.makedirs(os.path.dirname(full), exist_ok=True)
            mode = "wb" if isinstance(text, bytes) else "w"
            with open(full, mode) as f:
                f.write(text)

    def commit(self, msg="c", files=None):
        if files:
            self.put(files)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", msg)

    def base_config(self, text):
        """Commit .claude/pr-plan.yml on master (= origin/master) and fast-forward feat onto it."""
        self.git("checkout", "-q", "master")
        self.commit(files={".claude/pr-plan.yml": text})
        self.git("update-ref", "refs/remotes/origin/master", "master")
        self.git("checkout", "-q", "feat")
        self.git("merge", "-q", "--ff-only", "master")

    def run(self, plan_text, *args, name="plan.md"):
        """Run the script; return (exit code, stdout, stderr). The plan file lives outside the repo."""
        self.plan_path = os.path.join(self.root, name)
        with open(self.plan_path, "w", encoding="utf-8") as f:
            f.write(plan_text)
        argv = list(args) if any(a in ("--plan", "--compare") for a in args) else ["--plan", self.plan_path, *args]
        argv = [self.plan_path if a == "PLAN" else a for a in argv]
        r = subprocess.run([sys.executable, SCRIPT, *argv], cwd=self.dir, env=GIT_ENV, capture_output=True, text=True)
        return r.returncode, r.stdout, r.stderr

    def rows(self, plan_text, *args):
        code, out, err = self.run(plan_text, *args)
        assert code == 0, err
        rows = {}
        for line in out.splitlines()[2:]:
            k, v = line[2:-2].split(" | ", 1)
            rows.setdefault(k, []).append(v)
        return {k: v[0] if len(v) == 1 else v for k, v in rows.items()}

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)


BASE_FILES = {
    "README.md": "readme\n",
    "src/core.py": "def f():\n    return 1\n",
    "src/a.py": "import src.core  # src/core.py\n",
    "src/b.py": "# uses src/core.py\n",
    "src/leaf.py": "x = 1\n",
    "requirements.txt": "flask==3.0\n",
    "docs/guide.md": "guide\n",
}


class Base(unittest.TestCase):
    """Builds the base repo once per class; each test gets its own copy."""
    files = BASE_FILES

    @classmethod
    def setUpClass(cls):
        cls.template = Repo.create(cls.files)

    @classmethod
    def tearDownClass(cls):
        cls.template.cleanup()

    def setUp(self):
        self.repo = Repo(self.template.dir)
        self.addCleanup(self.repo.cleanup)


class BadInputs(Base):
    def assertExit2(self, plan_text, *args, msg=None):
        code, out, err = self.repo.run(plan_text, *args)
        self.assertEqual(code, 2, out + err)
        self.assertEqual(out, "")
        if msg:
            self.assertIn(msg, err)

    def test_not_a_git_repo(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "plan.md")
        with open(p, "w") as f:
            f.write(plan("a.py"))
        r = subprocess.run([sys.executable, SCRIPT, "--plan", p, "--base", "master"], cwd=d, env=GIT_ENV,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("not inside a git repository", r.stderr)

    def test_malformed_yaml_on_base(self):
        self.repo.base_config("protected_paths: [unclosed\n")
        self.assertExit2(plan("src/leaf.py"), msg="malformed .claude/pr-plan.yml")

    def test_config_value_not_a_list(self):
        self.repo.base_config("protected_paths: src/leaf.py\n")
        self.assertExit2(plan("src/leaf.py"), msg="must be a list of strings")

    def test_empty_files_to_change(self):
        self.assertExit2(plan(), msg="`## Files to change` is empty")

    def test_missing_files_to_change(self):
        self.assertExit2(plan("a.py", files_heading="## Files"), msg="no `## Files to change` section")

    def test_unresolvable_base(self):
        self.assertExit2(plan("a.py"), "--base", "bad..name", msg="not a valid branch name")
        self.assertExit2(plan("a.py"), "--base=-x", msg="not a valid branch name")

    def test_no_origin_head_needs_base(self):
        self.repo.git("symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
        self.assertExit2(plan("a.py"), msg="pass --base")

    def test_empty_base_uses_origin_head(self):
        # `--base "$BASE"` with BASE unset passes an empty string.
        self.assertEqual(self.repo.rows(plan("src/leaf.py"), "--base", "")["Files"], "0 new, 1 changed")

    def test_non_utf8_plan(self):
        path = os.path.join(self.repo.root, "bad.md")
        with open(path, "wb") as f:
            f.write(b"# Plan\n\xff\n")
        code, _, err = self.repo.run("", "--plan", path)
        self.assertEqual(code, 2)
        self.assertIn("cannot read plan", err)

    def test_unreadable_plan(self):
        code, _, err = self.repo.run(plan("a.py"), "--plan", "/nonexistent/plan.md")
        self.assertEqual(code, 2)
        self.assertIn("cannot read plan", err)

    def test_pyyaml_missing_with_config(self):
        self.repo.base_config("protected_paths: []\n")
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "plan.md")
        with open(p, "w") as f:
            f.write(plan("src/leaf.py"))
        saved, cwd = sys.modules.get("yaml"), os.getcwd()
        sys.modules["yaml"] = None  # makes `import yaml` raise ImportError
        err = io.StringIO()
        try:
            os.chdir(self.repo.dir)
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                code = sf.main(["--plan", p, "--base", "master"])
        finally:
            os.chdir(cwd)
            if saved is None:
                del sys.modules["yaml"]
            else:
                sys.modules["yaml"] = saved
        self.assertEqual(code, 2)
        self.assertIn("pip install pyyaml", err.getvalue())

    def test_pyyaml_not_needed_without_config(self):
        saved, cwd = sys.modules.get("yaml"), os.getcwd()
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "plan.md")
        with open(p, "w") as f:
            f.write(plan("src/leaf.py"))
        sys.modules["yaml"] = None
        try:
            os.chdir(self.repo.dir)
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                code = sf.main(["--plan", p, "--base", "master"])
        finally:
            os.chdir(cwd)
            if saved is None:
                del sys.modules["yaml"]
            else:
                sys.modules["yaml"] = saved
        self.assertEqual(code, 0)


class Config(Base):
    def test_config_only_on_pr_head_is_ignored(self):
        self.repo.commit(files={".claude/pr-plan.yml": "protected_paths: [src/leaf.py]\n", "src/leaf.py": "x = 2\n"})
        rows = self.repo.rows(plan("src/leaf.py"), "--base", "master")
        # The head's config is not read: src/leaf.py isn't protected, but the head's .claude/ file is (default).
        self.assertEqual(rows["Protected paths touched"], "`.claude/pr-plan.yml`")

    def test_config_on_base_replaces_default(self):
        self.repo.base_config("protected_paths: [src/leaf.py]\n")
        self.repo.commit(files={"src/leaf.py": "x = 2\n", ".github/ci.yml": "on: push\n"})
        rows = self.repo.rows(plan("src/leaf.py", ".github/ci.yml"), "--base", "master")
        self.assertEqual(rows["Protected paths touched"], "`src/leaf.py`")

    def test_base_not_fetched_uses_defaults_with_note(self):
        self.repo.git("update-ref", "-d", "refs/remotes/origin/master")
        self.repo.commit(files={"AGENTS.md": "x\n"})
        rows = self.repo.rows(plan("AGENTS.md", "src/leaf.py"), "--base", "master")
        self.assertIn("base not fetched; default protected paths used", rows["Note"])
        self.assertEqual(rows["Protected paths touched"], "`AGENTS.md`")
        self.assertEqual(rows["Network writes"], sf.NOT_YET)

    def test_base_not_fetched_has_one_note(self):
        self.repo.git("update-ref", "-d", "refs/remotes/origin/master")
        rows = self.repo.rows(plan("src/leaf.py"), "--base", "master")
        self.assertEqual(rows["Note"], "base not fetched; default protected paths used")

    def test_origin_prefix_is_stripped(self):
        self.repo.commit(files={"src/leaf.py": "x = 2\n"})
        p = plan("src/leaf.py")
        self.assertEqual(self.repo.run(p, "--base", "origin/master")[1], self.repo.run(p, "--base", "master")[1])
        self.assertEqual(self.repo.run(p)[1], self.repo.run(p, "--base", "master")[1])

    def test_slash_branch_kept(self):
        self.assertEqual(self.repo.run(plan("a.py"), "--base", "release/1.2")[0], 0)  # not fetched -> Note, still 0


class FilesAndSize(Base):
    def test_no_diff_counts_from_head(self):
        rows = self.repo.rows(plan("src/leaf.py", "src/new.py", "docs/", "newdir/"), "--base", "master")
        self.assertEqual(rows["Files"], "2 new, 2 changed")
        self.assertEqual(rows["Size"], "no diff yet; 4 files declared")
        self.assertEqual(rows["Network writes"], "not yet known (no diff)")
        self.assertEqual(rows["New dependencies"], "none")

    def test_diff_status_new_changed_deleted(self):
        self.repo.commit(files={"src/leaf.py": "x = 2\n", "src/new.py": "y = 1\n", "docs/guide.md": None})
        rows = self.repo.rows(plan("src/leaf.py", "src/new.py", "docs/"), "--base", "master")
        self.assertEqual(rows["Files"], "1 new, 1 changed, 1 deleted")
        self.assertEqual(rows["Size"], "+2 / -2 lines in 3 files")

    def test_binary_counted(self):
        self.repo.commit(files={"img.png": b"\x89PNG\x00\x01\x02"})
        rows = self.repo.rows(plan("img.png"), "--base", "master")
        self.assertEqual(rows["Size"], "+0 / -0 lines in 1 files (1 binary)")

    def test_non_path_backticks_ignored(self):
        text = plan("src/leaf.py").replace("- `src/leaf.py`: why.\n",
                                           "- `src/leaf.py`: calls `requests.post` and `foo()`.\nSee `bar.py` here.\n  - `nested.py`\n")
        rows = self.repo.rows(text, "--base", "master")
        self.assertEqual(rows["Files"], "0 new, 1 changed")

    def test_skipped_paths_note(self):
        rows = self.repo.rows(plan("src/leaf.py", "/etc/passwd", "../x.py", "src/*.py"), "--base", "master")
        self.assertEqual(rows["Files"], "0 new, 1 changed")
        self.assertIn("skipped declared paths (absolute, `.`, `..` or empty segment, or glob): ", rows["Note"])
        for p in ("`/etc/passwd`", "`../x.py`", "`src/*.py`"):
            self.assertIn(p, rows["Note"])

    def test_only_skipped_paths_is_not_empty(self):
        code, out, _ = self.repo.run(plan("/abs.py"), "--base", "master")
        self.assertEqual(code, 0)
        self.assertIn("| Files | 0 new, 0 changed |", out)

    def test_untagged_and_parenthetical_heading(self):
        for h in ("## Files to change", "## Files to change (grouped)", "## [CHECK] Files to change"):
            rows = self.repo.rows(plan("src/leaf.py", files_heading=h), "--base", "master")
            self.assertEqual(rows["Files"], "0 new, 1 changed")

    def test_untouched_declared_not_counted_once_diff_exists(self):
        self.repo.commit(files={"src/leaf.py": "x = 2\n"})
        rows = self.repo.rows(plan("src/leaf.py", "src/core.py"), "--base", "master")
        self.assertEqual(rows["Files"], "0 new, 1 changed")

    def test_declared_untouched_still_counted_in_protected_shared_and_deps_rows(self):
        self.repo.commit(files={"README.md": "x\n"})
        rows = self.repo.rows(plan("README.md", ".github/workflows/ci.yml", "src/core.py", "requirements.txt"), "--base", "master")
        self.assertEqual(rows["Files"], "0 new, 1 changed")
        self.assertEqual(rows["Protected paths touched"], "`.github/workflows/ci.yml` (declared)")
        self.assertEqual(rows["Shared code changed"], "`src/core.py` (2 files name it; declared)")
        self.assertEqual(rows["New dependencies"], "`requirements.txt` (declared; package names not yet known)")
        self.assertEqual(rows["Network writes"], "none detected; not yet known for 3 declared paths")

    def test_run_from_subdirectory(self):
        self.repo.commit(files={"src/core.py": "def f():\n    return 2\n"})
        code, out, err = self.repo.run(plan("src/core.py"), "--base", "master")
        sub = subprocess.run([sys.executable, SCRIPT, "--plan", self.repo.plan_path, "--base", "master"],
                             cwd=os.path.join(self.repo.dir, "docs"), env=GIT_ENV, capture_output=True, text=True)
        self.assertEqual((code, sub.returncode, sub.stdout), (0, 0, out))
        self.assertIn("`src/core.py` (2 files name it)", out)

    def test_fenced_bullets_ignored(self):
        text = plan("src/leaf.py").replace("- `src/leaf.py`: why.\n", "- `src/leaf.py`: why.\n```\n- `src/core.py`: example\n```\n")
        self.assertEqual(self.repo.rows(text, "--base", "master")["Files"], "0 new, 1 changed")

    def test_uncommitted_changes_ignored(self):
        self.repo.put({"src/leaf.py": "dirty\n"})
        rows = self.repo.rows(plan("src/leaf.py"), "--base", "master")
        self.assertEqual(rows["Size"], "no diff yet; 1 files declared")


class Protected(Base):
    def test_default_globs(self):
        self.repo.commit(files={".github/workflows/ci.yml": "x\n", "CODEOWNERS": "* @a\n", "docs/CODEOWNERS.bak": "x\n",
                                "sub/AGENTS.md": "x\n", "src/leaf.py": "x = 3\n"})
        rows = self.repo.rows(plan("src/leaf.py"), "--base", "master")
        self.assertEqual(rows["Protected paths touched"],
                         "`.github/workflows/ci.yml`, `CODEOWNERS`, `docs/CODEOWNERS.bak`, `sub/AGENTS.md`")

    def test_trailing_slash_glob_is_a_directory(self):
        self.assertTrue(sf.matches("infra/a/b.tf", ["infra/"]))
        self.assertTrue(sf.matches("svc/infra/b.tf", ["infra/"]))
        self.assertFalse(sf.matches("infrastructure/b.tf", ["infra/"]))
        self.assertTrue(sf.matches("infra/a.tf", ["infra/a.tf", "infra/"]))
        self.assertTrue(sf.matches("ops/infra/a.tf", ["ops/infra/"]))
        self.assertFalse(sf.matches("svc/ops/infra/a.tf", ["ops/infra/"]))

    def test_new_directory_declared_without_slash_covers_its_files(self):
        self.assertTrue(sf.covers("src/webhooks", "src/webhooks/a.py"))
        self.assertFalse(sf.covers("src/webhooks", "src/webhooks2/a.py"))

    def test_glob_semantics(self):
        self.assertFalse(sf.matches("a/b/c.yml", [".github/**"]))
        self.assertTrue(sf.matches(".github/a/b.yml", [".github/**"]))
        self.assertTrue(sf.matches("x/y/CLAUDE.md", ["CLAUDE.md"]))
        self.assertFalse(sf.matches("src/a/b.py", ["src/*.py"]))
        self.assertTrue(sf.matches("src/a/b.py", ["src/**/*.py"]))
        self.assertTrue(sf.matches("src/b.py", ["src/**/*.py"]))


class Shared(Base):
    files = dict(BASE_FILES, **{
        "skills/x/alpha/SKILL.md": "alpha\n",
        "skills/x/alpha/scripts/run.py": "print(1)\n",
        "skills/x/beta/SKILL.md": "beta\n",
        "skills/x/gamma/SKILL.md": "gamma\n",
        "tests/t1.py": "x\n",
    })

    def test_commonmark_fences(self):
        cases = [(["````", "```", "## x", "````", "## y"], {0, 1, 2, 3}),
                 (["```", "```python", "## x", "```", "## y"], {0, 1, 2, 3}),
                 (["~~~", "```", "## x", "~~~", "## y"], {0, 1, 2, 3})]
        for lines, inside in cases:
            with self.subTest(lines=lines):
                self.assertEqual(sf.fenced_lines(lines), inside)

    def test_unclean_declared_paths_skipped(self):
        for bad in ("./", "src/./leaf.py", "src//leaf.py"):
            with self.subTest(bad=bad):
                self.assertIn("skipped declared paths", self.repo.rows(plan(bad, "src/leaf.py"), "--base", "master")["Note"])
        self.assertEqual(self.repo.rows(plan("./src/leaf.py"), "--base", "master")["Files"], "0 new, 1 changed")

    def test_grep_error_is_bad_input(self):
        fake = subprocess.CompletedProcess([], 128, b"", b"fatal: bad")
        orig, sf.git = sf.git, lambda *a, **k: fake
        try:
            with self.assertRaisesRegex(sf.BadInput, "git grep failed: fatal: bad"):
                sf.grep_lines(["x"])
        finally:
            sf.git = orig

    def test_full_path_named_by_two_files(self):
        self.repo.commit(files={"src/core.py": "def f():\n    return 2\n", "src/leaf.py": "x = 2\n"})
        rows = self.repo.rows(plan("src/core.py", "src/leaf.py"), "--base", "master")
        self.assertEqual(rows["Shared code changed"], "`src/core.py` (2 files name it)")

    def test_only_whole_path_references_count(self):
        self.repo.commit(files={"src/leaf.py": "x = 2\n", "n1.md": "lib/src/leaf.py and src/leaf.pyc\n",
                                "n2.md": "mysrc/leaf.py src/leaf.py.bak\n", "n3.md": "run ./src/leaf.py\n",
                                "n4.md": "see `src/leaf.py`.\n"})
        rows = self.repo.rows(plan("src/leaf.py"), "--base", "master")
        self.assertEqual(rows["Shared code changed"], "`src/leaf.py` (2 files name it)")

    def test_deleted_file_still_named_is_shared(self):
        self.repo.commit(files={"src/core.py": None})
        rows = self.repo.rows(plan("src/leaf.py"), "--base", "master")
        self.assertEqual(rows["Shared code changed"], "`src/core.py` (2 files name it)")

    def test_same_basename_is_not_shared(self):
        # Many files say "SKILL.md"; only the full path counts.
        self.repo.commit(files={"skills/x/beta/SKILL.md": "beta 2\n"})
        rows = self.repo.rows(plan("skills/x/beta/SKILL.md"), "--base", "master")
        self.assertEqual(rows["Shared code changed"], "none detected")

    def test_skill_name_references(self):
        self.repo.commit(files={"skills/x/beta/SKILL.md": "run $(find_skill_dir alpha)/scripts/run.py\n",
                                "skills/x/gamma/SKILL.md": "see skills/x/alpha/ for details\n"})
        self.repo.commit(files={"skills/x/alpha/scripts/run.py": "print(2)\n"})
        rows = self.repo.rows(plan("skills/x/alpha/scripts/run.py"), "--base", "master")
        self.assertEqual(rows["Shared code changed"], "`skills/x/alpha/scripts/run.py` (skill `alpha` named by 2 files)")

    def test_hyphenated_skill_name(self):
        self.assertEqual(sf.ere_escape("pr-plan.v2"), r"pr-plan\.v2")
        self.repo.commit(files={"skills/x/my-skill/SKILL.md": "m\n", "skills/x/my-skill/run.py": "print(1)\n",
                                "skills/x/beta/SKILL.md": "find_skill_dir my-skill\n",
                                "skills/x/gamma/SKILL.md": "see skills/x/my-skill/\n"})
        self.repo.git("update-ref", "refs/remotes/origin/master", "HEAD")
        self.repo.commit(files={"skills/x/my-skill/run.py": "print(2)\n"})
        rows = self.repo.rows(plan("skills/x/my-skill/run.py"), "--base", "master")
        self.assertEqual(rows["Shared code changed"], "`skills/x/my-skill/run.py` (skill `my-skill` named by 2 files)")

    def test_skill_self_references_dont_count(self):
        self.repo.commit(files={"skills/x/alpha/SKILL.md": "find_skill_dir alpha\n", "skills/x/alpha/README": "/alpha\n"})
        self.repo.commit(files={"skills/x/alpha/scripts/run.py": "print(2)\n"})
        rows = self.repo.rows(plan("skills/x/alpha/scripts/run.py"), "--base", "master")
        self.assertEqual(rows["Shared code changed"], "none detected")

    def test_shared_ignore(self):
        self.repo.base_config("shared_ignore: [src/b.py]\n")
        self.repo.commit(files={"src/core.py": "def f():\n    return 2\n"})
        rows = self.repo.rows(plan("src/core.py"), "--base", "master")
        self.assertEqual(rows["Shared code changed"], "none detected")

    def test_shared_paths_override(self):
        self.repo.base_config("shared_paths: ['src/leaf.py']\n")
        self.repo.commit(files={"src/core.py": "def f():\n    return 2\n", "src/leaf.py": "x = 2\n"})
        rows = self.repo.rows(plan("src/core.py", "src/leaf.py"), "--base", "master")
        self.assertEqual(rows["Shared code changed"], "`src/leaf.py`")

    def test_scan_cap_note(self):
        many = {"m/f%02d.py" % i: "x\n" for i in range(55)}
        self.repo.git("checkout", "-q", "master")
        self.repo.commit(files=many)
        self.repo.git("update-ref", "refs/remotes/origin/master", "master")
        self.repo.git("checkout", "-q", "feat")
        self.repo.git("merge", "-q", "--ff-only", "master")
        self.repo.commit(files={k: "y\n" for k in many})
        rows = self.repo.rows(plan("m/"), "--base", "master")
        self.assertIn("shared-code scan stopped after 50 of 55 changed files", rows["Note"])


class DepsAndNetwork(Base):
    def test_manifest_adds(self):
        self.repo.commit(files={"requirements.txt": "flask==3.0\nredis>=5.0\nrequests[socks]==2.32\n",
                                "web/package.json": '{\n  "dependencies": {\n    "left-pad": "^1.3.0"\n  }\n}\n'})
        rows = self.repo.rows(plan("requirements.txt", "web/package.json"), "--base", "master")
        self.assertEqual(rows["New dependencies"],
                         "`requirements.txt` (adds: redis, requests); `web/package.json` (adds: left-pad)")

    def test_version_bumps_and_metadata_not_new(self):
        self.repo.commit(files={"web/package.json": '{\n  "version": "1.0.0",\n  "dependencies": {\n    "a": "^1.0.0"\n  }\n}\n'})
        self.repo.git("update-ref", "refs/remotes/origin/master", "HEAD")
        self.repo.commit(files={"requirements.txt": "flask==3.1\n",
                                "web/package.json": '{\n  "version": "1.0.1",\n  "dependencies": {\n    "a": "^1.1.0"\n  }\n}\n'})
        rows = self.repo.rows(plan("requirements.txt", "web/package.json"), "--base", "master")
        self.assertEqual(rows["New dependencies"], "`requirements.txt` (changed; no package names recognized); "
                         "`web/package.json` (changed; no package names recognized)")

    def test_engines_scripts_and_renamed_case_not_new(self):
        self.repo.commit(files={"requirements.txt": "Flask==3.1\n", "web/package.json":
                                '{\n  "engines": {\n    "node": ">=18"\n  },\n  "scripts": {\n    "deploy": "git push"\n  }\n}\n'})
        rows = self.repo.rows(plan("requirements.txt", "web/package.json"), "--base", "master")
        self.assertEqual(rows["New dependencies"], "`requirements.txt` (changed; no package names recognized); "
                         "`web/package.json` (changed; no package names recognized)")

    def test_manifest_changed_without_names(self):
        self.repo.commit(files={"requirements.txt": "flask==3.0\n# comment\n"})
        rows = self.repo.rows(plan("requirements.txt"), "--base", "master")
        self.assertEqual(rows["New dependencies"], "`requirements.txt` (changed; no package names recognized)")

    def test_requirements_directory_is_a_manifest(self):
        self.repo.commit(files={"requirements/base.txt": "flask==3.0\n"})
        rows = self.repo.rows(plan("requirements/base.txt"), "--base", "master")
        self.assertEqual(rows["New dependencies"], "`requirements/base.txt` (adds: flask)")

    def test_manifest_declared_no_diff(self):
        rows = self.repo.rows(plan("requirements.txt"), "--base", "master")
        self.assertEqual(rows["New dependencies"], "`requirements.txt` (declared; package names not yet known)")

    def test_network_patterns(self):
        self.repo.commit(files={
            "src/leaf.py": "x = 1\nimport requests\nrequests.post(url, json=b)\nrequests.get(url)\n",
            "ops/run.sh": "curl -X POST https://e\ncurl https://e\n",
            "web/a.js": "fetch(u, { method: 'PUT' })\nfetch(u)\n",
        })
        rows = self.repo.rows(plan("src/leaf.py"), "--base", "master")
        self.assertEqual(rows["Network writes"], "`ops/run.sh:1`, `src/leaf.py:3`, `web/a.js:1`")

    def test_network_patterns_other_languages(self):
        self.repo.commit(files={
            "a.dart": "http.post(Uri.parse(url), body: b);\nhttp.get(u);\n",
            "b.go": "http.Post(u, t, r)\nhttp.NewRequest(\"POST\", u, r)\nhttp.Get(u)\n",
            "c.ts": "axios.post(url, data);\naxios.get(u);\n",
            "d.ts": "fetch(url, {\n  method: 'POST',\n});\n",
            "e.sh": "gh api -X POST repos/o/r/issues\ngh api repos/o/r\ncurl -d @body.json https://e\ncurl https://e\n",
            "f.py": "urllib.request.Request(u, method=\"POST\")\n",
        })
        rows = self.repo.rows(plan("a.dart", "b.go", "c.ts", "d.ts", "e.sh", "f.py"), "--base", "master")
        self.assertEqual(rows["Network writes"],
                         "`a.dart:1`, `b.go:1`, `b.go:2`, `c.ts:1`, `d.ts:2`, `e.sh:1`, `e.sh:3`, `f.py:1`")

    def test_typechange_keeps_later_files_aligned(self):
        # A file-to-symlink change prints two patch blocks for one raw record.
        self.repo.put({"README.md": None})
        os.symlink("docs/guide.md", os.path.join(self.repo.dir, "README.md"))
        self.repo.commit(files={"src/leaf.py": "x = 1\nrequests.post(u)\n"})
        rows = self.repo.rows(plan("src/leaf.py"), "--base", "master")
        self.assertEqual(rows["Network writes"], "`src/leaf.py:2`")

    def test_submodule_log_format_keeps_files_aligned(self):
        # With diff.submodule=log a submodule bump prints no `diff --git` header.
        self.repo.git("config", "diff.submodule", "log")
        sha = self.repo.git("rev-parse", "HEAD").strip()
        self.repo.git("update-index", "--add", "--cacheinfo", "160000,%s,aaa" % sha)
        self.repo.put({"src/leaf.py": "x = 1\nrequests.post(u)\n"})
        self.repo.git("add", "src/leaf.py")
        self.repo.git("commit", "-q", "-m", "c")
        rows = self.repo.rows(plan("src/leaf.py"), "--base", "master")
        self.assertEqual(rows["Network writes"], "`src/leaf.py:2`")

    def test_no_network_writes(self):
        self.repo.commit(files={"src/leaf.py": "x = 9\n"})
        self.assertEqual(self.repo.rows(plan("src/leaf.py"), "--base", "master")["Network writes"], "none detected")


class IgnorePaths(Base):
    FIXTURE = {
        "skills/x/evals/files/AGENTS.md": "x\n",
        "skills/x/evals/files/requirements.txt": "redis==5.0\n",
        "skills/x/evals/files/app.py": "requests.post(url)\n",
        "src/leaf.py": "x = 2\n",
    }

    def test_fixture_flagged_without_ignore_paths(self):
        self.repo.commit(files=self.FIXTURE)
        rows = self.repo.rows(plan("src/leaf.py"), "--base", "master")
        self.assertEqual(rows["Protected paths touched"], "`skills/x/evals/files/AGENTS.md`")
        self.assertEqual(rows["New dependencies"], "`skills/x/evals/files/requirements.txt` (adds: redis)")
        self.assertEqual(rows["Network writes"], "`skills/x/evals/files/app.py:1`")

    def test_ignored_paths_skip_every_row(self):
        self.repo.base_config("ignore_paths: ['**/evals/files/**']\n")
        self.repo.commit(files=self.FIXTURE)
        rows = self.repo.rows(plan("src/leaf.py", "skills/x/evals/files/"), "--base", "master")
        self.assertEqual(rows["Files"], "0 new, 1 changed")
        self.assertEqual(rows["Size"], "+1 / -1 lines in 1 files")
        self.assertEqual(rows["Protected paths touched"], "none")
        self.assertEqual(rows["New dependencies"], "none")
        self.assertEqual(rows["Network writes"], "none detected")

    def test_only_ignored_changes_is_no_diff(self):
        self.repo.base_config("ignore_paths: ['**/evals/files/**']\n")
        self.repo.commit(files={"s/evals/files/x.py": "requests.post(u)\n"})
        rows = self.repo.rows(plan("src/leaf.py"), "--base", "master")
        self.assertEqual(rows["Network writes"], "not yet known (no diff)")
        self.assertTrue(rows["Size"].startswith("no diff yet"))

    def test_ignored_path_is_not_a_shared_candidate(self):
        self.repo.base_config("ignore_paths: [src/core.py]\n")
        self.repo.commit(files={"src/core.py": "def f():\n    return 2\n", "src/leaf.py": "x = 2\n"})
        rows = self.repo.rows(plan("src/core.py", "src/leaf.py"), "--base", "master")
        self.assertEqual(rows["Shared code changed"], "none detected")
        self.assertEqual(rows["Files"], "0 new, 1 changed")

    def test_default_agents_md_not_root_anchored(self):
        self.assertIn("AGENTS.md", sf.DEFAULTS["protected_paths"])
        self.assertEqual(sf.DEFAULTS["ignore_paths"], [])


class Determinism(Base):
    def test_unicode_and_order_byte_identical(self):
        self.repo.commit(files={"z.py": "1\n", "a.py": "1\n", "café.py": "1\n", "B.py": "1\n", "å/x.py": "1\n"})
        p = plan("z.py", "café.py", "a.py", "B.py", "å/x.py")
        out1, out2 = self.repo.run(p, "--base", "master")[1], self.repo.run(p, "--base", "master")[1]
        self.assertEqual(out1.encode(), out2.encode())
        p2 = plan("a.py", "B.py", "å/x.py", "z.py", "café.py")  # decomposed é, other order
        self.assertEqual(self.repo.run(p2, "--base", "master")[1].encode(), out1.encode())
        self.assertIn("| Files | 5 new, 0 changed |", out1)

    def test_pipe_escaped(self):
        self.assertEqual(sf.render([("Files", "a|b")]), "| | |\n|---|---|\n| Files | a\\|b |\n")


class Compare(Base):
    def compare(self, plan_text):
        return self.repo.rows(plan_text, "--compare", "PLAN", "--base", "master")["Changed since plan"]

    def drafted(self, *paths):
        """A plan whose table was generated before any diff."""
        text = plan(*paths, table="")
        self.repo.run(text, "--base", "master", "--write")
        with open(self.repo.plan_path, encoding="utf-8") as f:
            return f.read()

    def test_write_fills_markers(self):
        text = self.drafted("src/leaf.py")
        self.assertIn("<!-- scope-facts:begin -->\n| | |\n|---|---|\n| Files | 0 new, 1 changed |", text)
        self.assertTrue(text.endswith("## [CHECK] Out of scope\n- x\n"))
        self.repo.run(text, "--base", "master", "--write")  # idempotent
        with open(self.repo.plan_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), text)

    def test_write_keeps_crlf(self):
        text = plan("src/leaf.py", table="").replace("\n", "\r\n")
        self.repo.run(text, "--base", "master", "--write")
        with open(self.repo.plan_path, "rb") as f:
            raw = f.read()
        self.assertIn(b"| Files | 0 new, 1 changed |\r\n", raw)
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))
        self.assertFalse(os.path.exists(self.repo.plan_path + ".tmp"))

    def test_write_through_symlink(self):
        real = os.path.join(self.repo.root, "real.md")
        os.symlink(real, os.path.join(self.repo.root, "link.md"))
        self.assertEqual(self.repo.run(plan("src/leaf.py", table=""), "--base", "master", "--write", name="link.md")[0], 0)
        self.assertTrue(os.path.islink(self.repo.plan_path))
        with open(real, encoding="utf-8") as f:
            self.assertIn("| Files | 0 new, 1 changed |", f.read())

    def test_failed_write_removes_tmp(self):
        target = os.path.join(self.repo.root, "plan-dir")
        os.mkdir(target)
        with self.assertRaisesRegex(sf.BadInput, "cannot write plan"):
            sf.write_back(target, plan("src/leaf.py", table=""), "| | |\n")
        self.assertFalse(os.path.exists(target + ".tmp"))

    def test_write_needs_plan_not_compare(self):
        text = self.drafted("src/leaf.py")
        code, out, err = self.repo.run(text, "--compare", "PLAN", "--base", "master", "--write")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("--write needs --plan", err)
        with open(self.repo.plan_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), text)

    def test_write_without_markers_fails(self):
        self.assertEqual(self.repo.run(plan("src/leaf.py", table=False), "--base", "master", "--write")[0], 2)

    def test_none_when_matching(self):
        text = self.drafted("src/leaf.py")
        self.repo.commit(files={"src/leaf.py": "x = 2\n"})
        self.assertEqual(self.compare(text), "none")

    def test_placeholders_ignored_and_files_added_untouched(self):
        text = self.drafted("src/leaf.py", "src/new.py")
        self.repo.commit(files={"src/leaf.py": "x = 2\n", "src/extra.py": "y\n"})
        self.assertEqual(self.compare(text), "Files (new, not in plan: `src/extra.py`; untouched: `src/new.py`); still unknown: Network writes")

    def test_new_directory_declared_without_slash_is_not_a_change(self):
        text = self.drafted(".github/new", "src/leaf.py")
        self.repo.commit(files={"src/leaf.py": "x = 2\n", ".github/new/ci.yml": "x\n"})
        self.assertEqual(self.compare(text), "none")

    def test_changed_rows(self):
        text = self.drafted("src/leaf.py")
        self.repo.commit(files={"src/leaf.py": "x = 2\n", ".github/ci.yml": "x\n"})
        self.assertEqual(self.compare(text), "Files (new, not in plan: `.github/ci.yml`), Protected paths touched")

    def test_declared_directory_and_new_referencer_not_changes(self):
        # Plan-time rows name the declared directory and a reference count; neither is a scope change.
        text = self.drafted(".github/", "src/core.py")
        self.repo.commit(files={".github/workflows/ci.yml": "x\n", "src/core.py": "def f():\n    return 3\n",
                                "tests/test_core.py": "# src/core.py\n"})
        self.assertEqual(self.compare(text), "Files (new, not in plan: `tests/test_core.py`)")

    def test_unchanged_skill_entry_followed_by_path_not_a_change(self):
        # "(skill `x` named by N files)" must not pair its backticks with the next entry's.
        self.repo.commit(files={"skills/x/alpha/SKILL.md": "a\n", "skills/x/alpha/run.py": "1\n",
                                "skills/x/beta/SKILL.md": "find_skill_dir alpha\n",
                                "skills/x/gamma/SKILL.md": "see skills/x/alpha/\n",
                                "src/core.py": "c\n", "src/a.py": "src/core.py\n", "src/b.py": "src/core.py\n"})
        self.repo.git("update-ref", "refs/remotes/origin/master", "HEAD")
        paths = ("skills/x/alpha/run.py", "src/core.py")
        text = self.drafted(*paths)
        self.repo.commit(files={"skills/x/alpha/run.py": "2\n", "src/core.py": "d\n"})
        row = self.repo.rows(text, "--base", "master")["Shared code changed"]
        self.assertIn("skill `alpha` named by 2 files), `src/core.py` (2 files name it)", row)
        self.assertEqual(self.compare(text), "none")

    def test_directory_without_trailing_slash(self):
        self.repo.commit(files={"src/webhooks/a.py": "1\n"})
        self.repo.git("update-ref", "refs/remotes/origin/master", "HEAD")
        text = self.drafted("src/webhooks")
        self.assertIn("1 changed", self.repo.rows(text, "--base", "master")["Files"])
        self.repo.commit(files={"src/webhooks/a.py": "2\n"})
        self.assertEqual(self.compare(text), "none")

    def test_git_color_config_does_not_change_the_table(self):
        self.repo.commit(files={"src/a.py": "src/core.py\n", "src/b.py": "src/core.py\n"})
        self.repo.git("update-ref", "refs/remotes/origin/master", "HEAD")
        self.repo.commit(files={"src/core.py": "x\n"})
        want = self.repo.rows(plan("src/core.py"), "--base", "master")["Shared code changed"]
        self.repo.git("config", "color.ui", "always")
        self.repo.git("config", "diff.interHunkContext", "5")
        self.assertEqual(self.repo.rows(plan("src/core.py"), "--base", "master")["Shared code changed"], want)
        self.assertIn("2 files name it", want)

    def test_files_clause_names_kind_and_declared_deletes(self):
        # A modified or deleted path outside the plan is not called new; a declared path that was deleted is named.
        text = self.drafted("src/core.py")
        self.repo.commit(files={"src/core.py": None, "src/leaf.py": "x = 2\n"})
        self.assertIn("Files (deleted: `src/core.py`; changed, not in plan: `src/leaf.py`)", self.compare(text))

    def test_truncated_row_compared_by_count(self):
        # The stored row lists 10 paths and "(+2 more)"; a 13th protected path sorts after the shown ten.
        paths = [".github/w%02d.yml" % i for i in range(12)]
        text = self.drafted(*paths)
        self.assertIn("(+2 more)", text)
        self.repo.commit(files={p: "x\n" for p in paths})
        self.assertEqual(self.compare(text), "none")
        self.repo.commit(files={".github/z.yml": "x\n"})
        self.assertEqual(self.compare(text), "Files (new, not in plan: `.github/z.yml`), Protected paths touched")

    def test_check_matches_fresh_table(self):
        self.repo.run(plan("src/leaf.py", table=""), "--base", "master", "--write")
        with open(self.repo.plan_path, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(self.repo.run(text, "--base", "master", "--check"), (0, "", ""))
        crlf = text.replace("\n", "\r\n")
        self.assertEqual(self.repo.run(crlf, "--base", "master", "--check")[0], 0)

    def test_check_rejects_hand_edited_or_stale_table(self):
        text = self.drafted("src/leaf.py")
        edited = text.replace("| Files | 0 new, 1 changed |", "| Files | 1 changed |")
        code, out, err = self.repo.run(edited, "--base", "master", "--check")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("re-run with --write", err)
        self.assertIn("| Files | 1 changed |", err)
        self.repo.commit(files={"src/leaf.py": "x = 2\n"})  # stale: drafted before the diff
        self.assertEqual(self.repo.run(text, "--base", "master", "--check")[0], 1)
        with open(self.repo.plan_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), text)  # never writes

    def test_check_bad_usage(self):
        text = self.drafted("src/leaf.py")
        for args in (("--check", "--write"), ("--check", "--compare", "PLAN")):
            with self.subTest(args=args):
                self.assertEqual(self.repo.run(text, "--base", "master", *args)[0], 2)
        self.assertEqual(self.repo.run(plan("src/leaf.py", table=False), "--base", "master", "--check")[0], 2)

    def test_parse_table_keeps_trailing_escaped_pipe(self):
        text = "b\n| | |\n|---|---|\n| Note | a\\| |\n| Size | 3 |\ne\n"
        self.assertEqual(sf.parse_table(text, (0, 5)), {"Note": "a\\|", "Size": "3"})

    def test_still_unknown_without_diff(self):
        text = self.drafted("src/leaf.py")
        self.assertEqual(self.compare(text), "none; still unknown: Files, Size, Network writes")

    def test_legacy_plan_without_markers(self):
        self.repo.commit(files={"src/leaf.py": "x = 2\n"})
        self.assertEqual(self.compare(plan("src/leaf.py", table=False)), "n/a (plan has no scope facts)")

    def test_malformed_markers(self):
        self.repo.commit(files={"src/leaf.py": "x = 2\n"})
        text = plan("src/leaf.py").replace("<!-- scope-facts:end -->\n", "")
        self.assertEqual(self.compare(text), "n/a (malformed scope-facts markers)")
        text = plan("src/leaf.py") + "<!-- scope-facts:begin -->\n<!-- scope-facts:end -->\n"
        self.assertEqual(self.compare(text), "n/a (malformed scope-facts markers)")


class Fixture(unittest.TestCase):
    """The eval fixture repo builds and plan-round1.md's table matches a fresh no-diff run."""

    def test_round1_table_matches(self):
        files = os.path.join(ROOT, "skills", "devex", "local-development", "pr-plan", "evals", "files")
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        dest = os.path.join(d, "repo")
        subprocess.run(["bash", os.path.join(files, "make_repo.sh"), dest], env=GIT_ENV, check=True, capture_output=True)
        with open(os.path.join(files, "plan-round1.md"), encoding="utf-8") as f:
            text = f.read()
        r = subprocess.run([sys.executable, SCRIPT, "--plan", os.path.join(files, "plan-round1.md"), "--base", "master"],
                           cwd=dest, env=GIT_ENV, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        block = text.split(sf.BEGIN + "\n", 1)[1].split(sf.END, 1)[0]
        self.assertEqual(r.stdout, block)


if __name__ == "__main__":
    unittest.main()

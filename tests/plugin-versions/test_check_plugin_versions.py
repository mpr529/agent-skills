"""Tests for .github/scripts/check_plugin_versions.py, run against throwaway git repos."""
import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".github" / "scripts" / "check_plugin_versions.py"

spec = importlib.util.spec_from_file_location("check_plugin_versions", SCRIPT)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def manifest(version=None, other_version=None, skills=("alpha",), agents=()):
    def block(key, ver, skill_list):
        lines = [f"  {key}:", f"    name: {key}", f"    description: {key}."]
        if ver:
            lines.append(f"    version: {ver}")
        lines.append("    skills:")
        return lines + [f"      - {s}" for s in skill_list]

    one = block("one", version, skills)
    if agents:
        one += ["    agents:"] + [f"      - {a}" for a in agents]
    lines = ["version: 1", "plugins:"] + one + block("two", other_version, ["beta"])
    return "\n".join(lines) + "\n"


class SemverTests(unittest.TestCase):
    def test_valid_and_invalid(self):
        for ok in ["0.0.1", "1.0.8", "10.20.30", "1.0.0-rc.1", "1.0.0+build.5"]:
            self.assertIsNotNone(checker.parse_semver(ok), ok)
        for bad in ["1", "1.0", "01.0.0", "1.0.0.0", "v1.0.0", "1.0.0-", "", None, 1.0, 1]:
            self.assertIsNone(checker.parse_semver(bad), repr(bad))

    def test_ordering(self):
        order = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0", "1.0.1", "1.1.0", "2.0.0"]
        keys = [checker.parse_semver(v) for v in order]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(checker.parse_semver("1.0.0+a"), checker.parse_semver("1.0.0+b"))


class SemverValidationTests(unittest.TestCase):
    def errors(self, text):
        return checker.check_semver(checker.load_plugins(text))

    def test_valid_version_accepted(self):
        self.assertEqual(self.errors(manifest(version="1.0.8")), [])

    def test_missing_version_accepted(self):
        self.assertEqual(self.errors(manifest()), [])

    def test_invalid_version_rejected(self):
        for bad in ["1", "1.0", "latest", "1.0.0.0"]:
            self.assertEqual(len(self.errors(manifest(version=bad))), 1, bad)

    def test_real_manifest_is_valid(self):
        self.assertEqual(self.errors((ROOT / "marketplace.yaml").read_text()), [])


class DiffTests(unittest.TestCase):
    """Runs the script end to end: base commit on master, change committed on a branch."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.git("init", "-q", "-b", "master")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        self.git("config", "commit.gpgsign", "false")
        scripts = self.repo / ".github" / "scripts"
        scripts.mkdir(parents=True)
        (scripts / "check_plugin_versions.py").write_text(SCRIPT.read_text())
        self.write("skills/alpha/SKILL.md", "alpha\n")
        self.write("skills/beta/SKILL.md", "beta\n")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def run_check(self, base="master"):
        # The script resolves its repo root from its own location, so run the copy.
        result = subprocess.run(
            ["python3", str(self.repo / ".github/scripts/check_plugin_versions.py"), "--base", base],
            cwd=self.repo, capture_output=True, text=True,
        )
        return result.returncode, result.stderr + result.stdout

    def scenario(self, base_manifest, change):
        self.write("marketplace.yaml", base_manifest)
        self.commit("base")
        self.git("checkout", "-q", "-b", "feature")
        change()
        self.commit("change")
        return self.run_check()

    def test_content_change_without_bump_fails(self):
        code, out = self.scenario(
            manifest(version="1.0.0"), lambda: self.write("skills/alpha/SKILL.md", "changed\n")
        )
        self.assertEqual(code, 1, out)
        self.assertIn("one: content changed but version is still 1.0.0", out)
        self.assertIn("skills/alpha/SKILL.md", out)

    def test_content_change_with_bump_passes(self):
        def change():
            self.write("skills/alpha/SKILL.md", "changed\n")
            self.write("marketplace.yaml", manifest(version="1.0.1"))

        code, out = self.scenario(manifest(version="1.0.0"), change)
        self.assertEqual(code, 0, out)

    def test_bump_without_content_change_passes(self):
        code, out = self.scenario(
            manifest(version="1.0.0"), lambda: self.write("marketplace.yaml", manifest(version="1.1.0"))
        )
        self.assertEqual(code, 0, out)

    def test_version_decrease_fails(self):
        code, out = self.scenario(
            manifest(version="1.0.8"), lambda: self.write("marketplace.yaml", manifest(version="1.0.7"))
        )
        self.assertEqual(code, 1, out)
        self.assertIn("lower than 1.0.8", out)

    def test_version_removed_fails(self):
        code, out = self.scenario(
            manifest(version="1.0.8"), lambda: self.write("marketplace.yaml", manifest())
        )
        self.assertEqual(code, 1, out)
        self.assertIn("version was removed", out)

    def test_invalid_semver_fails(self):
        code, out = self.scenario(
            manifest(version="1.0.0"), lambda: self.write("marketplace.yaml", manifest(version="1.0"))
        )
        self.assertEqual(code, 1, out)
        self.assertIn("not valid semver", out)

    def test_unversioned_plugin_content_change_passes(self):
        code, out = self.scenario(manifest(), lambda: self.write("skills/alpha/SKILL.md", "changed\n"))
        self.assertEqual(code, 0, out)

    def test_adding_a_version_passes(self):
        def change():
            self.write("skills/alpha/SKILL.md", "changed\n")
            self.write("marketplace.yaml", manifest(version="1.0.0"))

        code, out = self.scenario(manifest(), change)
        self.assertEqual(code, 0, out)

    def test_other_plugin_content_change_does_not_require_bump(self):
        code, out = self.scenario(
            manifest(version="1.0.0"), lambda: self.write("skills/beta/SKILL.md", "changed\n")
        )
        self.assertEqual(code, 0, out)

    def test_eval_only_change_does_not_require_bump(self):
        code, out = self.scenario(
            manifest(version="1.0.0"), lambda: self.write("skills/alpha/evals/evals.json", "{}\n")
        )
        self.assertEqual(code, 0, out)

    def test_maintainer_instruction_change_does_not_require_bump(self):
        code, out = self.scenario(
            manifest(version="1.0.0"), lambda: self.write("skills/alpha/AGENTS.md", "changed\n")
        )
        self.assertEqual(code, 0, out)

    def test_claude_md_change_does_not_require_bump(self):
        code, out = self.scenario(
            manifest(version="1.0.0"), lambda: self.write("skills/alpha/CLAUDE.md", "changed\n")
        )
        self.assertEqual(code, 0, out)

    def test_nested_agents_md_change_does_not_require_bump(self):
        code, out = self.scenario(
            manifest(version="1.0.0"), lambda: self.write("skills/alpha/references/AGENTS.md", "changed\n")
        )
        self.assertEqual(code, 0, out)

    def test_agents_md_with_skill_change_without_bump_fails(self):
        def change():
            self.write("skills/alpha/AGENTS.md", "changed\n")
            self.write("skills/alpha/SKILL.md", "changed\n")

        code, out = self.scenario(manifest(version="1.0.0"), change)
        self.assertEqual(code, 1, out)
        self.assertIn("skills/alpha/SKILL.md", out)
        self.assertNotIn("skills/alpha/AGENTS.md", out)

    def test_skill_list_change_without_bump_fails(self):
        code, out = self.scenario(
            manifest(version="1.0.0"),
            lambda: self.write("marketplace.yaml", manifest(version="1.0.0", skills=("alpha", "beta"))),
        )
        self.assertEqual(code, 1, out)
        self.assertIn("skills/agents list", out)

    def test_deleted_file_without_bump_fails(self):
        code, out = self.scenario(manifest(version="1.0.0"), lambda: (self.repo / "skills/alpha/SKILL.md").unlink())
        self.assertEqual(code, 1, out)
        self.assertIn("skills/alpha/SKILL.md", out)

    def test_file_moved_out_of_plugin_without_bump_fails(self):
        def change():
            self.write("skills/gamma/SKILL.md", "alpha\n")
            (self.repo / "skills/alpha/SKILL.md").unlink()

        code, out = self.scenario(manifest(version="1.0.0"), change)
        self.assertEqual(code, 1, out)
        self.assertIn("skills/alpha/SKILL.md", out)

    def test_agents_path_change_without_bump_fails(self):
        agent = "alpha/agents/a.md"
        self.write(f"skills/{agent}", "agent\n")
        code, out = self.scenario(
            manifest(version="1.0.0", agents=(agent,)), lambda: self.write(f"skills/{agent}", "changed\n")
        )
        self.assertEqual(code, 1, out)
        self.assertIn(agent, out)

    def test_merging_base_into_branch_ignores_base_changes(self):
        self.write("marketplace.yaml", manifest(version="1.0.0"))
        self.commit("base")
        self.git("checkout", "-q", "-b", "feature")
        self.write("skills/beta/SKILL.md", "feature\n")
        self.commit("feature")
        self.git("checkout", "-q", "master")
        self.write("skills/alpha/SKILL.md", "master change\n")
        self.write("marketplace.yaml", manifest(version="1.0.1"))
        self.commit("master moves on")
        self.git("checkout", "-q", "feature")
        self.git("merge", "-q", "--no-edit", "master")
        code, out = self.run_check()
        self.assertEqual(code, 0, out)

    def test_branch_reusing_version_already_on_base_fails_after_merge(self):
        self.write("marketplace.yaml", manifest(version="1.0.0"))
        self.commit("base")
        self.git("checkout", "-q", "-b", "feature")
        self.write("skills/alpha/SKILL.md", "feature\n")
        self.write("marketplace.yaml", manifest(version="1.0.1"))
        self.commit("feature bumps to 1.0.1")
        self.git("checkout", "-q", "master")
        self.write("skills/alpha/SKILL.md", "other\n")
        self.write("marketplace.yaml", manifest(version="1.0.1"))
        self.commit("master already used 1.0.1")
        self.git("checkout", "-q", "feature")
        self.git("merge", "-q", "-X", "theirs", "--no-edit", "master")
        self.write("skills/alpha/SKILL.md", "feature again\n")
        self.commit("more feature work")
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("still 1.0.1", out)

    def merge_feature(self, bump):
        self.write("marketplace.yaml", manifest(version="1.0.0"))
        self.commit("base")
        self.git("checkout", "-q", "-b", "feature")
        self.write("skills/alpha/SKILL.md", "change\n")
        if bump:
            self.write("marketplace.yaml", manifest(version="1.0.1"))
        self.commit("feature")
        self.git("checkout", "-q", "master")
        self.git("merge", "-q", "--no-ff", "-m", "Merge pull request", "feature")
        return self.run_check(base="HEAD^")

    def test_push_of_merge_commit_without_bump_fails(self):
        code, out = self.merge_feature(bump=False)
        self.assertEqual(code, 1, out)

    def test_push_of_merge_commit_with_bump_passes(self):
        code, out = self.merge_feature(bump=True)
        self.assertEqual(code, 0, out)

    def test_unparseable_base_manifest_errors_instead_of_passing(self):
        code, out = self.scenario(
            "plugins: [unclosed\n", lambda: self.write("marketplace.yaml", manifest(version="1.0.0"))
        )
        self.assertEqual(code, 1, out)
        self.assertIn("Cannot read marketplace.yaml at merge-base", out)

    def test_base_without_manifest_passes(self):
        self.write("README.md", "x\n")
        self.commit("base")
        self.git("checkout", "-q", "-b", "feature")
        self.write("marketplace.yaml", manifest(version="1.0.0"))
        self.commit("add manifest")
        code, out = self.run_check()
        self.assertEqual(code, 0, out)

    def test_removed_versioned_plugin_is_allowed_with_notice(self):
        code, out = self.scenario(
            manifest(version="1.0.0", other_version="2.0.0"),
            lambda: self.write("marketplace.yaml", manifest(version="1.0.0").replace("two", "renamed")),
        )
        self.assertEqual(code, 0, out)
        self.assertIn("Notice: plugin 'two' (version 2.0.0) is gone", out)

    def test_missing_base_ref_reports_clear_error(self):
        self.write("marketplace.yaml", manifest(version="1.0.0"))
        self.commit("base")
        result = subprocess.run(
            ["python3", str(self.repo / ".github/scripts/check_plugin_versions.py"), "--base", "origin/nope"],
            cwd=self.repo, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("Cannot compare against base 'origin/nope'", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_new_versioned_plugin_passes(self):
        code, out = self.scenario(
            manifest(), lambda: self.write("marketplace.yaml", manifest(version="1.0.0", other_version="0.1.0"))
        )
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()

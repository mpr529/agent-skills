"""Offline tests for golden-path-assessment's assess.mjs, run against throwaway repos.

Run: python3 -m unittest discover -s tests/golden-path-assessment   (from the repo root)
"""
import json, os, shutil, subprocess, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SKILL = os.path.join(ROOT, "skills", "engineering", "frontend", "golden-path-assessment")
SCRIPT = os.path.join(SKILL, "scripts", "assess.mjs")
FIXTURES = os.path.join(SKILL, "evals", "files")


def write(root, rel, content):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(content if isinstance(content, str) else json.dumps(content))


def assess(root):
    out = subprocess.run(["node", SCRIPT, root, "--json"], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def result(report, check_id, package="."):
    return next(r for r in report["results"] if r["id"] == check_id and r["package"] == package)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class AssessTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        write(self.root, "package.json", {"name": "r", "private": True, "scripts": {"typecheck": "tsc -b"},
                                          "devDependencies": {"@workiva/tsconfig": "2.0.21"}})

    def test_relative_extends_without_composite_is_flagged(self):
        write(self.root, "tsconfig.json", {"files": [], "references": [{"path": "./packages/a"}]})
        write(self.root, "tsconfig.base.json", {"compilerOptions": {"strict": True}})
        write(self.root, "packages/a/tsconfig.json", {"extends": "../../tsconfig.base.json"})
        r = result(assess(self.root), "project-references")
        self.assertEqual(r["status"], "behind")
        self.assertIn("TS6306", r["evidence"])

    def test_relative_extends_chain_to_preset_is_composite(self):
        write(self.root, "tsconfig.json", {"files": [], "references": [{"path": "./packages/a"}]})
        write(self.root, "tsconfig.base.json", {"extends": "@workiva/tsconfig/browser"})
        write(self.root, "packages/a/tsconfig.json", {"extends": "../../tsconfig.base"})
        self.assertNotIn("TS6306", result(assess(self.root), "project-references")["evidence"])

    def test_composite_false_overrides_preset(self):
        write(self.root, "tsconfig.json", {"files": [], "references": [{"path": "./packages/a"}]})
        write(self.root, "packages/a/tsconfig.json", {"extends": "@workiva/tsconfig/browser",
                                                      "compilerOptions": {"composite": False}})
        self.assertIn("TS6306", result(assess(self.root), "project-references")["evidence"])

    def test_worktrees_are_not_scanned(self):
        write(self.root, "tsconfig.json", {"files": [], "references": [{"path": "./packages/a"}]})
        write(self.root, "packages/a/tsconfig.json", {"extends": "@workiva/tsconfig/browser"})
        write(self.root, ".worktrees/old/tsconfig.json", {"references": [{"path": "./missing"}]})
        self.assertNotIn(".worktrees", result(assess(self.root), "project-references")["evidence"])

    def test_node_version_falls_back_to_nvmrc(self):
        write(self.root, ".nvmrc", "22\n")
        r = result(assess(self.root), "node-version")
        self.assertEqual(r["status"], "behind")
        self.assertIn("v22", r["evidence"])

    def test_node_version_falls_back_to_tool_versions(self):
        write(self.root, ".tool-versions", "pnpm 11.2.0\nnodejs 18.20.0\n")
        self.assertIn("v18", result(assess(self.root), "node-version")["evidence"])

    def test_published_package_without_tsdown_is_a_library(self):
        write(self.root, "pnpm-workspace.yaml", "packages:\n  - packages/*\n")
        write(self.root, "packages/pub/package.json", {"name": "@workiva/pub", "exports": "./dist/index.js",
                                                        "files": ["dist"], "devDependencies": {"tsup": "8"}})
        write(self.root, "packages/int/package.json", {"name": "@local/int", "exports": "./src/index.ts"})
        write(self.root, "packages/priv/package.json", {"name": "@local/priv", "private": True,
                                                         "exports": "./dist/index.js", "publishConfig": {}})
        report = assess(self.root)
        kinds = {p["dir"]: p["kind"] for p in report["packages"]}
        self.assertEqual(kinds["packages/pub"], "library")
        self.assertEqual(kinds["packages/int"], "internal")
        self.assertEqual(kinds["packages/priv"], "internal")
        self.assertEqual(result(report, "tsdown", "packages/pub")["status"], "behind")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class FixtureScoreTests(unittest.TestCase):
    """The eval fixtures' scores are part of the eval design; a detector change must not move them silently."""

    EXPECTED = {"internal-monorepo": (20, 20), "hidden-gaps-monorepo": (18, 20),
                "mixed-monorepo": (8, 21), "legacy-app": (0, 18)}

    def test_fixture_scores(self):
        for name, (aligned, total) in self.EXPECTED.items():
            with self.subTest(fixture=name):
                counts = assess(os.path.join(FIXTURES, name))["counts"]
                self.assertEqual((counts["scored_aligned"], counts["scored_total"]), (aligned, total))


if __name__ == "__main__":
    unittest.main()

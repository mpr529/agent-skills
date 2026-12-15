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


def assess(root, *flags):
    out = subprocess.run(["node", SCRIPT, root, "--json", *flags], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def read(root, rel):
    with open(os.path.join(root, rel)) as f:
        return f.read()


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

    def single_package_references(self):
        write(self.root, "tsconfig.json", {"files": [], "references": [{"path": "./tsconfig.browser.json"}]})
        write(self.root, "tsconfig.browser.json", {"extends": "@workiva/tsconfig/browser"})

    def test_single_package_references_need_no_tsconfig_tools(self):
        self.single_package_references()
        self.assertEqual(result(assess(self.root), "project-references")["status"], "aligned")

    def test_single_package_with_tsconfig_tools_is_behind(self):
        self.single_package_references()
        write(self.root, "package.json", {"name": "r", "private": True, "devDependencies": {
            "@workiva/tsconfig": "2.0.21", "@workiva/tsconfig-tools": "2.0.21"}})
        r = result(assess(self.root), "project-references")
        self.assertEqual(r["status"], "behind")
        self.assertIn("remove", r["evidence"])

    def test_multi_package_references_need_tsconfig_tools(self):
        write(self.root, "tsconfig.json", {"files": [], "references": [{"path": "./packages/a"}]})
        write(self.root, "packages/a/package.json", {"name": "a", "private": True})
        write(self.root, "packages/a/tsconfig.json", {"extends": "@workiva/tsconfig/browser"})
        r = result(assess(self.root), "project-references")
        self.assertEqual((r["status"], r["evidence"]), ("behind", "references valid, no @workiva/tsconfig-tools"))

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

    def test_dangling_symlink_does_not_crash(self):
        os.symlink(os.path.join(self.root, "gone"), os.path.join(self.root, "dangling"))
        os.makedirs(os.path.join(self.root, "node_modules"))
        os.symlink(os.path.join(self.root, "gone"), os.path.join(self.root, "packages-link"))
        assess(self.root)

    def test_workflow_subdirectory_and_non_yaml_files_are_ignored(self):
        write(self.root, ".github/workflows/nested/ci.yaml", "uses: Workiva/gha-ts\n")
        write(self.root, ".github/workflows/README.md", "Workiva/gha-ts")
        write(self.root, ".github/workflows/ci.yml", "uses: Workiva/gha-ts/setup-node@v1\n")
        r = result(assess(self.root), "gha-ts")
        self.assertEqual(r["status"], "aligned")
        self.assertEqual(r["evidence"], "gha-ts in ci.yml")

    def test_reference_without_path_is_reported(self):
        write(self.root, "tsconfig.json", {"files": [], "references": [{}, {"path": "./packages/a"}]})
        write(self.root, "packages/a/tsconfig.json", {"extends": "@workiva/tsconfig/browser"})
        r = result(assess(self.root), "project-references")
        self.assertEqual(r["status"], "behind")
        self.assertIn('reference without a "path"', r["evidence"])

    def test_tsconfig_comments_are_parsed(self):
        write(self.root, "tsconfig.json", '{\n  // solution\n  "files": [],\n  "references": [{ "path": "./packages/a" },],\n}\n')
        write(self.root, "packages/a/tsconfig.json", '{ /* preset */ "extends": "@workiva/tsconfig/browser" }')
        self.assertNotIn("unparsable", result(assess(self.root), "project-references")["evidence"])

    def test_large_json_output_is_not_truncated_when_piped(self):
        write(self.root, "pnpm-workspace.yaml", "packages:\n  - packages/*\n")
        for i in range(400):
            write(self.root, f"packages/p{i}/package.json", {"name": f"p{i}", "files": ["dist"]})
        # Read through a pipe, as `assess.mjs --json | jq` would; process.exit used to cut this off at 64 KiB.
        node = subprocess.Popen(["node", SCRIPT, self.root, "--json"], stdout=subprocess.PIPE)
        cat = subprocess.run(["cat"], stdin=node.stdout, capture_output=True, text=True, check=True)
        node.stdout.close()
        self.assertEqual(node.wait(), 0)
        self.assertGreater(len(cat.stdout), 65536)
        self.assertEqual(len(json.loads(cat.stdout)["packages"]), 401)

    def test_typescript_native_preview_is_avoid(self):
        write(self.root, "package.json", {"name": "r", "private": True, "devDependencies": {
            "typescript": "npm:@typescript/typescript6@^6.0.2", "@typescript/native": "npm:typescript@^7.0.2"}})
        r = result(assess(self.root), "typescript-version")
        self.assertEqual(r["status"], "avoid")
        self.assertIn("@typescript/native", r["evidence"])

    def test_typescript6_alias_alone_is_v6(self):
        write(self.root, "package.json", {"name": "r", "private": True, "devDependencies": {
            "typescript": "npm:@typescript/typescript6@^6.0.2"}})
        r = result(assess(self.root), "typescript-version")
        self.assertEqual((r["status"], r["evidence"]), ("aligned", "v6"))

    def test_named_catalog_and_yaml_alias_resolve(self):
        write(self.root, "pnpm-workspace.yaml", "packages:\n  - app\ncatalog:\n  typescript: &ts 6.0.2\n"
              "catalogs:\n  build:\n    vite: ^8.0.1\n    ts-alias: *ts\n")
        write(self.root, "package.json", {"name": "r", "private": True, "devDependencies": {"typescript": "catalog:"}})
        write(self.root, "app/package.json", {"name": "app", "private": True, "devDependencies": {"vite": "catalog:build"}})
        write(self.root, "app/vite.config.ts", "")
        report = assess(self.root)
        self.assertEqual(result(report, "typescript-version")["evidence"], "v6")
        self.assertEqual(result(report, "vite-version", "app")["status"], "aligned")

    def test_routetree_covered_by_gen_glob(self):
        write(self.root, "package.json", {"name": "r", "private": True, "devDependencies": {"@tanstack/react-start": "1"}})
        write(self.root, "oxlint.config.ts", 'export default workiva({ ignorePatterns: ["**/*.gen.ts"] });\n')
        self.assertEqual(result(assess(self.root), "tanstack-routetree-ignore")["status"], "aligned")

    def test_dev_engines_array_form(self):
        write(self.root, "package.json", {"name": "r", "private": True, "devEngines": {
            "runtime": [{"name": "node", "version": "^24.0.0"}],
            "packageManager": [{"name": "pnpm", "version": "11.2.0", "onFail": "download"}]}})
        report = assess(self.root)
        self.assertEqual(result(report, "dev-engines")["status"], "aligned")
        self.assertEqual(result(report, "node-version")["status"], "aligned")

    def test_dev_engines_leftover_pins_are_behind(self):
        write(self.root, "package.json", {"name": "r", "private": True, "packageManager": "pnpm@11.2.0",
                                          "engines": {"node": ">=24"}, "devEngines": {
            "runtime": {"name": "node", "version": "^24.0.0"}, "packageManager": {"name": "pnpm", "version": "11.2.0"}}})
        r = result(assess(self.root), "dev-engines")
        self.assertEqual(r["status"], "behind")
        self.assertIn("packageManager, engines.node", r["evidence"])

    def test_npm_repo_is_behind_and_pnpm_version_not_scored(self):
        write(self.root, "package-lock.json", "{}")
        report = assess(self.root)
        r = result(report, "package-manager-pnpm")
        self.assertEqual(r["status"], "behind")
        self.assertIn("npm", r["evidence"])
        self.assertFalse([x for x in report["results"] if x["id"] == "pnpm-version"])

    def test_lint_staged_config_in_package_json(self):
        write(self.root, "package.json", {"name": "r", "private": True, "devDependencies": {"husky": "9", "lint-staged": "16"},
                                          "lint-staged": {"*": "oxfmt --no-error-on-unmatched-pattern"}})
        write(self.root, ".husky/pre-commit", "pnpm exec lint-staged\n")
        self.assertEqual(result(assess(self.root), "husky-lint-staged")["status"], "aligned")

    def test_avoid_tools_are_one_row_each_in_the_replacing_group(self):
        write(self.root, "package.json", {"name": "r", "private": True, "devDependencies": {
            "prettier": "3", "madge": "8", "typescript": "7.0.0"}})
        report = assess(self.root)
        avoid = [(r["id"], r["pr_group"]) for r in report["results"] if r["status"] == "avoid"]
        self.assertEqual(sorted(avoid), [("avoid-list", "3-lint"), ("format", "4-format"), ("typescript-version", "6-typescript")])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WriteModeTests(unittest.TestCase):
    START, END = "<!-- golden-path-badge:start -->", "<!-- golden-path-badge:end -->"

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)

    def copy_fixture(self, name):
        shutil.rmtree(self.root)
        shutil.copytree(os.path.join(FIXTURES, name), self.root)

    def files(self):
        return sorted(os.path.relpath(os.path.join(d, f), self.root) for d, _, fs in os.walk(self.root) for f in fs)

    def test_aligned_repo_gets_badge_only_and_stale_findings_removed(self):
        self.copy_fixture("internal-monorepo")
        write(self.root, "GOLDEN_PATH.md", "stale")
        before = set(self.files())
        report = assess(self.root, "--write")
        self.assertEqual(report["score"], 100)
        readme = read(self.root, "README.md")
        self.assertEqual(readme.count(self.START), 1)
        self.assertIn("golden%20path-100%25-brightgreen", readme)
        self.assertFalse(os.path.exists(os.path.join(self.root, "GOLDEN_PATH.md")))
        self.assertEqual(set(self.files()), before - {"GOLDEN_PATH.md"} | {"README.md"})

    def test_gapped_repo_gets_badge_and_findings_with_only_failing_items(self):
        self.copy_fixture("hidden-gaps-monorepo")
        original = read(self.root, "README.md")
        assess(self.root, "--write")
        readme = read(self.root, "README.md")
        self.assertTrue(readme.startswith("# Hidden gaps monorepo\n\n" + self.START))
        self.assertIn("](GOLDEN_PATH.md)", readme)
        self.assertIn("golden%20path-90%25-yellow", readme)
        self.assertEqual(readme.replace(readme[readme.index(self.START):readme.index(self.END) + len(self.END)] + "\n", "").replace("\n\n\n", "\n\n"), original)
        findings = read(self.root, "GOLDEN_PATH.md")
        self.assertIn("`husky-lint-staged`", findings)
        self.assertIn("`project-references`", findings)
        for aligned in ("`renovate`", "`lint`", "`format`", "`knip`", "`pnpm-version`"):
            self.assertNotIn(aligned, findings)
        self.assertLess(findings.index("5-deadcode-hooks"), findings.index("6-typescript"))

    def test_rerun_is_idempotent(self):
        self.copy_fixture("hidden-gaps-monorepo")
        assess(self.root, "--write")
        first = read(self.root, "README.md")
        assess(self.root, "--write")
        self.assertEqual(read(self.root, "README.md"), first)
        self.assertEqual(first.count(self.START), 1)
        self.assertEqual(first.count(self.END), 1)

    def test_missing_and_empty_readme(self):
        write(self.root, "package.json", {"name": "r", "private": True})
        assess(self.root, "--write")
        self.assertTrue(read(self.root, "README.md").startswith(self.START))
        write(self.root, "README.md", "")
        assess(self.root, "--write")
        readme = read(self.root, "README.md")
        self.assertEqual(readme.count(self.START), 1)
        self.assertTrue(os.path.exists(os.path.join(self.root, "GOLDEN_PATH.md")))

    def test_default_mode_writes_nothing(self):
        self.copy_fixture("hidden-gaps-monorepo")
        before = {f: read(self.root, f) for f in self.files()}
        assess(self.root)
        self.assertEqual({f: read(self.root, f) for f in self.files()}, before)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class FixtureScoreTests(unittest.TestCase):
    """The eval fixtures' scores are part of the eval design; a detector change must not move them silently."""

    EXPECTED = {"internal-monorepo": (20, 20), "hidden-gaps-monorepo": (18, 20),
                "mixed-monorepo": (8, 21), "legacy-app": (0, 17),
                "single-package-library": (17, 18), "single-package-library-tsconfig-tools": (17, 18)}

    def test_fixture_scores(self):
        for name, (aligned, total) in self.EXPECTED.items():
            with self.subTest(fixture=name):
                counts = assess(os.path.join(FIXTURES, name))["counts"]
                self.assertEqual((counts["scored_aligned"], counts["scored_total"]), (aligned, total))


if __name__ == "__main__":
    unittest.main()

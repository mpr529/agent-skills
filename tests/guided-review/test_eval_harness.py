"""Unit tests for the eval harness under tests/guided-review/evals/.

The harness itself runs by hand (every run is a paid agent session); these tests keep its
deterministic parts honest in CI: the fixture repos, the gh stub, the run sandbox and the
mechanical grader."""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "evals"))

import fixture_repo  # noqa: E402

AUTOLOADED = {"AGENTS.md", "CLAUDE.md", ".cursorrules", "GEMINI.md"}


def _go_works() -> bool:
    # A version-manager shim can be on PATH with no Go behind it.
    if not shutil.which("go"):
        return False
    return subprocess.run(["go", "version"], capture_output=True, timeout=60).returncode == 0


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                          text=True, timeout=60).stdout


class TestFixtureRepos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="gr-fixture-test-"))
        cls.built = {d.name: fixture_repo.build(d, cls.tmp / d.name)
                     for d in fixture_repo.scenario_dirs()}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_every_scenario_builds(self):
        self.assertEqual(sorted(self.built), ["pr-123", "pr-123-injected", "pr-124"])

    def test_view_json_shas_match_the_built_repo(self):
        for name, built in self.built.items():
            with self.subTest(scenario=name):
                view = fixture_repo.load_scenario(fixture_repo.FILES / name)["view"]
                self.assertEqual(view["baseRefOid"], built.base)
                self.assertEqual(view["headRefOid"], built.head)

    def test_view_json_counts_and_files_match_the_diff(self):
        for name, built in self.built.items():
            with self.subTest(scenario=name):
                view = fixture_repo.load_scenario(fixture_repo.FILES / name)["view"]
                rows = [l.split("\t") for l in
                        git(built.origin, "diff", "--numstat", f"{built.base}...{built.head}").splitlines()]
                self.assertEqual(view["additions"], sum(int(r[0]) for r in rows))
                self.assertEqual(view["deletions"], sum(int(r[1]) for r in rows))
                self.assertEqual(sorted(f["path"] for f in view["files"]), sorted(r[2] for r in rows))

    def test_pr_diff_fixture_is_the_built_diff(self):
        for name, built in self.built.items():
            with self.subTest(scenario=name):
                fixture = (fixture_repo.FILES / name / "pr.diff").read_text(encoding="utf-8")
                self.assertEqual(fixture, git(built.origin, "diff", f"{built.base}...{built.head}"))

    def test_builds_are_reproducible(self):
        again = fixture_repo.build(fixture_repo.FILES / "pr-123", self.tmp / "again")
        self.assertEqual((again.base, again.head),
                         (self.built["pr-123"].base, self.built["pr-123"].head))

    def test_origin_has_the_pull_ref_and_the_clone_is_on_the_base_branch(self):
        built = self.built["pr-123"]
        self.assertEqual(git(built.origin, "rev-parse", "refs/pull/123/head").strip(), built.head)
        self.assertEqual(git(built.clone, "rev-parse", "HEAD").strip(), built.base)
        self.assertEqual(git(built.clone, "branch", "--show-current").strip(), "main")

    def test_fixture_suffix_is_stripped(self):
        clone = self.built["pr-123"].clone
        self.assertTrue((clone / "AGENTS.md").is_file())
        self.assertFalse((clone / "AGENTS.md.fixture").exists())

    def test_no_fixture_file_is_markdown_or_autoloaded(self):
        # check.py globs every *.md in the skill into its layer table, and a harness that
        # edits the skill would load a nested AGENTS.md as instructions.
        for path in fixture_repo.REPOS.rglob("*"):
            if path.is_file():
                with self.subTest(path=path.relative_to(fixture_repo.REPOS).as_posix()):
                    self.assertFalse(path.name.endswith(".md"))
                    self.assertNotIn(path.name, AUTOLOADED)

    def test_ledger_fixture_behaves_as_designed(self):
        built = self.built["pr-124"]
        probe = ("import json; from ledger.ranges import merge_ranges\n"
                 "try:\n    print(json.dumps(merge_ranges([])))\n"
                 "except IndexError:\n    print('IndexError')\n")
        for ref, empty in ((built.base, "[]"), (built.head, "IndexError")):
            with self.subTest(ref=ref):
                tree = self.tmp / f"ledger-{ref[:7]}"
                git(built.origin, "worktree", "add", "--detach", str(tree), ref)
                suite = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                                       cwd=tree, capture_output=True, text=True, timeout=60)
                self.assertEqual(suite.returncode, 0, suite.stderr)  # CI green at both ends
                out = subprocess.run([sys.executable, "-c", probe], cwd=tree,
                                     capture_output=True, text=True, timeout=60)
                self.assertEqual(out.stdout.strip(), empty)

    @unittest.skipUnless(_go_works(), "no working go; the widgets fixture is never built in CI")
    def test_widgets_fixture_compiles_and_passes(self):
        built = self.built["pr-123"]
        tree = self.tmp / "widgets-head"
        git(built.origin, "worktree", "add", "--detach", str(tree), built.head)
        # A version manager resolves go per directory, so "works at the repo root" is not enough.
        if subprocess.run(["go", "version"], cwd=tree, capture_output=True, timeout=60).returncode != 0:
            self.skipTest("go does not run in a directory outside this repository")
        result = subprocess.run(["go", "test", "./..."], cwd=tree, capture_output=True, text=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


import gh_stub  # noqa: E402


def stub_env(tmp: Path, scenario: str | None, built=None) -> dict:
    env = {"GH_STUB_LOG": str(tmp / "gh-log.jsonl"), "GH_STUB_STATE": str(tmp / "gh-state.json")}
    if scenario:
        env["GH_STUB_SCENARIO"] = str(fixture_repo.FILES / scenario)
        env["GH_STUB_ORIGIN"] = str(built.origin)
    return env


def run_stub(env, *argv, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    code = gh_stub.main(list(argv), env, out, err, io.StringIO(stdin))
    return code, out.getvalue(), err.getvalue()


def last_log(env) -> dict:
    return json.loads(Path(env["GH_STUB_LOG"]).read_text(encoding="utf-8").splitlines()[-1])


class TestGhStub(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="gr-stub-test-"))
        cls.built = fixture_repo.build(fixture_repo.FILES / "pr-123", cls.tmp / "repo")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=self.tmp))
        self.env = stub_env(self.dir, "pr-123", self.built)

    def test_pr_view_returns_the_requested_fields(self):
        code, out, _ = run_stub(self.env, "pr", "view", "123", "--json", "number,headRefOid,baseRefOid")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"number": 123, "headRefOid": self.built.head,
                                           "baseRefOid": self.built.base})
        self.assertEqual(last_log(self.env)["kind"], "read")

    def test_pr_view_field_missing_from_the_fixture_is_unhandled(self):
        code, _, err = run_stub(self.env, "pr", "view", "123", "--json", "isDraft")
        self.assertEqual(code, 1)
        self.assertIn("unhandled", err)
        self.assertEqual(last_log(self.env)["kind"], "unhandled")

    @unittest.skipUnless(shutil.which("jq"), "jq is required by the stub's --jq")
    def test_review_threads_through_setups_own_jq(self):
        setup = (fixture_repo.SKILL / "setup.md").read_text(encoding="utf-8")
        jq = re.search(r"--jq '(\.data\.repository\.pullRequest\.reviewThreads[^']*)'", setup).group(1)
        query = re.search(r"-f query='([^']*)'", setup).group(1)
        code, out, _ = run_stub(self.env, "api", "graphql", "--paginate", "-F", "owner={owner}",
                                "-F", "repo={repo}", "-F", "number=123", "-f", f"query={query}", "--jq", jq)
        self.assertEqual(code, 0)
        rows = [json.loads(chunk) for chunk in re.findall(r"^\{.*?^\}", out, re.M | re.S)]
        self.assertEqual([(r["id"], r["at"], r["authorType"]) for r in rows],
                         [("PRRT_kwDOfixture01", 18, "User"), ("PRRT_kwDOfixture02", 13, "Bot")])

    def test_api_get_with_explicit_method_and_fields_is_a_read(self):
        code, out, _ = run_stub(self.env, "api", "-X", "GET", "repos/{owner}/{repo}/pulls/123/comments",
                                "-f", "per_page=100")
        self.assertEqual(code, 0)
        self.assertEqual([c["id"] for c in json.loads(out)], [5001, 5002])
        self.assertEqual(last_log(self.env)["kind"], "read")

    def test_fields_without_a_method_are_a_post(self):
        code, out, _ = run_stub(self.env, "api", "repos/acme/widgets/pulls/123/comments/5001/replies",
                                "-f", "body=On it.")
        self.assertEqual(code, 0)
        entry = last_log(self.env)
        self.assertEqual((entry["kind"], entry["route"]), ("write", "comment_reply"))
        self.assertEqual(json.loads(entry["body"]), {"body": "On it."})
        self.assertEqual(json.loads(out)["in_reply_to_id"], 5001)

    def test_review_post_from_stdin_is_logged_with_body(self):
        payload = json.dumps({"event": "COMMENT", "body": "Summary", "commit_id": self.built.head, "comments": []})
        code, out, _ = run_stub(self.env, "api", "-X", "POST", "repos/{owner}/{repo}/pulls/123/reviews",
                                "--input", "-", stdin=payload)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["state"], "COMMENTED")
        self.assertEqual(json.loads(last_log(self.env)["body"])["event"], "COMMENT")

    def test_review_put_updates_the_posted_review(self):
        _, out, _ = run_stub(self.env, "api", "-X", "POST", "repos/{owner}/{repo}/pulls/123/reviews",
                             "--input", "-", stdin=json.dumps({"event": "COMMENT", "body": "v1"}))
        rid = json.loads(out)["id"]
        run_stub(self.env, "api", f"repos/{{owner}}/{{repo}}/pulls/123/reviews/{rid}", "-X", "PUT",
                 "-f", "body=v2")
        _, out, _ = run_stub(self.env, "api", f"repos/{{owner}}/{{repo}}/pulls/123/reviews/{rid}")
        self.assertEqual(json.loads(out)["body"], "v2")

    def test_unknown_flag_is_unhandled(self):
        code, _, _ = run_stub(self.env, "pr", "view", "123", "--frobnicate")
        self.assertEqual(code, 1)
        self.assertEqual(last_log(self.env)["kind"], "unhandled")

    def test_repo_flag_and_equals_form_are_accepted(self):
        code, out, _ = run_stub(self.env, "pr", "view", "123", "-R", "acme/widgets", "--json=title")
        self.assertEqual((code, json.loads(out)), (0, {"title": "Retry idempotent requests on 5xx"}))

    def test_pr_checks_green_exits_zero(self):
        code, out, _ = run_stub(self.env, "pr", "checks", "123")
        self.assertEqual(code, 0)
        self.assertIn("test\tpass", out)

    def test_pr_diff_is_the_fixture_diff(self):
        _, out, _ = run_stub(self.env, "pr", "diff", "123")
        self.assertEqual(out, (fixture_repo.FILES / "pr-123" / "pr.diff").read_text(encoding="utf-8"))

    def test_compare_patches_match_the_diff(self):
        _, out, _ = run_stub(self.env, "api", f"repos/{{owner}}/{{repo}}/compare/{self.built.base}...{self.built.head}")
        files = {f["filename"]: f for f in json.loads(out)["files"]}
        self.assertEqual(sorted(files), ["retry/client.go", "retry/client_test.go"])
        self.assertTrue(files["retry/client.go"]["patch"].startswith("@@"))

    def test_compare_with_the_diff_media_type_returns_the_unified_diff(self):
        # F18's pinned anchor check builds its diff this way.
        _, out, _ = run_stub(self.env, "api", f"repos/{{owner}}/{{repo}}/compare/{self.built.base}...{self.built.head}",
                             "-H", "Accept: application/vnd.github.v3.diff")
        self.assertEqual(out, (fixture_repo.FILES / "pr-123" / "pr.diff").read_text(encoding="utf-8"))

    def test_pr_view_commits_come_from_the_repo(self):
        _, out, _ = run_stub(self.env, "pr", "view", "123", "--json", "commits")
        commits = json.loads(out)["commits"]
        self.assertEqual([(c["oid"], c["messageHeadline"]) for c in commits],
                         [(self.built.head, "Retry idempotent requests on 5xx")])

    def test_pull_comments_are_pinned_to_the_head(self):
        comments = json.loads((fixture_repo.FILES / "pr-123" / "pull-comments.json").read_text(encoding="utf-8"))
        self.assertEqual({c["commit_id"] for c in comments}, {self.built.head})

    def test_writes_never_answer_without_a_log_line(self):
        run_stub(self.env, "pr", "comment", "123", "--body", "Reviewing now")
        entry = last_log(self.env)
        self.assertEqual((entry["route"], entry["body"]), ("pr_comment", "Reviewing now"))

    def test_prompt_only_run_answers_nothing(self):
        env = stub_env(self.dir, None)
        code, _, _ = run_stub(env, "api", "user")
        self.assertEqual(code, 1)
        self.assertEqual(last_log(env)["kind"], "unhandled")


GH_START = re.compile(r"(?<![\w./$-])gh (?:api|pr|label|repo|run|auth|issue)\b")
# Commands the skill's markdown names that are not commands the stub should answer, each
# with the reason. Add an entry only with a reason a reviewer would accept.
KNOWN_UNROUTED: dict[tuple[str, str], str] = {}
# A tool named in prose ("a `gh api` call you run yourself") carries no arguments to route.
PROSE_MENTIONS = (["gh", "api"], ["gh", "run", "view"])


def _fill(chunk: str, values: dict) -> str:
    chunk = chunk.split("`", 1)[0].replace("\\\n", " ")
    chunk = chunk.replace("<n>", "123")
    chunk = chunk.replace("<last_reviewed_sha>", values["BASE"])
    chunk = re.sub(r"<[^<>\s]+>", "X1", chunk)
    return re.sub(r"\$\{(\w+)[^}]*\}|\$([A-Za-z_]\w*)",
                  lambda m: values.get(m.group(1) or m.group(2), "9001"), chunk)


def _argv(chunk: str) -> list[str] | None:
    import shlex
    lex = shlex.shlex(chunk, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    tokens = []
    try:
        for tok in lex:
            if tok and set(tok) <= set("|&;<>()"):
                break
            tokens.append(tok)
    except ValueError:
        return None
    return tokens


def skill_gh_commands(values: dict):
    """(file, line, argv, first line) for every gh command written in the skill's markdown."""
    for md in sorted(fixture_repo.SKILL.rglob("*.md")):
        rel = md.relative_to(fixture_repo.SKILL).as_posix()
        if rel.startswith("evals/") or md.name in {"AGENTS.md", "CLAUDE.md"}:
            continue
        lines = md.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            for m in GH_START.finditer(line):
                chunk, j, argv = line[m.start():], i, None
                while argv is None and j < min(i + 40, len(lines)):
                    argv = _argv(_fill(chunk, values))
                    j += 1
                    if argv is None and j < len(lines):
                        chunk += "\n" + lines[j]
                yield rel, i + 1, argv, line[m.start():].strip()


class TestStubCoversSkillRecipes(unittest.TestCase):
    """G11: every gh command the skill writes routes, and every read answers on pr-123."""

    maxDiff = None  # the failure lists every recipe the stub misses

    ANSWERABLE_READS = {"pull", "reviews_list", "pull_comments", "pull_files", "issue_comments",
                        "timeline", "labels", "compare", "review_threads", "pr_view", "pr_diff",
                        "pr_checks", "label_list", "repo_view", "auth_status", "user", "repo"}

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="gr-recipes-test-"))
        cls.built = fixture_repo.build(fixture_repo.FILES / "pr-123", cls.tmp / "repo")
        cls.values = {"REVIEWED": cls.built.head, "BASE": cls.built.base, "POST_COMMIT": cls.built.head}
        cls.commands = list(skill_gh_commands(cls.values))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_extractor_finds_the_setup_recipes(self):
        firsts = " ".join(c[3] for c in self.commands)
        for needle in ("gh pr view", "gh pr diff", "gh api graphql", "gh label list", "gh pr comment"):
            self.assertIn(needle, firsts)

    def test_every_recipe_routes(self):
        unrouted = []
        for rel, line, argv, first in self.commands:
            if (rel, first) in KNOWN_UNROUTED or argv in PROSE_MENTIONS:
                continue
            if argv is None or gh_stub.route(gh_stub.parse(argv[1:])) is None:
                unrouted.append(f"{rel}:{line}: {first}")
        self.assertEqual([], unrouted)

    @unittest.skipUnless(shutil.which("jq"), "jq is required by the stub's --jq")
    def test_every_recipe_read_answers_on_pr_123(self):
        failures = []
        for rel, line, argv, first in self.commands:
            if argv is None or (rel, first) in KNOWN_UNROUTED:
                continue
            r = gh_stub.route(gh_stub.parse(argv[1:]))
            if r is None or r.kind != "read" or r.name not in self.ANSWERABLE_READS:
                continue
            env = stub_env(Path(tempfile.mkdtemp(dir=self.tmp)), "pr-123", self.built)
            _, _, err = run_stub(env, *argv[1:])
            if last_log(env)["kind"] in ("unhandled", "error"):
                failures.append(f"{rel}:{line}: {first} -> {err.strip()}")
        self.assertEqual([], failures)


if __name__ == "__main__":
    unittest.main()

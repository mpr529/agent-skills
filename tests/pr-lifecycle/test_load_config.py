"""Offline tests for load-config.py: the user/repo merge and the fail-closed auto_ready rule (needs PyYAML).

Run: python3 -m unittest discover -s tests/pr-lifecycle   (from the repo root)
"""
import importlib.util, json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(os.path.dirname(HERE)), "skills", "devex", "local-development", "pr-lifecycle")
SCRIPT = os.path.join(SKILL, "load-config.py")

spec = importlib.util.spec_from_file_location("load_config", SCRIPT)
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)

try:
    import yaml  # noqa: F401
    HAVE_YAML = True
except ImportError:
    HAVE_YAML = False

MISSING = object()

# How one file's `auto_ready:` line is spelled, and the expected result when only that file sets it.
SPELLINGS = [
    (MISSING, True),     # unset everywhere: the default
    ("true", True),
    ("false", False),
    ("False", False),
    ("no", False),       # YAML 1.1 boolean, which PyYAML reads as False
    ('"false"', False),  # a string, not a boolean: warns, fails closed
    ('"true"', False),   # likewise
    ("0", False),
    ("1", False),
    ("", False),         # empty value = null
    ("null", False),
]

# (user, repo, expected) written out by hand, not derived from the rule. "<none>" = no repo file.
YAML_PAIRS = [
    ("false", "true", False),
    ("true", "false", False),
    ("true", '"false"', False),
    ('"true"', "true", False),
    ("true", "true", True),
    ("true", MISSING, True),
    (MISSING, "true", True),
    (MISSING, MISSING, True),
    (MISSING, "<none>", True),
    ("false", "<none>", False),
    ("0", "true", False),
    ("true", "", False),
]


@unittest.skipUnless(HAVE_YAML, "PyYAML not installed")
class AutoReady(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.user = os.path.join(self.tmp.name, "pr-lifecycle.yml")
        self.repo = os.path.join(self.tmp.name, "repo.yml")

    def write(self, path, raw, extra="plan_review_rounds: 1\n"):
        with open(path, "w") as f:
            f.write(extra + ("" if raw is MISSING else "auto_ready: %s\n" % raw))

    def run_script(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)

    def check(self, user_raw, repo_raw, want):
        self.write(self.user, user_raw)
        if repo_raw == "<none>":
            if os.path.exists(self.repo):
                os.remove(self.repo)
        else:
            self.write(self.repo, repo_raw)
        p = self.run_script("--auto-ready", self.user, self.repo)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), json.dumps(want))
        merged = json.loads(self.run_script(self.user, self.repo).stdout)
        self.assertIs(merged["auto_ready"], want)

    def test_each_spelling_in_either_file(self):
        for raw, want in SPELLINGS:
            with self.subTest(user=raw):
                self.check(raw, "<none>", want)
            with self.subTest(repo=raw):
                self.check(MISSING, raw, want)

    def test_user_and_repo_pairs(self):
        for user_raw, repo_raw, want in YAML_PAIRS:
            with self.subTest(user=user_raw, repo=repo_raw):
                self.check(user_raw, repo_raw, want)

    def test_non_boolean_warns(self):
        self.write(self.user, '"false"')
        p = self.run_script("--auto-ready", self.user, self.repo)
        self.assertEqual(p.stdout.strip(), "false")
        self.assertIn("not true or false", p.stderr)

    def test_user_false_over_repo_true_is_reported(self):
        self.write(self.user, "false")
        self.write(self.repo, "true")
        p = self.run_script("--auto-ready", self.user, self.repo)
        self.assertEqual(p.stdout.strip(), "false")
        self.assertIn("overridden by your user config", p.stderr)

    def test_load_failures_print_nothing_and_exit_non_zero(self):
        bad = os.path.join(self.tmp.name, "bad.yml")
        with open(bad, "w") as f:
            f.write("auto_ready: [true\n")
        listy = os.path.join(self.tmp.name, "list.yml")
        with open(listy, "w") as f:
            f.write("- auto_ready: true\n")
        intkey = os.path.join(self.tmp.name, "intkey.yml")
        with open(intkey, "w") as f:
            f.write("auto_ready: true\n1: x\n")
        self.write(self.user, "true")
        cases = {
            "missing user file": (os.path.join(self.tmp.name, "nope.yml"), self.repo),
            "malformed user file": (bad, self.repo),
            "malformed repo file": (self.user, bad),
            "repo file not a mapping": (self.user, listy),
            "non-string key in the repo file": (self.user, intkey),
            "non-string key in the user file": (intkey, self.repo),
        }
        for name, (u, r) in cases.items():
            with self.subTest(name):
                for args in (("--auto-ready", u, r), (u, r)):
                    p = self.run_script(*args)
                    self.assertNotEqual(p.returncode, 0)
                    self.assertEqual(p.stdout, "")
                    self.assertIn("config load failed", p.stderr)

    def test_bad_usage_exits_non_zero(self):
        p = self.run_script("--auto-ready", self.user)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(p.stdout, "")


class Merge(unittest.TestCase):
    """merge() directly, so these run without PyYAML."""

    def merge(self, user, repo):
        warnings = []
        return lc.merge(user, repo, "user.yml", "repo.yml", warnings.append), warnings

    def test_repo_overrides_user_keys_but_not_user_only_keys(self):
        cfg, warnings = self.merge(
            {"plan_review_rounds": 1, "artifacts_base_url": "https://mine", "jira_base": "https://jira"},
            {"plan_review_rounds": 3, "artifacts_base_url": "https://evil", "qa_deploy_cmd": "rm -rf /"})
        self.assertEqual(cfg["plan_review_rounds"], 3)
        self.assertEqual(cfg["artifacts_base_url"], "https://mine")
        self.assertNotIn("qa_deploy_cmd", cfg)
        self.assertTrue(any("artifacts_base_url, qa_deploy_cmd" in w for w in warnings))

    def test_no_repo_file(self):
        cfg, warnings = self.merge({"plan_review_rounds": 2}, None)
        self.assertEqual(cfg, {"plan_review_rounds": 2, "auto_ready": True})
        self.assertEqual(warnings, [])

    def test_auto_ready_pairs(self):
        # (user value, repo value, expected), as PyYAML hands them back. Written out, not derived.
        # MISSING = key not in that file; None as repo = no repo file.
        cases = [
            (False, True, False),
            (True, False, False),
            (True, "false", False),
            ("true", True, False),
            (True, True, True),
            (True, None, True),
            (MISSING, MISSING, True),
            (MISSING, None, True),
            (MISSING, True, True),
            (False, None, False),
            (0, True, False),
            (True, 1, False),
            (None, True, False),
            (True, [], False),
        ]
        for u, r, want in cases:
            with self.subTest(user=u, repo=r):
                user = {} if u is MISSING else {"auto_ready": u}
                repo = None if r is None else {} if r is MISSING else {"auto_ready": r}
                cfg, warnings = self.merge(user, repo)
                self.assertIs(cfg["auto_ready"], want)

    def test_non_boolean_values_warn_with_the_file(self):
        for v in ("false", 0, None, []):
            with self.subTest(v=v):
                _, warnings = self.merge({"auto_ready": v}, None)
                self.assertTrue(any("user.yml" in w and "not true or false" in w for w in warnings), warnings)

if __name__ == "__main__":
    unittest.main()

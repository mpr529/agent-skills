import importlib.util
import json
import os
import tempfile
import unittest

EVALS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "skills", "devex",
                     "local-development", "pr-review-comments", "evals", "files")
spec = importlib.util.spec_from_file_location("build_fixtures", os.path.join(EVALS, "build_fixtures.py"))
bf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bf)

DERIVED = ["mixed-stale-head", "mixed-new-reply", "fork-noedit", "evil-path", "injection"]


def committed(name):
    with open(os.path.join(EVALS, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


class DerivedEqualsOriginal(unittest.TestCase):
    def test_each_generated_fixture_equals_committed_original(self):
        built = bf.build()
        for name in DERIVED:
            with self.subTest(name=name):
                self.assertEqual(built[name], committed(name))

    def test_new_reply_first_snapshot_is_mixed(self):
        self.assertEqual(bf.build()["mixed-new-reply"]["graphql"][0], committed("mixed")["graphql"])

    def test_write_creates_all_files(self):
        with tempfile.TemporaryDirectory() as d:
            bf.write(d)
            bf.write(d)  # idempotent
            for name in DERIVED:
                self.assertTrue(os.path.isfile(os.path.join(d, "fixtures", name + ".json")))


if __name__ == "__main__":
    unittest.main()

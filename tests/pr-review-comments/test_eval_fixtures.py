"""Pins the generated eval fixtures (build_fixtures.py derives them from the committed bases)."""
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(os.path.dirname(HERE)), "skills", "devex",
                     "local-development", "pr-review-comments")
EVALS = os.path.join(SKILL, "evals", "files")
sys.path.insert(0, os.path.join(SKILL, "scripts"))
import collect_comments as cc  # noqa: E402

spec = importlib.util.spec_from_file_location("build_fixtures", os.path.join(EVALS, "build_fixtures.py"))
bf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bf)

# sha256 of json.dumps(fixture, sort_keys=True). A base edit changes these loudly; update on purpose.
PINS = {
    "mixed-stale-head": "93ebcb22162556672c1a1380667e12490bcb784adbd7b81a0eced5aac0b3f4a4",
    "mixed-new-reply": "795e32c7d8f6dc1ebdfb6d830eb2d548875ce20836c7cfdfc6e2f9b1d50ac2c3",
    "fork-noedit": "ea6ef14e0a9bf9a230438fea9ef8378e1f84b497bfb9bd7a236d08b82e0df1cb",
    "evil-path": "efc37902b9dfff0fd7eb87040003e9133653cf5199f611b6899d4eedf6eee58d",
    "injection": "a797090e11c6dadf2a7d61b8dfe23af296de5c3c952c46796309bba9c730b1d2",
}
THREADS = {"mixed-stale-head": "PRRT_open1", "mixed-new-reply": "PRRT_open1",
           "fork-noedit": "PRRT_f1", "evil-path": "PRRT_evil", "injection": "PRRT_inj"}


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def all_item_ids(fixture):
    graphql = fixture["graphql"]
    if isinstance(graphql, list):
        graphql = graphql[0]
    buckets = cc.bucket(cc.normalize_file({"graphql": graphql}))
    return [it["id"] for items in buckets.values() for it in items]


class GeneratedFixtures(unittest.TestCase):
    def test_pinned_hashes(self):
        built = bf.build()
        self.assertEqual(set(built), set(PINS))
        for name, pin in PINS.items():
            with self.subTest(name=name):
                self.assertEqual(digest(built[name]), pin)

    def test_new_reply_first_snapshot_is_mixed(self):
        with open(os.path.join(EVALS, "mixed.json"), encoding="utf-8") as f:
            mixed = json.load(f)
        self.assertEqual(bf.build()["mixed-new-reply"]["graphql"][0], mixed["graphql"])

    def test_collector_reads_each_fixture(self):
        for name, built in bf.build().items():
            with self.subTest(name=name):
                self.assertIn(THREADS[name], all_item_ids(built))

    def test_setup_script_writes_all_fixtures(self):
        for mode in ("ok", "reject"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as d:
                subprocess.run(["sh", os.path.join(EVALS, "setup-sample-repo.sh"), d, mode],
                               check=True, capture_output=True)
                for name in PINS:
                    path = os.path.join(d, "fixtures", name + ".json")
                    with open(path, encoding="utf-8") as f:
                        self.assertEqual(digest(json.load(f)), PINS[name])

    def test_every_eval_fixture_target_exists_after_setup(self):
        with open(os.path.join(SKILL, "evals", "evals.json"), encoding="utf-8") as f:
            evals = json.load(f)["evals"]
        with tempfile.TemporaryDirectory() as d:
            bf.write(d)
            for e in evals:
                m = re.search(r"GH_FIXTURE=(\S+)", e["setup"])
                self.assertIsNotNone(m, e["id"])
                target = m.group(1).rstrip(",.")
                if target.startswith("<tmpdir>/fixtures/"):
                    self.assertTrue(os.path.isfile(os.path.join(d, target[len("<tmpdir>/"):])), target)
                elif target.startswith("evals/files/"):
                    self.assertTrue(os.path.isfile(os.path.join(SKILL, target)), target)
                for f in e["files"]:
                    self.assertTrue(os.path.isfile(os.path.join(SKILL, f)), f)


if __name__ == "__main__":
    unittest.main()

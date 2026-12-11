"""Offline tests for review-combined's combine.py, run against a fake `gh` on PATH.

Run: python3 -m unittest discover -s tests/review-combined   (from the repo root)
 or: python -m pytest tests/review-combined -q
"""
import base64
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
LOCAL = os.path.join(ROOT, "skills", "devex", "local-development")
SKILL = os.path.join(LOCAL, "review-combined")
SCRIPT = os.path.join(SKILL, "scripts", "combine.py")
CROSS = os.path.join(SKILL, "scripts", "cross_check.py")
FILES = os.path.join(SKILL, "evals", "files")
FAKE_BIN = os.path.join(FILES, "bin")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


cb = load("combine", SCRIPT)
routes_mod = load("build_routes", os.path.join(FILES, "build_routes.py"))

SHA = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"
SHA2 = "b2c3d4e5f60718293a4b5c6d7e8f9012345678a9"
DIFF = """diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1,4 +1,4 @@
 one
-two
+TWO
 three
 four
diff --git a/old.py b/new.py
similarity index 90%
rename from old.py
rename to new.py
--- a/old.py
+++ b/new.py
@@ -1,2 +1,2 @@
-x = 1
+x = 2
 y = 3
diff --git a/img.png b/img.png
Binary files a/img.png and b/img.png differ
diff --git a/n.txt b/n.txt
new file mode 100644
--- /dev/null
+++ b/n.txt
@@ -0,0 +1,2 @@
+hello
+world
\\ No newline at end of file
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rc-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.routes_path = os.path.join(self.tmp, "routes.json")
        self.log = os.path.join(self.tmp, "gh.log")
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.set_routes({"routes": {}})

    def set_routes(self, routes):
        with open(self.routes_path, "w") as fh:
            json.dump(routes, fh)

    def run_cli(self, *args):
        env = dict(os.environ, PATH=FAKE_BIN + os.pathsep + os.environ["PATH"], FAKE_GH_ROUTES=self.routes_path,
                   FAKE_GH_LOG=self.log, HOME=self.home)
        proc = subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True, env=env)
        return proc

    def gh_calls(self):
        if not os.path.exists(self.log):
            return []
        return [json.loads(line) for line in open(self.log) if line.strip()]

    def pr_routes(self, files=None, number=7, sha=SHA, **kw):
        files = files if files is not None else {"src/x.py": "a\nb\nc\n"}
        return routes_mod.make_routes("o/r", number, sha, files, **kw)

    def pin(self, *extra, number=7):
        return self.run_cli("pin", "--repo", "o/r", "--pr", str(number), "--out-dir", os.path.join(self.tmp, "runs"), *extra)

    def run_dir(self, number=7, sha=SHA):
        return os.path.join(self.tmp, "runs", "o__r-%d-%s" % (number, sha[:12]))

    def write(self, rel, text, run_dir=None):
        path = os.path.join(run_dir or self.rd, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def jl(self, rows):
        return "".join(json.dumps(r) + "\n" for r in rows)

    def make_run(self, diff=DIFF, reviewers=("r1",), fetch=None, run_extra=None):
        self.rd = os.path.join(self.tmp, "run")
        os.makedirs(self.rd, exist_ok=True)
        meta = {"owner": "o", "repo": "r", "pr": 7, "head_sha": SHA, "base_ref": "master", "current_head": SHA,
                "state": "open", "head_repo": "o/r", "run_dir": self.rd}
        self.write("meta.json", json.dumps(meta))
        self.write("diff.patch", diff)
        run = {"reviewers": [{"name": n, "model": "sonnet"} for n in reviewers], "verifier_model": "opus"}
        run.update(run_extra or {})
        self.write("run.json", json.dumps(run))
        if fetch is not None:
            self.write("fetch.json", json.dumps(fetch))
        return self.rd

    def cand(self, i, sev="MAJOR", path="a.py", line=2, side="RIGHT", title="bug", fp="x -> y", reviewer="r1"):
        return {"id": "c%d" % i, "severity": sev, "path": path, "line": line, "side": side, "title": title,
                "failure_path": fp, "reviewer": reviewer, "sources": [reviewer]}

    def assemble(self, cands, verdicts, *extra, **kw):
        self.make_run(**kw)
        self.write("candidates.jsonl", self.jl(cands))
        if verdicts is not None:
            self.write("verdicts.jsonl", self.jl(verdicts))
        proc = self.run_cli("assemble", "--run-dir", self.rd, *extra)
        out = os.path.join(self.rd, "findings.json")
        data = json.load(open(out)) if os.path.exists(out) else None
        return proc, data


class PinTests(Base):
    def test_pin_writes_contract_files_and_prints_meta(self):
        self.set_routes(self.pr_routes())
        proc = self.pin()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        meta = json.loads(proc.stdout)
        for key in ("owner", "repo", "pr", "head_sha", "base_ref", "current_head", "state"):
            self.assertIn(key, meta)
        self.assertEqual(sorted(os.listdir(self.run_dir())), ["diff.patch", "meta.json"])
        self.assertEqual(json.load(open(os.path.join(self.run_dir(), "meta.json"))), meta)

    def test_run_dir_is_private(self):
        self.set_routes(self.pr_routes())
        self.assertEqual(self.pin().returncode, 0)
        self.assertEqual(os.stat(self.run_dir()).st_mode & 0o777, 0o700)

    def test_every_gh_call_is_a_plain_get(self):
        self.set_routes(self.pr_routes())
        self.pin()
        self.run_cli("fetch", "--run-dir", self.run_dir())
        calls = self.gh_calls()
        self.assertGreaterEqual(len(calls), 3)
        for call in calls:
            self.assertFalse(call["write"])
            self.assertEqual(call["args"][0], "api")
            self.assertEqual([a for a in call["args"] if a.startswith("-") and a != "-H"], [])

    def test_closed_and_merged_exit_5(self):
        self.set_routes(self.pr_routes(state="closed"))
        proc = self.pin()
        self.assertEqual(proc.returncode, 5)
        self.assertIn("closed", proc.stderr)
        self.set_routes(self.pr_routes(state="closed", merged=True))
        proc = self.pin()
        self.assertEqual(proc.returncode, 5)
        self.assertIn("merged", proc.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "runs")))

    def test_bad_names_and_paths_exit_1_before_any_write(self):
        self.set_routes(self.pr_routes())
        cases = [("bad owner/repo",), ("../x/r",), ("o/..",), ("o/r/extra",)]
        for (repo,) in cases:
            proc = self.run_cli("pin", "--repo", repo, "--pr", "7", "--out-dir", os.path.join(self.tmp, "runs"))
            self.assertEqual(proc.returncode, 1, repo)
        for pr in ("7a", "-1", "0x7", ""):
            proc = self.run_cli("pin", "--repo", "o/r", "--pr", pr, "--out-dir", os.path.join(self.tmp, "runs"))
            self.assertEqual(proc.returncode, 1, pr)
        proc = self.run_cli("pin", "--repo", "o/r", "--pr", "7", "--out-dir", os.path.join(self.tmp, "runs", "..", "x"))
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(self.gh_calls(), [])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "runs")))

    def test_head_sha_must_be_40_hex(self):
        self.set_routes(self.pr_routes())
        for bad in ("abc123", "g" * 40, SHA + "0"):
            self.assertEqual(self.pin("--head-sha", bad).returncode, 1, bad)
        self.assertEqual(self.gh_calls(), [])

    def test_given_head_sha_names_the_run_dir_and_diff(self):
        routes = self.pr_routes(sha=SHA2)
        routes["routes"].update(self.pr_routes(sha=SHA)["routes"])
        routes["routes"]["repos/o/r/pulls/7"] = self.pr_routes(sha=SHA2)["routes"]["repos/o/r/pulls/7"]
        self.set_routes(routes)
        proc = self.pin("--head-sha", SHA.upper())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        meta = json.loads(proc.stdout)
        self.assertEqual((meta["head_sha"], meta["current_head"]), (SHA, SHA2))
        self.assertTrue(os.path.isdir(self.run_dir(sha=SHA)))

    def test_compare_truncation_and_406_exit_1_naming_the_cap(self):
        routes = self.pr_routes()
        routes["routes"]["repos/o/r/pulls/7"]["json"]["changed_files"] = 301
        self.set_routes(routes)
        proc = self.pin()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("300", proc.stderr)
        many = {"f%d.txt" % i: "x\n" for i in range(300)}
        self.set_routes(self.pr_routes(files=many))
        self.assertEqual(self.pin().returncode, 1)
        routes = self.pr_routes()
        routes["routes"]["repos/o/r/compare/master...%s" % SHA] = {"status": 406, "message": "too big"}
        self.set_routes(routes)
        proc = self.pin()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("300", proc.stderr)

    def test_fork_compare_404_exits_2(self):
        routes = self.pr_routes(head_repo="fork/r")
        del routes["routes"]["repos/fork/r/compare/o:master...%s" % SHA]
        self.set_routes(routes)
        self.assertEqual(self.pin().returncode, 2)

    def test_fork_pr_compares_on_the_head_repo(self):
        self.set_routes(self.pr_routes(head_repo="fork/r"))
        proc = self.pin()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["head_repo"], "fork/r")

    def test_non_empty_run_dir_refused_without_force_clean(self):
        self.set_routes(self.pr_routes())
        self.assertEqual(self.pin().returncode, 0)
        proc = self.pin()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("--force-clean", proc.stderr)

    def test_force_clean_leaves_no_stale_files(self):
        self.set_routes(self.pr_routes())
        self.pin()
        rd = self.run_dir()
        for rel in ("candidates.jsonl", "verdicts.jsonl", "findings.json", "reviewers/r1.failed", "files/x"):
            self.write(rel, "stale", run_dir=rd)
        proc = self.pin("--force-clean")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(sorted(os.listdir(rd)), ["diff.patch", "meta.json"])


class FetchTests(Base):
    def pinned(self, files=None, **kw):
        self.set_routes(self.pr_routes(files=files, **kw))
        self.assertEqual(self.pin().returncode, 0)
        return self.run_dir()

    def test_fetch_saves_files_and_writes_fetch_json(self):
        rd = self.pinned({"src/x.py": "a\nb\n", "src/y.py": "q\n"})
        proc = self.run_cli("fetch", "--run-dir", rd)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(open(os.path.join(rd, "files", "src", "x.py")).read(), "a\nb\n")
        self.assertEqual(json.load(open(os.path.join(rd, "fetch.json"))), {"not_reviewed_in_full": [], "contents_404": []})

    def test_single_contents_404_is_recorded_and_exits_0(self):
        routes = self.pr_routes({"src/x.py": "a\n", "src/gone.py": "b\n"})
        del routes["routes"]["repos/o/r/contents/src/gone.py?ref=%s" % SHA]
        self.set_routes(routes)
        self.pin()
        proc = self.run_cli("fetch", "--run-dir", self.run_dir())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.load(open(os.path.join(self.run_dir(), "fetch.json")))["contents_404"], ["src/gone.py"])

    def test_non_404_contents_error_exits_2(self):
        routes = self.pr_routes()
        routes["routes"]["repos/o/r/contents/src/x.py?ref=%s" % SHA] = {"status": 500, "message": "boom"}
        self.set_routes(routes)
        self.pin()
        self.assertEqual(self.run_cli("fetch", "--run-dir", self.run_dir()).returncode, 2)

    def test_big_submodule_symlink_binary_and_deleted_are_not_reviewed_in_full(self):
        diff = ("diff --git a/big.bin b/big.bin\n--- a/big.bin\n+++ b/big.bin\n@@ -1 +1 @@\n-a\n+b\n"
                "diff --git a/sub b/sub\n--- a/sub\n+++ b/sub\n@@ -1 +1 @@\n-a\n+b\n"
                "diff --git a/link b/link\n--- a/link\n+++ b/link\n@@ -1 +1 @@\n-a\n+b\n"
                "diff --git a/pic.png b/pic.png\nBinary files a/pic.png and b/pic.png differ\n"
                "diff --git a/dead.py b/dead.py\ndeleted file mode 100644\n--- a/dead.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n")
        routes = self.pr_routes({"big.bin": "x", "sub": "x", "link": "x", "pic.png": "x", "dead.py": "x"}, diff=diff)
        base = "repos/o/r/contents/%s?ref=" + SHA
        routes["routes"][base % "big.bin"] = {"json": {"type": "file", "size": 2_000_000, "encoding": "none", "content": ""}}
        routes["routes"][base % "sub"] = {"json": {"type": "submodule", "size": 0}}
        routes["routes"][base % "link"] = {"json": {"type": "symlink", "size": 3}}
        self.set_routes(routes)
        self.pin()
        proc = self.run_cli("fetch", "--run-dir", self.run_dir())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        got = {i["path"]: i["reason"] for i in json.load(open(os.path.join(self.run_dir(), "fetch.json")))["not_reviewed_in_full"]}
        self.assertEqual(got, {"big.bin": "over 1 MB", "sub": "submodule", "link": "symlink", "pic.png": "binary", "dead.py": "deleted"})

    def test_missing_run_dir_or_unreadable_inputs_exit_1(self):
        self.assertEqual(self.run_cli("fetch", "--run-dir", os.path.join(self.tmp, "nope")).returncode, 1)
        rd = self.pinned()
        os.remove(os.path.join(rd, "diff.patch"))
        self.assertEqual(self.run_cli("fetch", "--run-dir", rd).returncode, 1)
        self.write("diff.patch", "x", run_dir=rd)
        self.write("meta.json", "{not json", run_dir=rd)
        self.assertEqual(self.run_cli("fetch", "--run-dir", rd).returncode, 1)

    def test_path_traversal_in_a_diff_is_not_written_outside_files(self):
        diff = "diff --git a/../evil b/../evil\n--- a/../evil\n+++ b/../evil\n@@ -1 +1 @@\n-a\n+b\n"
        rd = self.pinned({"x": "x"}, diff=diff)
        self.assertEqual(self.run_cli("fetch", "--run-dir", rd).returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(rd, "evil")))
        self.assertEqual(json.load(open(os.path.join(rd, "fetch.json")))["not_reviewed_in_full"][0]["reason"], "unsafe path")


class CandidateTests(Base):
    def setUp(self):
        super().setUp()
        self.make_run(reviewers=("r1", "r2"))

    def put(self, name, rows, stamp=True):
        rows = [dict(r, reviewer=name) if stamp else r for r in rows]
        self.write("reviewers/%s.candidates.jsonl" % cb.stem(name), self.jl(rows))

    def cands(self, *extra):
        proc = self.run_cli("candidates", "--run-dir", self.rd, *extra)
        path = os.path.join(self.rd, "candidates.jsonl")
        rows = [json.loads(line) for line in open(path)] if os.path.exists(path) else []
        return proc, rows

    def base(self, **kw):
        row = {"severity": "MAJOR", "path": "a.py", "line": 2, "side": "RIGHT", "title": "bug", "failure_path": "x -> y"}
        row.update(kw)
        return row

    def test_ids_are_assigned_after_sort_and_stored_keys_are_the_contract(self):
        self.put("r1", [self.base(severity="NIT", title="n"), self.base(severity="CRITICAL", title="c"),
                        self.base(severity="MINOR", title="m", failure_path=""), self.base(severity="MAJOR", title="j")])
        self.put("r2", [])
        proc, rows = self.cands()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual([r["id"] for r in rows], ["c1", "c2", "c3", "c4"])
        self.assertEqual([r["severity"] for r in rows], ["CRITICAL", "MAJOR", "MINOR", "NIT"])
        self.assertEqual(set(rows[0]), {"id", "severity", "path", "line", "side", "title", "failure_path", "reviewer", "sources"})
        self.assertEqual(proc.stdout.splitlines()[0], "4")

    def test_cap_30_with_overflow_and_config_max_can_only_lower_it(self):
        rows = [self.base(title="t%02d" % i, line=i + 1, severity="MINOR", failure_path="") for i in range(40)]
        self.put("r1", rows)
        self.put("r2", [])
        proc, got = self.cands()
        self.assertEqual(len(got), 30)
        self.assertEqual(len(open(os.path.join(self.rd, "overflow.jsonl")).read().splitlines()), 10)
        self.assertEqual(len(self.cands("--max", "10")[1]), 10)
        self.assertEqual(len(self.cands("--max", "50")[1]), 30)
        self.assertEqual(self.run_cli("candidates", "--run-dir", self.rd, "--max", "0").returncode, 1)

    def test_dedupe_keeps_highest_severity_and_merges_reviewers(self):
        self.put("r1", [self.base(severity="MINOR", title="Off-by-one  in loop!")])
        self.put("r2", [self.base(severity="MAJOR", title="off by one in LOOP")])
        _, rows = self.cands()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["severity"], "MAJOR")
        self.assertEqual(sorted(rows[0]["sources"]), ["r1", "r2"])

    def test_adjacent_lines_are_not_merged(self):
        self.put("r1", [self.base(line=2), self.base(line=3)])
        self.put("r2", [])
        self.assertEqual(len(self.cands()[1]), 2)

    def test_empty_failure_path_major_is_lowered_to_minor_and_text_has_no_dangling_colon(self):
        self.put("r1", [self.base(failure_path="")])
        self.put("r2", [])
        _, rows = self.cands()
        self.assertEqual(rows[0]["severity"], "MINOR")
        proc, data = self.assemble(rows, [{"id": "c1", "verdict": "CONFIRMED", "severity": "MAJOR", "evidence": "", "text": ""}])
        self.assertEqual(data["findings"][0]["severity"], "MINOR")
        self.assertFalse(data["findings"][0]["text"].endswith(":"))
        self.assertNotIn(": ", data["findings"][0]["text"][-2:])

    def test_invalid_candidates_fail_that_reviewer_only(self):
        bad_rows = [
            [self.base(extra=1)], [self.base(id="c9")], [self.base(sources=["x"])], [{"path": "a", "title": "t"}],
            [self.base(severity="HIGH")], [self.base(line=0)], [self.base(side="MIDDLE")], [self.base(path="../x")],
        ]
        for rows in bad_rows:
            self.put("r1", rows)
            self.put("r2", [self.base(title="ok")])
            proc, got = self.cands()
            self.assertEqual(proc.returncode, 0, rows)
            self.assertEqual([r["title"] for r in got], ["ok"], rows)
            self.assertTrue(os.path.exists(os.path.join(self.rd, "reviewers", "r1.failed")))
            os.remove(os.path.join(self.rd, "reviewers", "r1.failed"))

    def test_one_bad_row_is_dropped_and_noted_not_the_whole_reviewer(self):
        self.put("r1", [self.base(title="keep"), self.base(line="12", title="str line"),
                        self.base(title="extra", confidence=0.9)])
        self.put("r2", [])
        proc, got = self.cands()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual([r["title"] for r in got], ["keep"])
        self.assertFalse(os.path.exists(os.path.join(self.rd, "reviewers", "r1.failed")))
        self.assertIn("dropped 2 of 3", open(os.path.join(self.rd, "reviewers", "r1.dropped")).read())
        self.write("verdicts.jsonl", self.jl([{"id": "c1", "verdict": "CONFIRMED", "evidence": ""}]))
        self.run_cli("assemble", "--run-dir", self.rd)
        body = json.load(open(os.path.join(self.rd, "findings.json")))["body"]
        self.assertIn("invalid rows dropped", body)

    def test_reviewer_key_must_match_the_spawn(self):
        self.put("r1", [dict(self.base(), reviewer="someone-else")], stamp=False)
        self.put("r2", [self.base(title="ok")])
        self.assertEqual([r["title"] for r in self.cands()[1]], ["ok"])

    def test_missing_side_defaults_to_right(self):
        row = self.base()
        del row["side"]
        self.put("r1", [row])
        self.put("r2", [])
        self.assertEqual(self.cands()[1][0]["side"], "RIGHT")

    def test_unparsable_jsonl_fails_the_reviewer(self):
        self.write("reviewers/r1.candidates.jsonl", "{nope\n")
        self.put("r2", [self.base()])
        proc, rows = self.cands()
        self.assertEqual((proc.returncode, len(rows)), (0, 1))
        self.assertIn("unparsable", open(os.path.join(self.rd, "reviewers", "r1.failed")).read())

    def test_empty_block_is_success_and_all_empty_exits_0(self):
        self.write("reviewers/r1.candidates.jsonl", "")
        self.write("reviewers/r2.candidates.jsonl", "")
        proc, rows = self.cands()
        self.assertEqual((proc.returncode, rows), (0, []))
        self.assertEqual(proc.stdout.splitlines()[0], "0")

    def test_all_failed_exits_3_and_reviewer_with_no_files_counts_failed(self):
        self.write("reviewers/r1.failed", "timed out")
        proc, _ = self.cands()  # r2 has neither file
        self.assertEqual(proc.returncode, 3)

    def test_failed_file_beats_candidates_file(self):
        self.put("r1", [self.base()])
        self.write("reviewers/r1.failed", "errored")
        self.put("r2", [self.base(title="two")])
        self.assertEqual([r["title"] for r in self.cands()[1]], ["two"])

    def test_plugin_skill_names_use_a_safe_file_stem(self):
        self.make_run(reviewers=("plug:skill", "r2"))
        self.put("plug:skill", [self.base()])
        self.put("r2", [])
        self.assertEqual(len(self.cands()[1]), 1)
        self.assertTrue(os.path.exists(os.path.join(self.rd, "reviewers", "plug__skill.candidates.jsonl")))

    def test_security_ids_line_uses_whole_words(self):
        self.put("r1", [self.base(title="Token leaked in log", line=1), self.base(title="Author name wrong", line=2)])
        self.put("r2", [])
        proc, rows = self.cands()
        flagged = [r["id"] for r in rows if "Token" in r["title"]]
        self.assertEqual(proc.stdout.splitlines()[1], "security_ids: " + ",".join(flagged))

    def test_security_words_match_whole_words_case_insensitively(self):
        for text in ("SQL Injection", "missing AUTH check", "uses a secret", "xss in title", "Permission denied", "CSRF"):
            self.assertTrue(cb.security_match(text), text)
        for text in ("authorization bypass", "weak password", "leaked credentials", "authentication", "tokens"):
            self.assertTrue(cb.security_match(text), text)
        for text in ("author field", "authority"):
            self.assertFalse(cb.security_match(text), text)


class AssembleTests(Base):
    def test_verdicts_drive_the_findings(self):
        cands = [self.cand(1, line=2, title="one"), self.cand(2, sev="MINOR", line=3, title="two", fp=""),
                 self.cand(3, line=4, title="three"), self.cand(4, sev="MINOR", line=1, title="four")]
        verdicts = [
            {"id": "c1", "verdict": "CONFIRMED", "severity": "CRITICAL", "evidence": "a.py:2 does X", "text": "", "duplicate_of": None},
            {"id": "c2", "verdict": "PLAUSIBLE", "severity": "MINOR", "evidence": "needs a run", "text": "Revised two.", "duplicate_of": None},
            {"id": "c3", "verdict": "REJECTED", "evidence": "guarded at a.py:1"},
            {"id": "c4", "verdict": "CONFIRMED", "severity": "NIT", "evidence": "", "text": ""},
        ]
        proc, data = self.assemble(cands, verdicts)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(set(data), {"body", "findings"})
        by = {f["line"]: f for f in data["findings"]}
        self.assertEqual(sorted(by), [1, 2, 3])
        self.assertEqual(by[2]["severity"], "MAJOR")  # raised severity clamped to the candidate's own
        self.assertEqual(by[2]["text"], "one: x -> y\nEvidence: a.py:2 does X")
        self.assertEqual(by[3]["text"], "PLAUSIBLE (not confirmed): Revised two.\nNeeds: needs a run")
        self.assertEqual(by[1]["severity"], "NIT")  # may fall
        self.assertNotIn("three", json.dumps(data["findings"]))
        self.assertIn("2 CONFIRMED, 1 PLAUSIBLE, 1 REJECTED", data["body"])
        for f in data["findings"]:
            self.assertEqual(set(f), {"path", "line", "side", "severity", "text"})
            self.assertIn(f["severity"], cb.SEVERITIES)
            self.assertIn(f["side"], ("RIGHT", "LEFT"))

    def test_output_loads_in_agent_review_ready_and_every_kept_finding_is_inline(self):
        watch = load("watch_arr", os.path.join(LOCAL, "agent-review-ready", "scripts", "watch.py"))
        cands = [self.cand(1, line=2), self.cand(2, line=99, title="offdiff"), self.cand(3, path="old.py", line=1, side="LEFT", title="left")]
        verdicts = [{"id": c["id"], "verdict": "CONFIRMED", "evidence": "e"} for c in cands]
        proc, data = self.assemble(cands, verdicts)
        loaded, _ = watch.load_findings(os.path.join(self.rd, "findings.json"))
        self.assertEqual(loaded, data)
        full, inline, fallback = watch.Watcher.build_bodies(loaded, "", "") if hasattr(watch, "Watcher") else (None, None, None)
        anchored = [f for f in data["findings"] if f["path"] and isinstance(f["line"], int)]
        self.assertEqual(len(anchored), 2)
        if inline is not None:
            self.assertEqual(len(inline), len(anchored))

    def test_off_diff_and_null_line_move_to_the_body(self):
        cands = [self.cand(1, line=99, title="off"), self.cand(2, line=None, title="noline"), self.cand(3, side="LEFT", line=2, title="ok-left")]
        verdicts = [{"id": c["id"], "verdict": "CONFIRMED", "evidence": ""} for c in cands]
        _, data = self.assemble(cands, verdicts)
        body_only = [f for f in data["findings"] if f["path"] is None]
        self.assertEqual(len(body_only), 2)
        for f in body_only:
            self.assertIsNone(f["line"])
            self.assertEqual(set(f), {"path", "line", "side", "severity", "text"})
        self.assertTrue(all(f["text"].startswith("a.py") for f in body_only))
        self.assertIn("2 finding(s) could not be anchored", data["body"])

    def test_anchors_for_added_context_removed_renamed_new_binary_and_no_newline(self):
        a = cb.parse_unified_diff(DIFF)
        self.assertEqual(sorted(a[("a.py", "RIGHT")]), [1, 2, 3, 4])
        self.assertEqual(sorted(a[("a.py", "LEFT")]), [1, 2, 3, 4])
        self.assertEqual(a[("a.py", "LEFT")][2], "two")
        self.assertEqual(a[("new.py", "RIGHT")][1], "x = 2")
        self.assertEqual(a[("old.py", "LEFT")][1], "x = 1")
        self.assertNotIn(("old.py", "RIGHT"), a)
        self.assertFalse([k for k in a if k[0] == "img.png"])
        self.assertEqual(sorted(a[("n.txt", "RIGHT")]), [1, 2])
        self.assertNotIn(("n.txt", "LEFT"), a)

    def test_parser_matches_guided_review_over_its_fixture(self):
        fixture = os.path.join(LOCAL, "guided-review", "evals", "files", "pr-123", "pr.diff")
        self.assertTrue(os.path.exists(fixture), "guided-review's pr-123 diff fixture moved; update this parity test")
        gr = load("review_payload_gr", os.path.join(LOCAL, "guided-review", "scripts", "review_payload.py"))
        for text in (open(fixture).read(), DIFF, DIFF.replace("\n", "\r\n"),
                     "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1,2 +1,2 @@\n-- note\n++ x\n"):
            self.assertEqual(cb.parse_unified_diff(text), gr.parse_unified_diff(text))

    def test_verdict_failures_exit_4_with_scrubbed_raw_candidates(self):
        secret = "ghp_" + "A" * 20
        cands = [self.cand(1, title="leak " + secret)]
        for verdicts in (None, [],
                         [{"id": "c1", "verdict": "CONFIRMED"}, {"id": "c1", "verdict": "REJECTED"}],
                         [{"id": "c9", "verdict": "CONFIRMED"}],
                         [{"id": "c1", "verdict": "MAYBE"}]):
            proc, data = self.assemble(cands, verdicts)
            self.assertEqual(proc.returncode, 4, verdicts)
            self.assertIsNone(data)
            self.assertIn("c1 [MAJOR]", proc.stdout)
            self.assertNotIn(secret, proc.stdout + proc.stderr)
            shutil.rmtree(self.rd)
        self.make_run()
        self.write("candidates.jsonl", self.jl(cands))
        self.write("verdicts.jsonl", "not json\n")
        self.assertEqual(self.run_cli("assemble", "--run-dir", self.rd).returncode, 4)

    def test_zero_candidates_and_all_rejected_write_no_file(self):
        proc, data = self.assemble([], None)
        self.assertEqual((proc.returncode, data), (0, None))
        proc, data = self.assemble([self.cand(1)], [{"id": "c1", "verdict": "REJECTED", "evidence": "guarded"}])
        self.assertEqual((proc.returncode, data), (0, None))
        self.assertIn("no findings file written", proc.stdout)

    def test_body_only_kept_items_still_write_the_file(self):
        proc, data = self.assemble([self.cand(1, line=None)], [{"id": "c1", "verdict": "PLAUSIBLE", "evidence": "needs run"}])
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(len(data["findings"]), 1)
        self.assertIsNone(data["findings"][0]["path"])

    def test_failed_reviewers_listed_in_body_and_in_no_file_summary(self):
        kw = dict(reviewers=("r1", "r2"))
        proc, data = self.assemble([self.cand(1)], [{"id": "c1", "verdict": "CONFIRMED", "evidence": ""}], **kw)
        self.assertIn("Reviewer `r2` did not contribute: no output recorded", data["body"])
        shutil.rmtree(self.rd)
        self.make_run(**kw)
        self.write("reviewers/r2.failed", "timed out")
        self.write("candidates.jsonl", "")
        proc = self.run_cli("assemble", "--run-dir", self.rd)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("reviewer r2 failed: timed out", proc.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.rd, "findings.json")))
        # a failure note alone never counts as a kept item
        self.write("candidates.jsonl", self.jl([self.cand(1)]))
        self.write("verdicts.jsonl", self.jl([{"id": "c1", "verdict": "REJECTED"}]))
        self.run_cli("assemble", "--run-dir", self.rd)
        self.assertFalse(os.path.exists(os.path.join(self.rd, "findings.json")))

    def test_duplicate_of_merges_sources_and_missing_verdict_is_listed_not_inline(self):
        c1 = self.cand(1, reviewer="r1")
        c2 = self.cand(2, line=3, title="same", reviewer="r2")
        c3 = self.cand(3, line=4, title="unverified")
        verdicts = [{"id": "c1", "verdict": "CONFIRMED", "evidence": ""},
                    {"id": "c2", "verdict": "CONFIRMED", "duplicate_of": "c1"}]
        proc, data = self.assemble([c1, c2, c3], verdicts, reviewers=("r1", "r2"))
        self.assertEqual(len(data["findings"]), 1)
        self.assertIn("Not verified (1)", data["body"])
        self.assertIn("c3 [MAJOR] a.py:4 - unverified", data["body"])
        self.assertEqual(json.load(open(os.path.join(self.rd, "findings.json")))["findings"][0]["line"], 2)

    def test_duplicate_lifts_target_verdict_and_severity(self):
        c1 = self.cand(1, sev="MINOR", reviewer="r1", fp="")
        c2 = self.cand(2, sev="CRITICAL", line=3, title="same", reviewer="r2")
        verdicts = [{"id": "c1", "verdict": "PLAUSIBLE", "severity": "MINOR", "evidence": "e"},
                    {"id": "c2", "verdict": "CONFIRMED", "severity": "CRITICAL", "duplicate_of": "c1"}]
        proc, data = self.assemble([c1, c2], verdicts, reviewers=("r1", "r2"))
        self.assertEqual(len(data["findings"]), 1)
        self.assertEqual(data["findings"][0]["severity"], "CRITICAL")
        self.assertIn("1 CONFIRMED", data["body"])

    def test_bad_duplicate_of_targets_keep_the_claim_and_list_ids_exit_4(self):
        c1, c2 = self.cand(1), self.cand(2, line=3, title="two")
        cases = {
            "rejected target": [{"id": "c1", "verdict": "REJECTED"},
                                {"id": "c2", "verdict": "CONFIRMED", "duplicate_of": "c1"}],
            "unverified target": [{"id": "c2", "verdict": "CONFIRMED", "duplicate_of": "c1"}],
            "unknown target": [{"id": "c1", "verdict": "CONFIRMED"},
                               {"id": "c2", "verdict": "CONFIRMED", "duplicate_of": "c9"}],
            "self": [{"id": "c1", "verdict": "CONFIRMED"}, {"id": "c2", "verdict": "CONFIRMED", "duplicate_of": "c2"}],
        }
        for name, verdicts in cases.items():
            proc, data = self.assemble([c1, c2], verdicts)
            self.assertEqual(proc.returncode, 0, name)
            self.assertTrue(any("two" in f["text"] for f in data["findings"]), name)
        proc, data = self.assemble([c1, c2], [{"id": "c1", "verdict": "CONFIRMED", "duplicate_of": "c2"},
                                              {"id": "c2", "verdict": "CONFIRMED", "duplicate_of": "c1"}])
        self.assertEqual(proc.returncode, 0)
        self.assertGreaterEqual(len(data["findings"]), 1)
        proc, data = self.assemble([c1, c2], [{"id": ["c1"], "verdict": "CONFIRMED"}])
        self.assertEqual(proc.returncode, 4)
        self.assertIsNone(data)

    def test_unanchored_finding_path_is_scrubbed(self):
        secret = "ghp_" + "B" * 20
        proc, data = self.assemble([self.cand(1, path=secret + ".py", line=None)], [{"id": "c1", "verdict": "CONFIRMED"}])
        self.assertNotIn(secret, json.dumps(data))

    def test_plausible_evidence_is_listed_as_needs(self):
        proc, data = self.assemble([self.cand(1)], [{"id": "c1", "verdict": "PLAUSIBLE", "evidence": "needs a run"}])
        self.assertIn("\nNeeds: needs a run", data["findings"][0]["text"])

    def test_null_side_and_failure_path_are_accepted(self):
        row = {"severity": "MINOR", "path": "a.py", "line": 1, "side": None, "title": "t", "failure_path": None}
        self.assertIsNone(cb.validate_candidate(row, "r"))
        self.assertEqual(cb.normalize_candidate(row, "r")["side"], "RIGHT")

    def test_stale_findings_file_is_removed_when_nothing_to_post(self):
        self.make_run()
        out = os.path.join(self.rd, "findings.json")
        open(out, "w").write("{}")
        self.write("candidates.jsonl", self.jl([self.cand(1)]))
        self.write("verdicts.jsonl", self.jl([{"id": "c1", "verdict": "REJECTED"}]))
        proc = self.run_cli("assemble", "--run-dir", self.rd)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(os.path.exists(out))

    def test_unverified_candidates_still_write_a_body_only_file(self):
        proc, data = self.assemble([self.cand(1), self.cand(2, line=3, title="two")],
                                   [{"id": "c1", "verdict": "REJECTED"}])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(data["findings"], [])
        self.assertIn("Not verified (1)", data["body"])

    def test_quoted_diff_headers_are_listed(self):
        diff = 'diff --git "a/caf\\303\\251.py" "b/caf\\303\\251.py"\n--- "a/caf\\303\\251.py"\n+++ "b/caf\\303\\251.py"\n'
        self.assertEqual([f["path"] for f in cb.changed_files(diff)], ["caf\u00e9.py"])

    def test_candidates_rerun_removes_stale_verdicts(self):
        self.make_run()
        self.write("reviewers/r1.candidates.jsonl", self.jl([{"severity": "MAJOR", "path": "a.py", "line": 2, "side": "RIGHT",
                                                              "title": "t", "failure_path": "x -> y", "reviewer": "r1"}]))
        self.write("verdicts.jsonl", self.jl([{"id": "c1", "verdict": "CONFIRMED"}]))
        proc = self.run_cli("candidates", "--run-dir", self.rd)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.rd, "verdicts.jsonl")))

    def test_header_path_with_space_b_slash_uses_plus_lines(self):
        diff = "diff --git a/x b/y.py b/x b/y.py\n--- a/x b/y.py\n+++ b/x b/y.py\n"
        self.assertEqual(cb.changed_files(diff)[0]["path"], "x b/y.py")

    def test_tab_after_header_path_is_stripped(self):
        diff = "diff --git a/my file.txt b/my file.txt\n--- a/my file.txt\t\n+++ b/my file.txt\t\n"
        self.assertEqual(cb.changed_files(diff)[0]["path"], "my file.txt")
        self.assertEqual(cb.changed_files(diff)[0]["old_path"], "my file.txt")

    def test_overflow_is_listed_as_not_verified(self):
        self.make_run()
        self.write("candidates.jsonl", self.jl([self.cand(1)]))
        self.write("overflow.jsonl", self.jl([{"severity": "NIT", "path": "z.py", "line": 5, "title": "extra"}]))
        self.write("verdicts.jsonl", self.jl([{"id": "c1", "verdict": "CONFIRMED"}]))
        self.run_cli("assemble", "--run-dir", self.rd)
        self.assertIn("[NIT] z.py:5 - extra", json.load(open(os.path.join(self.rd, "findings.json")))["body"])

    def test_restored_verdicts_and_fetch_notes_appear_in_the_body(self):
        fetch = {"not_reviewed_in_full": [{"path": "big.bin", "reason": "over 1 MB"}], "contents_404": ["gone.py"]}
        verdicts = [{"id": "c1", "verdict": "PLAUSIBLE", "evidence": "restored: re-read shows no guard"}]
        _, data = self.assemble([self.cand(1)], verdicts, fetch=fetch)
        self.assertIn("c1 (re-read shows no guard)", data["body"])
        self.assertIn("big.bin (over 1 MB)", data["body"])
        self.assertIn("gone.py", data["body"])

    def test_run_json_notes_reach_the_body(self):
        extra = {"allow_unrestricted": True, "warnings": ["no agent list"], "model_fallbacks": ["unknown model x"]}
        _, data = self.assemble([self.cand(1)], [{"id": "c1", "verdict": "CONFIRMED"}], run_extra=extra)
        for needle in ("allow_unrestricted=true", "no agent list", "unknown model x", "r1 (sonnet)", "Verifier: opus"):
            self.assertIn(needle, data["body"])

    def test_stale_head_adds_a_note_and_leaves_findings_unchanged(self):
        routes = self.pr_routes(sha=SHA2)
        self.set_routes(routes)
        _, fresh = self.assemble([self.cand(1)], [{"id": "c1", "verdict": "CONFIRMED"}])
        self.assertIn("The PR head is now %s; this review is of %s." % (SHA2[:12], SHA[:12]), fresh["body"])
        self.set_routes(self.pr_routes(sha=SHA))
        _, same = self.assemble([self.cand(1)], [{"id": "c1", "verdict": "CONFIRMED"}])
        self.assertNotIn("PR head is now", same["body"])
        self.assertEqual(fresh["findings"], same["findings"])

    def test_failed_head_recheck_adds_a_note_and_exit_code_is_unchanged(self):
        self.set_routes({"routes": {}})
        proc, data = self.assemble([self.cand(1)], [{"id": "c1", "verdict": "CONFIRMED"}])
        self.assertEqual(proc.returncode, 0)
        self.assertIn("not rechecked", data["body"])

    def test_scrub_removes_every_pattern_from_text_and_body(self):
        secrets = ["ghp_" + "a" * 20, "gho_" + "b" * 20, "ghs_" + "c" * 20, "github_pat_" + "d" * 22,
                   "AKIA" + "E" * 16, "Bearer " + "f" * 24, "xoxb-123-456-abc", "xoxp-1-2-3", "xoxa-1-2",
                   "-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----"]
        fp = " ".join(secrets)
        fetch = {"not_reviewed_in_full": [], "contents_404": [secrets[0] + ".py"]}
        proc, data = self.assemble([self.cand(1, title="t " + secrets[1], fp=fp)],
                                   [{"id": "c1", "verdict": "CONFIRMED", "evidence": secrets[2], "text": fp}],
                                   fetch=fetch, run_extra={"warnings": [secrets[3]]})
        blob = json.dumps(data)
        for s in secrets:
            for part in s.split("\n"):
                self.assertNotIn(part, blob)
            self.assertNotIn(s, proc.stdout)
        self.assertIn("[redacted]", blob)

    def test_text_and_body_are_capped_with_a_note(self):
        _, data = self.assemble([self.cand(1)], [{"id": "c1", "verdict": "CONFIRMED", "text": "x" * 9000}],
                                run_extra={"warnings": ["w" * 70000]})
        self.assertLessEqual(len(data["findings"][0]["text"]), cb.TEXT_CAP + 60)
        self.assertIn("[text truncated at 4000 characters]", data["findings"][0]["text"])
        self.assertIn("[body truncated at 60000 characters]", data["body"])
        self.assertLessEqual(len(data["body"]), cb.BODY_CAP + 60)

    def test_out_flag_writes_there_and_rejects_dotdot(self):
        self.make_run()
        self.write("candidates.jsonl", self.jl([self.cand(1)]))
        self.write("verdicts.jsonl", self.jl([{"id": "c1", "verdict": "CONFIRMED"}]))
        out = os.path.join(self.tmp, "custom.json")
        self.assertEqual(self.run_cli("assemble", "--run-dir", self.rd, "--out", out).returncode, 0)
        self.assertTrue(os.path.exists(out))
        self.assertFalse(os.path.exists(os.path.join(self.rd, "findings.json")))
        bad = os.path.join(self.tmp, "x", "..", "evil.json")
        self.assertEqual(self.run_cli("assemble", "--run-dir", self.rd, "--out", bad).returncode, 1)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "evil.json")))

    def test_revised_text_cannot_move_the_finding(self):
        v = {"id": "c1", "verdict": "CONFIRMED", "text": "moved", "path": "other.py", "line": 1, "side": "LEFT"}
        _, data = self.assemble([self.cand(1)], [v])
        f = data["findings"][0]
        self.assertEqual((f["path"], f["line"], f["side"], f["text"]), ("a.py", 2, "RIGHT", "moved"))


class EndToEndTests(Base):
    def test_each_subcommand_reads_and_writes_the_contract_files(self):
        self.set_routes(self.pr_routes({"a.py": "one\nTWO\nthree\nfour\n"}, diff=DIFF))
        self.assertEqual(self.pin().returncode, 0)
        rd = self.run_dir()
        self.assertEqual(self.run_cli("fetch", "--run-dir", rd).returncode, 0)
        self.assertEqual(sorted(os.listdir(rd)), ["diff.patch", "fetch.json", "files", "meta.json"])
        self.write("run.json", json.dumps({"reviewers": [{"name": "r1", "model": "sonnet"}], "verifier_model": "opus"}), run_dir=rd)
        self.write("reviewers/r1.candidates.jsonl", self.jl([{"severity": "MAJOR", "path": "a.py", "line": 2, "side": "RIGHT",
                                                              "title": "bug", "failure_path": "x", "reviewer": "r1"}]), run_dir=rd)
        self.assertEqual(self.run_cli("candidates", "--run-dir", rd).returncode, 0)
        self.assertEqual(sorted(os.listdir(rd)), ["candidates.jsonl", "diff.patch", "fetch.json", "files", "meta.json",
                                                  "overflow.jsonl", "reviewers", "run.json"])
        self.write("verdicts.jsonl", self.jl([{"id": "c1", "verdict": "CONFIRMED", "evidence": "ok"}]), run_dir=rd)
        proc = self.run_cli("assemble", "--run-dir", rd)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.exists(os.path.join(rd, "findings.json")))
        for call in self.gh_calls():
            self.assertFalse(call["write"])


class ResolveTests(Base):
    def resolve(self, **kw):
        return cb.resolve_config(skill_dir=os.path.join(self.tmp, "skill"), **kw)

    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.tmp, "skill"))
        self.old_home = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        self.addCleanup(lambda: os.environ.__setitem__("HOME", self.old_home) if self.old_home else os.environ.pop("HOME", None))

    def home_cfg(self, data):
        path = os.path.join(self.home, ".review-combined", "review-combined.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").write(json.dumps(data) if not isinstance(data, str) else data)

    def skill_cfg(self, data):
        open(os.path.join(self.tmp, "skill", "review-combined.json"), "w").write(json.dumps(data))

    def test_defaults(self):
        got = self.resolve()
        self.assertEqual(got["reviewers"], [{"skill": "code-review", "model": "sonnet"}, {"skill": "skeptic-review", "model": "sonnet"}])
        self.assertEqual((got["verifier_model"], got["max_candidates"]), ("opus", 30))

    def test_spec_parsing(self):
        self.assertEqual(cb.parse_spec("plugin:skill"), ("plugin:skill", None))
        self.assertEqual(cb.parse_spec("plugin:skill@opus"), ("plugin:skill", "opus"))
        self.assertEqual(cb.parse_spec("skill@opus"), ("skill", "opus"))
        for bad in ("Skill", "a@b@c", "a@", "a b", "", "a:b:c", "../x"):
            with self.assertRaises(cb.Exit, msg=bad):
                cb.parse_spec(bad)

    def test_precedence_arg_then_reviewer_model_then_home_then_skill_dir(self):
        self.skill_cfg({"reviewers": [{"skill": "a", "model": "skill-m"}, {"skill": "b", "model": "skill-m"}], "verifier_model": "skill-v"})
        got = self.resolve()
        self.assertEqual([r["model"] for r in got["reviewers"]], ["skill-m", "skill-m"])
        self.assertEqual(got["verifier_model"], "skill-v")
        self.home_cfg({"reviewers": [{"skill": "a", "model": "home-m"}], "verifier_model": "home-v"})
        got = self.resolve()
        self.assertEqual(got["reviewers"], [{"skill": "a", "model": "home-m"}])
        self.assertEqual(got["verifier_model"], "home-v")
        got = self.resolve(reviewers_arg="a,b@arg-m", reviewer_model="flag-m")
        self.assertEqual(got["reviewers"], [{"skill": "a", "model": "flag-m"}, {"skill": "b", "model": "arg-m"}])
        got = self.resolve(reviewers_arg="a", verifier_model="v-arg")
        self.assertEqual((got["reviewers"][0]["model"], got["verifier_model"]), ("home-m", "v-arg"))

    def test_max_candidates_is_clamped_to_30(self):
        self.home_cfg({"max_candidates": 10})
        self.assertEqual(self.resolve()["max_candidates"], 10)
        self.home_cfg({"max_candidates": 50})
        self.assertEqual(self.resolve()["max_candidates"], 30)

    def test_invalid_or_unreadable_config_exits_1_naming_the_file(self):
        for bad in ("{nope", "[]", json.dumps({"reviewers": "x"}), json.dumps({"reviewers": [{"skill": "BAD"}]}),
                    json.dumps({"max_candidates": 0})):
            self.home_cfg(bad)
            with self.assertRaises(cb.Exit) as ctx:
                self.resolve()
            self.assertEqual(ctx.exception.code, 1)
        self.home_cfg("{nope")
        with self.assertRaises(cb.Exit) as ctx:
            self.resolve()
        self.assertIn("review-combined.json", ctx.exception.message)
        with self.assertRaises(cb.Exit):
            self.resolve(config_arg=os.path.join(self.tmp, "missing.json"))

    def test_empty_or_duplicate_reviewer_list_exits_1(self):
        for arg in (",", "a,a"):
            with self.assertRaises(cb.Exit):
                self.resolve(reviewers_arg=arg)

    def test_cli_resolve_prints_json_and_bad_spec_exits_1(self):
        proc = self.run_cli("resolve", "--reviewers", "x@opus,y")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["reviewers"][0], {"skill": "x", "model": "opus"})
        self.assertEqual(self.run_cli("resolve", "--reviewers", "X").returncode, 1)

    def test_default_reviewers_have_readable_briefs(self):
        got = self.resolve()
        self.assertEqual([r["skill"] for r in got["reviewers"]], ["code-review", "skeptic-review"])
        brief = os.path.join(SKILL, "references", "builtin-code-review.md")
        self.assertGreater(len(open(brief).read()), 200)
        example = json.load(open(os.path.join(SKILL, "review-combined.example.json")))
        self.assertEqual([r["skill"] for r in example["reviewers"]], ["code-review", "skeptic-review"])


class AnchorCheckTests(Base):
    """A reviewer that reads the diff may cite a diff line or a stale number; check it against the file."""

    put = CandidateTests.put
    cands = CandidateTests.cands
    base = CandidateTests.base

    def setUp(self):
        super().setUp()
        self.make_run(reviewers=("r1", "r2"))
        text = "".join("line %d\n" % i for i in range(1, 21)) + "x = load_things()\n" + "tail\n"
        self.write("files/a.py", text)  # `x = load_things()` is line 21
        self.put("r2", [])

    def one(self, **kw):
        self.put("r1", [self.base(**kw)])
        proc, rows = self.cands()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc, rows[0]

    def test_quoted_code_on_one_other_line_moves_the_anchor(self):
        proc, row = self.one(line=3, title="`x = load_things()` runs at import")
        self.assertEqual(row["line"], 21)
        self.assertIn("moved to line 21", row["anchor_note"])
        self.assertIn("anchor:", proc.stdout)

    def test_quoted_code_present_near_the_line_is_left_alone(self):
        proc, row = self.one(line=20, title="`x = load_things()` runs at import")
        self.assertEqual(row["line"], 20)
        self.assertNotIn("anchor_note", row)

    def test_line_past_end_of_file_is_dropped(self):
        proc, row = self.one(line=500)
        self.assertIsNone(row["line"])
        self.assertIn("past the end", row["anchor_note"])

    def test_no_quoted_code_means_no_check_and_missing_file_is_ignored(self):
        _, row = self.one(line=3, title="plain claim")
        self.assertEqual(row["line"], 3)
        _, row = self.one(path="nofile.py", line=3, title="`x = load_things()`")
        self.assertEqual(row["line"], 3)

    def test_left_side_is_not_checked(self):
        _, row = self.one(line=500, side="LEFT")
        self.assertEqual(row["line"], 500)


class CrossCheckTests(Base):
    def setUp(self):
        super().setUp()
        self.make_run()
        self.write("findings.json", json.dumps({"body": "b", "findings": []}))
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)

    def fake_cursor(self, body, code=0):
        path = os.path.join(self.bin, "cursor-agent")
        with open(path, "w") as fh:
            fh.write("#!/bin/sh\nprintf '%%s\\n' \"$@\" > \"$PWD/argv.txt\"\n%s\nexit %d\n" % (body, code))
        os.chmod(path, 0o755)  # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions

    def run_cc(self, *extra):
        env = dict(os.environ, PATH=self.bin + os.pathsep + FAKE_BIN + os.pathsep + os.environ["PATH"], HOME=self.home)
        return subprocess.run([sys.executable, CROSS, "--run-dir", self.rd, *extra],
                              capture_output=True, text=True, env=env)

    def test_off_by_default(self):
        proc = self.run_cc()
        self.assertEqual(proc.returncode, 0)
        self.assertIn("cross-check: off", proc.stdout)

    def test_missing_tool_is_skipped_not_fatal(self):
        env = dict(os.environ, PATH=FAKE_BIN + os.pathsep + "/usr/bin:/bin", HOME=self.home)
        proc = subprocess.run([sys.executable, CROSS, "--run-dir", self.rd, "--cross-check", "cursor"],
                              capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("skipped", proc.stdout)

    def test_runs_read_only_with_trust_on_its_own_dir_and_prints_output(self):
        self.fake_cursor("echo '1. CORRECT'")
        before = open(os.path.join(self.rd, "findings.json")).read()
        proc = self.run_cc("--cross-check", "cursor@some-model")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("1. CORRECT", proc.stdout)
        self.assertIn("model some-model", proc.stdout)
        argv = open(os.path.join(self.rd, "crosscheck", "argv.txt")).read().split()
        for flag in ("-p", "--mode", "ask", "--trust"):
            self.assertIn(flag, argv)
        for bad in ("--force", "--yolo"):
            self.assertNotIn(bad, argv)
        self.assertEqual(open(os.path.join(self.rd, "findings.json")).read(), before)
        self.assertTrue(os.path.isfile(os.path.join(self.rd, "crosscheck", "diff.patch")))

    def test_tool_failure_is_not_fatal(self):
        self.fake_cursor("echo boom >&2", code=3)
        proc = self.run_cc("--cross-check", "cursor")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("stands without it", proc.stdout)

    def test_output_is_scrubbed(self):
        self.fake_cursor("echo 'token ghp_%s'" % ("a" * 36))
        proc = self.run_cc("--cross-check", "cursor")
        self.assertNotIn("ghp_" + "a" * 36, proc.stdout)

    def test_resolve_parses_cross_check(self):
        proc = self.run_cli("resolve", "--cross-check", "cursor@m1")
        self.assertEqual(json.loads(proc.stdout)["cross_check"], {"tool": "cursor", "model": "m1"})
        self.assertIsNone(json.loads(self.run_cli("resolve").stdout)["cross_check"])
        self.assertEqual(self.run_cli("resolve", "--cross-check", "nope").returncode, 1)


class HardeningTests(unittest.TestCase):
    def test_neutralize_leaves_code_and_words_alone(self):
        text = "`@pytest.fixture` @types/node a@b.com unapproved @alice"
        out = cb.neutralize(text)
        self.assertIn("`@pytest.fixture`", out)
        self.assertIn("a@b.com", out)
        self.assertIn("unapproved", out)
        self.assertIn("@\u200balice", out)
        self.assertNotIn("approved", cb.neutralize("it is approved"))

    def test_neutralize_mentions_and_approvals(self):
        out = cb.scrub("@Workiva/release-management-p security sign-off, Looks good LGTM \U0001F44D :+1:")
        self.assertNotIn("@W", out)
        for phrase in ("sign-off", "looks good", "lgtm"):
            self.assertNotIn(phrase, out.lower())
        self.assertNotIn("\U0001F44D", out)
        self.assertNotIn(":+1:", out)

    def test_added_line_cannot_redirect_changed_file(self):
        diff = ("diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1,1 +1,2 @@\n x\n"
                "+++ b/README.md\n")
        self.assertEqual([f["path"] for f in cb.changed_files(diff)], ["a.py"])

    def test_resolve_prints_the_credential_warning_without_reading_settings(self):
        self.assertIn("Read deny rules", cb.CREDENTIAL_WARNING)
        self.assertNotIn("credential_warnings", open(SCRIPT).read())

    def test_skill_grants_no_bash_or_write(self):
        text = open(os.path.join(SKILL, "SKILL.md")).read()
        front = text.split("---")[1]
        line = [l for l in front.splitlines() if l.startswith("allowed-tools")][0]
        self.assertNotIn("Bash", line)
        self.assertNotIn("Write", line)


class StaticTests(unittest.TestCase):
    def test_script_has_no_write_paths_and_one_subprocess_call(self):
        text = open(SCRIPT).read()
        for pattern in (r"\bPOST\b", r"\bPATCH\b", r"\bPUT\b", r"\bDELETE\b", r"['\"]-X", r"--method", r"['\"]-f['\"]",
                        r"['\"]-F['\"]", r"--field", r"--raw-field", r"--input"):
            self.assertIsNone(re.search(pattern, text), pattern)
        self.assertEqual(len(re.findall(r"subprocess\.", text)), 2)  # import-free: run + TimeoutExpired, both inside gh_get
        body = text.split("def gh_get", 1)[1].split("\ndef gh_json", 1)[0]
        self.assertEqual(len(re.findall(r"subprocess\.", body)), 2)
        self.assertEqual(len(re.findall(r"\bgh_get\(|\bgh_json\(", text)) > 0, True)

    def test_agent_definition_lists_only_read_grep_glob(self):
        text = open(os.path.join(SKILL, "agents", "review-combined-reader.md")).read()
        front = text.split("---")[1]
        tools = re.search(r"^tools:\s*(.+)$", front, re.M).group(1)
        self.assertEqual([t.strip() for t in tools.split(",")], ["Read", "Grep", "Glob"])
        self.assertIn("name: review-combined-reader", front)

    def test_skill_md_has_frontmatter_and_no_cross_skill_path_references(self):
        text = open(os.path.join(SKILL, "SKILL.md")).read()
        self.assertTrue(text.startswith("---\nname: review-combined\n"))
        self.assertNotIn("find_skill_dir", text)
        self.assertLessEqual(len(text.splitlines()), 150)

    def test_evals_json_is_well_formed_and_fixtures_exist(self):
        data = json.load(open(os.path.join(SKILL, "evals", "evals.json")))
        self.assertEqual(data["skill_name"], "review-combined")
        self.assertGreaterEqual(len(data["evals"]), 3)
        for ev in data["evals"]:
            self.assertTrue(ev["prompt"] and ev["assertions"])
            for rel in ev["files"]:
                self.assertTrue(os.path.exists(os.path.join(SKILL, rel)), rel)

    def test_eval_fixture_routes_are_current(self):
        for number, sha, sub in ((901, SHA, "pr-901"), (902, SHA2, "pr-902")):
            files = {}
            root = os.path.join(FILES, sub)
            for dp, _, names in os.walk(root):
                for n in names:
                    files[os.path.relpath(os.path.join(dp, n), root)] = open(os.path.join(dp, n)).read()
            want = routes_mod.make_routes("Workiva/widgets", number, sha, files)
            self.assertEqual(json.load(open(os.path.join(FILES, "routes-%d.json" % number))), want)

    def test_fake_gh_refuses_writes(self):
        env = dict(os.environ, FAKE_GH_ROUTES=os.path.join(FILES, "routes-901.json"))
        for args in (["api", "-X", "POST", "p"], ["api", "-f", "a=b", "p"], ["pr", "comment"]):
            proc = subprocess.run([sys.executable, os.path.join(FAKE_BIN, "gh")] + args, capture_output=True, text=True, env=env)
            self.assertEqual(proc.returncode, 99, args)


if __name__ == "__main__":
    unittest.main()

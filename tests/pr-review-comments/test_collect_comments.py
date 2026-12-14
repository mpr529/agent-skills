"""Offline tests for collect_comments.py (no network, no gh).
Run: python3 -m unittest discover -s tests/pr-review-comments -v   (from the repo root)
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(HERE)), "skills", "devex",
                       "local-development", "pr-review-comments", "scripts")
sys.path.insert(0, SCRIPTS)
import collect_comments as cc  # noqa: E402


def user(login, bot=False):
    return {"login": login, "__typename": "Bot" if bot else "User"}


def comment(n, login, body, bot=False):
    return {"id": f"C{n}", "databaseId": n, "body": body, "url": f"https://x/{n}",
            "path": "a.py", "line": 3, "author": user(login, bot)}


def thread(tid, comments, resolved=False, outdated=False, total=None):
    return {"id": tid, "isResolved": resolved, "isOutdated": outdated, "path": "a.py", "line": 3,
            "comments": {"totalCount": total or len(comments), "nodes": comments}}


def conn(nodes, nxt=None):
    return {"pageInfo": {"hasNextPage": nxt is not None, "endCursor": nxt}, "nodes": nodes}


def response(threads=(), comments=(), reviews=(), nxt=(None, None, None)):
    return {"data": {"viewer": {"login": "me"}, "repository": {"pullRequest": {
        "author": user("author"),
        "reviewThreads": conn(list(threads), nxt[0]),
        "comments": conn(list(comments), nxt[1]),
        "reviews": conn(list(reviews), nxt[2])}}}}


def collect(resp):
    return cc.bucket(cc.normalize_file(resp))


class BucketTests(unittest.TestCase):
    def test_bucketing(self):
        resp = response(
            threads=[
                thread("T1", [comment(1, "rev", "fix this")]),
                thread("T2", [comment(2, "rev", "old")], resolved=True),
                thread("T3", [comment(3, "rev", "stale")], outdated=True),
                thread("T4", [comment(4, "rev", "q"), comment(5, "author", "done")]),
            ],
            comments=[comment(6, "rev", "general"), comment(7, "ci[bot]", "report", bot=True)],
            reviews=[{"id": "R1", "databaseId": 8, "body": "overall", "url": "u", "state": "COMMENTED",
                      "author": user("rev")}])
        b = collect(resp)
        self.assertEqual([i["id"] for i in b["open_threads"]], ["T1"])
        self.assertEqual([i["id"] for i in b["resolved"]], ["T2"])
        self.assertEqual([i["id"] for i in b["outdated"]], ["T3"])
        self.assertEqual([i["id"] for i in b["answered"]], ["T4"])
        self.assertEqual([i["id"] for i in b["top_level_comments"]], ["C6"])
        self.assertEqual([i["id"] for i in b["bot_status"]], ["C7"])
        self.assertEqual([i["id"] for i in b["review_bodies"]], ["R1"])
        self.assertEqual(b["open_threads"][0]["databaseId"], 1)

    def test_reviewer_reply_after_author_reply_stays_open(self):
        t = thread("T", [comment(1, "rev", "a"), comment(2, "author", "fixed"), comment(3, "rev", "still wrong")])
        b = collect(response(threads=[t]))
        self.assertEqual([i["id"] for i in b["open_threads"]], ["T"])
        self.assertEqual(b["answered"], [])

    def test_will_fix_later_is_answered_with_excerpt(self):
        t = thread("T", [comment(1, "rev", "a"), comment(2, "author", "will fix later")])
        b = collect(response(threads=[t]))
        self.assertEqual(len(b["answered"]), 1)
        self.assertEqual(b["answered"][0]["lastReply"], {"author": "author", "excerpt": "will fix later"})

    def test_viewer_reply_counts_as_answered(self):
        t = thread("T", [comment(1, "rev", "a"), comment(2, "me", "ack")])
        self.assertEqual(len(collect(response(threads=[t]))["answered"]), 1)

    def test_deleted_accounts_do_not_match(self):
        t = thread("T", [comment(1, "rev", "a"), {**comment(2, "x", "late"), "author": None}])
        resp = response(threads=[t])
        resp["data"]["repository"]["pullRequest"]["author"] = None
        b = collect(resp)
        self.assertEqual([i["id"] for i in b["open_threads"]], ["T"])

    def test_outdated_thread_falls_back_to_original_line(self):
        t = thread("T", [{**comment(1, "rev", "a"), "line": None}], outdated=True)
        t.update(line=None, originalLine=7)
        self.assertEqual(collect(response(threads=[t]))["outdated"][0]["line"], 7)

    def test_bot_detection(self):
        self.assertTrue(cc.is_bot({"login": "copilot", "__typename": "Bot"}))
        self.assertTrue(cc.is_bot({"login": "coderabbitai[bot]", "__typename": "User"}))
        self.assertFalse(cc.is_bot({"login": "alice", "__typename": "User"}))
        b = collect(response(threads=[thread("T", [comment(1, "copilot", "nit", bot=True)])]))
        self.assertTrue(b["open_threads"][0]["isBot"])

    def test_truncated_thread_never_answered(self):
        t = thread("T", [comment(1, "rev", "a"), comment(2, "author", "ok")], total=150)
        b = collect(response(threads=[t]))
        self.assertTrue(b["open_threads"][0]["truncated"])
        self.assertEqual(b["answered"], [])

    def test_review_bodies_flag_author_and_skip_pending(self):
        revs = [{"id": "R1", "databaseId": 1, "body": "self note", "url": "u", "state": "COMMENTED",
                 "author": user("author")},
                {"id": "R2", "databaseId": 2, "body": "draft", "url": "u", "state": "PENDING",
                 "author": user("rev")}]
        b = collect(response(reviews=revs))
        self.assertEqual([(r["id"], r["isMine"]) for r in b["review_bodies"]], [("R1", True)])

    def test_viewer_comments_are_mine_and_ghosts_are_not(self):
        cs = [comment(1, "me", "summary"), {**comment(2, "x", "old"), "author": None}]
        resp = response(comments=cs)
        resp["data"]["repository"]["pullRequest"]["author"] = None
        b = collect(resp)
        self.assertEqual([(c["id"], c["isMine"]) for c in b["top_level_comments"]],
                         [("C1", True), ("C2", False)])

    def test_minimized_and_dismissed_skipped(self):
        hidden = {**comment(1, "rev", "spam"), "isMinimized": True}
        revs = [{"id": "R1", "databaseId": 1, "body": "stale", "url": "u", "state": "DISMISSED",
                 "author": user("rev")}]
        b = collect(response(threads=[thread("T1", [hidden])], comments=[hidden], reviews=revs))
        self.assertEqual((b["open_threads"], b["top_level_comments"], b["review_bodies"]), ([], [], []))

    def test_minimized_root_keeps_visible_replies(self):
        hidden = {**comment(1, "rev", "off topic"), "isMinimized": True}
        b = collect(response(threads=[thread("T1", [hidden, comment(2, "rev2", "real bug")])]))
        self.assertEqual([(t["id"], t["body"]) for t in b["open_threads"]], [("T1", "real bug")])

    def test_author_self_note_thread_is_mine(self):
        b = collect(response(threads=[thread("T1", [comment(1, "author", "TODO")])]))
        self.assertTrue(b["open_threads"][0]["isMine"])

    def test_empty_review_bodies_dropped(self):
        revs = [{"id": f"R{i}", "databaseId": i, "body": body, "url": "u", "state": "COMMENTED",
                 "author": user("rev")} for i, body in enumerate(["", "  \n", None, "real"])]
        b = collect(response(reviews=revs))
        self.assertEqual([r["body"] for r in b["review_bodies"]], ["real"])

    def test_empty_changes_requested_review_kept(self):
        revs = [{"id": "R1", "databaseId": 1, "body": "", "url": "u", "state": "CHANGES_REQUESTED",
                 "author": user("rev")},
                {"id": "R2", "databaseId": 2, "body": "", "url": "u", "state": "APPROVED",
                 "author": user("rev")}]
        b = collect(response(reviews=revs))
        self.assertEqual([r["id"] for r in b["review_bodies"]], ["R1"])

    def test_open_thread_with_reply_carries_last_reply(self):
        b = collect(response(threads=[thread("T1", [comment(1, "rev", "a"), comment(2, "author", "ok"),
                                                    comment(3, "rev", "still broken")])]))
        t = b["open_threads"][0]
        self.assertEqual(t["lastReply"], {"author": "rev", "excerpt": "still broken"})
        b = collect(response(threads=[thread("T2", [comment(1, "rev", "a")])]))
        self.assertNotIn("lastReply", b["open_threads"][0])


def snap(resp):
    return {"buckets": collect(resp)}


class ContentsPathTests(unittest.TestCase):
    def test_hostile_path_encoded(self):
        self.assertEqual(cc.contents_path("src/$(touch x) a?b#c.py"),
                         "src/%24%28touch%20x%29%20a%3Fb%23c.py")

    def test_metacharacters_match_safe_charset(self):
        for p in ("a;b", "a`b`", "a'b\"c", "a&b", "a\nb", "a|b>c", "d/é/x"):
            self.assertRegex(cc.contents_path(p), r"^[A-Za-z0-9._~/%-]+$", p)

    def test_unsafe_segments_give_none(self):
        for p in ("", None, "/abs", "a//b", "a/./b", "../x", "a/..", "a/"):
            self.assertIsNone(cc.contents_path(p), p)

    def test_thread_item_carries_contents_path(self):
        t = thread("T1", [comment(1, "rev", "x")])
        t["path"] = "a b.py"
        it = collect(response(threads=[t]))["open_threads"][0]
        self.assertEqual(it["contentsPath"], "a%20b.py")

    def test_skill_template_runs_safely_in_shell(self):
        skill = os.path.join(os.path.dirname(SCRIPTS), "SKILL.md")
        with open(skill) as f:
            text = f.read()
        m = re.search(r"exactly `(gh api -X GET '[^']*' -f ref=<headRefOid>)`", text)
        self.assertIsNotNone(m, "Step 0.3 template not found in SKILL.md")
        oid = "5e21e9c9661ce637f0a888ad4a2bb52fc63d9e20"
        with tempfile.TemporaryDirectory() as d:
            canary = os.path.join(d, "canary")
            raw = 'src/$(touch "%s") a b?x=1#f.py' % canary
            cmd = (m.group(1).replace("<headRepository.nameWithOwner>", "forker/widgets")
                   .replace("<contentsPath>", cc.contents_path(raw)))
            cmd = cmd.replace("<headRefOid>", oid)
            # A shell function named gh stands in for the CLI, so no executable file is needed.
            stub = 'gh() { for a in "$@"; do printf "%s\\n" "$a"; done > "$ARGV_OUT"; }; '
            env = dict(os.environ, ARGV_OUT=os.path.join(d, "argv"))
            subprocess.run(["bash", "-c", stub + cmd], env=env, check=True)
            self.assertFalse(os.path.exists(canary))
            with open(env["ARGV_OUT"]) as f:
                argv = f.read().split("\n")[:-1]
            self.assertEqual(len(argv), 6, argv)
            self.assertEqual(argv[:3], ["api", "-X", "GET"])
            self.assertTrue(argv[3].startswith("repos/forker/widgets/contents/src/%24%28touch"))
            self.assertEqual(argv[4:], ["-f", "ref=" + oid])


class LastCommentIdTests(unittest.TestCase):
    def test_last_comment_id_includes_minimized(self):
        hidden = comment(3, "rev", "gone")
        hidden["isMinimized"] = True
        it = collect(response(threads=[thread("T1", [comment(1, "rev", "a"), hidden])]))["open_threads"][0]
        self.assertEqual(it["lastCommentId"], 3)
        self.assertEqual(it["commentCount"], 2)


def dump(obj, path):
    with open(path, "w") as f:
        json.dump(obj, f)


class CompareTests(unittest.TestCase):
    base = staticmethod(lambda: [thread("T1", [comment(1, "rev", "a")]),
                                 thread("T2", [comment(2, "rev", "b")])])

    def changed(self, before, after):
        return cc.compare(snap(before), snap(after))

    def test_unchanged_is_empty(self):
        r = response(threads=self.base())
        self.assertEqual(self.changed(r, response(threads=self.base())), [])

    def test_reviewer_and_author_replies_are_new_comment(self):
        for who in ("rev", "author", "me"):
            after = self.base()
            after[0] = thread("T1", [comment(1, "rev", "a"), comment(9, who, "more")])
            self.assertEqual(self.changed(response(threads=self.base()), response(threads=after)),
                             [{"id": "T1", "reason": "new_comment"}], who)

    def test_resolved_and_missing(self):
        after = [thread("T1", [comment(1, "rev", "a")], resolved=True)]
        self.assertEqual(self.changed(response(threads=self.base()), response(threads=after)),
                         [{"id": "T1", "reason": "resolved"}, {"id": "T2", "reason": "missing"}])

    def test_same_count_different_last_id(self):
        after = [thread("T1", [comment(7, "rev", "a")]), thread("T2", [comment(2, "rev", "b")])]
        self.assertEqual(self.changed(response(threads=self.base()), response(threads=after)),
                         [{"id": "T1", "reason": "new_comment"}])

    def test_thread_moving_bucket_without_new_comment_is_unchanged(self):
        after = self.base()
        after[0] = thread("T1", [comment(1, "rev", "a")], outdated=True)
        self.assertEqual(self.changed(response(threads=self.base()), response(threads=after)), [])

    def test_new_top_level_non_mine_listed_own_ignored(self):
        before = response(threads=self.base())
        theirs = response(threads=self.base(), comments=[comment(20, "rev", "also")])
        self.assertEqual(self.changed(before, theirs), [{"id": "top-level", "reason": "new_top_level"}])
        mine = response(threads=self.base(), comments=[comment(21, "me", "mine")])
        self.assertEqual(self.changed(before, mine), [])

    def test_new_thread_and_empty_changes_requested_review(self):
        before = response(threads=self.base())
        after = self.base() + [thread("T3", [comment(3, "rev", "new")])]
        self.assertEqual(self.changed(before, response(threads=after)),
                         [{"id": "T3", "reason": "new_thread"}])
        resolved = self.base() + [thread("T4", [comment(4, "rev", "x")], resolved=True)]
        self.assertEqual(self.changed(before, response(threads=resolved)), [])
        rev = [{"id": "R1", "databaseId": 1, "body": "", "url": "u", "state": "CHANGES_REQUESTED",
                "author": user("rev")}]
        self.assertEqual(self.changed(before, response(threads=self.base(), reviews=rev)),
                         [{"id": "top-level", "reason": "new_top_level"}])

    def test_compare_cli_and_unreadable_snapshot(self):
        run = ExitCodeTests().run_main
        with tempfile.TemporaryDirectory() as d:
            fx = os.path.join(d, "fx.json")
            sn = os.path.join(d, "snap.json")
            after = self.base()
            after[1] = thread("T2", [comment(2, "rev", "b"), comment(8, "rev", "c")])
            json.dump({"graphql": response(threads=after)}, open(fx, "w"))
            good = dict(snap(response(threads=self.base())), pr=1)
            dump(good, sn)
            rc, out, _ = run(["--repo", "o/r", "--pr", "1", "--from-file", fx, "--compare", sn])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out), {"changed": [{"id": "T2", "reason": "new_comment"}]})
            other_pr = os.path.join(d, "other.json")
            dump(dict(good, pr=2), other_pr)
            old = os.path.join(d, "old.json")
            stripped = json.loads(json.dumps(good))
            for it in stripped["buckets"]["open_threads"]:
                del it["lastCommentId"]
            dump(stripped, old)
            for bad in (os.path.join(d, "nope.json"), fx, other_pr, old):
                rc, out, err = run(["--repo", "o/r", "--pr", "1", "--from-file", fx, "--compare", bad])
                self.assertEqual((rc, out), (2, ""), bad)
                self.assertIn("snapshot", err)

    def test_contents_path_rejects_lone_surrogate(self):
        self.assertIsNone(cc.contents_path("\ud800/x"))


class PaginationTests(unittest.TestCase):
    def test_pages_until_done(self):
        pages = [
            response(threads=[thread("T1", [comment(1, "rev", "a")])], nxt=("c1", None, None)),
            response(threads=[thread("T2", [comment(2, "rev", "b")])], nxt=("c2", None, None)),
            response(threads=[thread("T3", [comment(3, "rev", "c")])]),
        ]
        calls = []

        def runner(args):
            calls.append(args)
            return json.dumps(pages[len(calls) - 1])

        got = cc.fetch_all("o/r", 5, runner)
        self.assertEqual([t["id"] for t in got["pr"]["reviewThreads"]], ["T1", "T2", "T3"])
        self.assertEqual(len(calls), 3)
        self.assertNotIn("threadsAfter=c1", calls[0])
        self.assertIn("threadsAfter=c1", calls[1])
        self.assertIn("threadsAfter=c2", calls[2])
        self.assertNotIn("shell", " ".join(map(str, calls[0][:2])))
        self.assertEqual(calls[0][calls[0].index("name=r") - 1], "-f")

    def test_null_connection_raises(self):
        page = response()
        page["data"]["repository"]["pullRequest"]["comments"] = None
        with self.assertRaises(cc.CollectError):
            cc.fetch_all("o/r", 5, lambda a: json.dumps(page))
        with self.assertRaises(cc.CollectError):
            cc.fetch_all("o/r", 5, lambda a: "null")

    def test_repeated_cursor_raises(self):
        page = response(threads=[thread("T1", [comment(1, "rev", "a")])], nxt=("c1", None, None))
        with self.assertRaises(cc.CollectError):
            cc.fetch_all("o/r", 5, lambda a: json.dumps(page))

    def test_independent_connections_not_duplicated(self):
        pages = [
            response(threads=[thread("T1", [comment(1, "rev", "a")])], comments=[comment(10, "rev", "x")],
                     nxt=(None, "k1", None)),
            response(threads=[thread("T1", [comment(1, "rev", "a")])], comments=[comment(11, "rev", "y")]),
        ]
        it = iter(pages)
        got = cc.fetch_all("o/r", 5, lambda a: json.dumps(next(it)))
        self.assertEqual(len(got["pr"]["reviewThreads"]), 1)
        self.assertEqual([c["id"] for c in got["pr"]["comments"]], ["C10", "C11"])


class ExitCodeTests(unittest.TestCase):
    def run_main(self, argv, runner=cc.gh_runner):
        err = io.StringIO()
        out = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            rc = cc.main(argv, runner)
        return rc, out.getvalue(), err.getvalue()

    def test_gh_error_exits_2(self):
        def boom(args):
            raise cc.CollectError("gh failed (rc=1): nope")
        rc, out, err = self.run_main(["--repo", "o/r", "--pr", "1"], boom)
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        self.assertIn("gh failed", err)

    def test_missing_fixture_exits_2(self):
        rc, _, err = self.run_main(["--repo", "o/r", "--pr", "1", "--from-file", "/nonexistent.json"])
        self.assertEqual(rc, 2)

    def test_from_file_output_shape(self):
        resp = response(threads=[thread("T1", [comment(1, "rev", "a")])])
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"graphql": resp}, f)
        try:
            rc, out, _ = self.run_main(["--repo", "o/r", "--pr", "7", "--from-file", f.name])
        finally:
            os.unlink(f.name)
        self.assertEqual(rc, 0)
        data = json.loads(out)
        self.assertEqual(data["pr"], 7)
        self.assertEqual(data["viewer"], "me")
        self.assertEqual(set(data["buckets"]), set(cc.BUCKETS))
        for k in ("id", "databaseId", "author", "isBot", "path", "line", "url", "body", "truncated",
                  "contentsPath", "commentCount", "lastCommentId"):
            self.assertIn(k, data["buckets"]["open_threads"][0])


if __name__ == "__main__":
    unittest.main()

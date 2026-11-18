"""Offline tests for ask-baymax's baymax_ask.py against an in-process mock server.

Run: python3 -m unittest discover -s tests/ask-baymax   (from the repo root)
"""
import importlib.util
import io
import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SKILL = os.path.join(ROOT, "skills", "devex", "local-development", "ask-baymax")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ba = load("baymax_ask", os.path.join(SKILL, "scripts", "baymax_ask.py"))
mb = load("mock_baymax", os.path.join(SKILL, "evals", "files", "mock_baymax.py"))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.token_file = os.path.join(self.dir, "token")
        self.code_file = os.path.join(self.dir, "code.txt")
        self.server = mb.make_server(0, code_file=self.code_file)
        self.state = self.server.state
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        self.sleeps = []
        p = mock.patch.object(ba, "sleep", lambda s: self.sleeps.append(s))
        p.start()
        self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for k in ("BAYMAX_BASE_URL", "BAYMAX_TOKEN_FILE", "BAYMAX_TIMEOUT"):
            os.environ.pop(k, None)
        git = mock.patch.object(ba, "_run", lambda cmd: "")
        git.start()
        self.addCleanup(git.stop)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)
        self.tmp.cleanup()

    def run_cli(self, *argv, stdin=None):
        full = [argv[0], "--base-url", self.url, "--token-file", self.token_file, *argv[1:]]
        out = io.StringIO()
        with redirect_stdout(out):
            if stdin is not None:
                with mock.patch.object(sys, "stdin", io.StringIO(stdin)):
                    code = ba.main(full)
            else:
                code = ba.main(full)
        text = out.getvalue()
        self.assertEqual(text.count("\n"), 1, text)
        return code, json.loads(text), text

    def save_token(self, token=mb.TOKEN, mode=0o600):
        with open(self.token_file, "w") as f:
            f.write(token + "\n")
        os.chmod(self.token_file, mode)

    def write_origin(self, url, token=mb.TOKEN):
        with open(self.token_file + ".origin", "w") as f:
            f.write(ba.origin_record(url, token))

    def asks(self):
        return [r for r in self.state.requests if r["path"] == "/api/v1/ask"]


class AuthTests(Base):
    def test_missing_token_exits_3_without_request(self):
        code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual(code, 3)
        self.assertEqual((out["kind"], out["reason"]), ("auth_needed", "no_token"))
        self.assertEqual(self.state.requests, [])
        for k in ("email", "email_source", "next"):
            self.assertIn(k, out)

    def test_empty_token_file_is_no_token(self):
        self.save_token("")
        code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual((code, out["reason"]), (3, "no_token"))

    def test_401_exits_3_and_keeps_token(self):
        self.save_token("tok-stale")
        code, out, text = self.run_cli("ask", "hi")
        self.assertEqual((code, out["reason"]), (3, "unauthorized"))
        self.assertTrue(os.path.exists(self.token_file))
        self.assertNotIn("tok-stale", text)

    def test_exit3_email_null_when_unresolved(self):
        _, out, _ = self.run_cli("ask", "hi")
        self.assertIsNone(out["email"])
        self.assertEqual(out["email_source"], "none")

    def test_verify_success_overwrites_stale_token(self):
        self.save_token("tok-stale")
        self.run_cli("initiate", "--email", "a@b.co")
        code, out, text = self.run_cli("verify", "--code", "-", stdin=mb.CODE + "\n")
        self.assertEqual(code, 0)
        self.assertEqual(out["token_file"], self.token_file)
        self.assertNotIn(mb.TOKEN, text)
        with open(self.token_file) as f:
            self.assertEqual(f.read().strip(), mb.TOKEN)

    def test_verify_code_file(self):
        self.run_cli("initiate", "--email", "a@b.co")
        code, _, _ = self.run_cli("verify", "--code-file", self.code_file)
        self.assertEqual(code, 0)

    def test_verify_wrong_code_exit_4_no_write(self):
        code, out, _ = self.run_cli("verify", "--code", "-", stdin="WRNG-CODE-00000")
        self.assertEqual((code, out["kind"]), (4, "verify_failed"))
        self.assertFalse(os.path.exists(self.token_file))

    def test_verify_4xx_exit_4(self):
        self.state.canned("/api/v1/auth/verify", 400, {"error": "bad"})
        code, _, _ = self.run_cli("verify", "--code", "-", stdin=mb.CODE)
        self.assertEqual(code, 4)

    def test_verify_requires_code_source(self):
        code, _, _ = self.run_cli("verify")
        self.assertEqual(code, 2)

    def test_full_login_then_ask(self):
        self.assertEqual(self.run_cli("initiate", "--email", "a@b.co")[0], 0)
        self.assertEqual(self.run_cli("verify", "--code-file", self.code_file)[0], 0)
        code, out, _ = self.run_cli("ask", "hello")
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])
        self.assertIn("Mock answer", out["answer"])
        for k in ("query_id", "model", "tools_used", "stop_reason", "warnings"):
            self.assertIn(k, out)


class InitiateTests(Base):
    def test_sidecar_blocks_second_initiate_without_request(self):
        self.assertEqual(self.run_cli("initiate", "--email", "a@b.co")[0], 0)
        n = len(self.state.requests)
        code, out, _ = self.run_cli("initiate", "--email", "other@b.co")
        self.assertEqual((code, out["kind"]), (6, "initiate_rate_limited"))
        self.assertEqual(len(self.state.requests), n)

    def test_old_sidecar_allows_initiate(self):
        with open(self.token_file + ".initiated", "w") as f:
            f.write(str(int(ba.time.time()) - 120))
        self.assertEqual(self.run_cli("initiate", "--email", "a@b.co")[0], 0)

    def test_429_exits_6_and_sidecar_unchanged(self):
        self.state.canned("/api/v1/auth/initiate", 429, {}, {"Retry-After": "30"})
        code, out, _ = self.run_cli("initiate", "--email", "a@b.co")
        self.assertEqual((code, out["retry_after_s"]), (6, 30))
        self.assertFalse(os.path.exists(self.token_file + ".initiated"))

    def test_initiate_and_verify_5xx_and_network_exit_9(self):
        self.state.canned("/api/v1/auth/initiate", 500, "boom")
        self.assertEqual(self.run_cli("initiate", "--email", "a@b.co")[0], 9)
        self.assertFalse(os.path.exists(self.token_file + ".initiated"))
        self.state.canned("/api/v1/auth/verify", 500, "boom")
        self.assertEqual(self.run_cli("verify", "--code", "-", stdin=mb.CODE)[0], 9)
        self.server.shutdown()
        self.server.server_close()
        self.assertEqual(self.run_cli("initiate", "--email", "a@b.co")[0], 9)
        self.assertEqual(self.run_cli("verify", "--code", "-", stdin=mb.CODE)[0], 9)
        self.server = mb.make_server(0)  # tearDown needs a live server object
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def test_verify_keeps_sidecar(self):
        self.run_cli("initiate", "--email", "a@b.co")
        self.run_cli("verify", "--code-file", self.code_file)
        self.assertTrue(os.path.exists(self.token_file + ".initiated"))

    def test_sidecar_refuses_symlink(self):
        target = os.path.join(self.dir, "elsewhere")
        os.symlink(target, self.token_file + ".initiated")
        with open(target, "w") as f:
            f.write("0")
        code, out, _ = self.run_cli("initiate", "--email", "a@b.co")
        self.assertEqual(code, 0)  # the DM was sent; a sidecar failure is only a warning
        self.assertTrue(any("cooldown" in w for w in out["warnings"]))
        with open(target) as f:
            self.assertEqual(f.read(), "0")


class EmailTests(Base):
    def test_flag_wins(self):
        with mock.patch.object(ba, "_run", lambda cmd: "git@x.co"):
            self.assertEqual(ba.resolve_email("flag@x.co"), ("flag@x.co", "flag"))

    def test_git(self):
        with mock.patch.object(ba, "_run", lambda cmd: "git@x.co" if cmd[0] == "git" else "gh@x.co"):
            self.assertEqual(ba.resolve_email(), ("git@x.co", "git"))

    def test_gh_when_git_empty(self):
        with mock.patch.object(ba, "_run", lambda cmd: "gh@x.co" if cmd[0] == "gh" else ""), \
                mock.patch.object(ba.shutil, "which", lambda n: "/usr/bin/gh"):
            self.assertEqual(ba.resolve_email(), ("gh@x.co", "gh"))

    def test_gh_null_is_missing(self):
        with mock.patch.object(ba, "_run", lambda cmd: "null" if cmd[0] == "gh" else ""), \
                mock.patch.object(ba.shutil, "which", lambda n: "/usr/bin/gh"):
            self.assertEqual(ba.resolve_email(), (None, "none"))

    def test_none_exits_2_for_initiate_only(self):
        with mock.patch.object(ba.shutil, "which", lambda n: None):
            code, out, _ = self.run_cli("initiate")
            self.assertEqual((code, out["field"]), (2, "email"))
            code, out, _ = self.run_cli("ask", "hi")
            self.assertEqual(code, 3)


class TokenFileTests(Base):
    def test_write_is_mode_600(self):
        self.run_cli("initiate", "--email", "a@b.co")
        self.run_cli("verify", "--code-file", self.code_file)
        self.assertEqual(stat.S_IMODE(os.stat(self.token_file).st_mode), 0o600)
        self.assertEqual([f for f in os.listdir(self.dir) if f.endswith(".tmp")], [])

    def test_symlinked_token_file_refused(self):
        target = os.path.join(self.dir, "real")
        open(target, "w").close()
        os.symlink(target, self.token_file)
        self.run_cli("initiate", "--email", "a@b.co")
        code, out, _ = self.run_cli("verify", "--code-file", self.code_file)
        self.assertEqual((code, out["kind"]), (2, "bad_input"))
        with open(target) as f:
            self.assertEqual(f.read(), "")

    def test_symlinked_parent_is_followed(self):
        real = os.path.join(self.dir, "real")
        os.mkdir(real)
        link = os.path.join(self.dir, "link")
        os.symlink(real, link)
        self.token_file = os.path.join(link, "token")
        self.run_cli("initiate", "--email", "a@b.co")
        self.assertEqual(self.run_cli("verify", "--code-file", self.code_file)[0], 0)
        self.assertTrue(os.path.exists(os.path.join(real, "token")))

    def test_token_path_that_is_a_directory_is_not_chmodded(self):
        d = os.path.join(self.dir, "adir")
        os.mkdir(d, 0o755)
        self.token_file = d
        code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual((code, out["kind"]), (2, "bad_input"))
        self.assertEqual(stat.S_IMODE(os.stat(d).st_mode), 0o755)

    def test_huge_timeout_rejected(self):
        code, out, _ = self.run_cli("ask", "hi", "--timeout", "1e300")
        self.assertEqual((code, out["kind"]), (2, "bad_input"))

    def test_incomplete_read_is_http_error(self):
        import http.client
        with mock.patch.object(ba.urllib.request.OpenerDirector, "open", side_effect=http.client.IncompleteRead(b"")):
            self.save_token()
            code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual((code, out["kind"]), (9, "http_error"))

    def test_empty_thread_context_path_is_an_error(self):
        self.save_token()
        code, out, _ = self.run_cli("ask", "hi", "--thread-context", "")
        self.assertEqual((code, out["kind"]), (2, "bad_input"))

    def test_code_and_code_file_together_rejected(self):
        code, out, _ = self.run_cli("verify", "--code", "-", "--code-file", self.code_file, stdin="X")
        self.assertEqual((code, out["kind"]), (2, "bad_input"))

    def test_missing_dir_is_created_0700(self):
        self.token_file = os.path.join(self.dir, "missing", "token")
        self.run_cli("initiate", "--email", "a@b.co")
        code, out, _ = self.run_cli("verify", "--code-file", self.code_file)
        self.assertEqual(code, 0, out)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(self.token_file)).st_mode), 0o700)

    def test_verify_preflight_fails_before_the_code_is_used(self):
        blocker = os.path.join(self.dir, "blocker")
        with open(blocker, "w") as f:
            f.write("x")
        self.token_file = os.path.join(blocker, "token")  # parent is a file
        self.run_cli("initiate", "--email", "a@b.co")
        code, out, _ = self.run_cli("verify", "--code-file", self.code_file)
        self.assertEqual((code, out["kind"]), (2, "bad_input"))
        self.assertFalse(self.state.code_used)

    def test_verify_429_is_busy_not_wrong_code(self):
        self.run_cli("initiate", "--email", "a@b.co")
        self.state.canned("/api/v1/auth/verify", 429, "{}", {"Retry-After": "7"})
        code, out, _ = self.run_cli("verify", "--code-file", self.code_file)
        self.assertEqual((code, out["kind"], out["retry_after_s"]), (8, "busy", 7))

    def test_verify_404_is_http_error(self):
        self.run_cli("initiate", "--email", "a@b.co")
        self.state.canned("/api/v1/auth/verify", 404, "{}")
        code, out, _ = self.run_cli("verify", "--code-file", self.code_file)
        self.assertEqual((code, out["kind"]), (9, "http_error"))

    def test_logout_removes_unreadable_token_file(self):
        with open(self.token_file, "wb") as f:
            f.write(b"\xff\xfe")
        code, out, _ = self.run_cli("logout")
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.token_file))

    def test_non_finite_timeout_rejected(self):
        for bad in ("inf", "nan"):
            code, out, _ = self.run_cli("ask", "hi", "--timeout", bad)
            self.assertEqual((code, out["kind"]), (2, "bad_input"), bad)

    def test_empty_query_rejected(self):
        code, out, _ = self.run_cli("ask", "   ")
        self.assertEqual((code, out["kind"]), (2, "bad_input"))

    def test_non_utf8_stdin_is_bad_input(self):
        class BadStdin:
            def read(self):
                raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
        with mock.patch.object(sys, "stdin", BadStdin()):
            code, out, _ = self.run_cli("ask", "--query", "-")
        self.assertEqual((code, out["kind"]), (2, "bad_input"))

    def test_unexpected_error_still_emits_one_json_object(self):
        with mock.patch.object(ba, "cmd_ask", side_effect=RuntimeError("boom")):
            code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual((code, out["kind"]), (1, "internal"))

    def test_wide_mode_is_fixed_with_warning(self):
        self.save_token(mode=0o644)
        _, out, _ = self.run_cli("ask", "hi")
        self.assertEqual(stat.S_IMODE(os.stat(self.token_file).st_mode), 0o600)
        self.assertTrue(any("600" in w for w in out["warnings"]))

    def test_read_strips_crlf_and_whitespace(self):
        with open(self.token_file, "wb") as f:
            f.write(("  " + mb.TOKEN + "\r\n").encode())
        os.chmod(self.token_file, 0o600)
        self.assertEqual(self.run_cli("ask", "hi")[0], 0)


class QueryTests(Base):
    def setUp(self):
        super().setUp()
        self.save_token()

    def body(self):
        return self.asks()[-1]["body"]

    def test_mention_stripped_and_prefix_prepended(self):
        self.run_cli("ask", "<@U123ABC> what is up")
        self.assertEqual(self.body()["query"], ba.PREFIX + "\n\nwhat is up")

    def test_prefix_text_is_verbatim(self):
        self.assertEqual(ba.PREFIX, "READ-ONLY TASK: do not post, create, edit or react to anything.")

    def test_no_prefix_flag(self):
        self.run_cli("ask", "plain", "--no-readonly-prefix")
        self.assertEqual(self.body()["query"], "plain")

    def test_limit_counts_prefix(self):
        room = ba.QUERY_LIMIT - len(ba.PREFIX + "\n\n")
        self.assertEqual(self.run_cli("ask", "x" * room)[0], 0)
        code, out, _ = self.run_cli("ask", "x" * (room + 1))
        self.assertEqual((code, out["limit"]), (2, 16000))

    def test_stdin_and_file_query(self):
        self.run_cli("ask", "--query", "-", stdin="from stdin")
        self.assertTrue(self.body()["query"].endswith("from stdin"))
        qf = os.path.join(self.dir, "q.txt")
        with open(qf, "w") as f:
            f.write("from file")
        self.run_cli("ask", "--query-file", qf)
        self.assertTrue(self.body()["query"].endswith("from file"))

    def test_query_source_required_once(self):
        self.assertEqual(self.run_cli("ask")[0], 2)
        self.assertEqual(self.run_cli("ask", "a", "--query", "b")[0], 2)

    def test_followup_keeps_prefix_with_context(self):
        ctx = os.path.join(self.dir, "ctx.json")
        with open(ctx, "w") as f:
            json.dump([{"role": "user", "content": "q1"}, {"role": "assistant", "content": "a1"}], f)
        self.assertEqual(self.run_cli("ask", "and then?", "--thread-context", ctx)[0], 0)
        b = self.body()
        self.assertTrue(b["query"].startswith(ba.PREFIX))
        self.assertEqual(len(b["thread_context"]), 2)

    def _ctx(self, data):
        p = os.path.join(self.dir, "ctx.json")
        with open(p, "w") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))
        return self.run_cli("ask", "q", "--thread-context", p)[0]

    def test_thread_context_validation(self):
        item = {"role": "user", "content": "x"}
        self.assertEqual(self._ctx([item] * 50), 0)
        self.assertEqual(self._ctx([item] * 51), 2)
        self.assertEqual(self._ctx([{"role": "user", "content": "x" * 48000}]), 0)
        self.assertEqual(self._ctx([{"role": "user", "content": "x" * 48001}]), 2)
        self.assertEqual(self._ctx([{"role": "system", "content": "x"}]), 2)
        self.assertEqual(self._ctx([{"role": "user", "content": 5}]), 2)
        self.assertEqual(self._ctx("{not json"), 2)
        self.assertEqual(self.run_cli("ask", "q", "--thread-context", os.path.join(self.dir, "none"))[0], 2)

    def test_body_limit_checked(self):
        items = [{"role": "user", "content": "é" * 960}] * 50  # 48,000 chars but > 64 KB encoded
        p = os.path.join(self.dir, "ctx.json")
        with open(p, "w") as f:
            json.dump(items, f, ensure_ascii=False)
        code, out, _ = self.run_cli("ask", "q", "--thread-context", p)
        self.assertEqual((code, out["field"]), (2, "body"))


class RetryTests(Base):
    def setUp(self):
        super().setUp()
        self.save_token()

    def test_429_then_200(self):
        self.state.canned("/api/v1/ask", 429, "{}", {"Retry-After": "3"})
        self.assertEqual(self.run_cli("ask", "hi")[0], 0)
        self.assertEqual(self.sleeps, [3.0])

    def test_retry_after_http_date(self):
        date = ba.time.strftime("%a, %d %b %Y %H:%M:%S GMT", ba.time.gmtime(ba.time.time() + 10))
        self.state.canned("/api/v1/ask", 503, "{}", {"Retry-After": date})
        self.assertEqual(self.run_cli("ask", "hi")[0], 0)
        self.assertTrue(8 <= self.sleeps[0] <= 11, self.sleeps)

    def test_long_retry_after_fails_fast(self):
        self.state.canned("/api/v1/ask", 429, "{}", {"Retry-After": "999"})
        code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual((code, out["kind"], out["retry_after_s"]), (8, "busy", 999))
        self.assertEqual(self.sleeps, [])

    def test_503_not_retried_in_write_mode(self):
        self.state.canned("/api/v1/ask", 503, "{}")
        code, out, _ = self.run_cli("ask", "hi", "--no-readonly-prefix")
        self.assertEqual((code, out["kind"]), (8, "busy"))
        self.assertEqual(len(self.asks()), 1)

    def test_429_still_retried_in_write_mode(self):
        self.state.canned("/api/v1/ask", 429, "{}", {"Retry-After": "1"})
        self.assertEqual(self.run_cli("ask", "hi", "--no-readonly-prefix")[0], 0)

    def test_exponential_without_header_then_exhausted(self):
        for _ in range(4):
            self.state.canned("/api/v1/ask", 503, "{}")
        code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual((code, out["kind"], out["attempts"]), (8, "busy", 4))
        self.assertEqual(self.sleeps, [2.0, 4.0, 8.0])

    def test_wait_past_deadline_exits_8(self):
        # deadline = timeout + slack; shrink the slack so a 20s Retry-After no longer fits
        self.state.canned("/api/v1/ask", 429, "{}", {"Retry-After": "20"})
        with mock.patch.object(ba, "DEADLINE_SLACK", 5.0):
            code, out, _ = self.run_cli("ask", "hi", "--timeout", "0.01")
        self.assertEqual((code, out["kind"]), (8, "busy"))

    def test_timeout_exits_7_and_is_not_retried(self):
        self.state.canned("/api/v1/ask", 200, "{}", delay=1.5)
        code, out, _ = self.run_cli("ask", "hi", "--timeout", "0.5")
        self.assertEqual((code, out["kind"]), (7, "timeout"))
        self.assertEqual(len(self.asks()), 1)
        self.assertEqual(self.sleeps, [])


class ErrorTests(Base):
    def setUp(self):
        super().setUp()
        self.save_token()

    def test_403_exits_5_once(self):
        self.state.canned("/api/v1/ask", 403, "{}")
        code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual((code, out["kind"], len(self.asks())), (5, "forbidden", 1))

    def test_500_and_422_exit_9_with_detail(self):
        self.state.canned("/api/v1/ask", 500, "server exploded")
        code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual((code, out["status"]), (9, 500))
        self.state.canned("/api/v1/ask", 422, '{"error":"bad body"}')
        code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual(code, 9)
        self.assertIn("bad body", out["detail"])

    def test_non_json_and_empty_answer_exit_9(self):
        self.state.canned("/api/v1/ask", 200, "<html>nope</html>")
        self.assertEqual(self.run_cli("ask", "hi")[0], 9)
        self.state.canned("/api/v1/ask", 200, {"response": {"text": "  "}})
        self.assertEqual(self.run_cli("ask", "hi")[0], 9)
        self.state.canned("/api/v1/ask", 200, {"response": {}})
        self.assertEqual(self.run_cli("ask", "hi")[0], 9)

    def test_deadline_stop_reason_warns(self):
        self.state.canned("/api/v1/ask", 200, {"query_id": "q", "response": {"text": "partial"}, "stop_reason": "deadline"})
        _, out, _ = self.run_cli("ask", "hi")
        self.assertTrue(any("240s" in w for w in out["warnings"]))

    def test_redirect_exits_9_without_resending_token(self):
        self.state.canned("/api/v1/ask", 302, "", {"Location": self.url + "/elsewhere"})
        code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual((code, out["status"]), (9, 302))
        self.assertEqual(len(self.state.requests), 1)

    def test_redaction_of_token_header_and_code(self):
        body = "echo Authorization: Bearer %s code %s" % (mb.TOKEN, mb.CODE)
        self.state.canned("/api/v1/ask", 500, body)
        code, out, text = self.run_cli("ask", "hi")
        self.assertEqual(code, 9)
        for secret in (mb.TOKEN, mb.CODE):
            self.assertNotIn(secret, text)
        self.state.canned("/api/v1/auth/verify", 500, "code was " + mb.CODE)
        _, _, text = self.run_cli("verify", "--code", "-", stdin=mb.CODE)
        self.assertNotIn(mb.CODE, text)

    def test_token_never_in_any_success_output(self):
        _, _, text = self.run_cli("ask", "hi")
        self.assertNotIn(mb.TOKEN, text)


class BaseUrlTests(Base):
    def test_plain_http_non_loopback_exits_2(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = ba.main(["initiate", "--base-url", "http://example.com", "--token-file", self.token_file, "--email", "a@b.co"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out.getvalue())["field"], "base_url")

    def test_https_and_loopback_accepted(self):
        for url in ("https://example.com/s/baymax/", "http://localhost:9", "http://127.0.0.1:9"):
            args = mock.Mock(base_url=url)
            self.assertTrue(ba.base_url(args).startswith(url.rstrip("/")))

    def test_env_overrides(self):
        os.environ["BAYMAX_BASE_URL"] = self.url
        os.environ["BAYMAX_TOKEN_FILE"] = self.token_file
        os.environ["BAYMAX_TIMEOUT"] = "5"
        self.run_cli_env = io.StringIO()
        with redirect_stdout(self.run_cli_env):
            code = ba.main(["initiate", "--email", "a@b.co"])
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(self.token_file + ".initiated"))
        os.environ["BAYMAX_TIMEOUT"] = "abc"
        self.save_token()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(ba.main(["ask", "hi"]), 2)


class LogoutTests(Base):
    def test_no_file_exits_0_without_request(self):
        code, out, _ = self.run_cli("logout")
        self.assertEqual(code, 0)
        self.assertEqual(self.state.requests, [])

    def test_statuses_all_remove_file(self):
        for status in (None, 401, 403, 500):
            self.save_token()
            with open(self.token_file + ".initiated", "w") as f:
                f.write("1")
            if status:
                self.state.canned("/api/v1/auth/logout", status, "{}")
            code, out, _ = self.run_cli("logout")
            self.assertEqual(code, 0)
            self.assertIn("removed", out["note"])
            self.assertFalse(os.path.exists(self.token_file))
            self.assertFalse(os.path.exists(self.token_file + ".initiated"))
            if status in (403, 500):
                self.assertTrue(out["warnings"])

    def test_network_error_still_removes_file(self):
        self.save_token()
        self.server.shutdown()
        self.server.server_close()
        code, out, _ = self.run_cli("logout")
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.token_file))
        self.assertTrue(out["warnings"])
        self.server = mb.make_server(0)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()


class OriginTests(Base):
    OTHER = "https://other.example/s/baymax"

    def test_unknown_host_refused_before_any_request(self):
        self.save_token()
        code, out, text = self.run_cli("ask", "hi", "--base-url", self.OTHER)
        self.assertEqual((code, out["kind"], out["field"]), (2, "bad_input", "base_url"))
        self.assertIn("--allow-host", out["error"])
        self.assertNotIn(mb.TOKEN, text)

    def test_recorded_origin_other_than_request_refused(self):
        self.save_token()
        self.write_origin("https://issuer.example")
        code, out, _ = self.run_cli("ask", "hi", "--base-url", self.OTHER)
        self.assertEqual((code, out["field"]), (2, "base_url"))

    def test_same_host_other_path_refused(self):
        self.save_token()
        code, out, _ = self.run_cli("ask", "hi", "--base-url", "https://h.wk-dev.wdesk.org/s/ai-sdlc-artifacts")
        self.assertEqual((code, out["field"]), (2, "base_url"))

    def test_default_url_with_trailing_slash_allowed(self):
        self.save_token()
        with mock.patch.object(ba, "http", return_value=(200, {}, json.dumps({"response": {"text": "ok"}}))):
            code, _, _ = self.run_cli("ask", "hi", "--base-url", ba.DEFAULT_BASE_URL.upper().replace("/S/BAYMAX", "/s/baymax") + "/")
        self.assertEqual(code, 0)

    def test_origin_for_a_different_token_is_ignored(self):
        self.save_token()
        with open(self.token_file + ".origin", "w") as f:
            f.write(ba.origin_record("https://issuer.example", "some-other-token"))
        with mock.patch.object(ba, "http", return_value=(200, {}, json.dumps({"response": {"text": "ok"}}))):
            code, _, _ = self.run_cli("ask", "hi", "--base-url", ba.DEFAULT_BASE_URL)
        self.assertEqual(code, 0)

    def test_url_only_origin_record_is_ignored(self):
        self.save_token()
        with open(self.token_file + ".origin", "w") as f:
            f.write("https://issuer.example\n")
        with mock.patch.object(ba, "http", return_value=(200, {}, json.dumps({"response": {"text": "ok"}}))):
            code, _, _ = self.run_cli("ask", "hi", "--base-url", ba.DEFAULT_BASE_URL)
        self.assertEqual(code, 0)

    def test_origin_survives_touching_the_token_file(self):
        self.save_token()
        self.write_origin("https://issuer.example")
        os.utime(self.token_file, (time.time() + 60, time.time() + 60))
        code, out, _ = self.run_cli("ask", "hi", "--base-url", self.OTHER)
        self.assertEqual((code, out["field"]), (2, "base_url"))

    def test_verify_removes_previous_origin_when_record_cannot_be_written(self):
        o = self.token_file + ".origin"
        with open(o, "w") as f:
            f.write("https://old.example\n")
        self.run_cli("initiate", "--email", "a@b.co")
        real = ba.safe_write
        def pick(path, data):
            if path == o:
                raise ba.Fail(2, "bad_input", "cannot write file")
            return real(path, data)
        with mock.patch.object(ba, "safe_write", pick):
            code, out, _ = self.run_cli("verify", "--code-file", self.code_file)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(o))
        self.assertTrue(out["warnings"])

    def test_symlinked_token_file_has_own_message(self):
        real = os.path.join(self.dir, "real")
        open(real, "w").close()
        os.symlink(real, self.token_file)
        code, out, _ = self.run_cli("initiate", "--email", "a@b.co")
        self.assertEqual(code, 2)
        self.assertIn("symlink", out["error"])
        self.assertNotIn("writable", out["error"])

    def test_default_port_and_api_prefix_normalised(self):
        self.assertEqual(ba.bound_url("https://H.example:443/s/baymax/api/v1"), "https://h.example/s/baymax")
        self.assertEqual(ba.bound_url("https://h.example:8443/s/baymax/"), "https://h.example:8443/s/baymax")
        self.save_token()
        with mock.patch.object(ba, "http", return_value=(200, {}, json.dumps({"response": {"text": "ok"}}))) as h:
            code, _, _ = self.run_cli("ask", "hi", "--base-url", "https://h.wk-dev.wdesk.org:443/s/baymax/api/v1")
        self.assertEqual(code, 0)
        self.assertEqual(h.call_args[0][2], "https://h.wk-dev.wdesk.org:443/s/baymax/api/v1/ask")

    def test_loopback_refused_for_a_real_token_with_a_record(self):
        self.save_token()
        self.write_origin(ba.bound_url(ba.DEFAULT_BASE_URL))
        code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual((code, out["field"]), (2, "base_url"))
        self.assertEqual(self.state.requests, [])

    def test_default_token_file_compared_by_realpath(self):
        self.save_token()
        link = os.path.join(self.dir, "link")
        os.symlink(self.token_file, link)
        with mock.patch.object(ba, "DEFAULT_TOKEN_FILE", link):
            code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual((code, out["field"]), (2, "base_url"))

    def test_loopback_refused_for_the_default_token_file(self):
        self.save_token()
        with mock.patch.object(ba, "DEFAULT_TOKEN_FILE", self.token_file):
            code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual((code, out["field"]), (2, "base_url"))
        self.assertEqual(self.state.requests, [])

    def test_allow_host_overrides(self):
        self.save_token()
        with mock.patch.object(ba, "http", return_value=(200, {}, json.dumps({"response": {"text": "ok"}}))) as h:
            code, _, _ = self.run_cli("ask", "hi", "--base-url", self.OTHER, "--allow-host")
        self.assertEqual(code, 0)
        self.assertTrue(h.call_args[0][2].startswith(self.OTHER))

    def test_verify_records_origin_and_logout_removes_it(self):
        self.run_cli("initiate", "--email", "a@b.co")
        code, _, _ = self.run_cli("verify", "--code-file", self.code_file)
        self.assertEqual(code, 0)
        with open(self.token_file + ".origin") as f:
            lines = f.read().split()
        self.assertEqual(lines[0], self.url)
        self.assertEqual(len(lines[1]), 64)
        self.run_cli("logout")
        self.assertFalse(os.path.exists(self.token_file + ".origin"))

    def test_logout_with_bad_base_url_still_removes_token(self):
        self.save_token()
        code, out, _ = self.run_cli("logout", "--base-url", "ftp://x")
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.token_file))
        self.assertTrue(any("skipped or failed" in w for w in out["warnings"]))

    def test_logout_to_unknown_host_skips_server_call(self):
        self.save_token()
        code, out, _ = self.run_cli("logout", "--base-url", self.OTHER)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.token_file))
        self.assertEqual(self.state.requests, [])


class PartialFailureTests(Base):
    def test_verify_token_write_failure_restores_old_origin(self):
        o = self.token_file + ".origin"
        with open(o, "w") as f:
            f.write("https://old.example\n")
        self.run_cli("initiate", "--email", "a@b.co")
        real = ba.safe_write
        def pick(path, data):
            if path == self.token_file:
                raise ba.Fail(2, "bad_input", "cannot write file", detail="disk full")
            return real(path, data)
        with mock.patch.object(ba, "safe_write", pick):
            code, _, _ = self.run_cli("verify", "--code-file", self.code_file)
        self.assertEqual(code, 2)
        with open(o) as f:
            self.assertEqual(f.read(), "https://old.example\n")

    def test_verify_timeout_says_run_initiate_again(self):
        self.run_cli("initiate", "--email", "a@b.co")
        with mock.patch.object(ba, "http", side_effect=ba.Fail(7, "timeout", "request timed out")):
            code, out, _ = self.run_cli("verify", "--code-file", self.code_file)
        self.assertEqual((code, out["kind"]), (7, "timeout"))
        self.assertIn("initiate again", out["next"])

    def test_hint_only_for_ask_usage_errors(self):
        code, out, _ = self.run_cli("verify", "--bogus")
        self.assertEqual(code, 2)
        self.assertNotIn("hint", out)

    def test_dash_query_usage_error_has_hint(self):
        code, out, _ = self.run_cli("ask", "--query", "--why")
        self.assertEqual(code, 2)
        self.assertIn("--query=", out["hint"])

    def test_complete_body_after_deadline_is_not_a_timeout(self):
        self.save_token()
        class Done:
            status, headers = 200, {}
            n = 0
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def isclosed(self): return self.n >= 1  # Content-Length body: closed after its last byte
            def read1(self, n):
                time.sleep(0.3)
                self.n += 1
                return b'{"response": {"text": "late but whole"}}' if self.n == 1 else b""
        with mock.patch.object(ba.urllib.request.OpenerDirector, "open", return_value=Done()):
            code, out, _ = self.run_cli("ask", "hi", "--timeout", "0.1")
        self.assertEqual((code, out.get("answer")), (0, "late but whole"))

    def test_verify_save_failure_says_rerun_initiate(self):
        self.run_cli("initiate", "--email", "a@b.co")
        real = ba.safe_write
        def boom(path, data):
            if path == self.token_file:
                raise ba.Fail(2, "bad_input", "cannot write file", detail="disk full")
            return real(path, data)
        with mock.patch.object(ba, "safe_write", boom):
            code, out, text = self.run_cli("verify", "--code-file", self.code_file)
        self.assertEqual((code, out["kind"]), (2, "bad_input"))
        self.assertIn("run initiate again", out["error"])
        self.assertNotIn(mb.TOKEN, text)

    def test_initiate_preflights_token_dir_before_dm(self):
        ro = os.path.join(self.dir, "ro")
        os.makedirs(ro, mode=0o500)
        self.token_file = os.path.join(ro, "token")
        try:
            if os.access(ro, os.W_OK):
                self.skipTest("directory permissions not enforced (running as root)")
            code, out, _ = self.run_cli("initiate", "--email", "a@b.co")
        finally:
            os.chmod(ro, 0o700)
        self.assertEqual((code, out["field"]), (2, "token_file"))
        self.assertEqual(self.state.requests, [])

    def test_trickling_body_hits_total_deadline(self):
        self.save_token()
        class Slow:
            status, headers = 200, {}
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def isclosed(self): return False
            def read1(self, n):
                time.sleep(0.2)
                return b"x"
        with mock.patch.object(ba.urllib.request.OpenerDirector, "open", return_value=Slow()):
            code, out, _ = self.run_cli("ask", "hi", "--timeout", "0.5")
        self.assertEqual((code, out["kind"]), (7, "timeout"))

    def test_large_buffered_answer_is_kept(self):
        self.save_token()
        body = json.dumps({"response": {"text": "a" * 30000}}).encode()
        class Buf:
            status, headers = 200, {}
            def __init__(self): self.b = io.BytesIO(body)
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def isclosed(self): return False
            def read1(self, n): return self.b.read(min(n, 8192))
        with mock.patch.object(ba.urllib.request.OpenerDirector, "open", return_value=Buf()):
            code, out, _ = self.run_cli("ask", "hi")
        self.assertEqual((code, len(out["answer"])), (0, 30000))

    def test_non_ascii_query_within_limit_is_sent(self):
        self.save_token()
        code, out, _ = self.run_cli("ask", "日" * 12000)
        self.assertEqual(code, 0)
        self.assertEqual(len(self.state.requests[-1]["body"]["query"]) > 12000, True)

    def test_initiate_loopback_with_default_token_file_refused(self):
        with mock.patch.object(ba, "DEFAULT_TOKEN_FILE", self.token_file), mock.patch.object(ba, "http") as h:
            code, out, _ = self.run_cli("initiate", "--email", "a@b.co", "--base-url", "http://127.0.0.1:9")
        self.assertEqual((code, out["field"]), (2, "base_url"))
        h.assert_not_called()


class Round7Tests(Base):
    def test_verify_loopback_with_default_token_file_refused(self):
        with mock.patch.object(ba, "DEFAULT_TOKEN_FILE", self.token_file), mock.patch.object(ba, "http") as h:
            code, out, _ = self.run_cli("verify", "--code", "-", "--base-url", "http://127.0.0.1:9", stdin=mb.CODE)
        self.assertEqual((code, out["field"]), (2, "base_url"))
        h.assert_not_called()

    def test_retry_after_naive_http_date_is_utc(self):
        import email.utils
        when = email.utils.formatdate(time.time() + 30).replace("GMT", "-0000")
        self.assertAlmostEqual(ba.retry_after({"Retry-After": when}), 30, delta=3)

    def test_output_is_ascii_json(self):
        with mock.patch.object(ba, "http", return_value=(200, {}, json.dumps({"response": {"text": "caf\u00e9 \ud800"}}))):
            self.save_token()
            code, _, text = self.run_cli("ask", "hi")
        self.assertEqual(code, 0)
        self.assertTrue(text.isascii())

    def test_oversized_response_body_refused(self):
        class R:
            status = 200
            headers = {}
            def __init__(self):
                self.fp = None
            def read1(self, n=-1):
                return b"x" * 8192
            def isclosed(self):
                return False
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
        with mock.patch.object(ba, "RESPONSE_LIMIT", 20000), \
                mock.patch("urllib.request.OpenerDirector.open", return_value=R()):
            with self.assertRaises(ba.Fail) as cm:
                ba.http(ba.Run() if hasattr(ba, "Run") else mock.Mock(), "GET", "https://x.example/")
        self.assertEqual(cm.exception.code if hasattr(cm.exception, "code") else cm.exception.args[0], 9)


class SkillFilesTests(unittest.TestCase):
    def test_canvas_id_only_in_api_md_origin_note(self):
        cid = "F0CH9S95RT3"
        for dirpath, dirs, names in os.walk(SKILL):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for n in names:
                p = os.path.join(dirpath, n)
                with open(p, encoding="utf-8", errors="ignore") as f:
                    text = f.read()
                if cid in text:
                    self.assertEqual(os.path.relpath(p, SKILL), os.path.join("references", "api.md"))


if __name__ == "__main__":
    unittest.main()

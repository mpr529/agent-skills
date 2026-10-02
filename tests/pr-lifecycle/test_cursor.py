"""Offline tests for the Cursor usage source (cost-report.py --usage-source cursor, fetch-cursor-usage.py).

Fixtures are shaped from Cursor's docs (Get Agent Usage; /teams/filtered-usage-events). No network, no real keys.
Run: python3 -m unittest discover -s tests/pr-lifecycle   (from the repo root)
"""
import importlib.util, json, os, subprocess, sys, tempfile, unittest, io, contextlib

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(os.path.dirname(HERE)), "skills", "devex", "local-development", "pr-lifecycle")


def load(name, fname):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SKILL, fname))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cost = load("cost_report", "cost-report.py")
fetch = load("fetch_cursor_usage", "fetch-cursor-usage.py")

CLOUD = {  # Get Agent Usage response
    "totalUsage": {"inputTokens": 1000, "outputTokens": 500, "cacheWriteTokens": 2000, "cacheReadTokens": 4000, "totalTokens": 7500},
    "runs": [
        {"id": "run-1", "usageUuid": "u1", "usage": {"inputTokens": 600, "outputTokens": 300, "cacheWriteTokens": 1000, "cacheReadTokens": 2000, "totalTokens": 3900}},
        {"id": "run-2", "usage": {"inputTokens": 400, "outputTokens": 200, "cacheWriteTokens": 1000, "cacheReadTokens": 2000, "totalTokens": 3600}},
    ],
}


def ev(ts="1750979225854", model="claude-4.5-sonnet", cents=20.0, cloud=None, **tok):
    t = {"inputTokens": 126, "outputTokens": 450, "cacheWriteTokens": 6112, "cacheReadTokens": 11964, "totalCents": 18.0}
    t.update(tok)
    e = {"timestamp": ts, "userEmail": "developer@company.com", "model": model, "kind": "Usage-based",
         "isTokenBasedCall": True, "tokenUsage": t}
    if cents is not None:
        e["chargedCents"] = cents
    if cloud:
        e["cloudAgentId"] = cloud
    return e


def run_cli(args, data):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "u.json")
        json.dump(data, open(p, "w"))
        return subprocess.run([sys.executable, os.path.join(SKILL, "cost-report.py"), "--usage-source", "cursor",
                               "--cursor-usage", p] + args, capture_output=True, text=True)


class CursorReport(unittest.TestCase):
    def test_cloud_only_is_tokens_only(self):
        s = cost.cursor_summary({"cloud": dict(CLOUD, agentId="bc-1")})
        (r,) = s["rows"]
        self.assertEqual(r["total_tokens"], 7500)
        self.assertIsNone(r["cost_usd"])
        self.assertIn("tokens only", r["basis"])

    def test_bare_cloud_response_accepted(self):
        (r,) = cost.cursor_summary(CLOUD)["rows"]
        self.assertEqual(r["tokens"]["cacheReadTokens"], 4000)

    def test_cloud_without_total_sums_runs(self):
        (r,) = cost.cursor_summary({"cloud": {"agentId": "bc-1", "runs": CLOUD["runs"]}})["rows"]
        self.assertEqual(r["total_tokens"], 7500)

    def test_local_uses_charged_cents_and_labels(self):
        s = cost.cursor_summary({"usageEvents": [ev(cents=20.0), ev(cents=30.5)]})
        (r,) = s["rows"]
        self.assertEqual(r["cost_usd"], 0.505)
        self.assertEqual(r["cost_basis"], "Cursor-reported")
        self.assertEqual(r["basis"], "window-attributed, approximate")
        self.assertEqual(r["tokens"]["inputTokens"], 252)

    def test_events_without_charged_cents_are_tokens_only(self):
        (r,) = cost.cursor_summary({"usageEvents": [ev(cents=None)]})["rows"]
        self.assertIsNone(r["cost_usd"])
        self.assertEqual(r["total_tokens"], 126 + 450 + 6112 + 11964)

    def test_partial_pricing_is_disclosed(self):
        (r,) = cost.cursor_summary({"usageEvents": [ev(cents=100.0), ev(cents=None)]})["rows"]
        self.assertEqual(r["cost_usd"], 1.0)
        self.assertIn("1 of 2 events", cost._cursor_cost(r))

    def test_bad_cents_ignored(self):
        e = ev(cents=-5)
        e2 = ev(cents=None); e2["chargedCents"] = "20"
        (r,) = cost.cursor_summary({"usageEvents": [e, e2]})["rows"]
        self.assertIsNone(r["cost_usd"])

    def test_cloud_events_not_double_counted(self):
        data = {"cloud": dict(CLOUD, agentId="bc-1"),
                "events": [ev(cloud="bc-1"), ev(cloud="bc-other"), ev(cents=10.0)]}
        s = cost.cursor_summary(data)
        kinds = [r["kind"] for r in s["rows"]]
        self.assertEqual(kinds, ["cursor-cloud", "cursor-local"])
        self.assertEqual(s["rows"][1]["events"], 1)
        self.assertEqual(len(s["notes"]), 2)

    def test_window_excludes_outside_events(self):
        data = {"events": [ev(ts="1000"), ev(ts="5000"), ev(ts="9000")], "window": {"since": 2000, "until": 6000}}
        (r,) = cost.cursor_summary(data)["rows"]
        self.assertEqual(r["events"], 1)

    def test_never_sums_across_bases(self):
        data = {"cloud": dict(CLOUD, agentId="bc-1"), "events": [ev(cents=50.0)]}
        j = json.loads(cost.cursor_report(data, "T", True))
        self.assertEqual(j["source"], "cursor")
        self.assertNotIn("pr_total_cost", j)
        self.assertIn("$0.50 Cursor-reported", j["total_line"])
        self.assertIn("window-attributed, approximate", j["total_line"])
        self.assertEqual(j["total_line"].count("$"), 1)  # only the local row carries dollars

    def test_markdown_labels_each_basis_and_has_no_list_price(self):
        md = cost.cursor_report({"cloud": dict(CLOUD, agentId="bc-1"), "usageEvents": [ev()]}, "QAF-1")
        self.assertIn("Cursor-reported", md)
        self.assertIn("window-attributed, approximate", md)
        self.assertIn("tokens only", md)
        self.assertIn("not** Bedrock list-price", md)
        self.assertNotIn("developer@company.com", md)

    def test_empty_file_reports_unknown_with_reason(self):
        self.assertIn("**Reason:**", cost.cursor_report({}, "T"))

    def test_cli_cursor_mode_needs_no_session_or_rates(self):
        r = run_cli(["--title", "QAF-1"], {"cloud": dict(CLOUD, agentId="bc-1")})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Cursor Cloud Agent bc-1", r.stdout)

    def test_cli_bad_file_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "u.json"); open(p, "w").write("not json")
            r = subprocess.run([sys.executable, os.path.join(SKILL, "cost-report.py"), "--usage-source", "cursor", "--cursor-usage", p],
                               capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("unusable", r.stderr)

    def test_refresh_twice_is_identical(self):
        data = {"cloud": dict(CLOUD, agentId="bc-1"), "events": [ev()]}
        self.assertEqual(run_cli([], data).stdout, run_cli([], data).stdout)

    def test_claude_mode_unchanged_default(self):
        r = subprocess.run([sys.executable, os.path.join(SKILL, "cost-report.py")], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--session", r.stderr)


class Fetch(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self._orig = fetch.http_json
        fetch.http_json = self.fake

    def tearDown(self):
        fetch.http_json = self._orig

    def fake(self, method, url, key, body=None):
        self.calls.append((method, url, key, body))
        if method == "GET":
            return CLOUD
        page = body["page"]
        return {"usageEvents": [ev(ts=str(1790899200000 + page))], "pagination": {"currentPage": page, "hasNextPage": page < 2}}

    def test_cloud_fetch(self):
        r = fetch.fetch_cloud("bc-0001", "k")
        self.assertEqual(self.calls[0][:2], ("GET", "https://api.cursor.com/v1/agents/bc-0001/usage"))
        self.assertEqual(r["totalUsage"]["inputTokens"], 1000)
        self.assertEqual(len(r["runs"]), 2)

    def test_agent_id_validated(self):
        with self.assertRaises(ValueError):
            fetch.fetch_cloud("../x?y", "k")

    def test_events_paginate_and_filter(self):
        evs = fetch.fetch_events("a@b.com", 1, 2, "k")
        self.assertEqual(len(evs), 2)
        m, url, _, body = self.calls[0]
        self.assertEqual((m, url), ("POST", "https://api.cursor.com/teams/filtered-usage-events"))
        self.assertEqual((body["email"], body["startDate"], body["endDate"], body["pageSize"]), ("a@b.com", 1, 2, 1000))

    def test_time_parsing(self):
        self.assertEqual(fetch.to_ms("2026-10-02T00:00:00Z"), 1790899200000)
        self.assertEqual(fetch.to_ms("1790899200000"), 1790899200000)
        with self.assertRaises(ValueError):
            fetch.to_ms("yesterday")

    def test_key_never_missing_silently(self):
        with self.assertRaises(FileNotFoundError):
            fetch.read_key({})
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "k")
            open(p, "w").write("# c\nCURSOR_API_KEY='sekret'\n")
            self.assertEqual(fetch.read_key({"CURSOR_API_KEY_FILE": p}), "sekret")
            open(p, "w").write("OTHER=1\n")
            with self.assertRaises(FileNotFoundError):
                fetch.read_key({"CURSOR_API_KEY_FILE": p})

    def run_main(self, argv, env):
        old = dict(os.environ)
        os.environ.pop("CURSOR_API_KEY_FILE", None)
        os.environ.update(env)
        out, err = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = fetch.main(argv)
        finally:
            os.environ.clear(); os.environ.update(old)
        return rc, out.getvalue(), err.getvalue()

    def test_main_without_key_exits_3(self):
        rc, _, err = self.run_main(["--agent-id", "bc-1"], {})
        self.assertEqual(rc, 3)
        self.assertIn("Cursor API key not configured", err)
        self.assertEqual(self.calls, [])

    def test_main_writes_normalized_json_that_report_reads(self):
        with tempfile.TemporaryDirectory() as d:
            kf = os.path.join(d, "k"); open(kf, "w").write("CURSOR_API_KEY=sekret\n")
            rc, out, err = self.run_main(["--agent-id", "bc-1", "--user-email", "a@b.com", "--since", "1790899200000", "--until", "1790902800000"],
                                         {"CURSOR_API_KEY_FILE": kf})
        self.assertEqual(rc, 0, err)
        self.assertNotIn("sekret", out + err)
        data = json.loads(out)
        self.assertEqual(data["window"], {"since": 1790899200000, "until": 1790902800000})
        rows = cost.cursor_summary(data)["rows"]
        self.assertEqual([r["kind"] for r in rows], ["cursor-cloud", "cursor-local"])

    def test_api_error_is_specific(self):
        def boom(*a, **k):
            raise fetch.FetchError("HTTP 401 from /v1/agents/bc-1/usage")
        fetch.http_json = boom
        with tempfile.TemporaryDirectory() as d:
            kf = os.path.join(d, "k"); open(kf, "w").write("CURSOR_API_KEY=sekret\n")
            rc, _, err = self.run_main(["--agent-id", "bc-1"], {"CURSOR_API_KEY_FILE": kf})
        self.assertEqual(rc, 4)
        self.assertTrue(err.startswith("Cursor API error: HTTP 401"))
        self.assertNotIn("sekret", err)

    def test_key_not_a_cli_argument(self):
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                fetch.main(["--agent-id", "bc-1", "--api-key", "x"])


if __name__ == "__main__":
    unittest.main()

"""Offline tests for refresh-cost.py: --refresh and --check-fresh (stdlib unittest, no network, no real keys).

HTTP to the artifacts service is replaced by an in-memory fake (`rc.http`), and Cursor's API by
`rc.fetch.http_json`, the same monkeypatch style as test_cursor.py.
Run: python3 -m unittest discover -s tests/pr-lifecycle   (from the repo root)
"""
import contextlib, datetime, importlib.util, io, json, os, re, shutil, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(os.path.dirname(HERE)), "skills", "devex", "local-development", "pr-lifecycle")
sys.path.insert(0, HERE)
import test_cost as tc  # noqa: E402  (session/card fixtures)
import test_cursor as tcur  # noqa: E402  (Cursor fixtures)

spec = importlib.util.spec_from_file_location("refresh_cost", os.path.join(SKILL, "refresh-cost.py"))
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)

KEY = "sekrit-artifacts-key-0001"
CURSOR_KEY = "sekrit-cursor-key-0002"
BASE = "http://artifacts.fake.local/s/ai-sdlc-artifacts"
T0 = datetime.datetime(2026, 10, 2, 12, 0, 0, tzinfo=datetime.timezone.utc)

README = """# AI-SDLC Audit Trail — QAF-1

| Step | Skill | Status |
|------|-------|--------|
| [00 — Dispatch](%(b)s/r/7/00-dispatch) | — | ✅ |
| [01 — Ticket](%(b)s/r/7/01-ticket) | — | ✅ |
| [03 — Plan](%(b)s/r/7/03-dev-plan) | — | ✅ |
| [04 — Implement](%(b)s/r/7/04-implement) | — | ✅ |
| 05 — Simplify | simplify | ✅ |
| 06 — CI | — | ✅ |
| 07 — QA | — | ⏳ pending |
""" % {"b": BASE}

OVERRIDES = {"stages": [{"row": "04 — Implement", "from": "2026-10-01T10:00:00", "to": "2026-10-01T10:00:03", "agents": []},
                        {"row": "05 — Simplify", "from": "2026-10-01T10:00:03", "to": "2026-10-01T10:00:05", "agents": []}]}


def wr(path, text):
    with open(path, "w") as f:
        f.write(text)


class FakeService:
    """In-memory ai-sdlc-artifacts: stages keep history with a createdAt that increases per POST."""

    def __init__(self):
        self.store, self.history, self.calls, self.n = {}, [], [], 0
        self.fail_post = None
        self.down = False
        self.post_status = 200

    def put(self, repo, pr, stage, content, age_s=None):
        self.n += 1
        t = T0 + datetime.timedelta(seconds=self.n if age_s is None else age_s)
        self.store[(repo, str(pr), stage)] = content
        self.history.append({"repo": repo, "pr": str(pr), "stage": stage, "createdAt": t.strftime("%Y-%m-%dT%H:%M:%S.000Z")})

    def http(self, method, url, key, body=None):
        self.calls.append((method, url, key, body))
        if self.down:
            raise rc.ServiceError("URLError calling the artifacts service")
        path = url[len(BASE):].split("?")[0].strip("/").split("/")
        if method == "POST":
            if self.fail_post == body["stage"]:
                return 500, ""
            self.put(body["repo"], body["pr"], body["stage"], body["content"])
            return self.post_status, json.dumps({"ok": True})
        if len(path) == 3:   # artifacts/repo/pr
            repo, pr = path[1], path[2]
            return 200, json.dumps({"artifacts": [{k: h[k] for k in ("stage", "createdAt")} for h in self.history if (h["repo"], h["pr"]) == (repo, pr)]})
        repo, pr, stage = path[1], path[2], path[3]
        c = self.store.get((repo, pr, stage))
        return (200, c) if c is not None else (404, "")

    def stage(self, name, repo="r", pr="7"):
        return self.store.get((repo, pr, name))

    def posts(self, stage):
        return [c for c in self.calls if c[0] == "POST" and c[3]["stage"] == stage]


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.svc = FakeService()
        self._http, rc.http = rc.http, self.svc.http
        self._fp, rc.fetch_prices_card = rc.fetch_prices_card, lambda region: None
        self._ch, rc.fetch.http_json = rc.fetch.http_json, self.cursor_http
        self._fc, rc.first_commit_time = rc.first_commit_time, lambda b=None: "2026-10-02T09:00:00Z"
        self.cursor_calls, self.cursor_error = [], None
        self.addCleanup(self.restore)
        self.keyfile = self.path("api.env")
        wr(self.keyfile, "API_KEY=%s\n" % KEY)
        self.cursor_key = self.path("cursor.env")
        wr(self.cursor_key, "CURSOR_API_KEY=%s\n" % CURSOR_KEY)
        self.cfg_lines = ['artifacts_base_url: "%s"' % BASE, "artifacts_api_key_source: %s" % self.keyfile]
        self.overrides = self.path("overrides.json")
        wr(self.overrides, json.dumps(OVERRIDES))
        self.session = tc.write_session(self.d.name, tc.session_entries())
        self.put_card(0)
        self.svc.put("r", 7, "README", README)
        self._env = dict(os.environ)
        os.environ.pop("CURSOR_AGENT_ID", None)
        os.environ.pop("COST_OVERRIDES", None)
        os.environ.pop("CURSOR_SINCE", None)
        self.addCleanup(self.restore_env)

    def restore(self):
        rc.http, rc.fetch_prices_card, rc.fetch.http_json, rc.first_commit_time = self._http, self._fp, self._ch, self._fc

    def restore_env(self):
        os.environ.clear()
        os.environ.update(self._env)

    def path(self, name):
        return os.path.join(self.d.name, name)

    def put_card(self, days_ago, card=None, as_of=None):
        day = (rc.utc_today() - datetime.timedelta(days=days_ago)).isoformat()
        c = dict(card or tc.GOOD_CARD, as_of=as_of or (day + "T00:00:00Z"))
        self.svc.put("_shared", 0, day, json.dumps(c))
        return day

    def cursor_http(self, method, url, key, body=None):
        self.cursor_calls.append((method, url, key, body))
        if self.cursor_error:
            raise rc.fetch.FetchError(self.cursor_error)
        if method == "GET":
            return dict(tcur.CLOUD)
        return {"usageEvents": [tcur.ev(ts=str(rc.utc_now_ms() - 3600000), cents=41.5)], "pagination": {"hasNextPage": False}}

    def config(self, *extra):
        p = self.path("pr-lifecycle.yml")
        wr(p, "\n".join(self.cfg_lines + list(extra)) + "\n")
        return p

    def run_main(self, *argv, session=True, overrides=True, config=None):
        args = list(argv)
        args += ["--config", config or self.config(), "--projects-dir", self.path("no-projects")]
        if "--check-fresh" not in args:
            if session:
                args += ["--session", self.session]
            if overrides:
                args += ["--overrides", self.overrides]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = rc.main(args)
        return code, out.getvalue(), err.getvalue()

    def refresh(self, *extra, **kw):
        return self.run_main("--refresh", "--repo", "r", "--pr", "7", "--ticket", "QAF-1", *extra, **kw)

    def check(self, **kw):
        return self.run_main("--check-fresh", "--repo", "r", "--pr", "7", **kw)

    def rows(self):
        return {rc.strip_link(split[0]): split for split in (rc.split_row(l) for l in self.svc.stage("README").splitlines() if l.startswith("|") and "---" not in l and "Step" not in l)}

    def total(self):
        return [l for l in self.svc.stage("README").splitlines() if l.startswith("Total:")]

    def assertNoSecrets(self, *texts):
        blob = "\n".join(texts) + "\n".join(str(c[3]) for c in self.svc.calls if c[0] == "POST")
        for s in (KEY, CURSOR_KEY):
            self.assertNotIn(s, blob)


class RefreshTranscript(Base):
    def test_transcript_source_posts_cost_and_rewrites_readme(self):
        code, out, err = self.refresh()
        self.assertEqual(code, 0, err)
        md = self.svc.stage("09-cost")
        self.assertIn("list price", md.lower())
        self.assertIn("## By group", md)
        (t,) = self.total()
        self.assertRegex(t, r"^Total: ~\$\d+\.\d\d \(est\., PR total = core \+ quality gates \+ audit recording; audit overhead ~\$\d+\.\d\d, \d+%; skill development excluded\)")
        self.assertIn("[09 — Cost](%s/r/7/09-cost)" % BASE, t)
        self.assertTrue(t.endswith("— interim"))
        self.assertEqual(out.strip().splitlines()[-1], "Cost: " + t[len("Total: "):-len(" — [09 — Cost](%s/r/7/09-cost) — interim" % BASE)] + " (interim)")
        self.assertNoSecrets(out, err)

    def test_row_cells_follow_the_rules(self):
        self.refresh()
        rows = self.rows()
        for r in ("00 — Dispatch", "01 — Ticket", "06 — CI"):
            self.assertEqual(rows[r][3:5], ["—", "—"], r)
        self.assertRegex(rows["04 — Implement"][3], r"^\d+(k|M)?$")
        self.assertRegex(rows["04 — Implement"][4], r"^\$\d+\.\d\d")
        self.assertNotIn("09", rows["04 — Implement"][3] + rows["04 — Implement"][4])
        self.assertEqual(rows["03 — Plan"][3:5], ["unknown", "unknown"])   # model work, no window override
        self.assertEqual(rows["07 — QA"][3:5], ["—", "—"])                   # still pending: left alone
        hdr = [l for l in self.svc.stage("README").splitlines() if l.startswith("| Step")][0]
        self.assertIn("Tokens", hdr)
        self.assertIn("Est. cost", hdr)

    def test_total_is_tokens_only_when_a_model_has_no_price(self):
        self.svc.store.clear(); self.svc.history.clear(); self.svc.put("r", 7, "README", README)
        card = json.loads(json.dumps(tc.GOOD_CARD)); card["models"] = {"claude-other-1": tc.GOOD_CARD["models"]["claude-sonnet-5-5"]}
        self.put_card(0, card)
        self.refresh()
        self.assertRegex(self.total()[0], r"^Total: [\d,]+ tokens \(est\., tokens only")

    def test_model_prices_without_a_card(self):
        self.svc.store.clear(); self.svc.history.clear(); self.svc.put("r", 7, "README", README)
        code, out, _ = self.refresh(config=self.config("model_prices:", "  claude-sonnet-5-5:", "    input: 3.0", "    output: 15.0",
                                                       "    cache_read: 0.3", "    cache_write: 3.75"))
        self.assertNotIn("unknown", out)
        self.assertIn("~$", self.total()[0])

    def test_rate_card_lookback_skips_invalid_and_labels_as_of(self):
        self.svc.store.clear(); self.svc.history.clear(); self.svc.put("r", 7, "README", README)
        bad = json.loads(json.dumps(tc.GOOD_CARD)); bad["models"]["claude-sonnet-5-5"]["standard"]["output"] = 0
        self.put_card(1, bad)
        d2 = self.put_card(2, as_of="2026-09-30T00:00:00Z")
        self.refresh()
        self.assertIn("rates as of 2026-09-30", self.svc.stage("09-cost"))
        self.assertIn(d2, d2)

    def test_missing_card_is_fetched_and_posted_to_the_shared_slot(self):
        self.svc.store.clear(); self.svc.history.clear(); self.svc.put("r", 7, "README", README)
        rc.fetch_prices_card = lambda region: json.dumps(dict(tc.GOOD_CARD, as_of="2026-10-02T00:00:00Z"))
        self.refresh()
        shared = [c for c in self.svc.calls if c[0] == "POST" and c[3]["repo"] == "_shared"]
        self.assertEqual(len(shared), 1)
        self.assertEqual(shared[0][3]["stage"], rc.utc_today().isoformat())

    def test_no_rates_is_unknown_with_reason(self):
        self.svc.store.clear(); self.svc.history.clear(); self.svc.put("r", 7, "README", README)
        code, out, _ = self.refresh()
        self.assertEqual(code, 0)
        self.assertIn("**Reason:** no rates", self.svc.stage("09-cost"))
        self.assertEqual(out.strip().splitlines()[-1], "Cost: unknown (no rates) (interim)")

    def test_script_error_is_unknown_with_reason(self):
        code, out, _ = self.refresh(config=None, overrides=False, session=True, *["--overrides", self.path("missing.json")])
        self.assertEqual(code, 0)
        self.assertIn("**Reason:** script error", self.svc.stage("09-cost"))
        self.assertRegex(self.total()[0], r"^Total: unknown \(script error: ")
        self.assertEqual(self.rows()["04 — Implement"][3:5], ["unknown", "unknown"])


class RefreshCursor(Base):
    def test_cloud_agent_source(self):
        os.environ["CURSOR_AGENT_ID"] = "bc-0001"
        code, out, err = self.refresh("--final", config=self.config("cursor_api_key_source: " + self.cursor_key), session=False)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.cursor_calls[0][1], "https://api.cursor.com/v1/agents/bc-0001/usage")
        self.assertEqual(self.cursor_calls[0][2], CURSOR_KEY)         # read from the key file, not argv
        self.assertIn("Cursor Cloud Agent bc-0001", self.svc.stage("09-cost"))
        self.assertNotIn("Reason:", self.svc.stage("09-cost"))
        self.assertIn("Total: cloud agent 7,500 tokens", self.total()[0])
        self.assertNotIn("$", self.total()[0])
        self.assertEqual(self.rows()["04 — Implement"][3:5], ["n/a", "n/a"])
        self.assertEqual(self.rows()["06 — CI"][3:5], ["—", "—"])
        self.assertNoSecrets(out, err)

    def test_local_session_uses_first_commit_window_and_labels_basis(self):
        code, out, _ = self.refresh(config=self.config("cursor_api_key_source: " + self.cursor_key, "cursor_user_email: dev@example.invalid"), session=False)
        self.assertEqual(code, 0)
        post = [c for c in self.cursor_calls if c[0] == "POST"][0]
        self.assertEqual(post[3]["email"], "dev@example.invalid")
        self.assertEqual(post[3]["startDate"], rc.fetch.to_ms("2026-10-02T09:00:00Z"))
        md = self.svc.stage("09-cost")
        self.assertIn("window-attributed, approximate", md)
        self.assertIn("$0.41 Cursor-reported", self.total()[0])
        self.assertNotIn("dev@example.invalid", md + self.svc.stage("README"))

    def test_key_not_configured_reason(self):
        os.environ["CURSOR_AGENT_ID"] = "bc-1"
        code, out, _ = self.refresh(session=False)
        self.assertEqual(self.cursor_calls, [])
        self.assertIn("**Reason:** Cursor API key not configured", self.svc.stage("09-cost"))
        self.assertEqual(self.total()[0].split(" — ")[0], "Total: unknown (Cursor API key not configured)")

    def test_api_error_reason_and_no_key_leak(self):
        os.environ["CURSOR_AGENT_ID"] = "bc-1"
        self.cursor_error = "HTTP 401 from /v1/agents/bc-1/usage"
        code, out, err = self.refresh(config=self.config("cursor_api_key_source: " + self.cursor_key), session=False)
        self.assertEqual(code, 0)
        self.assertIn("**Reason:** Cursor API error: HTTP 401 from /v1/agents/bc-1/usage", self.svc.stage("09-cost"))
        self.assertNoSecrets(out, err, self.svc.stage("09-cost"), self.svc.stage("README"))

    def test_local_window_unknown(self):
        rc.first_commit_time = lambda b=None: None
        code, out, _ = self.refresh(config=self.config("cursor_api_key_source: " + self.cursor_key, "cursor_user_email: a@b.c"), session=False)
        self.assertIn("Cursor local window unknown", self.svc.stage("09-cost"))

    def test_later_success_replaces_unknown(self):
        os.environ["CURSOR_AGENT_ID"] = "bc-1"
        cfg = self.config("cursor_api_key_source: " + self.cursor_key)
        self.cursor_error = "HTTP 401 from /v1/agents/bc-1/usage"
        self.refresh(config=cfg, session=False)
        self.assertIn("Reason:", self.svc.stage("09-cost"))
        self.cursor_error = None
        self.refresh(config=cfg, session=False)
        self.assertNotIn("Reason:", self.svc.stage("09-cost"))
        self.assertEqual(len(self.total()), 1)
        self.assertIn("cloud agent 7,500 tokens", self.total()[0])


class RefreshUnknown(Base):
    def test_no_source_is_unknown_with_reason_everywhere(self):
        code, out, _ = self.refresh(session=False)
        self.assertEqual(code, 0)
        md = self.svc.stage("09-cost")
        self.assertIn("**Tokens:** unknown", md)
        self.assertIn("**Reason:** no Claude Code transcript and Cursor not configured", md)
        self.assertEqual(self.total()[0].split(" — ")[0], "Total: unknown (no Claude Code transcript and Cursor not configured)")
        rows = self.rows()
        for r in ("03 — Plan", "04 — Implement", "05 — Simplify"):
            self.assertEqual(rows[r][3:5], ["unknown", "unknown"], r)
        for r in ("00 — Dispatch", "01 — Ticket", "06 — CI"):
            self.assertEqual(rows[r][3:5], ["—", "—"], r)
        self.assertEqual(out.strip().splitlines()[-1], "Cost: unknown (no Claude Code transcript and Cursor not configured) (interim)")


class ReadmeRules(Base):
    def seeded(self, tok, cost_cell, row="04 — Implement"):
        self.svc.put("r", 7, "README", README.replace("| Step | Skill | Status |", "| Step | Skill | Status | Tokens | Est. cost |").replace("|------|-------|--------|", "|------|-------|--------|--------|-----------|")
                     .replace("| [04 — Implement](%s/r/7/04-implement) | — | ✅ |" % BASE, "| [04 — Implement](%s/r/7/04-implement) | — | ✅ | %s | %s |" % (BASE, tok, cost_cell)))

    def computed(self):
        self.refresh()
        return self.rows()["04 — Implement"][3:5]

    def test_figures_within_ten_percent_are_kept_and_larger_gaps_replaced(self):
        self.refresh()
        tok, c = self.rows()["04 — Implement"][3:5]
        n = rc.parse_tokens(tok)
        self.assertIsNotNone(n)
        # keep when within 10% (a slightly different rendering of the same figures survives)
        self.seeded("%d" % int(n * 1.05), c)
        self.refresh()
        self.assertEqual(self.rows()["04 — Implement"][3], "%d" % int(n * 1.05))
        # replace when off by more than 10%
        self.seeded("%d" % int(n * 3), "$99.99")
        self.refresh()
        self.assertEqual(self.rows()["04 — Implement"][3:5], [tok, c])

    def test_pointer_or_blank_cells_become_figures_or_unknown(self):
        self.seeded("see 09-cost", "see 09-cost")
        self.refresh()
        self.assertNotIn("see", " ".join(self.rows()["04 — Implement"][3:5]))
        self.seeded("see 07", "")
        self.refresh(overrides=False)   # no window overrides: cannot be windowed
        self.assertEqual(self.rows()["04 — Implement"][3:5], ["unknown", "unknown"])

    def test_unwindowed_row_keeps_real_figures_from_pr_prepare(self):
        self.seeded("95k", "$0.20")
        self.refresh(overrides=False)
        self.assertEqual(self.rows()["04 — Implement"][3:5], ["95k", "$0.20"])

    def test_total_line_is_unique_and_inserted_after_the_table(self):
        self.svc.put("r", 7, "README", README + "\nTotal: old (a)\n\nnotes\n\nTotal: old (b)\n")
        self.refresh()
        self.assertEqual(len(self.total()), 1)
        self.svc.put("r", 7, "README", README + "\nnotes below\n")
        self.refresh()
        lines = self.svc.stage("README").splitlines()
        i = [k for k, l in enumerate(lines) if l.startswith("Total:")][0]
        self.assertTrue(lines[i - 1] == "" and lines[i - 2].startswith("|"))
        self.assertIn("notes below", lines)

    def test_no_readme_still_posts_cost(self):
        del self.svc.store[("r", "7", "README")]
        code, out, _ = self.refresh()
        self.assertEqual(code, 0)
        self.assertIsNotNone(self.svc.stage("09-cost"))
        self.assertIn("no README", out)


class RefreshFinalAndIdempotence(Base):
    def test_final_drops_interim_and_adds_footer(self):
        self.refresh("--final")
        r = self.svc.stage("README")
        self.assertNotIn("interim", self.total()[0])
        self.assertTrue(r.rstrip().endswith(re.search(r"\*\*Cost:\*\*.*", r).group(0)))
        self.assertRegex(r, r"\n\n\*\*Result:\*\* ✅ Ready for external review\n\n\*\*Cost:\*\* ~\$\d")
        self.assertEqual(r.count("**Result:**"), 1)
        self.assertEqual(r.count("**Cost:**"), 1)

    def test_final_keeps_an_existing_result_and_accepts_an_override(self):
        self.svc.put("r", 7, "README", README + "\n**Result:** 🔧 findings fixed, ready\n")
        self.refresh("--final")
        self.assertIn("**Result:** 🔧 findings fixed, ready", self.svc.stage("README"))
        self.refresh("--final", "--result", "✅ Ready")
        self.assertIn("**Result:** ✅ Ready\n", self.svc.stage("README"))
        self.assertEqual(self.svc.stage("README").count("**Result:**"), 1)

    def test_final_draft_sets_the_draft_result(self):
        self.refresh("--final", "--draft")
        self.assertIn("**Result:** %s\n\n**Cost:**" % rc.DRAFT_RESULT, self.svc.stage("README"))
        self.assertEqual(self.svc.stage("README").count("**Result:**"), 1)

    def test_final_config_failed_sets_its_own_result(self):
        self.refresh("--final", "--config-failed")
        r = self.svc.stage("README")
        self.assertIn("**Result:** %s\n" % rc.CONFIG_FAILED_RESULT, r)
        self.assertNotIn("auto_ready: false", r)

    def test_a_later_ready_run_replaces_a_not_ready_result(self):
        for flag in ("--draft", "--config-failed"):
            with self.subTest(flag):
                self.refresh("--final", flag)
                self.refresh("--final")  # auto_ready is true now: this run undrafts
                r = self.svc.stage("README")
                self.assertIn("**Result:** ✅ Ready for external review\n", r)
                self.assertNotIn("not marked ready", r)
                self.assertEqual(r.count("**Result:**"), 1)

    def test_result_flags_are_exclusive_and_need_final(self):
        for extra in (("--draft",), ("--config-failed",), ("--result", "x"),
                      ("--final", "--draft", "--result", "x"), ("--final", "--draft", "--config-failed")):
            with self.subTest(extra=extra):
                self.svc.put("r", 7, "README", README)
                code, out, err = self.refresh(*extra)
                self.assertEqual(code, 0)  # never fails a step
                self.assertRegex(out.strip().splitlines()[-1], r"^Cost: unknown \(script error: .+\)$")
                self.assertEqual(self.svc.stage("README"), README)  # nothing written

    def test_interim_adds_no_footer(self):
        self.refresh()
        self.assertNotIn("**Result:**", self.svc.stage("README"))
        self.assertNotIn("**Cost:**", self.svc.stage("README"))

    def test_double_run_is_identical(self):
        for extra in ((), ("--final",)):
            self.refresh(*extra)
            first = (self.svc.stage("09-cost"), self.svc.stage("README"))
            self.refresh(*extra)
            self.assertEqual(first, (self.svc.stage("09-cost"), self.svc.stage("README")))
            self.assertEqual(len(self.total()), 1)

    def test_cursor_double_run_is_identical(self):
        os.environ["CURSOR_AGENT_ID"] = "bc-1"
        cfg = self.config("cursor_api_key_source: " + self.cursor_key)
        self.refresh(config=cfg, session=False)
        first = (self.svc.stage("09-cost"), self.svc.stage("README"))
        self.refresh(config=cfg, session=False)
        self.assertEqual(first, (self.svc.stage("09-cost"), self.svc.stage("README")))


class CumulativeCost(Base):
    """Cost only grows: a refresh never records a lower total than 09-cost already holds."""

    def usd(self, text):
        return float(re.search(r"~\$([\d.]+)", text).group(1))

    def second_session(self, scale=3):
        d = os.path.join(self.d.name, "other")
        os.makedirs(d)
        ents = tc.session_entries()
        for e in ents:
            u = (e.get("message") or {}).get("usage")
            if u:
                for k in ("input_tokens", "output_tokens"):
                    if k in u:
                        u[k] *= scale
        p = tc.write_session(d, ents)
        q = os.path.join(d, "other-session.jsonl")   # the ledger keys on the file stem
        os.rename(p, q)
        return q

    def total_usd(self):
        return self.usd(self.total()[0])

    def test_ledger_is_recorded_and_rerun_is_stable(self):
        self.refresh()
        md = self.svc.stage("09-cost")
        self.assertIn("<!-- cost-ledger:", md)
        a = self.total_usd()
        self.refresh()
        self.assertEqual(self.total_usd(), a)
        self.assertEqual(self.svc.stage("09-cost").count("cost-ledger:"), 1)

    def test_two_sessions_sum(self):
        self.refresh()
        one = self.total_usd()
        s2 = self.second_session()
        code, out, _ = self.refresh("--session", s2, session=False)
        sessions = json.loads(re.search(r"cost-ledger: (\{.*?\})\s*-->", self.svc.stage("09-cost")).group(1))["sessions"]
        self.assertEqual(len(sessions), 2)
        total = round(sum(sessions.values()), 2)
        self.assertEqual(self.total_usd(), total)   # the sum, not just "greater": the first session is kept
        self.assertGreater(total, one)
        self.assertIn("kept: recorded", out)
        row = re.search(r"\| \*\*PR total[^|]*\| [^|]*\| [^|]*\| [^|]*\| \*\*~\$([\d.]+)\*\*", self.svc.stage("09-cost"))
        self.assertEqual(float(row.group(1)), total)   # the stage the README links to shows the cumulative total

    def test_rows_do_not_shrink_when_a_smaller_session_is_refreshed(self):
        s2 = self.second_session()
        self.refresh("--session", s2, session=True)     # big session first, rows priced from both
        big = self.rows()["04 — Implement"][3]
        self.refresh(session=True)                       # now refresh only the small one
        self.assertEqual(self.rows()["04 — Implement"][3], big)

    def test_rows_do_not_shrink_when_every_session_is_priced_small_first(self):
        s2 = self.second_session()
        self.refresh("--session", s2, session=True)     # both sessions, big one recorded
        big = self.rows()["04 — Implement"][3:5]
        self.refresh("--session", self.session, "--session", s2, session=False)   # small first, everything priced
        self.assertEqual(self.rows()["04 — Implement"][3:5], big)

    def test_allow_decrease_that_prices_nothing_keeps_the_recorded_figure(self):
        self.refresh()
        before = (self.svc.stage("09-cost"), self.svc.stage("README"))
        code, out, _ = self.refresh("--allow-decrease", session=False)
        self.assertIn("(kept: this refresh gave", out.strip().splitlines()[-1])
        self.assertEqual(before, (self.svc.stage("09-cost"), self.svc.stage("README")))

    def test_keep_path_still_honours_final(self):
        self.refresh()
        a = self.total_usd()
        code, out, _ = self.refresh("--final", session=False)    # prices nothing, but --final must still finish the README
        self.assertEqual(self.total_usd(), a)
        self.assertNotIn("interim", self.total()[0])
        self.assertIn("**Result:**", self.svc.stage("README"))

    def test_keep_path_reposts_the_recorded_stage(self):
        self.refresh()
        n, md = len(self.svc.posts("09-cost")), self.svc.stage("09-cost")
        self.refresh(session=False)
        self.assertEqual(len(self.svc.posts("09-cost")), n + 1)   # a newer version keeps --check-fresh happy
        self.assertEqual(self.svc.stage("09-cost"), md)

    def test_same_stem_later_single_refresh_hits_its_own_entry(self):
        s2 = self.second_session()
        s3 = os.path.join(self.d.name, "x", os.path.basename(self.session))
        os.makedirs(os.path.dirname(s3))
        shutil.copy(s2, s3)
        s1 = os.path.join(self.d.name, "y", os.path.basename(self.session))
        os.makedirs(os.path.dirname(s1))
        shutil.copy(self.session, s1)
        self.refresh("--session", s1, "--session", s3, session=False)
        led = lambda: json.loads(re.search(r"cost-ledger: (\{.*?\})\s*-->", self.svc.stage("09-cost")).group(1))["sessions"]
        before = led()
        self.refresh("--session", s3, session=False)           # just one of the pair, in a later run
        self.assertEqual(led(), before)

    def test_single_session_then_colliding_pair_does_not_double_count(self):
        s2 = self.second_session()
        a = os.path.join(self.d.name, "a", os.path.basename(self.session))
        os.makedirs(os.path.dirname(a))
        shutil.copy(self.session, a)
        b = os.path.join(self.d.name, "b", os.path.basename(self.session))
        os.makedirs(os.path.dirname(b))
        shutil.copy(s2, b)
        self.refresh("--session", a, session=False)
        self.refresh("--session", a, "--session", b, session=False)
        sessions = json.loads(re.search(r"cost-ledger: (\{.*?\})\s*-->", self.svc.stage("09-cost")).group(1))["sessions"]
        self.assertEqual(len(sessions), 2)
        self.assertFalse([k for k in sessions if "@" not in k])

    def test_same_stem_in_two_dirs_are_separate_sessions(self):
        s2 = self.second_session()
        s3 = os.path.join(self.d.name, "x", os.path.basename(self.session))
        os.makedirs(os.path.dirname(s3))
        shutil.copy(s2, s3)
        s1 = os.path.join(self.d.name, "y", os.path.basename(self.session))
        os.makedirs(os.path.dirname(s1))
        shutil.copy(self.session, s1)
        self.refresh("--session", s1, "--session", s3, session=False)
        sessions = json.loads(re.search(r"cost-ledger: (\{.*?\})\s*-->", self.svc.stage("09-cost")).group(1))["sessions"]
        self.assertEqual(len(sessions), 2)

    def test_unreadable_session_keeps_its_recorded_cost(self):
        s2 = self.second_session()
        self.refresh("--session", s2, session=True)   # prices both
        both = self.total_usd()
        os.remove(s2)
        self.refresh()                                  # only the first is priced now
        self.assertEqual(self.total_usd(), both)

    def test_lower_figure_for_same_session_is_ignored(self):
        self.refresh()
        a = self.total_usd()
        wr(self.session, "")   # truncated transcript: same id, much lower cost
        self.refresh("--session", self.session, session=False)
        self.assertEqual(self.total_usd(), a)

    def test_legacy_total_is_a_floor(self):
        self.svc.put("r", 7, "09-cost", "# old report, no ledger")
        self.svc.put("r", 7, "README", README.replace("Total: ", "Total: ~$500.00 (est.) — ") if "Total: " in README else README + "\nTotal: ~$500.00 (est.)\n")
        code, out, _ = self.refresh()
        self.assertEqual(self.total_usd(), 500.0)
        self.assertIn('"legacy": 500.0', self.svc.stage("09-cost"))

    def test_allow_decrease_starts_over(self):
        self.svc.put("r", 7, "09-cost", "# old report")
        self.svc.put("r", 7, "README", README + "\nTotal: ~$500.00 (est.)\n")
        self.refresh("--allow-decrease")
        self.assertLess(self.total_usd(), 500.0)

    def test_unknown_refresh_keeps_a_recorded_figure(self):
        self.refresh()
        before = (self.svc.stage("09-cost"), self.svc.stage("README"))
        code, out, _ = self.refresh(session=False)
        self.assertIn("(kept: this refresh gave", out.strip().splitlines()[-1])
        self.assertEqual(before, (self.svc.stage("09-cost"), self.svc.stage("README")))

    def test_unknown_with_nothing_recorded_still_writes_unknown(self):
        code, out, _ = self.refresh(session=False)
        self.assertIn("Cost: unknown", out)

    def test_merge_ledger(self):
        s, t, leg = rc.merge_ledger({"sessions": {"a": 5.0}, "legacy": 20.0}, {"a": 4.0, "b": 3.0})
        self.assertEqual((s, t, leg), ({"a": 5.0, "b": 3.0}, 20.0, 20.0))

    def test_merge_ledger_collision_never_lowers_the_total(self):
        prior = {"sessions": {"S": 10.0}, "legacy": None}
        s, t, leg = rc.merge_ledger(prior, {"S@aaaa": 1.0, "S@bbbb": 1.0})
        self.assertEqual((t, leg), (10.0, 10.0))       # the bare $10 can't be assigned to one of the pair: it becomes the floor
        self.assertNotIn("S", s)
        s, t, _ = rc.merge_ledger(prior, {"S@aaaa": 4.0, "S@bbbb": 1.0})
        self.assertEqual(t, 10.0)
        s, t, _ = rc.merge_ledger(prior, {"S@aaaa": 8.0, "S@bbbb": 7.0})
        self.assertEqual(t, 15.0)                      # real growth past the floor still counts, once

    def test_drop_sessions(self):
        rec = {"sessions": {"good": 1.0, "other": 2.0, "S@aa": 3.0, "S@bb": 4.0}, "legacy": 9.0}
        self.assertEqual(rc.drop_sessions(rec, ["other"])["sessions"], {"good": 1.0, "S@aa": 3.0, "S@bb": 4.0})
        self.assertEqual(rc.drop_sessions(rec, ["S@aa"])["legacy"], 9.0)          # the floor stays
        self.assertEqual(rec["sessions"]["other"], 2.0)                           # input untouched
        for bad in ("nope", "S"):                                                 # unknown; ambiguous stem
            with self.assertRaises(ValueError):
                rc.drop_sessions(rec, [bad])

    def ledger(self):
        return json.loads(re.search(r"cost-ledger: (\{.*?\})\s*-->", self.svc.stage("09-cost")).group(1))

    def test_collision_after_a_big_bare_entry_does_not_lower_the_total(self):
        s2 = self.second_session()
        a = os.path.join(self.d.name, "a", os.path.basename(self.session))
        os.makedirs(os.path.dirname(a))
        shutil.copy(s2, a)                              # the big one, recorded bare
        self.refresh("--session", a, session=False)
        big = self.total_usd()
        b = os.path.join(self.d.name, "b", os.path.basename(self.session))
        c = os.path.join(self.d.name, "c", os.path.basename(self.session))
        for x in (b, c):
            os.makedirs(os.path.dirname(x))
            shutil.copy(self.session, x)                # two small sessions now collide with it
        self.refresh("--session", b, "--session", c, session=False)
        self.assertGreaterEqual(self.total_usd(), big)
        self.assertEqual(len([k for k in self.ledger()["sessions"] if "@" in k]), 2)

    def test_drop_session_removes_only_that_session(self):
        s2 = self.second_session()
        self.refresh("--session", s2, session=True)     # good + other-session
        both = self.total_usd()
        code, out, _ = self.refresh("--drop-session", "other-session", session=True)
        sessions = self.ledger()["sessions"]
        self.assertNotIn("other-session", sessions)
        self.assertEqual(len(sessions), 1)
        self.assertLess(self.total_usd(), both)
        self.assertEqual(self.total_usd(), round(sum(sessions.values()), 2))

    def test_drop_session_unknown_id_changes_nothing(self):
        self.refresh()
        md, n = self.svc.stage("09-cost"), len(self.svc.posts("09-cost"))
        code, out, _ = self.refresh("--drop-session", "nope", session=True)
        self.assertIn("no such session", out)
        self.assertEqual((self.svc.stage("09-cost"), len(self.svc.posts("09-cost"))), (md, n))

    def test_drop_session_needs_a_priced_session(self):
        s2 = self.second_session()
        self.refresh("--session", s2, session=True)
        md = self.svc.stage("09-cost")
        code, out, _ = self.refresh("--drop-session", "other-session", "--session", "/no/such.jsonl", session=False)
        self.assertIn("needs a priced session", out)
        self.assertEqual(self.svc.stage("09-cost"), md)


class NeverFails(Base):
    def last(self, out):
        return out.strip().splitlines()[-1]

    def test_service_down(self):
        self.svc.down = True
        code, out, _ = self.refresh()
        self.assertEqual(code, 0)
        self.assertTrue(self.last(out).startswith("Cost: unknown ("))

    def test_missing_config(self):
        code, out, _ = self.run_main("--refresh", "--repo", "r", "--pr", "7", config=self.path("nope.yml"))
        self.assertEqual(code, 0)
        self.assertIn("Cost: unknown (artifacts service not configured", out)

    def test_missing_api_key(self):
        wr(self.keyfile, "nothing here\n")
        code, out, _ = self.refresh()
        self.assertEqual(code, 0)
        self.assertIn("Cost: unknown (artifacts API key not found", out)

    def test_bad_arguments(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = rc.main(["--refresh"])
        self.assertEqual(code, 0)
        self.assertTrue(self.last(out.getvalue()).startswith("Cost: unknown (script error"))

    def test_unexpected_exception_still_posts_unknown(self):
        orig = rc.get_card
        rc.get_card = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        self.addCleanup(setattr, rc, "get_card", orig)
        code, out, _ = self.refresh()
        self.assertEqual(code, 0)
        self.assertIn("**Reason:** script error: boom", self.svc.stage("09-cost"))

    def test_201_created_is_success(self):
        self.svc.post_status = 201
        code, out, err = self.refresh()
        self.assertEqual(code, 0, err)
        self.assertNotIn("unknown", out.strip().splitlines()[-1])
        self.assertIn("## By group", self.svc.stage("09-cost"))

    def test_post_failure_does_not_raise(self):
        self.svc.fail_post = "09-cost"
        code, out, _ = self.refresh()
        self.assertEqual(code, 0)
        self.assertTrue(self.last(out).startswith("Cost: unknown ("))

    def test_key_never_printed_even_on_error(self):
        self.svc.down = True
        code, out, err = self.refresh()
        self.assertNoSecrets(out, err)


class CheckFresh(Base):
    def seed_trail(self, cost_after=True, total="Total: ~$1.00 (est.) — [09 — Cost](x)"):
        self.svc.store.clear(); self.svc.history.clear()
        self.svc.put("r", 7, "00-dispatch", "d"); self.svc.put("r", 7, "04-implement", "i"); self.svc.put("r", 7, "06-ci", "c")
        if cost_after:
            self.svc.put("r", 7, "09-cost", "# Cost")
        self.svc.put("r", 7, "README", README + ("\n%s\n" % total if total else ""))

    def test_fresh_ok(self):
        self.seed_trail()
        code, out, err = self.check()
        self.assertEqual(code, 0, err)
        self.assertIn("cost fresh", out)

    def test_readme_newer_than_cost_is_fine(self):
        self.seed_trail()
        self.svc.put("r", 7, "README", README + "\nTotal: ~$1 — x\n")
        self.assertEqual(self.check()[0], 0)

    def test_stale_09_cost_fails_and_names_the_stage(self):
        self.seed_trail()
        self.svc.put("r", 7, "06-ci", "newer CI result")
        code, out, err = self.check()
        self.assertEqual(code, 1)
        self.assertIn("09-cost", err)
        self.assertIn("older than 06-ci", err)

    def test_missing_09_cost_fails(self):
        self.seed_trail(cost_after=False)
        code, _, err = self.check()
        self.assertEqual(code, 1)
        self.assertIn("no 09-cost artifact", err)

    def test_interim_total_fails(self):
        self.seed_trail(total="Total: ~$1.00 (est.) — [09 — Cost](x) — interim")
        code, _, err = self.check()
        self.assertEqual(code, 1)
        self.assertIn("interim", err)

    def test_missing_total_fails(self):
        self.seed_trail(total=None)
        code, _, err = self.check()
        self.assertEqual(code, 1)
        self.assertIn("no `Total:` line", err)

    def test_unknown_total_that_is_final_passes(self):
        self.seed_trail(total="Total: unknown (no rates) — [09 — Cost](x)")
        self.assertEqual(self.check()[0], 0)

    def test_service_down_fails_closed(self):
        self.seed_trail()
        self.svc.down = True
        code, _, err = self.check()
        self.assertEqual(code, 1)
        self.assertIn("cannot verify", err)

    def test_refresh_final_then_check_then_stale_then_refresh_again(self):
        self.svc.put("r", 7, "04-implement", "i")
        self.refresh("--final")
        self.assertEqual(self.check()[0], 0)
        self.svc.put("r", 7, "05-simplify", "s")
        self.assertEqual(self.check()[0], 1)
        self.refresh("--final")
        self.assertEqual(self.check()[0], 0)

    def test_interim_refresh_does_not_pass_the_gate(self):
        self.refresh()
        self.assertEqual(self.check()[0], 1)


class Helpers(unittest.TestCase):
    def test_simple_yaml_fallback(self):
        cfg = rc.simple_yaml('# c\nartifacts_base_url: "http://x/s/a"  # note\nartifacts_api_key_source: ~/.env.x\n'
                             'price_tier: standard\nmodel_prices:\n  claude-a-1:\n    input: 3.0\n    output: 15\nslack_notifications: false\nagent_models: {}\n')
        self.assertEqual(cfg["artifacts_base_url"], "http://x/s/a")
        self.assertEqual(cfg["model_prices"], {"claude-a-1": {"input": 3.0, "output": 15}})
        self.assertIs(cfg["slack_notifications"], False)
        self.assertEqual(cfg["agent_models"], {})

    def test_token_formats_roundtrip(self):
        self.assertEqual(rc.fmt_tok(412000), "412k")
        self.assertEqual(rc.fmt_tok(950), "950")
        self.assertEqual(rc.fmt_tok(1500000), "1.5M")
        self.assertEqual(rc.parse_tokens("412k"), 412000)
        self.assertEqual(rc.parse_tokens("1,234"), 1234)
        self.assertIsNone(rc.parse_tokens("see 09-cost"))

    def test_only_the_user_config_beside_the_script_is_default(self):
        args = rc.build_parser().parse_args(["--refresh", "--repo", "r", "--pr", "1"])
        self.assertEqual(args.config, "")   # default resolves to <script dir>/pr-lifecycle.yml, never a repo file
        for flag in ("--api-key", "--cursor-key", "--secret"):
            with self.assertRaises(ValueError):
                rc.build_parser().parse_args(["--refresh", "--repo", "r", "--pr", "1", flag, "x"])


class FindSession(unittest.TestCase):
    """find_session never prices a transcript that does not mention the PR (an unrelated `~` session once was)."""

    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.root = os.path.join(self.d.name, "projects")
        self.home = "/home/u"
        self.repo_dir = "/home/u/code/my_repo"
        self.now = 2_000_000_000

    def transcript(self, cwd, name, text, age_days=0):
        d = os.path.join(self.root, rc.project_key(cwd))
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, name + ".jsonl")
        wr(p, json.dumps({"message": {"content": text}}) + "\n")
        t = self.now - age_days * 86400
        os.utime(p, (t, t))
        return p

    def find(self, cwd=None, top=None):
        return rc.find_session("", self.root, "grc-evergreen", "16350", cwd=cwd or self.repo_dir + "/sub",
                               top=self.repo_dir if top is None else top, now=self.now)

    def test_explicit_session_wins(self):
        p = self.transcript(self.home, "a", "nothing")
        self.assertEqual(rc.find_session(p, self.root, "grc-evergreen", "16350"), p)
        self.assertIsNone(rc.find_session(p + ".missing", self.root, "grc-evergreen", "16350"))

    def test_project_key_matches_claude_code(self):
        self.assertEqual(rc.project_key("/Users/j.r/code/my_repo x"), "-Users-j-r-code-my-repo-x")

    def test_unrelated_home_session_is_never_used(self):
        self.transcript(self.home, "unrelated", "some other work")
        self.assertIsNone(self.find())

    def test_walk_up_stops_at_git_toplevel(self):
        self.transcript(self.home, "home", "https://github.com/Workiva/grc-evergreen/pull/16350", age_days=30)
        self.assertIsNone(self.find())

    def test_newest_local_session_that_mentions_the_pr(self):
        old = self.transcript(self.repo_dir, "old", "gh pr view https://github.com/Workiva/grc-evergreen/pull/16350", age_days=1)
        self.transcript(self.repo_dir, "newer", "a different PR: grc-evergreen/pull/16351")
        self.assertEqual(self.find(), old)

    def test_session_started_in_another_repo_is_found(self):
        other = self.transcript("/home/u/code/tooling", "s", "POST artifacts/grc-evergreen/16350/08-review-round-01", age_days=2)
        self.assertEqual(self.find(), other)

    def test_old_sessions_elsewhere_are_ignored(self):
        self.transcript("/home/u/code/tooling", "s", "grc-evergreen/pull/16350", age_days=rc.SESSION_LOOKBACK_DAYS + 1)
        self.assertIsNone(self.find())

    def test_reference_must_be_exact(self):
        p = self.transcript(self.repo_dir, "nl", "done\nWorkiva/grc-evergreen/16350")   # JSON-escaped newline before the ref
        self.assertEqual(self.find(), p)
        os.remove(p)
        for text in ("grc-evergreen/163500", "xgrc-evergreen/16350", "grc-evergreen-bugbot/16350"):
            self.transcript("/home/u/code/t", "s", text)
            self.assertIsNone(self.find(), text)

    def test_refresh_command_flags_count_as_a_mention(self):
        p = self.transcript(self.repo_dir, "flags", "python3 refresh-cost.py --refresh --repo grc-evergreen --pr 16350")
        self.assertEqual(self.find(), p)
        os.remove(p)
        self.transcript(self.repo_dir, "other", "--repo grc-evergreen --pr 163501")
        self.assertIsNone(self.find())

    def test_flags_form_tolerates_quotes_and_line_continuations(self):
        p = self.transcript(self.repo_dir, "qf", 'refresh-cost.py --refresh --repo "grc-evergreen" \\\n  --pr 16350')
        self.assertEqual(self.find(), p)

    def test_no_git_toplevel_only_checks_the_cwd(self):
        self.transcript("/home/u/code", "parent", "grc-evergreen/pull/16350", age_days=30)
        self.assertIsNone(self.find(cwd="/home/u/code/scratch", top=""))
        here = self.transcript("/home/u/code/scratch", "here", "grc-evergreen/pull/16350", age_days=30)
        self.assertEqual(self.find(cwd="/home/u/code/scratch", top=""), here)

    def test_match_across_read_chunks(self):
        p = self.transcript(self.repo_dir, "big", "")
        with open(p, "w") as f:
            f.write("x" * ((1 << 20) - 6) + " grc-evergreen/pull/16350\n")
        self.assertEqual(self.find(), p)


class ReviewStages(Base):
    """Per-round README figures for /pr-prepare rounds without hand-written overrides."""

    def rounds_session(self):
        d = self.path("rounds")
        os.makedirs(d, exist_ok=True)
        return tc.write_session(d, self.entries())

    def entries(self):
        R, U = tc.reply, tc.usage
        post = lambda n: ("Bash", {"command": "post_artifact 08-review-round-%02d body" % n})
        return [
            tc.prompt("2026-10-01T09:59:00Z", "status please"),
            R("2026-10-01T09:59:30Z", "m0", [("Bash", {"command": "git status"})], U(100, 100)),
            R("2026-10-01T10:00:00Z", "m1", [("Bash", {"command": "gh pr view https://github.com/o/r/pull/7"})], U(1000, 1000)),
            R("2026-10-01T10:01:00Z", "m2", [post(1)], U(1000, 1000)),
            R("2026-10-01T10:02:00Z", "m3", [("Agent", {"description": "gate", "prompt": "read 08-review-round-01 first"})], U(1000, 1000)),
            R("2026-10-01T10:03:00Z", "m4", [post(2)], U(1000, 1000)),
            R("2026-10-01T10:04:00Z", "m5", [post(2)], U(1000, 1000)),
            R("2026-10-01T10:05:00Z", "m6", [("Bash", {"command": "echo done"})], U(1000, 1000)),
        ]

    def test_windows_are_contiguous_and_skip_agent_prompts(self):
        st = rc.review_stages(self.rounds_session(), "r", "7")
        self.assertEqual([(s["row"], s["from"], s["to"]) for s in st], [
            ("08 — Code Review 1", "2026-10-01T10:00:00Z", "2026-10-01T10:02:00Z"),
            ("08 — Code Review 2", "2026-10-01T10:02:00Z", "2026-10-01T10:05:00Z")])
        self.assertTrue(all(s["agents_in_window"] for s in st))

    def test_round_named_in_the_same_turn_as_the_next_has_no_window_and_does_not_crash(self):
        R, U = tc.reply, tc.usage
        both = ("Bash", {"command": "get 08-review-round-01 08-review-round-02"})
        entries = [
            tc.prompt("2026-10-01T09:59:00Z", "go"),
            R("2026-10-01T10:00:00Z", "m1", [("Bash", {"command": "gh pr view https://github.com/o/r/pull/7"})], U(1000, 1000)),
            R("2026-10-01T10:01:00Z", "m2", [both], U(1000, 1000)),
            R("2026-10-01T10:02:00Z", "m3", [("Bash", {"command": "post_artifact 08-review-round-02 x"})], U(1000, 1000)),
            R("2026-10-01T10:03:00Z", "m4", [("Bash", {"command": "echo done"})], U(1000, 1000)),
        ]
        d = self.path("same_turn"); os.makedirs(d, exist_ok=True)
        st = rc.review_stages(tc.write_session(d, entries), "r", "7")
        self.assertEqual([s["row"] for s in st], ["08 — Code Review 2"])

    def test_round_one_starts_after_earlier_stages(self):
        R, U = tc.reply, tc.usage
        entries = [
            tc.prompt("2026-10-01T09:59:00Z", "go"),
            R("2026-10-01T10:00:00Z", "m1", [("Bash", {"command": "gh pr view https://github.com/o/r/pull/7"})], U(1000, 1000)),
            R("2026-10-01T10:01:00Z", "m2", [("Bash", {"command": "post_artifact 04-implement body"})], U(1000, 1000)),
            R("2026-10-01T10:02:00Z", "m3", [("Bash", {"command": "post_artifact 07-qa-round-1 body"})], U(1000, 1000)),
            R("2026-10-01T10:03:00Z", "m4", [("Bash", {"command": "post_artifact 08-review-round-01 body"})], U(1000, 1000)),
            R("2026-10-01T10:04:00Z", "m5", [("Bash", {"command": "echo done"})], U(1000, 1000)),
        ]
        d = self.path("earlier"); os.makedirs(d, exist_ok=True)
        st = rc.review_stages(tc.write_session(d, entries), "r", "7")
        self.assertEqual([(s["row"], s["from"], s["to"]) for s in st],
                         [("08 — Code Review 1", "2026-10-01T10:03:00Z", "2026-10-01T10:04:00Z")])

    def test_late_pr_mention_does_not_hide_rounds(self):
        R, U = tc.reply, tc.usage
        entries = [
            tc.prompt("2026-10-01T09:59:00Z", "go"),
            R("2026-10-01T10:01:00Z", "m1", [("Bash", {"command": "post_artifact 08-review-round-01 x"})], U(1000, 1000)),
            R("2026-10-01T10:02:00Z", "m2", [("Bash", {"command": "refresh-cost.py --refresh --repo r --pr 7"})], U(1000, 1000)),
        ]
        d = self.path("late"); os.makedirs(d, exist_ok=True)
        st = rc.review_stages(tc.write_session(d, entries), "r", "7")
        self.assertEqual([s["row"] for s in st], ["08 — Code Review 1"])

    def test_non_list_stages_override_is_left_alone(self):
        wr(self.overrides, json.dumps({"stages": {"a": 1}}))
        self.assertEqual(rc.with_review_stages(self.overrides, self.rounds_session(), "r", "7", self.d.name), self.overrides)

    def test_readme_links_do_not_stretch_the_last_round(self):
        R, U = tc.reply, tc.usage
        entries = [
            tc.prompt("2026-10-01T09:59:00Z", "go"),
            R("2026-10-01T10:00:00Z", "m1", [("Bash", {"command": "post_artifact 08-review-round-01 x"})], U(1000, 1000)),
            R("2026-10-01T10:01:00Z", "m2", [("Bash", {"command": "post_artifact README '[r1](https://h/r/7/08-review-round-01)'"})], U(1000, 1000)),
            R("2026-10-01T10:02:00Z", "m3", [("Bash", {"command": "echo qa"})], U(1000, 1000)),
        ]
        d = self.path("readme"); os.makedirs(d, exist_ok=True)
        (st,) = rc.review_stages(tc.write_session(d, entries), "r", "7")
        self.assertEqual(st["to"], "2026-10-01T10:01:00Z")

    def test_no_rounds_no_stages(self):
        self.assertEqual(rc.review_stages(self.session, "r", "7"), [])
        self.assertEqual(rc.review_stages(self.path("missing.jsonl"), "r", "7"), [])

    def test_caller_rows_win_and_missing_rows_are_added(self):
        sess = self.rounds_session()
        mine = {"stages": [{"row": "08 — Code Review 1", "from": "a", "to": "b", "agents": []}]}
        wr(self.overrides, json.dumps(mine))
        with open(rc.with_review_stages(self.overrides, sess, "r", "7", self.d.name)) as f:
            merged = json.load(f)
        self.assertEqual([(s["row"], s["from"]) for s in merged["stages"]],
                         [("08 — Code Review 1", "a"), ("08 — Code Review 2", "2026-10-01T10:02:00Z")])
        self.assertEqual(rc.with_review_stages("", self.session, "r", "7", self.d.name), "")
        wr(self.overrides, "not json")
        self.assertEqual(rc.with_review_stages(self.overrides, sess, "r", "7", self.d.name), self.overrides)

    def test_refresh_fills_review_row_cells(self):
        self.session = self.rounds_session()
        self.svc.put("r", 7, "README", README + "| [08 — Code Review 1](%s/r/7/08-review-round-01) | skeptic-review | 🔧 Fixed 1, deferred 0 | 81k | n/a |\n" % BASE)
        code, _, err = self.refresh(overrides=False)
        self.assertEqual(code, 0, err)
        tok, cost = self.rows()["08 — Code Review 1"][3:5]
        self.assertRegex(cost, r"^\$\d+\.\d\d$")
        self.assertNotEqual(tok, "81k")


if __name__ == "__main__":
    unittest.main()

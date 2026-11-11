"""Offline tests for cost-report.py and fetch-prices.py (stdlib unittest, no network).

Run: python3 -m unittest discover -s tests/pr-lifecycle   (from the repo root)
"""
import importlib.util, json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(os.path.dirname(HERE)), "skills", "devex", "local-development", "pr-lifecycle")


def load(name, fname):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SKILL, fname))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cost = load("cost_report", "cost-report.py")
prices = load("fetch_prices", "fetch-prices.py")

GOOD_CARD = {
    "as_of": "2026-10-01T00:00:00Z", "unit": "USD per 1M tokens",
    "models": {"claude-sonnet-5-5": {"standard": {
        "input": 3.0, "output": 15.0, "cache_read": 0.3, "cache_write_5m": 3.75, "cache_write_1h": 6.0}}},
}
MODEL = "claude-sonnet-5-5"


def usage(inp=0, out=0, cr=0, cw=0):
    return {"input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": cr,
            "cache_creation_input_tokens": cw, "cache_creation": {"ephemeral_1h_input_tokens": 0}}


def prompt(ts, text):
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": text}}


def reply(ts, mid, calls=(), u=None, text="ok"):
    content = [{"type": "text", "text": text}]
    for i, (name, inp) in enumerate(calls):
        content.append({"type": "tool_use", "id": "%s-%d" % (mid, i), "name": name, "input": inp})
    return {"type": "assistant", "timestamp": ts, "requestId": mid,
            "message": {"id": mid, "model": MODEL, "stop_reason": "end_turn", "content": content,
                        "usage": u or usage(1000, 1000)}}


def write_session(d, entries):
    p = os.path.join(d, "session.jsonl")
    with open(p, "w") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")
    return p


def run_report(d, session, card, *extra):
    rates = os.path.join(d, "card.json")
    with open(rates, "w") as f:
        json.dump(card, f)
    return subprocess.run([sys.executable, os.path.join(SKILL, "cost-report.py"), "--session", session,
                           "--rates", rates, "--subagents", os.path.join(d, "none")] + list(extra),
                          capture_output=True, text=True)


def session_entries():
    return [
        prompt("2026-10-01T10:00:00Z", "Work on PR #12 implement the change"),
        reply("2026-10-01T10:00:01Z", "m1", [("Bash", {"command": "make test"})], usage(1000, 2000)),
        reply("2026-10-01T10:00:02Z", "m2", [("Bash", {"command": "curl -s $BASE_URL/artifacts -d @-"})], usage(500, 500)),
        reply("2026-10-01T10:00:03Z", "m3", [("Edit", {"file_path": "/Users/x/.claude/skills/pr-lifecycle/SKILL.md"})],
              usage(7000, 7000)),
        reply("2026-10-01T10:00:04Z", "m4", [("Skill", {"skill": "code-review"})], usage(2000, 1000)),
    ]


class CardChecks(unittest.TestCase):
    def test_good_card_ok(self):
        self.assertEqual(cost.card_problems(GOOD_CARD), [])

    def test_bad_cards_rejected(self):
        def with_rate(v):
            c = json.loads(json.dumps(GOOD_CARD))
            c["models"][MODEL]["standard"]["input"] = v
            return c
        for v in (0, -1, 1000.01, 1e9, "3", None, True, float("nan")):
            self.assertTrue(cost.card_problems(with_rate(v)), "should reject %r" % (v,))
        for c in ({}, {"models": {}}, {"models": {"m": {}}}, [], None):
            self.assertTrue(cost.card_problems(c))

    def test_check_rates_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            ok, bad = os.path.join(d, "ok.json"), os.path.join(d, "bad.json")
            with open(ok, "w") as f:
                json.dump(GOOD_CARD, f)
            with open(bad, "w") as f:
                json.dump({"models": {MODEL: {"standard": {"input": -5}}}}, f)
            run = lambda p: subprocess.run([sys.executable, os.path.join(SKILL, "cost-report.py"),
                                            "--check-rates", p], capture_output=True).returncode
            self.assertEqual(run(ok), 0)
            self.assertEqual(run(bad), 1)
            self.assertEqual(run(os.path.join(d, "missing.json")), 1)


class Pricing(unittest.TestCase):
    def test_longest_prefix_and_cost(self):
        p = cost.Pricer(GOOD_CARD, "standard")
        t = {"input": 1_000_000, "output": 1_000_000, "cache_read": 0, "cache_write_5m": 0, "cache_write_1h": 0}
        self.assertAlmostEqual(p.cost("claude-sonnet-5-5-20260101", t), 18.0)
        self.assertIsNone(p.cost("claude-unknown-1", t))

    def test_missing_1h_rate_falls_back_to_5m(self):
        card = json.loads(json.dumps(GOOD_CARD))
        del card["models"][MODEL]["standard"]["cache_write_1h"]
        t = {"input": 0, "output": 0, "cache_read": 0, "cache_write_5m": 0, "cache_write_1h": 1_000_000}
        self.assertAlmostEqual(cost.Pricer(card, "standard").cost(MODEL, t), 3.75)


class Report(unittest.TestCase):
    def test_groups_and_skilldev_footnote(self):
        with tempfile.TemporaryDirectory() as d:
            r = run_report(d, write_session(d, session_entries()), GOOD_CARD, "--json")
            self.assertEqual(r.returncode, 0, r.stderr)
            out = json.loads(r.stdout)
            blob = json.dumps(out)
            for g in ("core", "quality", "audit", "skilldev"):
                self.assertIn(g, blob)

    def test_markdown_has_groups_overhead_and_skilldev_footnote(self):
        with tempfile.TemporaryDirectory() as d:
            r = run_report(d, write_session(d, session_entries()), GOOD_CARD)
            self.assertEqual(r.returncode, 0, r.stderr)
            md = r.stdout
            for label in ("Core work", "Quality gates", "Audit recording"):
                self.assertIn(label, md)
            self.assertIn("Audit overhead", md)
            self.assertIn("rates as of 2026-10-01", md)
            skill_lines = [l for l in md.splitlines() if "kill development" in l]
            self.assertTrue(skill_lines, "skill development footnote missing")
            self.assertNotIn("Skill development (excluded) |", md)  # not a table row

    def test_unpriced_model_shows_na_not_misleading_share(self):
        other = {"as_of": GOOD_CARD["as_of"], "models": {"claude-other-1": GOOD_CARD["models"][MODEL]}}
        with tempfile.TemporaryDirectory() as d:
            r = run_report(d, write_session(d, session_entries()), other)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("n/a of the PR total", r.stdout)
            self.assertNotIn("100%", r.stdout)

    def test_skilldev_excluded_from_total(self):
        with tempfile.TemporaryDirectory() as d:
            ents = session_entries()
            base = json.loads(run_report(d, write_session(d, ents), GOOD_CARD, "--json").stdout)
            ents[3] = reply("2026-10-01T10:00:03Z", "m3", [("Edit", {"file_path": "/Users/x/.claude/skills/a/SKILL.md"})],
                            usage(70000, 70000))
            big = json.loads(run_report(d, write_session(d, ents), GOOD_CARD, "--json").stdout)
            self.assertEqual(json.dumps(base.get("pr_total"), sort_keys=True),
                             json.dumps(big.get("pr_total"), sort_keys=True),
                             "skill development must not change the PR total")

    def test_tokens_only_without_usable_prices(self):
        with tempfile.TemporaryDirectory() as d:
            r = run_report(d, write_session(d, session_entries()), {"models": {}})
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("rate card rejected", r.stderr)
            self.assertIn("n/a", r.stdout)
            self.assertNotIn("$", r.stdout.replace("$0", ""))

    def test_poisoned_card_does_not_inflate_cost(self):
        with tempfile.TemporaryDirectory() as d:
            card = json.loads(json.dumps(GOOD_CARD))
            card["models"][MODEL]["standard"]["output"] = 1e9
            r = run_report(d, write_session(d, session_entries()), card)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("rate card rejected", r.stderr)
            self.assertNotIn("1000000000", r.stdout)

    def test_duplicate_stream_lines_counted_once(self):
        with tempfile.TemporaryDirectory() as d:
            ents = session_entries()
            once = json.loads(run_report(d, write_session(d, ents), GOOD_CARD, "--json").stdout)
            dup = json.loads(run_report(d, write_session(d, ents + [ents[1]]), GOOD_CARD, "--json").stdout)
            self.assertEqual(json.dumps(once, sort_keys=True), json.dumps(dup, sort_keys=True))

    def test_stage_counts_subagents_that_started_in_its_window(self):
        with tempfile.TemporaryDirectory() as d:
            sub = os.path.join(d, "subs")
            os.makedirs(sub)
            for aid, ts in (("a1", "2026-10-01T10:00:01Z"), ("a2", "2026-10-01T10:00:09Z")):
                with open(os.path.join(sub, "agent-%s.jsonl" % aid), "w") as f:
                    f.write(json.dumps(reply(ts, "s" + aid, u=usage(1000, 1000))) + "\n")
                with open(os.path.join(sub, "agent-%s.meta.json" % aid), "w") as f:
                    json.dump({"description": "review " + aid}, f)
            ov = os.path.join(d, "ov.json")
            with open(ov, "w") as f:
                json.dump({"stages": [{"row": "08 — Code Review 1", "from": "2026-10-01T10:00:00Z", "to": "2026-10-01T10:00:05Z",
                                       "agents": [], "agents_in_window": True}]}, f)
            r = run_report(d, write_session(d, session_entries()), GOOD_CARD, "--json", "--overrides", ov, "--subagents", sub)
            self.assertEqual(r.returncode, 0, r.stderr)
            (st,) = json.loads(r.stdout)["stages"]
            self.assertEqual(st["agents"], ["review a1"])


def offer():
    def sku(n, usage_type, price, svc="Claude Sonnet 5.5 (Amazon Bedrock Edition)", region="us-east-1", unit="1M tokens"):
        return n, {"attributes": {"servicename": svc, "regionCode": region, "usagetype": usage_type}}, \
               {n: {"t": {"priceDimensions": {"d": {"unit": unit, "pricePerUnit": {"USD": price}}}}}}
    rows = [sku("a", "USE1-MP:USE1_input_tokens_standard-Units", "3.00"),
            sku("b", "USE1-MP:USE1_output_tokens_standard-Units", "15.00"),
            sku("c", "USE1-MP:USE1_cache_read_tokens_standard-Units", "0.30"),
            sku("d", "USE1-MP:USE1_cache_write_tokens_standard-Units", "3.75"),
            sku("e", "USE1-MP:USE1_cache_write_tokens_1h_standard-Units", "6.00"),
            sku("f", "USE1-MP:USE1_input_tokens_global_standard-Units", "2.70"),
            sku("g", "USE1-MP:USE1_input_tokens_standard-Units", "99", svc="Titan Text"),
            sku("h", "USE2-MP:USE2_input_tokens_standard-Units", "4.00", region="us-east-2"),
            sku("i", "USE1-MP:USE1_output_tokens_standard-Units", "1.00", unit="1K tokens")]
    products = {n: p for n, p, _ in rows}
    ond = {}
    for _, _, t in rows:
        ond.update(t)
    return {"publicationDate": "2026-10-01T00:00:00Z", "products": products, "terms": {"OnDemand": ond}}


class ModelPrices(unittest.TestCase):
    def test_overlay_prices_unlisted_model(self):
        card = cost.apply_model_prices({"models": {}}, {"claude-opus-5-5": {
            "input": 5, "output": 25, "cache_read": 0.5, "cache_write": 6}}, "standard")
        self.assertEqual(cost.Pricer(card, "standard").rates("claude-opus-5-5")["output"], 25)

    def test_overlay_overrides_card_and_keeps_others(self):
        card = cost.apply_model_prices(GOOD_CARD, {MODEL: {
            "input": 1, "output": 2, "cache_read": 0.1, "cache_write": 1}}, "standard")
        self.assertEqual(cost.Pricer(card, "standard").rates(MODEL)["input"], 1)
        self.assertEqual(GOOD_CARD["models"][MODEL]["standard"]["input"], 3.0)  # input not mutated

    def test_bad_entries_skipped(self):
        for bad in ({"input": 1}, {"input": 0, "output": 2, "cache_read": 1, "cache_write": 1},
                    {"input": 1, "output": 5000, "cache_read": 1, "cache_write": 1}):
            card = cost.apply_model_prices({"models": {}}, {"m": bad}, "standard")
            self.assertIsNone(cost.Pricer(card, "standard").rates("m"))


class UnknownReport(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, os.path.join(SKILL, "cost-report.py"), *args],
                              capture_output=True, text=True)

    def test_markdown_has_unknowns_and_reason(self):
        out = cost.unknown_report("no Claude Code transcript", "QAF-1")
        self.assertIn("# Cost — QAF-1", out)
        self.assertIn("**Tokens:** unknown", out)
        self.assertIn("**Cost:** unknown", out)
        self.assertIn("**Reason:** no Claude Code transcript", out)
        self.assertNotIn("$", out)

    def test_blank_reason_is_never_empty(self):
        self.assertIn("**Reason:** unspecified", cost.unknown_report("  \n ", ""))

    def test_reason_whitespace_collapsed(self):
        self.assertIn("**Reason:** script error: bad json", cost.unknown_report("script error:\nbad   json"))

    def test_json_mode(self):
        d = json.loads(cost.unknown_report("no rates", "", True))
        self.assertTrue(d["unknown"])
        self.assertEqual(d["reason"], "no rates")
        self.assertIsNone(d["pr_total_cost"])
        self.assertEqual(d["stages"], [])

    def test_cli_needs_no_session_or_rates(self):
        r = self.run_cli("--unknown-reason", "no rates", "--title", "QAF-2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("**Reason:** no rates", r.stdout)
        self.assertEqual(json.loads(self.run_cli("--unknown-reason", "x", "--json").stdout)["reason"], "x")

    def test_normal_mode_still_requires_session(self):
        self.assertNotEqual(self.run_cli().returncode, 0)


class FetchPrices(unittest.TestCase):
    def test_slug(self):
        self.assertEqual(prices.slug("Claude Sonnet 5.5 (Amazon Bedrock Edition)"), "claude-sonnet-5-5")

    def test_build_card_parses_tiers_and_filters(self):
        card = prices.build_card(offer(), "us-east-1")
        self.assertEqual(card["as_of"], "2026-10-01T00:00:00Z")
        m = card["models"]["claude-sonnet-5-5"]
        self.assertEqual(m["standard"], {"input": 3.0, "output": 15.0, "cache_read": 0.3,
                                         "cache_write_5m": 3.75, "cache_write_1h": 6.0})
        self.assertEqual(m["global"], {"input": 2.7})
        self.assertEqual(list(card["models"]), ["claude-sonnet-5-5"])  # Titan and other regions excluded
        self.assertEqual(cost.card_problems(card), [])

    def test_no_claude_rates_exits(self):
        o = offer()
        o["products"] = {}
        with self.assertRaises(SystemExit):
            prices.build_card(o)


if __name__ == "__main__":
    unittest.main()

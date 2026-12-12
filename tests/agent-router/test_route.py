from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = next(
    p
    for p in (
        HERE.parents[1] / "skills" / "agent-router" / "scripts",
        HERE.parents[1] / "skills" / "devex" / "local-development" / "agent-router" / "scripts",
    )
    if p.is_dir()
)
sys.path.insert(0, str(SCRIPTS))

import router
import router._guards
from router._route import ROUTE_FREE_ASK_SAY, append_unless_replayed, layer_log_entry
from router.decision import ModeGrant, Proposal, RouteDecision, Turn

MODEL_ROUTES = (
    "create-pr", "verify-this", "deslop", "how", "why", "plan-epic", "start-ticket",
    "create-ticket", "approval-check", "refresh-wiki", "explore", "cursor-guide", "ci-investigator",
)
SUBAGENTS = {"explore", "cursor-guide", "ci-investigator"}
CLAUDE_REALIZATION = {"create-ticket": "new-ticket", "cursor-guide": None, "ci-investigator": None}
ALIASES = {"create-ticket": ["new-ticket"]}
PLAYBOOKS = {"mode-skill": ["babysit", "bug-fix", "investigation", "prototype"]}


def _row(route_id: str, invocation: str) -> dict:
    realizations = {"cursor": route_id, "claude": CLAUDE_REALIZATION.get(route_id, route_id)}
    return {
        "id": route_id,
        "kind": "subagent" if route_id in SUBAGENTS else "skill",
        "invocation": invocation,
        "intent": f"Use {route_id} for its own kind of request.",
        "not_for": f"Requests that {route_id} does not cover.",
        "aliases": ALIASES.get(route_id, []),
        "playbooks": PLAYBOOKS.get(route_id, []),
        "command": f"/{route_id}" if invocation == "user-only" else None,
        "realizations": realizations,
    }


def _bundle(routes: list[dict], guards: dict) -> dict:
    canonical = json.dumps({"guards": guards, "routes": routes}, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return {
        "schema_version": 1,
        "catalog_sha": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "routes": routes,
        "guards": guards,
        "observe": {
            row["id"]: {
                "aliases": sorted({row["id"], *row["aliases"], *(ref for ref in row["realizations"].values() if ref)}),
                "realizations": row["realizations"],
                "playbooks": row["playbooks"],
                "kind": row["kind"],
                "invocation": row["invocation"],
            }
            for row in routes
        },
    }


ROUTES = sorted(
    [_row("mode-skill", "user-only"), _row("technical-writing", "user-only")]
    + [_row(route_id, "model") for route_id in MODEL_ROUTES],
    key=lambda row: row["id"],
)
CATALOG = _bundle(ROUTES, {})
GUARDED_CATALOG = _bundle(ROUTES, {"rules": []})
CATALOG_NAMES = sorted({name for row in ROUTES for name in [row["id"], *row["aliases"]]})
NO_GUARD = (None, None)


def decide(route_id: str, *, turn: str = "hello", host: str = "cursor", guard_result=NO_GUARD, **proposal):
    return router.route(Turn(turn), Proposal(route_id=route_id, reason="r", **proposal), CATALOG, host, guard_result=guard_result)


def flat(dispatch) -> dict:
    d = dispatch.decision
    return {
        "layer": d.layer, "action": d.action, "target": d.target, "playbook": d.playbook, "mode": d.mode,
        "rule_id": d.rule_id, "fallback": d.fallback, "mode_suggestion": d.mode_suggestion,
        "realization": dispatch.realization, "say": dispatch.say,
    }


def named_routes(text: str) -> list[str]:
    return [n for n in CATALOG_NAMES if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", text, re.IGNORECASE)]


EXPECTED_BASE = {
    "layer": "classifier", "action": "forward", "target": None, "playbook": None, "mode": "off",
    "rule_id": None, "fallback": "none", "mode_suggestion": "off", "realization": None, "say": None,
}


class OutcomeTest(unittest.TestCase):
    def test_model_invocable_route_invokes_its_host_realization(self):
        expected = {**EXPECTED_BASE, "action": "invoke", "target": "how", "realization": "how"}
        self.assertEqual(flat(decide("how")), expected)

    def test_user_only_route_recommends_with_a_route_line(self):
        expected = {
            **EXPECTED_BASE, "action": "recommend", "target": "mode-skill", "playbook": "investigation",
            "realization": "mode-skill", "say": "Route: mode-skill (investigation)",
        }
        self.assertEqual(flat(decide("mode-skill", playbook="investigation")), expected)
        self.assertEqual(decide("technical-writing").say, "Route: technical-writing")

    def test_none_forwards(self):
        self.assertEqual(flat(decide("none")), EXPECTED_BASE)

    def test_classifier_ask_asks_without_a_fallback(self):
        self.assertEqual(flat(decide("ask")), {**EXPECTED_BASE, "action": "ask", "say": ROUTE_FREE_ASK_SAY})

    def test_unknown_id_asks_and_names_no_route(self):
        self.assertEqual(flat(decide("made-up-skill")), {**EXPECTED_BASE, "action": "ask", "fallback": "unknown_id", "say": ROUTE_FREE_ASK_SAY})
        self.assertEqual(named_routes(ROUTE_FREE_ASK_SAY), [])
        self.assertNotIn("made-up-skill", ROUTE_FREE_ASK_SAY)

    def test_alias_is_not_a_route_id(self):
        self.assertEqual(decide("new-ticket").decision.fallback, "unknown_id")

    def test_playbook_outside_the_route_asks(self):
        for route_id, playbook in (("how", "investigation"), ("mode-skill", "made-up-playbook")):
            with self.subTest(route_id=route_id, playbook=playbook):
                result = flat(decide(route_id, playbook=playbook))
                self.assertEqual(result, {**EXPECTED_BASE, "action": "ask", "fallback": "invalid_playbook", "say": ROUTE_FREE_ASK_SAY})

    def test_host_without_a_realization_forwards(self):
        self.assertEqual(flat(decide("cursor-guide", host="claude")), {**EXPECTED_BASE, "fallback": "host_miss"})
        self.assertEqual(decide("cursor-guide", host="cursor").realization, "cursor-guide")
        self.assertEqual(decide("create-ticket", host="claude").realization, "new-ticket")


class GuardTest(unittest.TestCase):
    def test_guard_target_overrides_the_proposal(self):
        guard = RouteDecision(layer="guard", action="invoke", target="deslop", rule_id="G-slash-deslop")
        expected = {**EXPECTED_BASE, "layer": "guard", "action": "invoke", "target": "deslop", "rule_id": "G-slash-deslop", "realization": "deslop"}
        self.assertEqual(flat(decide("how", guard_result=(guard, None))), expected)

    def test_guard_recommend_downgrades_model_route_and_never_escalates_user_only(self):
        recommend_guard = RouteDecision(layer="guard", action="recommend", target="deslop", rule_id="F-open-pr-no-duplicate")
        expected = {**EXPECTED_BASE, "layer": "guard", "action": "recommend", "target": "deslop", "rule_id": "F-open-pr-no-duplicate", "realization": "deslop", "say": "Route: deslop"}
        self.assertEqual(flat(decide("how", guard_result=(recommend_guard, None))), expected)

        invoke_guard = RouteDecision(layer="guard", action="invoke", target="mode-skill", rule_id="G-slash-mode")
        escalate_attempt = flat(decide("how", guard_result=(invoke_guard, None)))
        self.assertEqual(escalate_attempt["action"], "recommend")
        self.assertEqual(escalate_attempt["say"], "Route: mode-skill")

    def test_opt_out_guard_forwards_over_a_valid_proposal(self):
        guard = RouteDecision(layer="guard", action="forward", rule_id="G-opt-out")
        self.assertEqual(flat(decide("how", guard_result=(guard, None))), {**EXPECTED_BASE, "layer": "guard", "rule_id": "G-opt-out"})

    def test_targetless_guard_drops_a_stray_playbook_and_unattended_mode(self):
        for action, expected_say in (("forward", None), ("ask", ROUTE_FREE_ASK_SAY)):
            with self.subTest(action=action):
                guard = RouteDecision(layer="guard", action=action, rule_id="G-bad", playbook="babysit", mode="unattended")
                result = flat(decide("mode-skill", guard_result=(guard, None)))
                self.assertEqual(result, {**EXPECTED_BASE, "layer": "guard", "action": action, "rule_id": "G-bad", "say": expected_say})

    def test_guard_target_missing_from_catalog_asks(self):
        guard = RouteDecision(layer="guard", action="invoke", target="made-up-skill", rule_id="G-x")
        result = flat(decide("how", guard_result=(guard, None)))
        self.assertEqual(result, {**EXPECTED_BASE, "layer": "guard", "action": "ask", "rule_id": "G-x", "fallback": "unknown_id", "say": ROUTE_FREE_ASK_SAY})

    def test_decide_uses_evaluate_guards_when_it_is_implemented(self):
        guard = RouteDecision(layer="guard", action="invoke", target="why", rule_id="G-phrase-why")
        with mock.patch.object(router._guards, "evaluate_guards", return_value=(guard, None)) as evaluate:
            result = router.route(Turn("hi"), Proposal(route_id="how", reason="r"), GUARDED_CATALOG, "cursor")
        evaluate.assert_called_once_with(Turn("hi"), GUARDED_CATALOG)
        self.assertEqual((result.decision.target, result.decision.rule_id), ("why", "G-phrase-why"))

    def test_slash_fallback_while_evaluate_guards_is_a_stub(self):
        cases = {
            "/deslop this branch": ("guard", "deslop", "G-slash-deslop"),
            "  /New-Ticket for the MCP idea": ("guard", "create-ticket", "G-slash-create-ticket"),
            "/however this goes": ("classifier", "how", None),
            "> /deslop this branch": ("classifier", "how", None),
            "```\n/deslop\n```": ("classifier", "how", None),
            "please /deslop": ("classifier", "how", None),
        }
        stub = mock.patch.object(router._guards, "evaluate_guards", side_effect=NotImplementedError("stub"))
        for text, expected in cases.items():
            with self.subTest(text=text), stub:
                d = router.route(Turn(text), Proposal(route_id="how", reason="r"), GUARDED_CATALOG, "cursor").decision
                self.assertEqual((d.layer, d.target, d.rule_id), expected)

    def test_bundle_without_guards_skips_evaluate_guards(self):
        def strict(turn, catalog):
            if not catalog["guards"]:
                raise ValueError("catalog has no compiled guards table")
            raise AssertionError("guards table should be empty here")

        cases = {
            "/deslop this branch": ("guard", "deslop", "G-slash-deslop"),
            "please /deslop": ("classifier", "how", None),
        }
        for text, expected in cases.items():
            with self.subTest(text=text), mock.patch.object(router._guards, "evaluate_guards", side_effect=strict) as evaluate:
                d = router.route(Turn(text), Proposal(route_id="how", reason="r"), CATALOG, "cursor").decision
                evaluate.assert_not_called()
                self.assertEqual((d.layer, d.target, d.rule_id), expected)


class ModeTest(unittest.TestCase):
    def test_unattended_suggestion_without_a_grant_is_stripped(self):
        expected = {
            **EXPECTED_BASE, "action": "recommend", "target": "mode-skill", "fallback": "mode_stripped",
            "mode_suggestion": "unattended", "realization": "mode-skill", "say": "Route: mode-skill",
        }
        self.assertEqual(flat(decide("mode-skill", mode_suggestion="unattended")), expected)

    def test_grant_for_another_route_still_strips(self):
        grant = ModeGrant(rule_id="G-mode-unattended", allowed_routes=("how",))
        d = decide("mode-skill", mode_suggestion="unattended", guard_result=(None, grant)).decision
        self.assertEqual((d.mode, d.layer, d.rule_id, d.fallback), ("off", "classifier", None, "mode_stripped"))

    def test_guard_grant_covering_the_route_sets_unattended(self):
        grant = ModeGrant(rule_id="G-mode-unattended", allowed_routes=("mode-skill",))
        d = decide("mode-skill", playbook="babysit", mode_suggestion="unattended", guard_result=(None, grant)).decision
        self.assertEqual((d.mode, d.layer, d.rule_id, d.fallback), ("unattended", "guard", "G-mode-unattended", "none"))


class LayerLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def entry(self, route_id: str, latency_ms: float, turn: str = "the user's raw turn", guard_result=NO_GUARD):
        proposal = Proposal(route_id=route_id, reason="r")
        dispatch = router.route(Turn(turn), proposal, CATALOG, "cursor", guard_result=guard_result)
        return layer_log_entry(Turn(turn), proposal, "cursor", CATALOG, dispatch, latency_ms)

    def test_identical_replay_adds_no_line(self):
        log = self.tmp / "run.jsonl"
        self.assertTrue(append_unless_replayed(log, self.entry("how", 1.25)))
        self.assertFalse(append_unless_replayed(log, self.entry("how", 9.5)))
        rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            sorted(rows[0]),
            ["catalog_sha", "fallback", "input_hash", "latency_ms", "layer", "mode_suggestion", "model_used", "rule_or_route_id"],
        )
        self.assertEqual((rows[0]["layer"], rows[0]["rule_or_route_id"], rows[0]["latency_ms"]), ("classifier", "how", 1.25))

    def test_a_different_input_adds_a_line(self):
        log = self.tmp / "run.jsonl"
        append_unless_replayed(log, self.entry("how", 1.0))
        self.assertTrue(append_unless_replayed(log, self.entry("how", 1.0, turn="another turn")))
        self.assertTrue(append_unless_replayed(log, self.entry("why", 1.0)))
        self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 3)

    def test_same_input_with_a_different_decision_adds_a_line(self):
        log = self.tmp / "run.jsonl"
        guard = RouteDecision(layer="guard", action="forward", rule_id="G-opt-out")
        append_unless_replayed(log, self.entry("how", 1.0))
        self.assertTrue(append_unless_replayed(log, self.entry("how", 1.0, guard_result=(guard, None))))
        rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["layer"], r["rule_or_route_id"]) for r in rows], [("classifier", "how"), ("guard", "G-opt-out")])

    def test_log_holds_no_turn_text_and_no_unknown_proposal_id(self):
        log = self.tmp / "run.jsonl"
        append_unless_replayed(log, self.entry("made-up-skill", 1.0))
        text = log.read_text(encoding="utf-8")
        self.assertNotIn("raw turn", text)
        self.assertNotIn("made-up-skill", text)
        self.assertEqual(json.loads(text)["rule_or_route_id"], "ask")

    def test_write_leaves_no_temp_file(self):
        log = self.tmp / "run.jsonl"
        append_unless_replayed(log, self.entry("how", 1.0))
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["run.jsonl"])


class CliTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.catalog = cls.tmp / "catalog.json"
        cls.catalog.write_text(json.dumps(CATALOG), encoding="utf-8")
        cls.addClassCleanup(shutil.rmtree, cls.tmp)

    def run_cli(self, *args: str, stdin: str = "") -> dict:
        result = subprocess.run(
            [sys.executable, "-S", "-m", "router", "route", "--catalog", str(self.catalog), *args],
            input=stdin, capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(SCRIPTS)}, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_prints_one_flat_dispatch(self):
        out = self.run_cli("--tool", "cursor", "--proposal", "mode-skill", "--reason", "r", "--playbook", "investigation", "--turn", "hi")
        self.assertEqual(out, {**EXPECTED_BASE, "action": "recommend", "target": "mode-skill", "playbook": "investigation",
                               "realization": "mode-skill", "say": "Route: mode-skill (investigation)"})

    def test_reads_the_turn_from_stdin_without_its_trailing_newline(self):
        log = self.tmp / "stdin.jsonl"
        self.run_cli("--tool", "cursor", "--proposal", "how", "--reason", "r", "--log", str(log), stdin="hi\n")
        self.run_cli("--tool", "cursor", "--proposal", "how", "--reason", "r", "--log", str(log), "--turn", "hi")
        self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 1)

    def test_replayed_call_logs_once_with_latency(self):
        log = self.tmp / "replay.jsonl"
        args = ("--tool", "claude", "--proposal", "mode-skill", "--reason", "r", "--mode-suggestion", "unattended", "--turn", "hi", "--log", str(log))
        first, second = self.run_cli(*args), self.run_cli(*args)
        self.assertEqual(first, second)
        self.assertEqual((first["mode"], first["fallback"], first["mode_suggestion"]), ("off", "mode_stripped", "unattended"))
        rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertIsInstance(rows[0]["latency_ms"], float)

    def test_slash_turn_wins_over_the_proposal(self):
        out = self.run_cli("--tool", "cursor", "--proposal", "how", "--reason", "r", "--turn", "/deslop this branch")
        self.assertEqual((out["layer"], out["action"], out["target"]), ("guard", "invoke", "deslop"))


class BuildCliTest(unittest.TestCase):
    def build_args(self, with_guards: bool) -> tuple:
        import router.__main__ as cli

        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        refs = root / "references"
        refs.mkdir()
        if with_guards:
            (refs / "guards.yaml").write_text("", encoding="utf-8")
        with mock.patch.object(cli, "build", return_value=("{}", "")) as build:
            self.assertEqual(cli.main(["build", "--root", str(root)]), 0)
        return build.call_args.args, refs

    def test_build_passes_guards_yaml_only_when_it_exists(self):
        args, refs = self.build_args(with_guards=True)
        self.assertEqual(args, (refs / "catalog.yaml", refs / "guards.yaml"))
        args, refs = self.build_args(with_guards=False)
        self.assertEqual(args, (refs / "catalog.yaml", None))


if __name__ == "__main__":
    unittest.main()

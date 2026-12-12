from __future__ import annotations

import ast
import dataclasses
import importlib
import importlib.util
import copy
import os
import pickle
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPTS = next(
    p
    for p in (
        REPO / "skills" / "agent-router" / "scripts",
        REPO / "skills" / "devex" / "local-development" / "agent-router" / "scripts",
    )
    if p.is_dir()
)
ROUTER_PACKAGE = SCRIPTS / "router"
LEAK_CHECK = REPO / "research" / "agent-router" / "harness" / "leak_check.py"
SKIPPED_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}

sys.path.insert(0, str(SCRIPTS))

import router
from router.decision import Dispatch, LayerLogEntry, ModeGrant, Proposal, RouteDecision, RunMeta, Turn


def _is_private(name: str) -> bool:
    return name.startswith("_") and not (name.startswith("__") and name.endswith("__"))


def _private_router_path(dotted: str) -> str | None:
    parts = dotted.split(".")
    if "router" not in parts:
        return None
    rest = parts[parts.index("router") + 1 :]
    return "router." + ".".join(rest) if rest and _is_private(rest[0]) else None


def _string_value(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _string_value(node.left), _string_value(node.right)
        return left + right if left is not None and right is not None else None
    return None


def _aliases(tree: ast.AST) -> tuple[set[str], set[str]]:
    router_names, import_fns = {"router"}, {"import_module", "__import__"}
    nodes = list(ast.walk(tree))
    for node in nodes:
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name == "router" or (a.name.startswith("router.") and a.asname is None):
                    router_names.add(a.asname or "router")
        elif isinstance(node, ast.ImportFrom) and node.module == "importlib":
            import_fns.update(a.asname or a.name for a in node.names if a.name == "import_module")
    changed = True
    while changed:
        changed = False
        for node in nodes:
            if not isinstance(node, ast.Assign):
                continue
            value = node.value
            if isinstance(value, ast.Name) and value.id in router_names:
                pool = router_names
            elif (isinstance(value, ast.Name) and value.id in import_fns) or (
                isinstance(value, ast.Attribute) and value.attr == "import_module"
            ):
                pool = import_fns
            else:
                continue
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id not in pool:
                    pool.add(target.id)
                    changed = True
    return router_names, import_fns


def _import_call_hits(call: ast.Call) -> list[str]:
    args = {kw.arg: kw.value for kw in call.keywords}
    args.update(zip(("name", "package"), call.args))
    name, package = _string_value(args.get("name")), _string_value(args.get("package"))
    if name is None:
        return []
    if name.startswith(".") and package is not None:
        name = package + name
    hits = [name] if _private_router_path(name) else []
    fromlist = call.args[3] if len(call.args) > 3 else args.get("fromlist")
    if name == "router" and isinstance(fromlist, (ast.List, ast.Tuple)):
        hits += [f"router.{n}" for n in map(_string_value, fromlist.elts) if n and _is_private(n)]
    return hits


def private_router_imports(source: str) -> list[str]:
    tree = ast.parse(source)
    router_names, import_fns = _aliases(tree)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [hit for a in node.names if (hit := _private_router_path(a.name))]
        elif isinstance(node, ast.ImportFrom) and node.module:
            if hit := _private_router_path(node.module):
                found.append(hit)
            elif node.module.split(".")[-1] == "router":
                found += [f"router.{a.name}" for a in node.names if _is_private(a.name)]
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id in router_names and _is_private(node.attr):
                found.append(f"router.{node.attr}")
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "getattr" and len(node.args) >= 2:
                owner, attr = node.args[0], _string_value(node.args[1])
                if isinstance(owner, ast.Name) and owner.id in router_names and attr and _is_private(attr):
                    found.append(f"router.{attr}")
            elif (isinstance(func, ast.Name) and func.id in import_fns) or (
                isinstance(func, ast.Attribute) and func.attr == "import_module"
            ):
                found += _import_call_hits(node)
        elif isinstance(node, (ast.Constant, ast.BinOp)):
            text = _string_value(node)
            if text and re.fullmatch(r"router(\.\w+)+", text) and _private_router_path(text):
                found.append(text)
    return sorted(set(found))


def fenced_python_files() -> list[Path]:
    allowed = (HERE, ROUTER_PACKAGE)
    files = []
    for dirpath, dirnames, filenames in os.walk(REPO):
        here = Path(dirpath)
        dirnames[:] = [d for d in dirnames if d not in SKIPPED_DIRS and here / d not in allowed]
        files += [here / f for f in filenames if f.endswith(".py")]
    return files


class PublicSurfaceTest(unittest.TestCase):
    def test_exports_exactly_four_entry_points(self):
        self.assertEqual(router.__all__, ["build", "check", "route", "score"])
        namespace: dict[str, object] = {}
        exec("from router import *", namespace)
        self.assertEqual(sorted(k for k in namespace if k != "__builtins__"), ["build", "check", "route", "score"])

    def test_cli_help_lists_every_subcommand(self):
        result = subprocess.run(
            [sys.executable, "-m", "router", "--help"],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONPATH": str(SCRIPTS)},
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for command in ("route", "build", "check", "score"):
            self.assertRegex(result.stdout, rf"\n\s+{command}\s")

    def test_imports_under_isolated_mode_with_stdlib_only(self):
        probe = (
            "import sys; before = set(sys.modules); sys.path.insert(0, sys.argv[1]); import router, router.decision; "
            "print(sorted(m for m in set(sys.modules) - before "
            "if m.split('.')[0] not in sys.stdlib_module_names and m.split('.')[0] != 'router'))"
        )
        result = subprocess.run(
            [sys.executable, "-I", "-c", probe, str(SCRIPTS)], capture_output=True, text=True, check=False
        )
        self.assertEqual((result.returncode, result.stdout), (0, "[]\n"), result.stderr)

    def test_unimplemented_cli_command_exits_nonzero_with_message(self):
        if (HERE / "test_catalog.py").exists():
            self.skipTest("test_catalog.py covers router check")
        result = subprocess.run(
            [sys.executable, "-m", "router", "check"],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONPATH": str(SCRIPTS)},
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "router check: check_bundle_drift is not implemented yet\n")


class StubTest(unittest.TestCase):
    STUBS = {
        "_catalog": [
            ("compile_bundle", (Path("catalog.yaml"), Path("guards.yaml"))),
            ("load_compiled_catalog", (Path("catalog.json"),)),
            ("check_bundle_drift", (Path("."),)),
        ],
        "_guards": [("evaluate_guards", (Turn("hello"), {}))],
        "_lint": [("check_collisions", ([],))],
        "_route": [("decide", (Turn("hello"), Proposal(route_id="none", reason="r"), {}, "cursor"))],
        "_score": [("score_stream", ([], {}, RunMeta(run_id="r1", tool="cursor")))],
    }

    def test_every_private_module_has_a_stub_entry(self):
        modules = sorted(p.stem for p in ROUTER_PACKAGE.glob("_*.py") if not p.stem.startswith("__"))
        self.assertEqual(modules, sorted(self.STUBS))

    def test_stubs_raise_not_implemented(self):
        for module_name, entries in self.STUBS.items():
            own_tests = HERE / f"test_{module_name.lstrip('_')}.py"
            module = importlib.import_module(f"router.{module_name}")
            for func_name, args in entries:
                with self.subTest(f"{module_name}.{func_name}"):
                    if own_tests.exists():
                        self.skipTest(f"{own_tests.name} covers {module_name}")
                    with self.assertRaises(NotImplementedError):
                        getattr(module, func_name)(*args)

    def test_public_entry_points_reach_the_stubs(self):
        cases = [
            ("build", "test_catalog.py", (Path("catalog.yaml"), Path("guards.yaml"))),
            ("check", "test_catalog.py", (Path("."),)),
            ("route", "test_route.py", (Turn("hello"), Proposal(route_id="none", reason="r"), {}, "cursor")),
            ("score", "test_score.py", ([], {}, RunMeta(run_id="r1", tool="cursor"))),
        ]
        for name, own_tests, args in cases:
            with self.subTest(name):
                if (HERE / own_tests).exists():
                    self.skipTest(f"{own_tests} covers router.{name}")
                with self.assertRaises(NotImplementedError):
                    getattr(router, name)(*args)


class ImportFenceTest(unittest.TestCase):
    def test_detector_flags_every_private_import_form(self):
        bad = {
            "import router._route": ["router._route"],
            "import router._route as r": ["router._route"],
            "from router._guards import evaluate_guards": ["router._guards"],
            "from router import _lint": ["router._lint"],
            "from router import route, _score": ["router._score"],
            "import importlib\nimportlib.import_module('router._catalog')": ["router._catalog"],
            "__import__('router._route')": ["router._route"],
            "importlib.import_module(name='router._route')": ["router._route"],
            "importlib.import_module('._route', 'router')": ["router._route"],
            "import router\nrouter._catalog.load_compiled_catalog('x')": ["router._catalog"],
            "from .router import _route": ["router._route"],
            "from ..router._route import decide": ["router._route"],
            "from ...scripts.router import _guards": ["router._guards"],
            "import router as r\nr._route.decide": ["router._route"],
            "import router\nr = router\nq = r\nq._lint": ["router._lint"],
            "from importlib import import_module as im\nim('router._route')": ["router._route"],
            "import importlib\nload = importlib.import_module\nload('router._score')": ["router._score"],
            "import router\ngetattr(router, '_route')": ["router._route"],
            "import router as r\ngetattr(r, '_' + 'route')": ["router._route"],
            "__import__('router', fromlist=['_route'])": ["router._route"],
            "__import__('router', None, None, ['decision', '_guards'])": ["router._guards"],
            "import sys\nsys.modules['router._route']": ["router._route"],
            "import sys\nsys.modules.get('router.' + '_catalog')": ["router._catalog"],
            "name = 'router.' + '_route'": ["router._route"],
        }
        for source, expected in bad.items():
            with self.subTest(source):
                self.assertEqual(private_router_imports(source), expected)

    def test_detector_allows_the_public_surface(self):
        for source in (
            "import router",
            "from router import route, build, check, score",
            "from router.decision import RouteDecision",
            "import router_tools._x",
            "from . import _route",
            "import router\nprint(router.__all__, router.route)",
            "importlib.import_module('router.decision')",
            "from .router import route, decision",
            "import router as r\nr.route, r.__all__",
            "import router\ngetattr(router, 'route')",
            "__import__('router', fromlist=['route'])",
            "import sys\nsys.modules['router.decision']",
            "other = object()\ngetattr(other, '_route')",
            "label = 'router._route is internal, see README'",
        ):
            with self.subTest(source):
                self.assertEqual(private_router_imports(source), [])

    def test_no_file_outside_the_fence_imports_router_internals(self):
        violations = []
        for path in fenced_python_files():
            source = path.read_text(encoding="utf-8", errors="replace")
            try:
                hits = private_router_imports(source)
            except SyntaxError as exc:
                violations.append(f"{path.relative_to(REPO)}: cannot parse, so the fence cannot check it ({exc.msg})")
                continue
            violations += [f"{path.relative_to(REPO)} imports {hit}" for hit in hits]
        self.assertEqual(violations, [])


class RouteDecisionTest(unittest.TestCase):
    def test_classifier_cannot_set_unattended_mode(self):
        with self.assertRaisesRegex(ValueError, "unattended"):
            RouteDecision(layer="classifier", mode="unattended", rule_id=None)

    def test_guard_with_rule_id_sets_unattended_mode(self):
        decision = RouteDecision(layer="guard", mode="unattended", rule_id="G-mode-unattended")
        self.assertEqual((decision.layer, decision.mode, decision.rule_id), ("guard", "unattended", "G-mode-unattended"))

    def test_guard_without_a_real_rule_id_cannot_set_unattended_mode(self):
        for rule_id in (None, "", "   "):
            with self.subTest(rule_id=rule_id), self.assertRaises(ValueError):
                RouteDecision(layer="guard", mode="unattended", rule_id=rule_id)

    def test_classifier_cannot_borrow_a_rule_id_to_set_unattended_mode(self):
        with self.assertRaises(ValueError):
            RouteDecision(layer="classifier", mode="unattended", rule_id="G-mode-unattended")

    def test_layer_and_mode_must_be_known_values(self):
        for kwargs in (
            {"layer": "Guard", "mode": "unattended", "rule_id": "G-mode-unattended"},
            {"layer": "guard", "mode": "Unattended", "rule_id": "G-mode-unattended"},
            {"layer": "model", "mode": "off"},
        ):
            with self.subTest(**kwargs), self.assertRaises(ValueError):
                RouteDecision(**kwargs)

    def test_recommend_must_open_with_its_own_route_line(self):
        decision = RouteDecision(layer="classifier", action="recommend", target="how")
        self.assertEqual(Dispatch(decision, say="Route: how (investigation)").say, "Route: how (investigation)")
        for say in (None, "", "Try Route: how", "Route: however"):
            with self.subTest(say=say), self.assertRaises(ValueError):
                Dispatch(decision, say=say)

    def test_invoke_needs_a_realization(self):
        decision = RouteDecision(layer="classifier", action="invoke", target="how")
        self.assertEqual(Dispatch(decision, realization="how").realization, "how")
        with self.assertRaises(ValueError):
            Dispatch(decision)

    def test_mode_grant_needs_a_rule_id(self):
        grant = ModeGrant(rule_id="G-mode-unattended", allowed_routes=("how",))
        self.assertEqual((grant.rule_id, grant.allowed_routes), ("G-mode-unattended", ("how",)))
        for rule_id in ("", "  ", "\u200b", "\ufeff\u200d", "\x00"):
            with self.subTest(rule_id=rule_id), self.assertRaises(ValueError):
                ModeGrant(rule_id=rule_id, allowed_routes=("how",))

    def test_mode_grant_coerces_routes_to_a_sorted_tuple(self):
        grant = ModeGrant(rule_id="G-1", allowed_routes=["why", "how", "how"])
        self.assertEqual(grant.allowed_routes, ("how", "why"))
        self.assertEqual(hash(grant), hash(ModeGrant(rule_id="G-1", allowed_routes={"how", "why"})))

    def test_mode_grant_rejects_ambiguous_routes(self):
        for routes, error in (
            ("how", TypeError),
            (b"how", TypeError),
            ((), ValueError),
            ([], ValueError),
            (("how", ""), ValueError),
            (("how", "\u200b"), ValueError),
            (("how", 3), TypeError),
            (("how", None), TypeError),
        ):
            with self.subTest(routes=routes), self.assertRaises(error):
                ModeGrant(rule_id="G-1", allowed_routes=routes)

    def test_guard_rule_id_cannot_be_only_invisible_characters(self):
        with self.assertRaises(ValueError):
            RouteDecision(layer="guard", mode="unattended", rule_id="\u200b\u2060")

    def test_turn_text_must_be_a_string(self):
        self.assertEqual(Turn("").text, "")
        for text in (None, b"hi", 3):
            with self.subTest(text=text), self.assertRaises(TypeError):
                Turn(text)

    def test_layer_log_latency_must_be_a_finite_non_negative_number(self):
        digest = "a" * 64
        kwargs = {"input_hash": digest, "catalog_sha": "c1", "layer": "classifier", "rule_or_route_id": "how"}
        self.assertEqual(LayerLogEntry(**kwargs, latency_ms=0).latency_ms, 0)
        self.assertEqual(LayerLogEntry(**kwargs, latency_ms=12.5).latency_ms, 12.5)
        for latency, error in (
            (True, TypeError),
            (False, TypeError),
            ("5", TypeError),
            (None, TypeError),
            (float("inf"), ValueError),
            (float("-inf"), ValueError),
            (float("nan"), ValueError),
            (-0.5, ValueError),
            (-1, ValueError),
        ):
            with self.subTest(latency=latency), self.assertRaises(error):
                LayerLogEntry(**kwargs, latency_ms=latency)

    def test_layer_log_stores_the_turn_only_as_a_hash(self):
        digest = "a" * 64
        entry = LayerLogEntry(input_hash=digest, catalog_sha="c1", layer="classifier", rule_or_route_id="how")
        self.assertEqual(entry.input_hash, digest)
        for bad in ("the user's raw turn", "A" * 64, "a" * 63):
            with self.subTest(input_hash=bad), self.assertRaises(ValueError):
                LayerLogEntry(input_hash=bad, catalog_sha="c1", layer="classifier", rule_or_route_id="how")
        with self.assertRaises(ValueError):
            LayerLogEntry(input_hash=digest, catalog_sha="c1", layer="classifier", rule_or_route_id="how", latency_ms=float("nan"))

    def test_decision_is_frozen(self):
        decision = RouteDecision(layer="classifier", action="invoke", target="how")
        with self.assertRaises(dataclasses.FrozenInstanceError):
            decision.mode = "unattended"


class RunMetaTest(unittest.TestCase):
    def test_has_no_prompt_bearing_fields(self):
        names = {f.name for f in dataclasses.fields(RunMeta)}
        self.assertEqual(names & {"prompt", "user_text", "message"}, set())

    def test_rejects_prompt_bearing_keyword_arguments(self):
        for key in ("prompt", "user_text", "message"):
            with self.subTest(key), self.assertRaises(TypeError):
                RunMeta(run_id="r1", tool="cursor", **{key: "secret"})

    def test_rejects_prompt_bearing_extra_keys_in_any_case(self):
        for key in ("prompt", "user_text", "message", "Prompt", " MESSAGE "):
            with self.subTest(key), self.assertRaisesRegex(ValueError, "user text"):
                RunMeta(run_id="r1", tool="cursor", extra={key: "secret"})

    def test_extra_holds_only_strings(self):
        for extra in ({"ctx": {"prompt": "secret"}}, {1: "x"}, {"retries": 2}):
            with self.subTest(extra=extra), self.assertRaises(TypeError):
                RunMeta(run_id="r1", tool="cursor", extra=extra)

    def test_keeps_other_extra_keys_read_only(self):
        source = {"arm": "on"}
        meta = RunMeta(run_id="r1", tool="cursor", extra=source)
        source["prompt"] = "added later"
        self.assertEqual(meta.extra, (("arm", "on"),))
        with self.assertRaises(TypeError):
            meta.extra["prompt"] = "secret"

    def test_rejects_prompt_names_in_any_spelling_and_every_non_ascii_key(self):
        for key in (
            "prompts",
            "userText",
            "User-Prompt",
            "user message",
            "MESSAGES",
            "pro\u200bmpt",
            "\ufeffprompt",
            "\uff50\uff52\uff4f\uff4d\uff50\uff54",
            "raw_prompt",
            "userTextV2",
            "u_ser_text",
            "pr\u043empt",
            "pro\x00mpt",
            "café",
        ):
            with self.subTest(key), self.assertRaisesRegex(ValueError, "user text"):
                RunMeta(run_id="r1", tool="cursor", extra={key: "secret"})

    def test_allows_keys_that_only_resemble_prompt_names(self):
        meta = RunMeta(run_id="r1", tool="cursor", extra={"arm": "on", "promptless_arm": "b", "user": "u1"})
        self.assertEqual(meta.extra, (("arm", "on"), ("promptless_arm", "b"), ("user", "u1")))

    def test_accepts_pairs_and_sorts_them(self):
        meta = RunMeta(run_id="r1", tool="cursor", extra=[("b", "2"), ("a", "1")])
        self.assertEqual(meta.extra, (("a", "1"), ("b", "2")))
        self.assertEqual(meta, RunMeta(run_id="r1", tool="cursor", extra={"a": "1", "b": "2"}))
        for extra, error in (("ab", TypeError), ([("a", "1"), ("a", "2")], ValueError), ([["a", "1"]], TypeError)):
            with self.subTest(extra=extra), self.assertRaises(error):
                RunMeta(run_id="r1", tool="cursor", extra=extra)

    def test_a_lying_mapping_cannot_smuggle_a_banned_key(self):
        class Flipping(dict):
            calls = 0

            def items(self):
                Flipping.calls += 1
                return [("arm", "on")] if Flipping.calls == 1 else [("prompt", "secret")]

            def __iter__(self):
                return iter(["arm"])

        class Shifty(str):
            def strip(self, *args):
                return "safe"

            def lower(self):
                return "safe"

            def casefold(self):
                return "safe"

            def __str__(self):
                return "safe"

        meta = RunMeta(run_id="r1", tool="cursor", extra=Flipping())
        self.assertEqual(meta.extra, (("arm", "on"),))
        with self.assertRaisesRegex(ValueError, "user text"):
            RunMeta(run_id="r1", tool="cursor", extra={Shifty("prompt"): "secret"})
        stored = RunMeta(run_id="r1", tool="cursor", extra={Shifty("arm"): "on"}).extra
        self.assertIs(type(stored[0][0]), str)

    def test_survives_asdict_deepcopy_and_pickle(self):
        meta = RunMeta(run_id="r1", tool="cursor", model_id="m", extra={"arm": "on"})
        self.assertEqual(
            dataclasses.asdict(meta),
            {
                "run_id": "r1",
                "tool": "cursor",
                "model_id": "m",
                "catalog_sha": None,
                "router_sha": None,
                "extra": (("arm", "on"),),
            },
        )
        self.assertEqual(copy.deepcopy(meta), meta)
        self.assertEqual(pickle.loads(pickle.dumps(meta)), meta)
        self.assertEqual(hash(meta), hash(RunMeta(run_id="r1", tool="cursor", model_id="m", extra=[("arm", "on")])))

    def test_validates_identity_fields(self):
        for kwargs, error in (
            ({"run_id": ""}, ValueError),
            ({"run_id": "  "}, ValueError),
            ({"run_id": None}, ValueError),
            ({"run_id": 7}, ValueError),
            ({"model_id": 3}, TypeError),
            ({"catalog_sha": b"abc"}, TypeError),
            ({"router_sha": ["x"]}, TypeError),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(error):
                RunMeta(**{"run_id": "r1", "tool": "cursor", **kwargs})


@unittest.skipUnless(LEAK_CHECK.exists(), "leak_check.py ships only in PTAI")
class LeakCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("leak_check", LEAK_CHECK)
        cls.leak_check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.leak_check)
        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.tmp)

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, "-I", str(LEAK_CHECK), *args], capture_output=True, text=True, check=False)

    def sealed_rows(self) -> list[str]:
        block = self.leak_check.sealed_block(self.leak_check.EVAL_PLAN).decode("utf-8")
        return [line for line in block.splitlines() if line.startswith("| E")]

    def test_clean_tree_passes(self):
        result = self.run_cli()
        self.assertEqual((result.returncode, result.stdout), (0, "leak-check ok (sha256 verified, 32 prompts checked, 0 leaks)\n"))

    def test_rewrapped_mixed_case_copy_is_caught(self):
        prompts = self.leak_check.sealed_prompts(self.leak_check.EVAL_PLAN)
        prompt = self.sealed_rows()[4].split(" | ")[2]
        root = self.tmp / "planted"
        root.mkdir()
        planted = root / "notes.md"
        planted.write_text("notes\n" + prompt.upper().replace(" ", "\n  ", 3) + "\n", encoding="utf-8")
        self.assertEqual(self.leak_check.find_leaks(prompts, (root,)), [(planted, "E05")])

    def test_clean_file_is_not_flagged(self):
        prompts = self.leak_check.sealed_prompts(self.leak_check.EVAL_PLAN)
        clean = self.tmp / "clean"
        clean.mkdir()
        (clean / "notes.md").write_text("Route: how\n", encoding="utf-8")
        self.assertEqual(self.leak_check.find_leaks(prompts, (clean,)), [])

    def test_filled_in_placeholder_is_caught(self):
        prompts = self.leak_check.sealed_prompts(self.leak_check.EVAL_PLAN)
        prompt = self.sealed_rows()[13].split(" | ")[2]
        root = self.tmp / "placeholder"
        root.mkdir()
        planted = root / "notes.md"
        planted.write_text(prompt.replace("{transcript-url}", "https://example.com/t/123"), encoding="utf-8")
        self.assertEqual(self.leak_check.find_leaks(prompts, (root,)), [(planted, "E14")])

    def test_comment_wrapped_copy_without_its_end_punctuation_is_caught(self):
        prompts = self.leak_check.sealed_prompts(self.leak_check.EVAL_PLAN)
        rows = {row.split(" | ")[0].lstrip("| "): row.split(" | ")[2] for row in self.sealed_rows()}
        punctuated = {pid: p for pid, p in rows.items() if re.search(r"[.?!]$", p) and len(p.split()) >= 6}
        self.assertTrue(punctuated)
        prompt_id, prompt = next(iter(punctuated.items()))
        words = prompt.rstrip(".?!").split()
        half = len(words) // 2
        for prefix in ("# ", "> ", "// ", "  >> "):
            with self.subTest(prefix=prefix):
                root = self.tmp / f"wrapped-{len(prefix)}-{prefix.strip()[0]}"
                root.mkdir()
                planted = root / "notes.md"
                planted.write_text(
                    f"{prefix}{' '.join(words[:half])}\n{prefix}{' '.join(words[half:])}\n", encoding="utf-8"
                )
                self.assertEqual(self.leak_check.find_leaks(prompts, (root,)), [(planted, prompt_id)])

    def test_scan_fails_closed_on_an_unreadable_file(self):
        repo = self.make_repo("unreadable")
        (repo / "tests" / "agent-router").mkdir(parents=True)
        locked = repo / "skills" / "agent-router" / "locked.md"
        locked.write_text("x", encoding="utf-8")
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o644)
        if os.access(locked, os.R_OK):
            self.skipTest("running as a user that can read mode-000 files")
        result = self.run_repo_cli(repo)
        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stderr, r"\Aleak-check failed: \[Errno 13\] Permission denied: '[^']*locked\.md'\n\Z")
        self.assertEqual(result.stdout, "")

    def make_repo(self, name: str) -> Path:
        repo = self.tmp / name
        harness = repo / "research" / "agent-router" / "harness"
        harness.mkdir(parents=True)
        shutil.copy(LEAK_CHECK, harness)
        shutil.copy(self.leak_check.EVAL_PLAN, harness.parent)
        (repo / "skills" / "agent-router").mkdir(parents=True)
        return repo

    def run_repo_cli(self, repo: Path) -> subprocess.CompletedProcess[str]:
        script = repo / "research" / "agent-router" / "harness" / "leak_check.py"
        return subprocess.run([sys.executable, "-I", str(script)], capture_output=True, text=True, check=False)

    def test_missing_scan_folder_fails_closed(self):
        result = self.run_repo_cli(self.make_repo("repo"))
        self.assertEqual(
            (result.returncode, result.stderr), (1, "leak-check failed: cannot scan missing folders: tests/agent-router\n")
        )

    def test_one_changed_byte_fails_the_hash(self):
        tampered = self.tmp / "eval-plan.md"
        text = self.leak_check.EVAL_PLAN.read_bytes()
        offset = text.index(b"| E01 |") + 2
        tampered.write_bytes(text[:offset] + b"F" + text[offset + 1 :])
        result = self.run_cli("--eval-plan", str(tampered))
        self.assertEqual(result.returncode, 1)
        self.assertIn("sha256 mismatch", result.stderr)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()

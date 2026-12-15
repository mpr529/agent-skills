from __future__ import annotations

import ast
import dataclasses
import copy
import os
import pickle
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPTS = REPO / "skills" / "devex" / "local-development" / "agent-router" / "scripts"
ROUTER_PACKAGE = SCRIPTS / "router"
SKILL_ROOT = SCRIPTS.parent
SKIPPED_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}

sys.path.insert(0, str(SCRIPTS))

import router
from router.decision import RunMeta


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
        self.assertEqual(sorted(router.__all__), ["check", "load_table", "route", "score"])

    def test_cli_help_lists_every_subcommand(self):
        result = subprocess.run([sys.executable, "-m", "router", "--help"], cwd=SCRIPTS, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        for command in ("route", "check", "score"):
            self.assertRegex(result.stdout, rf"\n\s+{command}\s")

    def test_route_help_has_no_inline_text_flags(self):
        result = subprocess.run([sys.executable, "-m", "router", "route", "--help"], cwd=SCRIPTS, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotRegex(result.stdout, r"--turn(?:\s|,|$)")
        self.assertNotRegex(result.stdout, r"--reason(?:\s|,|$)")
        self.assertNotRegex(result.stdout, r"--class(?:\s|,|$)")
        self.assertIn("--turn-file", result.stdout)
        self.assertIn("--proposal-file", result.stdout)

    def test_imports_under_isolated_mode_with_stdlib_only(self):
        code = f"import sys; sys.path.insert(0, {str(SCRIPTS)!r}); import router, router.decision, router.__main__"
        result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=False)
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_the_committed_table_passes_check(self):
        self.assertEqual(router.check(SKILL_ROOT), [])


class ImportFenceTest(unittest.TestCase):
    def test_detector_flags_every_private_import_form(self):
        bad = {
            "import router._table": ["router._table"],
            "import router._table as t": ["router._table"],
            "from router._table import validate": ["router._table"],
            "from router import _table": ["router._table"],
            "from router import route, _score": ["router._score"],
            "import importlib\nimportlib.import_module('router._table')": ["router._table"],
            "__import__('router._score')": ["router._score"],
            "importlib.import_module(name='router._score')": ["router._score"],
            "importlib.import_module('._score', 'router')": ["router._score"],
            "import router\nrouter._table.validate({})": ["router._table"],
            "from .router import _score": ["router._score"],
            "from ..router._score import score_stream": ["router._score"],
            "from ...scripts.router import _table": ["router._table"],
            "import router as r\nr._score.score_stream": ["router._score"],
            "import router\nr = router\nq = r\nq._table": ["router._table"],
            "from importlib import import_module as im\nim('router._score')": ["router._score"],
            "import importlib\nload = importlib.import_module\nload('router._score')": ["router._score"],
            "import router\ngetattr(router, '_score')": ["router._score"],
            "import router as r\ngetattr(r, '_' + 'score')": ["router._score"],
            "__import__('router', fromlist=['_score'])": ["router._score"],
            "__import__('router', None, None, ['decision', '_table'])": ["router._table"],
            "import sys\nsys.modules['router._score']": ["router._score"],
            "import sys\nsys.modules.get('router.' + '_table')": ["router._table"],
            "name = 'router.' + '_score'": ["router._score"],
        }
        for source, expected in bad.items():
            with self.subTest(source):
                self.assertEqual(private_router_imports(source), expected)

    def test_detector_allows_the_public_surface(self):
        for source in (
            "import router",
            "from router import route, build, check, score",
            "from router.decision import ModelChoice",
            "import router_tools._x",
            "from . import _score",
            "import router\nprint(router.__all__, router.route)",
            "importlib.import_module('router.decision')",
            "from .router import route, decision",
            "import router as r\nr.route, r.__all__",
            "import router\ngetattr(router, 'route')",
            "__import__('router', fromlist=['route'])",
            "import sys\nsys.modules['router.decision']",
            "other = object()\ngetattr(other, '_score')",
            "label = 'router._score is internal, see README'",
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
                "table_sha": None,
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
            ({"table_sha": b"abc"}, TypeError),
            ({"router_sha": ["x"]}, TypeError),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(error):
                RunMeta(**{"run_id": "r1", "tool": "cursor", **kwargs})


if __name__ == "__main__":
    unittest.main()

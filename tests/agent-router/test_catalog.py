from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
CATALOG_YAML = SCRIPTS.parent / "references" / "catalog.yaml"

sys.path.insert(0, str(SCRIPTS))

from router._catalog import CatalogError, check_bundle_drift, compile_bundle, load_compiled_catalog

ROUTE_IDS = [
    "ci-investigator",
    "cursor-guide",
    "dart-to-ts-migration",
    "draft-pr",
    "explore",
    "general-skill-creator",
    "guided-review",
    "humanify",
    "monitor-ci",
    "pr-description-sync",
    "pr-lifecycle",
    "pr-prepare",
    "pr-qa",
    "pr-review-comments",
    "project-intro",
    "resolve-ci-failure",
    "security-audit",
    "workiva-api-design-system",
    "workiva-pt-taxonomy",
]


def make_route(route_id: str = "alpha", **overrides) -> dict:
    route = {
        "id": route_id,
        "kind": "skill",
        "invocation": "model",
        "intent": f"Does the {route_id} work.",
        "not_for": f"Anything but the {route_id} work.",
        "aliases": [],
        "playbooks": [],
        "realizations": {"cursor": route_id, "claude": route_id},
    }
    route.update(overrides)
    return route


def without(route: dict, key: str) -> dict:
    return {k: v for k, v in route.items() if k != key}


class WorkdirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def write(self, name: str, text: str) -> Path:
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def catalog(self, *routes: dict) -> Path:
        return self.write("catalog.yaml", json.dumps({"routes": list(routes)}))

    def compile(self, *routes: dict) -> tuple[str, str]:
        return compile_bundle(self.catalog(*routes))

    def assertRejects(self, pattern: str, *routes: dict) -> None:
        with self.assertRaisesRegex(CatalogError, pattern):
            self.compile(*routes)


class CommittedCatalogTest(WorkdirTest):
    @classmethod
    def setUpClass(cls):
        cls.catalog_json, cls.routes_md = compile_bundle(CATALOG_YAML)
        cls.bundle = json.loads(cls.catalog_json)

    def test_has_exactly_the_nineteen_starter_routes(self):
        self.assertEqual([r["id"] for r in self.bundle["routes"]], ROUTE_IDS)
        self.assertEqual(sorted(self.bundle["observe"]), ROUTE_IDS)

    def test_sentinels_are_not_rows(self):
        for sentinel in ("forward", "ask", "none"):
            self.assertNotIn(sentinel, self.bundle["observe"])

    def test_bundle_keys_and_route_keys(self):
        self.assertEqual(
            sorted(self.bundle), ["catalog_sha", "guards", "observe", "routes", "schema_version"]
        )
        self.assertEqual(self.bundle["schema_version"], 1)
        self.assertEqual(self.bundle["guards"], {})
        for route in self.bundle["routes"]:
            self.assertEqual(
                sorted(route),
                ["aliases", "command", "id", "intent", "invocation", "kind", "not_for", "playbooks", "realizations"],
            )
            self.assertEqual(sorted(route["realizations"]), ["claude", "cursor"])

    def test_cursor_only_subagents_have_no_claude_realization(self):
        for route_id in ("cursor-guide", "ci-investigator"):
            with self.subTest(route_id):
                realizations = self.bundle["observe"][route_id]["realizations"]
                self.assertEqual(realizations, {"cursor": route_id, "claude": None})

    def test_claude_built_in_explore_subagent_keeps_its_own_name(self):
        entry = self.bundle["observe"]["explore"]
        self.assertEqual(entry["realizations"], {"cursor": "explore", "claude": "Explore"})
        self.assertEqual(entry["aliases"], ["Explore", "explore"])

    def test_only_dart_to_ts_migration_is_user_only(self):
        user_only = {r["id"]: r["command"] for r in self.bundle["routes"] if r["invocation"] == "user-only"}
        self.assertEqual(user_only, {"dart-to-ts-migration": "/dart-to-ts-migration"})
        for route in self.bundle["routes"]:
            if route["invocation"] == "model":
                self.assertIsNone(route["command"], route["id"])

    def test_starter_routes_carry_no_aliases_or_playbooks(self):
        extras = {r["id"]: (r["aliases"], r["playbooks"]) for r in self.bundle["routes"] if r["aliases"] or r["playbooks"]}
        self.assertEqual(extras, {})

    def test_routes_md_names_every_route_within_budget(self):
        self.assertLessEqual(len(self.routes_md), 12_000)
        for route_id in ROUTE_IDS:
            self.assertIn(f"\n## {route_id}\n", self.routes_md)
        self.assertIn(self.bundle["catalog_sha"], self.routes_md)

    def test_compiling_twice_is_byte_identical(self):
        again = compile_bundle(CATALOG_YAML)
        self.assertEqual(again, (self.catalog_json, self.routes_md))
        digest = lambda pair: hashlib.sha256("\0".join(pair).encode()).hexdigest()
        self.assertEqual(digest(again), digest((self.catalog_json, self.routes_md)))

    def test_json_has_sorted_keys_and_a_trailing_newline(self):
        self.assertEqual(self.catalog_json, json.dumps(self.bundle, sort_keys=True, indent=2) + "\n")

    def test_route_and_alias_order_do_not_change_the_output(self):
        routes = [make_route("beta"), make_route("alpha", aliases=["a1", "a2"])]
        forward = self.compile(*routes)
        backward = self.compile(*reversed([dict(r, aliases=list(reversed(r["aliases"]))) for r in routes]))
        self.assertEqual(forward, backward)

    def test_catalog_sha_follows_the_content_only(self):
        sha = lambda *routes: json.loads(self.compile(*routes)[0])["catalog_sha"]
        base = sha(make_route("alpha"))
        self.assertEqual(sha(make_route("alpha")), base)
        self.assertNotEqual(sha(make_route("alpha", intent="Does something else.")), base)
        self.assertEqual(len(base), 64)

    def test_catalog_sha_matches_the_canonical_routes_and_guards(self):
        canonical = json.dumps(
            {"guards": self.bundle["guards"], "routes": self.bundle["routes"]}, sort_keys=True, separators=(",", ":")
        )
        self.assertEqual(self.bundle["catalog_sha"], hashlib.sha256(canonical.encode()).hexdigest())

    def test_guards_are_embedded_and_change_the_sha(self):
        catalog = self.catalog(make_route())
        guards = self.write("guards.yaml", json.dumps({"rules": [{"id": "G-1", "kind": "slash"}]}))
        with_guards = json.loads(compile_bundle(catalog, guards)[0])
        without_guards = json.loads(compile_bundle(catalog)[0])
        self.assertEqual(with_guards["guards"], {"rules": [{"id": "G-1", "kind": "slash"}]})
        self.assertEqual(without_guards["guards"], {})
        self.assertNotEqual(with_guards["catalog_sha"], without_guards["catalog_sha"])

    def test_guards_must_be_a_mapping_and_must_exist(self):
        catalog = self.catalog(make_route())
        with self.assertRaisesRegex(CatalogError, "guards.yaml must be a mapping"):
            compile_bundle(catalog, self.write("guards.yaml", "- a\n- b\n"))
        with self.assertRaisesRegex(CatalogError, "guards.yaml must be a mapping"):
            compile_bundle(catalog, self.write("guards.yaml", ""))
        with self.assertRaises(FileNotFoundError):
            compile_bundle(catalog, self.tmp / "absent.yaml")


class RejectionTest(WorkdirTest):
    def test_duplicate_ids(self):
        self.assertRejects("duplicate route id 'alpha'", make_route("alpha"), make_route("alpha"))

    def test_sentinels_are_not_catalog_rows(self):
        for sentinel in ("forward", "ask", "none"):
            with self.subTest(sentinel):
                self.assertRejects(f"{sentinel!r} is a built-in sentinel", make_route(sentinel))

    def test_sentinels_are_not_aliases(self):
        for sentinel in ("forward", "ask", "none"):
            with self.subTest(sentinel):
                self.assertRejects(
                    f"aliases entry {sentinel!r} is a built-in sentinel", make_route("alpha", aliases=[sentinel])
                )
                self.assertRejects(
                    "is a built-in sentinel", make_route("alpha", aliases=["a1", sentinel])
                )

    def test_sentinels_are_not_realizations_on_either_host_in_any_case(self):
        for sentinel in ("forward", "ask", "none", "None", "FORWARD", "Ask"):
            with self.subTest(sentinel):
                self.assertRejects(
                    f"cursor realization entry {sentinel!r} is a built-in sentinel",
                    make_route("alpha", realizations={"cursor": sentinel, "claude": "alpha"}),
                )
                self.assertRejects(
                    f"claude realization entry {sentinel!r} is a built-in sentinel",
                    make_route("alpha", realizations={"cursor": "alpha", "claude": sentinel}),
                )

    def test_sentinels_are_not_playbooks(self):
        for sentinel in ("forward", "ask", "none"):
            with self.subTest(sentinel):
                self.assertRejects(
                    f"playbooks entry {sentinel!r} is a built-in sentinel", make_route("alpha", playbooks=[sentinel])
                )
                self.assertRejects("is a built-in sentinel", make_route("alpha", playbooks=["bug-fix", sentinel]))

    def test_names_that_merely_contain_a_sentinel_are_fine(self):
        route = make_route(
            "alpha",
            aliases=["none-of-these", "ask-me", "forwarded"],
            playbooks=["no-op", "asking"],
            realizations={"cursor": "alpha", "claude": "None-ish"},
        )
        entry = json.loads(self.compile(route)[0])["observe"]["alpha"]
        self.assertEqual(entry["aliases"], ["None-ish", "alpha", "ask-me", "forwarded", "none-of-these"])

    def test_duplicate_alias_names_both_routes(self):
        self.assertRejects(
            r"'shared' names both route 'alpha' and route 'beta'",
            make_route("alpha", aliases=["shared"]),
            make_route("beta", aliases=["shared"]),
        )

    def test_alias_may_not_shadow_another_routes_id_or_realization(self):
        self.assertRejects(
            "names both route 'alpha' and route 'beta'", make_route("alpha"), make_route("beta", aliases=["alpha"])
        )
        self.assertRejects(
            "names both route 'alpha' and route 'beta'",
            make_route("alpha", realizations={"cursor": "alpha", "claude": "alpha-file"}),
            make_route("beta", aliases=["alpha-file"]),
        )

    def test_names_collide_regardless_of_case(self):
        self.assertRejects(
            "names both route",
            make_route("alpha", realizations={"cursor": "alpha", "claude": "Shared"}),
            make_route("beta", realizations={"cursor": "beta", "claude": "shared"}),
        )

    def test_an_alias_may_not_repeat_its_own_id_or_itself(self):
        self.assertRejects("alias repeats the route id", make_route("alpha", aliases=["alpha"]))
        self.assertRejects("lists an entry twice", make_route("alpha", aliases=["a1", "a1"]))

    def test_alias_must_be_a_lowercase_token(self):
        for alias in ("", " a", "a b", "/a", "A", "a_b", 5, None, True):
            with self.subTest(alias=alias):
                self.assertRejects("aliases entry", make_route("alpha", aliases=[alias]))

    def test_realization_refs_fail_closed(self):
        for ref in ("", " ", "a b", "a\tb", " alpha", "alpha ", "alpha\n", "../x", "a/b", "-a", 5, True, ["a"]):
            with self.subTest(ref=ref):
                self.assertRejects(
                    "realization .* must be a single token or null",
                    make_route("alpha", realizations={"cursor": ref, "claude": "alpha"}),
                )
                self.assertRejects(
                    "realization .* must be a single token or null",
                    make_route("alpha", realizations={"cursor": "alpha", "claude": ref}),
                )

    def test_realizations_need_both_hosts_and_at_least_one_ref(self):
        self.assertRejects("exactly", make_route("alpha", realizations={"cursor": "alpha"}))
        self.assertRejects("exactly", make_route("alpha", realizations={"cursor": "a", "claude": "a", "codex": "a"}))
        self.assertRejects("exactly", make_route("alpha", realizations=["alpha"]))
        self.assertRejects("name no host", make_route("alpha", realizations={"cursor": None, "claude": None}))

    def test_two_routes_may_not_share_a_realization_on_one_host(self):
        self.assertRejects(
            "'shared' names both route 'alpha' and route 'beta'",
            make_route("alpha", realizations={"cursor": "shared", "claude": "alpha"}),
            make_route("beta", realizations={"cursor": "shared", "claude": "beta"}),
        )

    def test_user_only_routes_need_a_literal_command_that_names_their_realization(self):
        user_only = make_route("alpha", invocation="user-only")
        self.assertRejects("needs a literal command", user_only)
        for command in (None, "", "   ", "alpha", "/other", "/alpha {playbook}", "/alpha }"):
            with self.subTest(command=command):
                self.assertRejects("literal command|must start with", dict(user_only, command=command))
        _, routes_md = self.compile(dict(user_only, command="/alpha  now"))
        self.assertIn("- command: `/alpha now`", routes_md)

    def test_model_routes_take_no_command(self):
        self.assertRejects("only a user-only route takes a command", make_route("alpha", command="/alpha"))

    def test_playbook_constraints(self):
        self.assertRejects("playbooks must be a list", make_route("alpha", playbooks="bug-fix"))
        self.assertRejects("lists an entry twice", make_route("alpha", playbooks=["bug-fix", "bug-fix"]))
        self.assertRejects("playbooks entry", make_route("alpha", playbooks=["Bug Fix"]))
        self.assertRejects("only a skill can carry playbooks", make_route("alpha", kind="subagent", playbooks=["x"]))
        self.assertRejects(
            "playbook 'beta' of route 'alpha' is also a name of route 'beta'",
            make_route("alpha", playbooks=["beta"]),
            make_route("beta"),
        )
        self.assertRejects(
            "playbook 'beta' of route 'alpha' is also a name of route 'beta'",
            make_route("beta"),
            make_route("alpha", playbooks=["beta"]),
        )

    def test_route_shape_errors(self):
        self.assertRejects("unknown keys", make_route("alpha", tags=["x"]))
        self.assertRejects("missing keys \\['not_for'\\]", without(make_route("alpha"), "not_for"))
        self.assertRejects("missing keys \\['aliases'\\]", without(make_route("alpha"), "aliases"))
        self.assertRejects("kind must be one of", make_route("alpha", kind="agent"))
        self.assertRejects("invocation must be one of", make_route("alpha", invocation="auto"))
        self.assertRejects("id must be a lowercase kebab-case token", make_route("Alpha Beta"))
        self.assertRejects("id must be a lowercase kebab-case token", make_route(7))
        for text in ("", "   ", None, 4, "bad\u200btext"):
            with self.subTest(text=text):
                self.assertRejects("intent must be non-empty printable text", make_route("alpha", intent=text))
                self.assertRejects("not_for must be non-empty printable text", make_route("alpha", not_for=text))

    def test_top_level_shape_errors(self):
        for raw in ("", "- a\n", "{}", '{"routes": []}', '{"routes": {}}', '{"routes": [1]}', '{"routes": [], "x": 1}'):
            with self.subTest(raw=raw):
                with self.assertRaises(CatalogError):
                    compile_bundle(self.write("catalog.yaml", raw))

    def test_yaml_duplicate_keys_are_rejected_not_overwritten(self):
        raw = "routes:\n  - id: alpha\n    id: beta\n"
        with self.assertRaisesRegex(CatalogError, "line 3: duplicate key 'id'"):
            compile_bundle(self.write("catalog.yaml", raw))

    def test_non_utf8_files_are_catalog_errors(self):
        bad = self.tmp / "catalog.yaml"
        bad.write_bytes(b"routes:\n  - id: \xff\xfe\n")
        with self.assertRaisesRegex(CatalogError, "catalog.yaml: not valid UTF-8"):
            compile_bundle(bad)
        guards = self.write("guards.yaml", "")
        guards.write_bytes(b"rules: \xff\n")
        with self.assertRaisesRegex(CatalogError, "guards.yaml: not valid UTF-8"):
            compile_bundle(self.catalog(make_route()), guards)

    def test_guards_with_nan_or_infinity_are_catalog_errors_not_invalid_json(self):
        catalog = self.catalog(make_route())
        for value in (".nan", ".inf", "-.inf"):
            with self.subTest(value):
                guards = self.write("guards.yaml", f"limit: {value}\n")
                with self.assertRaisesRegex(CatalogError, "JSON cannot carry"):
                    compile_bundle(catalog, guards)

    def test_yaml_parse_errors_name_the_file(self):
        with self.assertRaisesRegex(CatalogError, "catalog.yaml"):
            compile_bundle(self.write("catalog.yaml", "routes: [\n"))

    def test_routes_md_over_budget_fails_the_build(self):
        self.assertRejects("routes.md is .* characters, over the 12000 limit", make_route("alpha", intent="word " * 3000))

    def test_missing_pyyaml_is_a_catalog_error(self):
        catalog = self.catalog(make_route())
        with mock.patch.dict(sys.modules, {"yaml": None}):
            with self.assertRaisesRegex(CatalogError, "PyYAML is needed"):
                compile_bundle(catalog)


class LoadCompiledCatalogTest(WorkdirTest):
    def setUp(self):
        super().setUp()
        self.text, _ = compile_bundle(CATALOG_YAML)
        self.json_path = self.write("catalog.json", self.text)

    def tamper(self, edit) -> Path:
        bundle = json.loads(self.text)
        edit(bundle)
        return self.write("tampered.json", json.dumps(bundle))

    def test_loads_the_compiled_bundle(self):
        loaded = load_compiled_catalog(self.json_path)
        self.assertEqual(loaded, json.loads(self.text))
        self.assertEqual(len(loaded["routes"]), 19)

    def test_loads_with_python_isolated_and_stdlib_only(self):
        probe = (
            "import sys; sys.path.insert(0, sys.argv[1]); "
            "from router._catalog import load_compiled_catalog; "
            "c = load_compiled_catalog(sys.argv[2]); "
            "print(len(c['routes']), 'yaml' in sys.modules, sorted(m for m in sys.modules "
            "if m.split('.')[0] not in sys.stdlib_module_names and m.split('.')[0] not in ('router', '__main__')))"
        )
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", probe, str(SCRIPTS), str(self.json_path)],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            check=False,
        )
        self.assertEqual((result.returncode, result.stdout), (0, "19 False []\n"), result.stderr)

    def test_hand_edited_routes_fail_even_when_the_sha_is_left_alone(self):
        path = self.tamper(lambda b: b["routes"][0].update(intent="Changed by hand."))
        with self.assertRaisesRegex(CatalogError, "catalog_sha does not match"):
            load_compiled_catalog(path)

    def test_hand_edited_observe_fails(self):
        path = self.tamper(lambda b: b["observe"]["project-intro"]["aliases"].append("sneaky"))
        with self.assertRaisesRegex(CatalogError, "observe does not match"):
            load_compiled_catalog(path)

    def test_hand_edited_guards_fail(self):
        path = self.tamper(lambda b: b["guards"].update(rules=[]))
        with self.assertRaisesRegex(CatalogError, "catalog_sha does not match"):
            load_compiled_catalog(path)

    def test_wrong_shape_fails_closed(self):
        cases = {
            "schema": lambda b: b.update(schema_version=2),
            "extra key": lambda b: b.update(extra=1),
            "missing key": lambda b: b.pop("observe"),
            "route without id": lambda b: b["routes"][0].pop("id"),
            "routes not a list": lambda b: b.update(routes=5),
        }
        for name, edit in cases.items():
            with self.subTest(name), self.assertRaises(CatalogError):
                load_compiled_catalog(self.tamper(edit))
        for text in ("[]", "null", "not json"):
            with self.subTest(text), self.assertRaises(ValueError):
                load_compiled_catalog(self.write("bad.json", text))

    def test_schema_version_must_be_the_integer_one(self):
        for version in (True, 1.0, "1", None, 0, 2):
            with self.subTest(version=version):
                path = self.tamper(lambda b: b.update(schema_version=version))
                with self.assertRaisesRegex(CatalogError, "schema_version"):
                    load_compiled_catalog(path)

    def test_invalid_or_truncated_json_is_a_catalog_error(self):
        for name, text in (
            ("truncated", self.text[: len(self.text) // 2]),
            ("empty", ""),
            ("garbage", "not json"),
            ("trailing", self.text + "{"),
        ):
            with self.subTest(name):
                with self.assertRaisesRegex(CatalogError, "not readable JSON"):
                    load_compiled_catalog(self.write("bad.json", text))

    def test_non_utf8_bundle_is_a_catalog_error(self):
        path = self.tmp / "bad.json"
        path.write_bytes(b'{"routes": "\xff"}')
        with self.assertRaisesRegex(CatalogError, "not readable JSON"):
            load_compiled_catalog(path)

    def reseal(self, edit) -> Path:
        def apply(bundle):
            edit(bundle)
            routes = sorted(bundle["routes"], key=lambda r: r["id"])
            canonical = json.dumps({"guards": bundle["guards"], "routes": routes}, sort_keys=True, separators=(",", ":"))
            bundle["catalog_sha"] = hashlib.sha256(canonical.encode()).hexdigest()
            bundle["observe"] = {
                r["id"]: {
                    "aliases": sorted({r["id"], *r["aliases"], *(v for v in r["realizations"].values() if v)}),
                    "realizations": r["realizations"],
                    "playbooks": r["playbooks"],
                    "kind": r["kind"],
                    "invocation": r["invocation"],
                }
                for r in routes
            }

        return self.tamper(apply)

    def test_resealed_hand_edits_with_invalid_routes_cannot_load(self):
        cases = {
            "sentinel alias": lambda b: b["routes"][0]["aliases"].append("forward"),
            "sentinel realization": lambda b: b["routes"][0]["realizations"].update(cursor="none"),
            "sentinel playbook": lambda b: b["routes"][0]["playbooks"].append("ask"),
            "sentinel id": lambda b: b["routes"][0].update(id="ask"),
            "bad kind": lambda b: b["routes"][0].update(kind="agent"),
            "unknown field": lambda b: b["routes"][0].update(tags=[]),
            "empty intent": lambda b: b["routes"][0].update(intent=""),
            "no routes": lambda b: b.update(routes=[]),
        }
        for name, edit in cases.items():
            with self.subTest(name):
                with self.assertRaisesRegex(CatalogError, "invalid routes"):
                    load_compiled_catalog(self.reseal(edit))

    def test_a_resealed_hand_edit_with_valid_routes_still_loads(self):
        path = self.reseal(lambda b: b["routes"][0].update(intent="Reworded by hand but still valid."))
        self.assertEqual(load_compiled_catalog(path)["routes"][0]["intent"], "Reworded by hand but still valid.")

    def test_nan_in_a_bundle_is_a_catalog_error(self):
        text = self.text.replace('"guards": {}', '"guards": {"x": NaN}')
        self.assertNotEqual(text, self.text)
        with self.assertRaisesRegex(CatalogError, "malformed routes"):
            load_compiled_catalog(self.write("nan.json", text))


class BundleDriftTest(WorkdirTest):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "skill"
        self.refs = self.root / "references"
        self.refs.mkdir(parents=True)
        shutil.copy(CATALOG_YAML, self.refs / "catalog.yaml")
        catalog_json, routes_md = compile_bundle(self.refs / "catalog.yaml")
        (self.refs / "catalog.json").write_text(catalog_json, encoding="utf-8")
        (self.refs / "routes.md").write_text(routes_md, encoding="utf-8")

    def flip_last_byte(self, name: str) -> None:
        path = self.refs / name
        data = bytearray(path.read_bytes())
        data[-2] ^= 1
        path.write_bytes(bytes(data))

    def test_fresh_bundle_has_no_drift(self):
        self.assertEqual(check_bundle_drift(self.root), [])

    def test_one_changed_byte_in_catalog_json_names_only_that_file(self):
        self.flip_last_byte("catalog.json")
        problems = check_bundle_drift(self.root)
        self.assertEqual(len(problems), 1)
        self.assertIn("catalog.json", problems[0])
        self.assertNotIn("routes.md", problems[0])

    def test_one_changed_byte_in_routes_md_names_only_that_file(self):
        self.flip_last_byte("routes.md")
        problems = check_bundle_drift(self.root)
        self.assertEqual(len(problems), 1)
        self.assertIn("routes.md", problems[0])

    def test_trailing_newline_difference_is_drift(self):
        path = self.refs / "routes.md"
        path.write_bytes(path.read_bytes().rstrip(b"\n"))
        self.assertEqual(len(check_bundle_drift(self.root)), 1)

    def test_a_missing_committed_file_is_named(self):
        (self.refs / "routes.md").unlink()
        problems = check_bundle_drift(self.root)
        self.assertEqual(len(problems), 1)
        self.assertRegex(problems[0], r"routes\.md: missing")

    def test_editing_the_yaml_without_rebuilding_is_drift_in_both_files(self):
        path = self.refs / "catalog.yaml"
        original = path.read_text(encoding="utf-8")
        edited = original.replace("Open a new draft pull request", "Open a draft pull request")
        self.assertNotEqual(edited, original)
        path.write_text(edited)
        problems = check_bundle_drift(self.root)
        self.assertEqual(sorted(p.split(":")[0].rsplit("/", 1)[1] for p in problems), ["catalog.json", "routes.md"])

    def test_comment_only_yaml_edits_are_not_drift(self):
        path = self.refs / "catalog.yaml"
        path.write_text("# a note\n" + path.read_text(encoding="utf-8"))
        self.assertEqual(check_bundle_drift(self.root), [])

    def test_a_catalog_that_does_not_compile_is_reported_not_raised(self):
        (self.refs / "catalog.yaml").write_text("routes: []\n", encoding="utf-8")
        problems = check_bundle_drift(self.root)
        self.assertEqual(len(problems), 1)
        self.assertIn("cannot build the bundle", problems[0])

    def test_non_utf8_files_are_reported_not_raised(self):
        (self.refs / "catalog.yaml").write_bytes(b"routes: \xff\n")
        problems = check_bundle_drift(self.root)
        self.assertEqual(len(problems), 1)
        self.assertIn("cannot build the bundle", problems[0])
        self.assertIn("not valid UTF-8", problems[0])

    def test_a_non_utf8_committed_json_is_drift_not_a_crash(self):
        (self.refs / "catalog.json").write_bytes(b"\xff\xfe")
        problems = check_bundle_drift(self.root)
        self.assertEqual(len(problems), 1)
        self.assertIn("catalog.json", problems[0])

    def test_a_missing_catalog_yaml_is_reported(self):
        (self.refs / "catalog.yaml").unlink()
        self.assertRegex(check_bundle_drift(self.root)[0], "cannot build the bundle")

    def test_guards_yaml_is_part_of_the_build(self):
        (self.refs / "guards.yaml").write_text(json.dumps({"rules": []}), encoding="utf-8")
        problems = check_bundle_drift(self.root)
        self.assertEqual(len(problems), 2)
        catalog_json, routes_md = compile_bundle(self.refs / "catalog.yaml", self.refs / "guards.yaml")
        (self.refs / "catalog.json").write_text(catalog_json, encoding="utf-8")
        (self.refs / "routes.md").write_text(routes_md, encoding="utf-8")
        self.assertEqual(check_bundle_drift(self.root), [])

    def run_check(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "router", "check", "--root", str(self.root)],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONPATH": str(SCRIPTS), "PYTHONDONTWRITEBYTECODE": "1"},
            check=False,
        )

    def test_cli_check_exits_zero_when_clean_and_one_naming_the_file_on_drift(self):
        clean = self.run_check()
        self.assertEqual((clean.returncode, clean.stdout, clean.stderr), (0, "", ""))
        self.flip_last_byte("catalog.json")
        drifted = self.run_check()
        self.assertEqual(drifted.returncode, 1)
        self.assertIn("catalog.json", drifted.stderr)


if __name__ == "__main__":
    unittest.main()

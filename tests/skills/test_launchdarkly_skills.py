"""Checks for the LaunchDarkly skills under skills/engineering/feature-flags.

Tool decisions come from the PTAI-868 sheet, LaunchDarkly tab, "Team decision" column.
The lists below are a snapshot of that sheet. Update them when the sheet changes.
Deny by default: any tool name in shipped text that is not on the ALLOW list fails
the classification check. Only names in PROSE are exempt, because they are not tools.

SDK snippet rules record API mistakes found by checking the published SDK source.

Run the checks:      python3 -m unittest discover -s tests/skills -v
Print the report:    python3 tests/skills/test_launchdarkly_skills.py --report
"""
import json
import re
import sys
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SHIPPED = ROOT / "skills" / "engineering" / "feature-flags"
MARKETPLACE = ROOT / "marketplace.yaml"
PLUGIN_KEY = "launchdarkly"

ALLOW = {
    "archive-flag", "create-experiment", "create-view", "link-view-resources", "find-members",
    "get-factory-repo-settings", "get-factory-settings", "get-project", "list-factory-github-repos",
    "list-factory-repo-settings", "create-approval-request", "create-flag", "create-metric",
    "create-segment", "check-flag-rollout-complete", "check-removal-readiness", "find-stale-flags",
    "get-doc", "get-experiment", "get-experiment-metric-results", "get-experiment-results", "get-flag",
    "get-flag-health", "get-flag-status-across-envs", "get-flag-unique-context-exposures",
    "get-member-self", "get-metric", "get-resource-views", "get-sdk-active", "get-segment",
    "get-service-connections-usage", "get-view", "list-approval-requests", "list-experiments",
    "list-flags", "list-metric-events", "list-metrics", "list-projects", "list-release-policies",
    "list-segments", "list-view-resources", "list-views", "match-release-policies",
    "query-change-history", "search-docs",
}

DROP = {
    "create-project", "invite-members", "get-context-instances", "get-session-event-chunk-url",
    "get-session-event-chunks", "get-session-timestamp-event-chunk-url", "query-flag-evaluations",
    "query-sessions", "query-timeline-events", "search-contexts", "create-automated-rollout-config",
    "update-factory-repo-settings", "update-factory-settings", "delete-alert", "delete-dashboard",
    "delete-factory-repo-settings", "delete-flag", "save-and-start-experiment-iteration",
    "start-experiment-iteration", "stop-experiment-iteration", "update-experiment",
    "update-flag-settings", "update-view", "get-environment", "get-alert", "get-alert-firing-history",
    "get-dashboard", "get-keys", "list-alerts", "list-dashboards", "preview-graph",
    "query-aggregations", "query-error-groups", "query-logs", "query-service-map", "query-traces",
    "create-alert", "create-dashboard", "create-graph", "toggle-alert", "update-alert",
    "apply-approval-request", "copy-flag-config", "manage-expiring-targets", "start-guarded-rollout",
    "stop-guarded-rollout", "toggle-flag", "update-individual-targets", "update-off-variation",
    "update-prerequisites", "update-rollout", "update-segment-rules", "update-segment-targets",
    "update-targeting-rules",
}

DROP_WILDCARDS = [
    "agentcontrol", "agent-graph", "agent-skill", "ai-tool", "dataset", "evaluation", "playground",
    "prompt-snippet",
]

PROSE = {"find-and-replace", "copy-paste"}

# detect, plan, and apply run inside the launchdarkly-sdk-install evals end to end.
SDK_STEPS_COVERED_BY_PARENT = {"launchdarkly-sdk-detect", "launchdarkly-sdk-plan", "launchdarkly-sdk-apply"}

SDK_SNIPPET_RULES = [
    (re.compile(r"\.(bool|string|int|float|number|json)_variation\("),
     "Python SDK has no typed variation methods (launchdarkly-server-sdk 9.18.2). Use variation()."),
    (re.compile(r"\{\s*flags\s*\}\s*=\s*useFlags\("),
     "useFlags() returns the flag set directly (launchdarkly-react-client-sdk 3.9.4)."),
    (re.compile(r"TrackMetric\([^\n]*,\s*nil\)"),
     "Go ldvalue.Value is not nil-able. Pass ldvalue.Null() as the data argument."),
    (re.compile(r"\binit\([^)\n]*(CLIENT_SIDE|clientSideId|client_side)", re.I),
     "A server SDK init must take an SDK key, not a client-side ID."),
    (re.compile(r"\b(baseUrl|streamUrl|eventsUrl)\b"),
     "Browser and React SDK options are baseUri, streamUri, and eventsUri."),
]

URL_FORBIDDEN = [
    (re.compile(r"npx skills", re.I), "public skills installer command"),
    (re.compile(r"launchdarkly/ai-tooling", re.I), "public repo install path"),
    (re.compile(r"mcp\.launchdarkly\.com", re.I), "public MCP endpoint"),
    (re.compile(r"/signup|\bsign[ -]up\b|\bsigning up\b", re.I), "sign-up instruction or link"),
    (re.compile(r"\?source=|source-launchdarkly", re.I), "attribution query parameter"),
    (re.compile(r"app\.launchdarkly\.com/projects", re.I), "hard-coded dashboard deep link"),
    (re.compile(r"api[ -]token|access token|api key", re.I), "API token instruction"),
    (re.compile(r"remotely hosted", re.I), "stale MCP wording"),
]

TOOL_VERBS = (
    "get|list|create|update|delete|toggle|start|stop|save|query|search|check|find|match|apply|"
    "copy|manage|archive|invite|preview|link|resolve|send|add|remove|set|sync|export|import"
)
TOOL_TOKEN = re.compile(rf"(?<![A-Za-z0-9#-])((?:{TOOL_VERBS})-[a-z0-9]+(?:-[a-z0-9]+)*)(?![\w-])")
MD_LINK = re.compile(r"\]\(([^)\s]+)\)")
FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def shipped_text_files():
    for path in sorted(SHIPPED.rglob("*")):
        parts = path.relative_to(SHIPPED).parts
        if not path.is_file() or "evals" in parts or any(p.endswith("-workspace") for p in parts):
            continue
        if path.suffix in {".md", ".ts", ".tsx", ".sh", ".py", ".json"}:
            yield path


def tool_references():
    refs = defaultdict(set)
    for path in shipped_text_files():
        for match in TOOL_TOKEN.finditer(path.read_text(encoding="utf-8")):
            refs[match.group(1)].add(str(path.relative_to(ROOT)))
    return refs


def unapproved_tool_names():
    return {
        name: files
        for name, files in tool_references().items()
        if decision(name) not in {"ALLOW", "PROSE (not a tool)"}
    }


def unapproved_tool_names_in(text):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        skill = root / "launchdarkly-probe" / "SKILL.md"
        skill.parent.mkdir()
        skill.write_text(text + "\n", encoding="utf-8")
        with mock.patch.multiple(__name__, ROOT=root, SHIPPED=root):
            return unapproved_tool_names()


def decision(name):
    if name in DROP:
        return "DROP"
    if any(w in name for w in DROP_WILDCARDS):
        return "DROP (wildcard)"
    if name in ALLOW:
        return "ALLOW"
    if name in PROSE:
        return "PROSE (not a tool)"
    return "NOT ON SHEET"


def slugify(heading):
    text = heading.strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors_in(path):
    return {slugify(line.lstrip("#")) for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("#")}


def skill_dirs():
    return sorted(p.parent for p in SHIPPED.rglob("SKILL.md"))


def marketplace_plugin_skills(text, plugin):
    """Return the skill paths listed under plugins.<plugin>.skills, by indentation."""
    lines = text.splitlines()
    in_plugins = False
    in_plugin = False
    in_skills = False
    skills = []
    for line in lines:
        if line.startswith("plugins:"):
            in_plugins = True
            continue
        if not in_plugins or not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if indent == 2 and line.strip().endswith(":"):
            in_plugin = line.strip()[:-1] == plugin
            in_skills = False
            continue
        if not in_plugin:
            continue
        if indent == 4 and line.strip() == "skills:":
            in_skills = True
            continue
        if indent == 4:
            in_skills = False
            continue
        item = re.match(r"^\s+-\s+(\S+)\s*$", line)
        if in_skills and item:
            skills.append(item.group(1))
    return skills


def build_report():
    refs = tool_references()
    lines = ["| Tool | Decision | Referenced in |", "|---|---|---|"]
    for name in sorted(refs, key=lambda n: (decision(n), n)):
        files = ", ".join(sorted(refs[name]))
        lines.append(f"| `{name}` | {decision(name)} | {files} |")
    return "\n".join(lines)


class LaunchDarklySkills(unittest.TestCase):
    def test_metric_choose_health_is_kind_aware(self):
        directory = SHIPPED / "launchdarkly-metric-choose"
        text = (directory / "SKILL.md").read_text(encoding="utf-8")
        inventory = text.split("### Step 3:", 1)[1].split("### Step 4:", 1)[0]

        self.assertRegex(
            inventory,
            r"(?is)custom.*event key.*list-metric-events",
        )
        self.assertRegex(inventory, r"(?is)pageview.*valid.*URL")
        self.assertRegex(inventory, r"(?is)click.*valid.*URL.*selector")
        self.assertNotIn(
            "| **Healthy** | Event key appears in `list-metric-events` |",
            inventory,
        )

        fixture = json.loads(
            (directory / "evals/files/mock-metrics/list-metrics.json").read_text(encoding="utf-8")
        )
        auto_collected = {item["kind"]: item for item in fixture["items"] if item["kind"] != "custom"}
        self.assertTrue(auto_collected["pageview"]["urls"])
        self.assertNotIn("eventKey", auto_collected["pageview"])
        self.assertTrue(auto_collected["click"]["urls"])
        self.assertTrue(auto_collected["click"]["selector"])
        self.assertNotIn("eventKey", auto_collected["click"])

        evals = json.loads((directory / "evals/evals.json").read_text(encoding="utf-8"))["evals"]
        self.assertTrue(
            any(
                "pageview" in case["prompt"].lower()
                and "click" in case["prompt"].lower()
                and any("healthy" in assertion.lower() for assertion in case["assertions"])
                for case in evals
            )
        )

    def test_metric_create_distinguishes_error_count_from_error_rate(self):
        text = (SHIPPED / "launchdarkly-metric-create/SKILL.md").read_text(encoding="utf-8")
        proposal = text.split("### Step 4:", 1)[1].split("### Step 5:", 1)[0]
        template_rows = {}
        for line in proposal.splitlines():
            if not line.startswith("|") or "---" in line:
                continue
            cells = [cell.strip().strip("*").lower() for cell in line.strip("|").split("|")]
            if len(cells) >= 3:
                template_rows[cells[0]] = cells

        self.assertEqual(template_rows["error count"][2], "`count`")
        self.assertEqual(template_rows["error rate"][2], "`occurrence`")
        self.assertRegex(
            proposal,
            r'(?is)explicitly says "error rate".*`occurrence`',
        )

    def test_error_rate_measure_type_is_consistent_across_metric_skills(self):
        create_text = (SHIPPED / "launchdarkly-metric-create/SKILL.md").read_text(encoding="utf-8")
        create_proposal = create_text.split("### Step 4:", 1)[1].split("### Step 5:", 1)[0]
        create_error_rate = None
        for line in create_proposal.splitlines():
            cells = [cell.strip().strip("*").lower() for cell in line.strip("|").split("|")]
            if cells and cells[0] == "error rate":
                create_error_rate = cells[2].strip("`")
                break
        self.assertIsNotNone(create_error_rate, "metric-create must define an error-rate template")

        choose_text = (SHIPPED / "launchdarkly-metric-choose/SKILL.md").read_text(encoding="utf-8")
        choose_error_rates = re.findall(
            r"api-error-rate\s+\((count|occurrence),",
            choose_text,
        )
        self.assertGreaterEqual(
            len(choose_error_rates),
            2,
            "metric-choose must show error-rate measure types in both canonical examples",
        )
        self.assertEqual(set(choose_error_rates), {create_error_rate})

        fixture = json.loads(
            (
                SHIPPED
                / "launchdarkly-metric-choose/evals/files/mock-metrics/list-metrics.json"
            ).read_text(encoding="utf-8")
        )
        fixture_error_rate = next(
            item["measureType"] for item in fixture["items"] if item["key"] == "api-error-rate"
        )
        self.assertEqual(fixture_error_rate, create_error_rate)

    def test_flag_lookup_skills_require_a_resolved_environment(self):
        for skill in ("launchdarkly-flag-command", "launchdarkly-flag-discovery"):
            with self.subTest(skill=skill):
                text = (SHIPPED / skill / "SKILL.md").read_text(encoding="utf-8")
                self.assertNotRegex(text, r"(?i)default(?:s|ing)? to `production`")
                self.assertRegex(text, r"(?is)environment.*repo.*deployment context")
                self.assertRegex(text, r"(?is)environment.*confirm")
                self.assertRegex(text, r"(?is)environment.*unclear.*ask")

    def test_no_drop_tool_names_in_shipped_text(self):
        hits = []
        for path in shipped_text_files():
            text = path.read_text(encoding="utf-8")
            for name in DROP:
                if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text):
                    hits.append(f"{path.relative_to(ROOT)}: {name}")
        self.assertEqual(hits, [])

    def test_no_wildcard_dropped_tool_names_in_shipped_text(self):
        hits = [
            f"{name} in {', '.join(sorted(files))}"
            for name, files in tool_references().items()
            if any(w in name for w in DROP_WILDCARDS)
        ]
        self.assertEqual(hits, [])

    def test_every_tool_reference_is_on_the_approved_list(self):
        unapproved = [
            f"{name} in {', '.join(sorted(files))}"
            for name, files in unapproved_tool_names().items()
        ]
        self.assertEqual(unapproved, [])

    def test_deny_by_default_catches_get_environments_in_every_reference_form(self):
        for form in (
            "`get-environments`",
            "`mcp__launchdarkly__get-environments`",
            "`launchdarkly/get-environments`",
        ):
            with self.subTest(form=form):
                unapproved = unapproved_tool_names_in(f"Call {form} before listing flags.")
                self.assertIn("get-environments", unapproved)

    def test_deny_by_default_catches_drop_names_in_every_reference_form(self):
        for name in ("delete-flag", "get-environment"):
            self.assertEqual(decision(name), "DROP")
            for form in (f"`{name}`", f"`mcp__launchdarkly__{name}`", f"`launchdarkly/{name}`"):
                with self.subTest(name=name, form=form):
                    unapproved = unapproved_tool_names_in(f"Call {form} before listing flags.")
                    self.assertIn(name, unapproved)

    def test_no_known_wrong_sdk_calls_in_shipped_text(self):
        hits = []
        for path in shipped_text_files():
            text = path.read_text(encoding="utf-8")
            for pattern, why in SDK_SNIPPET_RULES:
                for match in pattern.finditer(text):
                    line = text[: match.start()].count("\n") + 1
                    hits.append(f"{path.relative_to(ROOT)}:{line}: {why} ({match.group(0)})")
        self.assertEqual(hits, [])

    def test_no_public_install_signup_or_token_instructions(self):
        hits = []
        for path in shipped_text_files():
            text = path.read_text(encoding="utf-8")
            for pattern, why in URL_FORBIDDEN:
                for match in pattern.finditer(text):
                    line = text[: match.start()].count("\n") + 1
                    hits.append(f"{path.relative_to(ROOT)}:{line}: {why}: {match.group(0)}")
        self.assertEqual(hits, [])

    def test_relative_links_and_anchors_resolve(self):
        problems = []
        for path in shipped_text_files():
            if path.suffix != ".md":
                continue
            for match in MD_LINK.finditer(path.read_text(encoding="utf-8")):
                target = match.group(1)
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                file_part, _, anchor = target.partition("#")
                dest = path if not file_part else (path.parent / file_part).resolve()
                where = f"{path.relative_to(ROOT)}: {target}"
                if not dest.exists():
                    problems.append(f"{where}: missing file")
                    continue
                if anchor and dest.is_file() and dest.suffix == ".md" and anchor not in anchors_in(dest):
                    problems.append(f"{where}: missing anchor")
        self.assertEqual(problems, [])

    def test_find_skill_dir_variables_are_assigned_in_the_same_file(self):
        problems = []
        for path in shipped_text_files():
            text = path.read_text(encoding="utf-8")
            for var in set(re.findall(r"\$(SDK_DIR)/", text)):
                if f"{var}=$(find_skill_dir " not in text:
                    problems.append(str(path.relative_to(ROOT)))
        self.assertEqual(problems, [])

    def test_frontmatter_matches_repo_convention(self):
        problems = []
        for directory in skill_dirs():
            where = str(directory.relative_to(ROOT))
            text = (directory / "SKILL.md").read_text(encoding="utf-8")
            front = FRONT.match(text)
            if not front:
                problems.append(f"{where}: no frontmatter")
                continue
            fields = front.group(1)
            name = re.search(r"^name: (\S+)$", fields, re.M)
            if not name or name.group(1) != directory.name:
                problems.append(f"{where}: name does not match directory")
            if not re.search(r"^description: ", fields, re.M):
                problems.append(f"{where}: no description")
            if not re.search(r"^  owner: \S+$", fields, re.M):
                problems.append(f"{where}: no metadata.owner")
            version = re.search(r'^  version: "([^"]+)"$', fields, re.M)
            if not version or not SEMVER.match(version.group(1)):
                problems.append(f"{where}: metadata.version is not semver")
            for key in ("license", "compatibility"):
                if re.search(rf"^{key}:", fields, re.M):
                    problems.append(f"{where}: top-level {key} is not a repo convention")
        self.assertEqual(problems, [])

    def test_marketplace_plugin_lists_exactly_the_skill_directories(self):
        listed = marketplace_plugin_skills(MARKETPLACE.read_text(encoding="utf-8"), PLUGIN_KEY)
        expected = sorted(d.relative_to(ROOT / "skills").as_posix() for d in skill_dirs())
        self.assertEqual(sorted(listed), expected)

    def test_evals_are_valid_and_point_at_existing_fixtures(self):
        problems = []
        for directory in skill_dirs():
            if directory.name in SDK_STEPS_COVERED_BY_PARENT:
                continue
            evals_path = directory / "evals" / "evals.json"
            where = str(evals_path.relative_to(ROOT))
            if not evals_path.exists():
                problems.append(f"{where}: missing")
                continue
            doc = json.loads(evals_path.read_text(encoding="utf-8"))
            if doc.get("skill_name") != directory.name:
                problems.append(f"{where}: skill_name does not match directory")
            for case in doc.get("evals", []):
                if not case.get("assertions"):
                    problems.append(f"{where}: eval {case.get('id')} has no assertions")
                if not case.get("files"):
                    problems.append(f"{where}: eval {case.get('id')} has no fixture files")
                for rel in case.get("files", []):
                    if not (directory / rel).exists():
                        problems.append(f"{where}: eval {case.get('id')} fixture {rel} is missing")
        self.assertEqual(problems, [])


def main():
    if "--report" in sys.argv:
        print(build_report())
        return
    unittest.main(argv=[sys.argv[0]])


if __name__ == "__main__":
    main()

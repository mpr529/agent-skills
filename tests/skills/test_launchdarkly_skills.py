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

KEY_TERM = re.compile(
    r"sdk.?key|mobile.?key|client.?side.?id|api.?key|\bthe keys?\b|\bcredentials?\b|"
    r"(?<!process)(?<!meta)\.env(?!\.example|\.sample)(?![A-Za-z])|\bsecret files?\b",
    re.I,
)
KEY_ACTION_WORDS = (
    r"(fetch(?:es|ing)?|retriev(?:e|es|ing)|ask(?:s|ing)?|paste[sd]?|pasting|cop(?:y|ies|ying|ied)|"
    r"writ(?:e|es|ing|ten)|add(?:s|ing)?|append(?:s|ing)?|insert(?:s|ing)?|puts?|putting|"
    r"updat(?:e|es|ing)|sav(?:e|es|ing)|giv(?:e|es|ing)|provid(?:e|es|ing)|collect(?:s|ing)?|enter|enters|"
    r"send(?:s|ing)?|read(?:s|ing)?|open(?:s|ing)?|load(?:s|ing)?|shar(?:e|es|ing)|populat(?:e|es|ing|ed)|"
    r"creat(?:e|es|ing)(?!\s+React\b|-)|edit(?:s|ing)?|modif(?:y|ies|ying|ied)|"
    r"stor(?:e|es|ing)|persist(?:s|ing)?)"
)
KEY_ACTION = re.compile(rf"\b{KEY_ACTION_WORDS}\b", re.I)
BARE_ACTION_START = re.compile(rf"^(?:or\s+|and\s+)?{KEY_ACTION_WORDS}\b", re.I)
NEGATED = re.compile(
    r"\b(not|never|no|nor|without|avoid|cannot|can't|won't|don't|doesn't|do not|does not|must not)\b", re.I
)
VERBAL_NEGATION = re.compile(r"\b(not|never|don't|doesn't|do not|does not|must not|cannot|can't|won't)\b", re.I)
CLAUSE_SPLIT = re.compile(r"(,|;|:|\bthen\b|\bbut\b|\bwhile\b|\bwhereas\b)", re.I)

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


def clause_flagged(sentence):
    segments = CLAUSE_SPLIT.split(sentence)
    clauses = segments[0::2]
    separators = [None] + segments[1::2]
    carried = False
    for clause, separator in zip(clauses, separators):
        inherits = separator == "," and carried and bool(BARE_ACTION_START.match(clause.strip()))
        negated = bool(NEGATED.search(clause)) or inherits
        if KEY_ACTION.search(clause) and not negated:
            return True
        if inherits:
            carried = True
        else:
            carried = bool(VERBAL_NEGATION.search(clause))
    return False


def key_handling_hits(text):
    hits = []
    for number, line in enumerate(text.splitlines(), start=1):
        for sentence in re.split(r"(?<=[.!?])\s+", line):
            if KEY_TERM.search(sentence) and clause_flagged(sentence):
                hits.append((number, sentence.strip()))
    return hits


def json_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from json_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from json_strings(item)


def eval_texts(path):
    if path.suffix == ".json":
        yield from json_strings(json.loads(path.read_text(encoding="utf-8")))
    else:
        yield path.read_text(encoding="utf-8", errors="replace")


def eval_text_files():
    for path in sorted(SHIPPED.rglob("*")):
        parts = path.relative_to(SHIPPED).parts
        if path.is_file() and "evals" in parts and not any(p.endswith("-workspace") for p in parts):
            yield path


def key_handling_tree_hits():
    hits = []
    for path in list(shipped_text_files()) + list(eval_text_files()):
        for text_block in eval_texts(path):
            for number, sentence in key_handling_hits(text_block):
                hits.append(f"{path.relative_to(ROOT)}:{number}: {sentence}")
    return hits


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

    def test_no_skill_fetches_writes_or_asks_for_sdk_keys(self):
        self.assertEqual(key_handling_tree_hits(), [])

    def test_key_handling_catches_reviewer_paraphrases(self):
        for sentence in (
            "Read the client-side ID from .env",
            "Create a .env with the SDK key",
            "If no key is set, ask the user to paste the mobile key",
            "Without fetching keys, add LAUNCHDARKLY_SDK_KEY=abc to .env",
            "Add VITE_LD_BASE_URL to the .env file.",
        ):
            with self.subTest(sentence=sentence):
                self.assertEqual(len(key_handling_hits(sentence)), 1)

    def test_key_handling_allows_names_placeholders_and_code(self):
        for sentence in (
            "Add placeholder variable names to `.env.example` when the project uses dotenv.",
            "Reference LAUNCHDARKLY_SDK_KEY by name and never read its value.",
            "The developer sets LAUNCHDARKLY_SDK_KEY in their own secret manager.",
            "const clientSideID = import.meta.env.VITE_LAUNCHDARKLY_CLIENT_SIDE_ID;",
            "export const ldClient = init(process.env.LAUNCHDARKLY_SDK_KEY);",
        ):
            with self.subTest(sentence=sentence):
                self.assertEqual(key_handling_hits(sentence), [])

    def test_negation_suppresses_only_its_own_clause(self):
        self.assertEqual(
            len(key_handling_hits("Do not ask about account status, then write the mobile key to a file.")),
            1,
        )

    def test_eval_files_are_scanned_for_key_handling(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evals = root / "launchdarkly-probe" / "evals"
            evals.mkdir(parents=True)
            case = {"id": 1, "expected_output": "Ask the user to paste the mobile key."}
            (evals / "evals.json").write_text(json.dumps({"evals": [case]}), encoding="utf-8")
            with mock.patch.multiple(__name__, ROOT=root, SHIPPED=root):
                hits = key_handling_tree_hits()
        self.assertEqual(len(hits), 1)

    def test_key_handling_probe_flags_fetch_write_and_ask(self):
        for sentence in (
            "Fetch the SDK key with get-project.",
            "Ask the user to paste their mobile key.",
            "Write LAUNCHDARKLY_SDK_KEY=... into .env.",
            "Retrieve the client-side ID from the API.",
            "Ask the user to copy the credential from the UI.",
            "Do not ask about account status. Ask the user to paste the mobile key.",
        ):
            with self.subTest(sentence=sentence):
                self.assertEqual(len(key_handling_hits(sentence)), 1)
        for sentence in (
            "Never fetch SDK keys; the developer supplies them by name.",
            "The developer sets LAUNCHDARKLY_SDK_KEY in their own secret manager.",
        ):
            with self.subTest(sentence=sentence):
                self.assertEqual(key_handling_hits(sentence), [])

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

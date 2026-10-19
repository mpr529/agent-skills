"""Checks for the LaunchDarkly skills under skills/engineering/feature-flags.

Tool decisions come from the PTAI-868 sheet, LaunchDarkly tab, "Team decision" column.
The lists below are a snapshot of that sheet. Update them when the sheet changes.

Run the checks:      python3 -m unittest discover -s tests/skills -v
Print the report:    python3 tests/skills/test_launchdarkly_skills.py --report
"""
import re
import sys
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHIPPED = ROOT / "skills" / "engineering" / "feature-flags"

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

OPTIONAL = {
    "get-environments": "not on the approved tool list; shipped text marks it optional",
    "get-code-references": "not on the approved tool list; shipped text marks it optional",
}

PROSE = {"find-and-replace", "copy-paste"}

TOOL_VERBS = (
    "get|list|create|update|delete|toggle|start|stop|save|query|search|check|find|match|apply|"
    "copy|manage|archive|invite|preview|link|resolve|send|add|remove|set|sync|export|import"
)
TOOL_TOKEN = re.compile(rf"(?<![\w#/-])((?:{TOOL_VERBS})-[a-z0-9]+(?:-[a-z0-9]+)*)(?![\w-])")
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
MD_LINK = re.compile(r"\]\(([^)\s]+)\)")
FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def shipped_text_files():
    for path in sorted(SHIPPED.rglob("*")):
        if not path.is_file() or "evals" in path.relative_to(SHIPPED).parts:
            continue
        if path.suffix in {".md", ".ts", ".tsx", ".sh", ".py", ".json"}:
            yield path


def tool_references():
    refs = defaultdict(set)
    for path in shipped_text_files():
        for match in TOOL_TOKEN.finditer(path.read_text(encoding="utf-8")):
            refs[match.group(1)].add(str(path.relative_to(ROOT)))
    return refs


def decision(name):
    if name in DROP:
        return "DROP"
    if any(w in name for w in DROP_WILDCARDS):
        return "DROP (wildcard)"
    if name in ALLOW:
        return "ALLOW"
    if name in OPTIONAL:
        return "OPTIONAL (not in sheet)"
    if name in PROSE:
        return "PROSE (not a tool)"
    return "UNCLASSIFIED"


def slugify(heading):
    text = heading.strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors_in(path):
    slugs = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            slugs.add(slugify(line.lstrip("#")))
    return slugs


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

    def test_every_tool_reference_is_classified(self):
        unclassified = [
            f"{name} in {', '.join(sorted(files))}"
            for name, files in tool_references().items()
            if decision(name) == "UNCLASSIFIED"
        ]
        self.assertEqual(unclassified, [])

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

    def test_frontmatter_has_name_matching_directory_and_owner(self):
        problems = []
        for skill_md in sorted(SHIPPED.rglob("SKILL.md")):
            text = skill_md.read_text(encoding="utf-8")
            front = FRONT.match(text)
            where = str(skill_md.relative_to(ROOT))
            if not front:
                problems.append(f"{where}: no frontmatter")
                continue
            fields = front.group(1)
            name = re.search(r"^name: (\S+)$", fields, re.M)
            if not name or name.group(1) != skill_md.parent.name:
                problems.append(f"{where}: name does not match directory")
            if not re.search(r"^description: ", fields, re.M):
                problems.append(f"{where}: no description")
            if not re.search(r"^  owner: \S+$", fields, re.M):
                problems.append(f"{where}: no metadata.owner")
        self.assertEqual(problems, [])

    def test_every_skill_is_listed_in_marketplace(self):
        marketplace = (ROOT / "marketplace.yaml").read_text(encoding="utf-8")
        skill_dirs = [p.parent.relative_to(ROOT / "skills") for p in SHIPPED.rglob("SKILL.md")]
        missing = [
            str(d) for d in skill_dirs if f"- {d.as_posix()}" not in marketplace
        ]
        self.assertEqual(missing, [])


def main():
    if "--report" in sys.argv:
        print(build_report())
        return
    unittest.main(argv=[sys.argv[0]])


if __name__ == "__main__":
    main()

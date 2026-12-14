"""Content audits for the shipped plugin.

These catch the failure modes that slip through code review because nothing
executes them: a placeholder left in a file people copy, a repo-specific
identifier baked into portable content, an undocumented setting, or agent
frontmatter that one of the two host tools silently rejects.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / "skills/engineering/frontend/dart-to-ts-migration"
SKILL_DIR = PLUGIN
SKILL = SKILL_DIR / "SKILL.md"
SCRIPTS_DIR = PLUGIN / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import campaign_config  # noqa: E402  (import after sys.path edit)
import campaign_decisions  # noqa: E402

PLACEHOLDER = re.compile(r"<[a-z0-9][a-z0-9-]*>")

# Worked examples need concrete values, and these files exist to be read rather
# than executed, so they may name a real repository.
EXAMPLE_PATHS = {"README.md", "reference/", "templates/"}

# Identifiers from the repository this methodology came from. Portable content
# must not assume them.
REPO_SPECIFIC = (
    "doc_plat_client",
    "kirkrichardson",
    "Dustyholmes",
    "@doc-plat-client",
    "web_skin_dart",
)


def shipped_files(suffixes=(".md", ".mdc", ".json", ".py")):
    for path in sorted(PLUGIN.rglob("*")):
        if not path.is_file() or path.suffix not in suffixes:
            continue
        relative = path.relative_to(PLUGIN).as_posix()
        if "__pycache__" in relative or relative.startswith(
            ("scripts/tests/", ".pytest_cache/")
        ):
            continue
        yield relative, path


def is_example(relative):
    return any(relative.startswith(prefix) for prefix in EXAMPLE_PATHS)


# --------------------------------------------------------------------------- #
# Placeholders
# --------------------------------------------------------------------------- #

def test_example_contract_has_no_placeholders():
    """Copying the example must produce settings that actually run.

    The built-in defaults deliberately carry placeholders, because no default
    can know a repo's build targets. The example is what people copy, so it must
    not.
    """
    path = PLUGIN / "reference/campaign.config.example.json"
    found = campaign_config.unresolved_placeholders(json.loads(path.read_text()))

    assert found == [], "placeholders in the example contract: {0}".format(found)


def test_built_in_defaults_still_declare_their_placeholders():
    """The guard that makes the kickoff hard stop meaningful."""
    assert campaign_config.unresolved_placeholders(campaign_config.DEFAULTS) == [
        "commands.setup",
        "commands.generate",
        "commands.tsCheck",
        "oracle.location",
    ]


# --------------------------------------------------------------------------- #
# Portability
# --------------------------------------------------------------------------- #

def test_no_repo_specific_identifiers_in_portable_content():
    offenders = []
    for relative, path in shipped_files():
        if is_example(relative):
            continue
        text = path.read_text(encoding="utf-8")
        if path == SKILL:
            # agent-skills requires the owner's handle in SKILL.md frontmatter.
            text = re.sub(r"(?m)^  owner: \S+$", "", text)
        for identifier in REPO_SPECIFIC:
            if identifier in text:
                offenders.append("{0}: {1}".format(relative, identifier))

    assert offenders == [], "\n".join(offenders)


# --------------------------------------------------------------------------- #
# Documentation completeness
# --------------------------------------------------------------------------- #

def test_every_contract_key_is_documented():
    """Nobody should have to read Python to learn what a setting does."""
    documentation = (PLUGIN / "reference/campaign-config.md").read_text(
        encoding="utf-8"
    )
    undocumented = [
        path
        for path, _ in campaign_config._flatten(campaign_config.DEFAULTS)
        if path not in documentation and path.split(".")[-1] not in documentation
    ]

    assert undocumented == [], "undocumented settings: {0}".format(undocumented)


@pytest.mark.parametrize(
    "term",
    [
        "Slice",
        "Oracle",
        "Paired-native",
        "Named approval",
        "Modernization baseline",
        "Semantic SHA",
        "Branch claim",
        "Override",
        "Finding",
        "Quarantine",
        "Decision log",
        "Planning mode",
        "Basic planning question",
        "Architectural question",
        "Assumption",
        "Selection flag",
    ],
)
def test_glossary_defines_the_terms_people_meet(term):
    glossary = (PLUGIN / "reference/glossary.md").read_text(encoding="utf-8")

    assert "**{0}**".format(term) in glossary


def test_glossary_explains_every_outcome_token():
    glossary = (PLUGIN / "reference/glossary.md").read_text(encoding="utf-8")

    for token in ("PROGRESSED", "NEEDS_HUMAN", "BLOCKED", "COMPLETE"):
        assert "**`{0}`**".format(token) in glossary


# --------------------------------------------------------------------------- #
# Agent and skill frontmatter
# --------------------------------------------------------------------------- #

def frontmatter(path):
    text = path.read_text(encoding="utf-8")
    match = re.match(r"\A---\r?\n(.*?)^---\r?\n", text, re.MULTILINE | re.DOTALL)
    assert match, "{0} has no frontmatter".format(path.name)
    fields = {}
    for line in match.group(1).splitlines():
        found = re.match(r"^([a-zA-Z-]+):(.*)$", line)
        if found:
            fields[found.group(1)] = found.group(2).strip()
    return fields


@pytest.mark.parametrize("path", sorted((PLUGIN / "agents").glob("*.md")))
def test_agent_frontmatter_satisfies_both_hosts(path):
    """Claude Code skips an agent with no description. Cursor derives a missing
    name from the filename, but being explicit keeps the two hosts aligned."""
    fields = frontmatter(path)

    assert fields.get("name") == path.stem
    assert fields.get("description") in ("", ">-"), "use a folded description"


@pytest.mark.parametrize("path", sorted((PLUGIN / "agents").glob("*.md")))
def test_read_only_agents_declare_it_for_both_hosts(path):
    """`readonly` is Cursor-only; Claude Code expresses this as disallowedTools.

    An agent that is read-only in one host and unconstrained in the other is not
    read-only.
    """
    fields = frontmatter(path)
    if "readonly" not in fields:
        return

    assert fields["readonly"] == "true"
    assert fields.get("disallowedTools") == "Write, Edit"


def test_every_campaign_state_file_ships_a_template():
    """A file the validator requires must be copyable, not reconstructed."""
    templates = {path.name for path in (PLUGIN / "templates/campaign").glob("*.md")}

    assert templates == {
        "WORK.md",
        "MIGRATION.md",
        "RUN.md",
        "DECISIONS.md",
        "REVIEW.md",
    }


def test_the_decision_template_starts_with_nothing_chosen():
    """An unset mode is what forces the agent to ask how to build the plan."""
    text = (PLUGIN / "templates/campaign/DECISIONS.md").read_text(encoding="utf-8")

    assert "planning_mode: unset" in text


def test_the_decision_template_parses_and_counts_as_documented():
    """Agents copy the template, so each example must be a legal entry."""
    text = (PLUGIN / "templates/campaign/DECISIONS.md").read_text(encoding="utf-8")
    for placeholder, value in (
        ("`<name>`, `<YYYY-MM-DD>`", "Pat Example, 2026-01-01"),
        (
            "`` `<guidance path>` ``, `<section or lines>`, at `<sha>`",
            "`guidance/how-we-migrate.md`, at `a1b2c3d`",
        ),
    ):
        assert placeholder in text
        text = text.replace(placeholder, value)
    body = text[campaign_decisions.FRONTMATTER.match(text).end() :]

    decisions = campaign_decisions.parse_decisions(body)

    assert [(item.identifier, item.status) for item in decisions] == [
        ("D1", "open"),
        ("D2", "answered"),
        ("D3", "guided"),
        ("D4", "assumed"),
        ("D5", "open"),
    ]
    assert decisions[4].stop_the_line == "browser test"
    assert [item.identifier for item in decisions if item.counts_toward_limit] == [
        "D1",
        "D2",
    ]


def test_the_planning_playbook_names_every_stop_the_line_condition():
    """The validator accepts exactly these names, so the playbook must teach them."""
    text = (PLUGIN / "playbooks/planning.md").read_text(encoding="utf-8")

    for name in campaign_decisions.STOP_THE_LINE:
        assert "- `{0}`: ".format(name) in text, name


def test_the_methodology_skill_stays_explicitly_invoked():
    """A campaign has human gates, so the skill must not load opportunistically.

    This is also what makes /dart-to-ts-migration the only way to start one.
    """
    fields = frontmatter(SKILL)

    assert fields.get("name") == "dart-to-ts-migration"
    assert fields.get("disable-model-invocation") == "true"


# --------------------------------------------------------------------------- #
# The skill
# --------------------------------------------------------------------------- #

def test_the_skill_is_the_only_methodology_document():
    """A second rules document beside SKILL.md drifts from it."""
    assert sorted(path.name for path in SKILL_DIR.glob("*.md")) == ["SKILL.md"]


def test_the_skill_links_every_playbook():
    """A playbook that SKILL.md does not link is one that no campaign loads."""
    text = SKILL.read_text(encoding="utf-8")
    playbooks = sorted(path.name for path in (SKILL_DIR / "playbooks").glob("*.md"))

    assert playbooks == [
        "commands.md",
        "delivery.md",
        "human-communication.md",
        "interop-and-lifecycle.md",
        "planning.md",
        "source-contract-and-judge.md",
        "ui.md",
    ]
    for name in playbooks:
        assert "](playbooks/{0})".format(name) in text, name


def test_the_skill_states_the_campaign_rules():
    text = SKILL.read_text(encoding="utf-8")

    for heading in (
        "## Campaign outcome",
        "## Shared-infrastructure promotion gate",
        "## Subagents",
    ):
        assert "\n{0}\n".format(heading) in text, heading
    assert "Execution branch: campaignPrefix<slug>" in text
    assert "**Out of campaign scope:**" in text
    assert "## Model routing" not in text


def test_dispatch_finds_an_agent_a_plugin_install_namespaced():
    """A plugin install prefixes each agent with the plugin name, so dispatching
    only the bare name finds nothing there."""
    text = _prose(SKILL)

    assert "ends in `:<name>`" in text
    assert "dispatch a general-purpose subagent whose prompt is the body of `<skill-dir>/agents/<name>.md`" in text


def _prose(path):
    """A document's text with each run of whitespace collapsed to one space."""
    return " ".join(path.read_text(encoding="utf-8").split())


def test_the_kickoff_proposes_the_contract_and_reads_it_back():
    text = _prose(SKILL_DIR / "playbooks/planning.md")

    assert "check_campaign_contract.py --json" in text
    for label in (
        '"from your settings file"',
        '"from your message"',
        '"proposed by me"',
        '"built-in default"',
    ):
        assert label in text, label
    assert "Show only the values you propose, the ones whose check failed" in text
    assert "Keep the message to about 350 words" in text
    assert '"Does this look right?"' in text
    assert "Then run the contract check again on the file you wrote" in text


def test_a_guidance_conflict_gets_a_recommendation_and_waits():
    """The entry said both to recommend a resolution and not to pick a side."""
    text = _prose(SKILL_DIR / "playbooks/planning.md")

    assert (
        "Say what each one requires, recommend one and say why, and do not apply it until "
        "the person answers."
    ) in text
    assert "You do not pick a side" not in text


def test_a_missing_handle_is_asked_for_in_the_closing_question():
    """The kickoff ends with one question, so a failed handle lookup must not add a second."""
    text = _prose(SKILL_DIR / "playbooks/planning.md")
    evals = json.loads((SKILL_DIR / "evals/evals.json").read_text(encoding="utf-8"))["evals"]

    assert (
        'When you have no handle, ask for it in that question: '
        '"Does this look right, and what is your GitHub handle?"'
    ) in text
    assert "3. Ask the person for their own handle, in the kickoff's closing question." in text
    assert any(
        "asks for the handle in its one closing question" in a for a in evals[0]["assertions"]
    )


def test_the_kickoff_takes_a_handle_or_guidance_from_the_person():
    """In the second dry run, the person named a guidance file and no rule said what to do with it."""
    text = _prose(SKILL_DIR / "playbooks/planning.md")

    assert (
        "A kickoff carries a slug, and perhaps the person's GitHub handle or a guidance "
        "document, which you read back for them to confirm."
    ) in text
    assert "A kickoff carries a slug and nothing else" not in text
    assert (
        "A document the person gives you, by path or pasted, is a proposed `guidance` entry "
        "even when the settings file sets that list."
    ) in text
    assert "Save pasted text as a file in the repo, commit it with the settings file in step 2" in text
    assert (
        "When `docs.guidance` already lists documents, or the person has given you one, "
        "say that you will use them instead of asking for one."
    ) in text


def test_the_kickoff_finds_the_reviewer_instead_of_asking():
    """Plan approval and blockers default to the person who starts the campaign."""
    text = _prose(SKILL_DIR / "playbooks/planning.md")

    assert "Do not ask who should review the plan." in text
    assert "`gh api user --jq 'select(.type == \"User\") | .login'`" in text
    assert "`gh auth status` can name an app" in text
    assert "Never guess a handle." in text
    assert "Show the handle you found in the kickoff read-back" in text
    assert "**Directed by:**" in (PLUGIN / "templates/campaign/WORK.md").read_text(
        encoding="utf-8"
    )


def test_the_kickoff_explains_the_documents_it_proposes():
    text = _prose(SKILL_DIR / "playbooks/planning.md")

    for rule in (
        "Propose a role only for a list that you searched.",
        "Name the documents in at most two sentences",
        "Write each list you searched for: the documents the person confirmed "
        "for it, or an empty list when there are none.",
    ):
        assert rule in text, rule
    assert "## 3. Load the repo's architecture and guidance documents" in text


def test_the_planning_playbook_defines_every_kind_of_question():
    """One definition, so the other documents refer to it instead of drifting."""
    text = _prose(SKILL_DIR / "playbooks/planning.md")

    assert "## Three kinds of question" in text
    for term in (
        "**Basic planning questions**",
        "**Architectural questions**",
        "**Stop-the-line questions**",
    ):
        assert term in text, term
    assert "### What counts toward the limit" in text
    assert "`thresholds.maxArchitecturalQuestions`" in text
    for name in ("SKILL.md", "playbooks/human-communication.md"):
        assert "planning.md#three-kinds-of-question" in (SKILL_DIR / name).read_text(
            encoding="utf-8"
        ), name
    assert "**Stop-the-line question**" in _prose(SKILL_DIR / "reference/glossary.md")


def test_the_approval_request_puts_the_costliest_assumptions_first():
    """Nothing is still open at approval, so assumptions are what it commits to."""
    text = (SKILL_DIR / "playbooks/human-communication.md").read_text(encoding="utf-8")
    section = " ".join(
        text.split("### What approving commits you to", 1)[1].split("\n### ", 1)[0].split()
    )

    assert "Give the three that would cost the most in full, in about 50 words each" in section
    assert "List the rest one line each, grouped by plan section" in section
    assert "they send it back, as [How to approve](#how-to-approve) shows" in section
    assert "What I need from you" not in text
    planning = _prose(SKILL_DIR / "playbooks/planning.md")
    assert "the approval request lists every assumption." in planning
    assert "shows them every assumption" not in planning


def test_the_approval_request_stays_short_and_copyable():
    """The dry run's request was 1,389 words, and its approval steps were prose."""
    text = _prose(SKILL_DIR / "playbooks/human-communication.md")

    assert "Keep it to about 600 words" in text
    assert "number only the ones you include" in text
    assert "the question limit, where it came from" in text
    assert "Each finding that is still open or was overridden" in text
    assert "### Changed since you saw the draft" in text
    assert "### What I checked" not in text
    assert 'Point to what you checked by its heading, "What I checked" in the pull' in text
    assert (
        "When the branch is not on GitHub yet, give those as paths in the repo, and leave out "
        "the commands that reach GitHub"
    ) in text
    assert "Link to what you checked" not in text
    assert "Link to what you checked" not in _prose(SKILL)

    raw = (SKILL_DIR / "playbooks/human-communication.md").read_text(encoding="utf-8")
    block = raw.split("### How to approve", 1)[1].split("```bash\n", 1)[1].split("```", 1)[0]
    approval, _, reopen = block.partition("\n\n")
    assert approval.splitlines()[:3] == [
        "git fetch origin <branch>",
        "git switch <branch>",
        "git merge --ff-only origin/<branch>",
    ]
    assert approval.splitlines()[-1] == "git push"
    assert "--reopen" in reopen
    assert reopen.splitlines()[-1] == "# git push"


def test_the_plan_approval_rules_are_stated_once():
    """Stricter copies in other files made agents refuse a real approval."""
    rules = _prose(SKILL).split("### Plan approval", 1)[1].split(" ## ", 1)[0]

    assert (
        "a clear approval from them here, of the plan revision you asked them to approve, "
        "is enough"
    ) in rules
    assert "Approval of an earlier revision does not carry over" in rules
    assert "An approver outside this conversation runs the command themselves." in rules
    assert "../SKILL.md#plan-approval" in _prose(SKILL_DIR / "playbooks/planning.md")
    for relative, path in shipped_files():
        for phrase in ("never treat a comment as approval", "never ask the agent to run it"):
            assert phrase not in _prose(path), (relative, phrase)


def test_the_guided_decisions_take_one_line():
    """Approving does not make them the person's, so listing each one cost words for nothing."""
    text = _prose(SKILL_DIR / "playbooks/human-communication.md")
    section = text.split("### What your guidance decided", 1)[1].split("###", 1)[0]

    assert "One line: the ID of each `guided` decision" in section
    assert "answered six decisions: D9 (rule 2), D10 (rule 7)" in section
    assert "Every `guided` decision, one line each" not in text


def test_each_question_keeps_to_about_100_words():
    """The second dry run's question messages were its longest, at 804 and 836 words."""
    text = _prose(SKILL_DIR / "playbooks/human-communication.md")
    evals = json.loads((SKILL_DIR / "evals/evals.json").read_text(encoding="utf-8"))["evals"]

    assert "**Keep each question to about 100 words.**" in text
    assert "The person must be able to answer from the message alone." in text
    assert (
        "Leave the rest of the evidence in the question's `DECISIONS.md` entry, and give its ID."
    ) in text
    assert any("Each question is about 100 words" in a for a in evals[2]["assertions"])


def test_a_reviewer_who_opened_the_pull_request_is_mentioned():
    """GitHub refuses a review request to the pull request's author."""
    delivery = _prose(SKILL_DIR / "playbooks/delivery.md")
    planning = _prose(SKILL_DIR / "playbooks/planning.md")

    assert "GitHub refuses a review request to the pull request's author" in delivery
    assert "@-mention them in your comment instead" in delivery
    assert (
        "Whichever handle gets the request, check who opened the pull request first"
    ) in delivery
    assert "When you cannot write to GitHub" in delivery
    assert "give the request in the conversation instead" in delivery
    assert "ask for review as [Delivery](delivery.md#when-a-cycle-ends) says" in planning


def test_each_decision_asks_for_one_choice():
    planning = _prose(SKILL_DIR / "playbooks/planning.md")
    reviewer = _prose(SKILL_DIR / "agents/dart-to-ts-plan-reviewer.md")

    assert "1. Which LaunchDarkly flag key selects this seam. 2. What exact boundary" in planning
    assert "When the evidence for 4, 5, or 6 comes up empty, or 7 needs a shared API" in planning
    assert "ask no more than one" in planning
    assert "That check is a basic planning question, so it does not count." in planning
    assert "A decision that asks for more than one choice is a `should-fix`" in reviewer


def test_the_kickoff_is_described_the_same_way_everywhere():
    """SKILL.md and the writing playbook defer to planning instead of restating it."""
    planning = _prose(SKILL_DIR / "playbooks/planning.md")
    skill = _prose(SKILL)
    writing = _prose(SKILL_DIR / "playbooks/human-communication.md")

    assert "\n0. Take the kickoff.\n" not in (SKILL_DIR / "playbooks/planning.md").read_text(
        encoding="utf-8"
    )
    assert "carries the work of step 1 and the question of step 4" in planning
    assert "ask for the candidate first, by itself" in planning
    assert "planning.md#0-take-the-kickoff" in skill
    assert "once you know the candidate" in skill
    assert "Send another message only" not in writing


def test_the_mode_recommendation_is_one_rule():
    """The dry run's two runs got opposite advice from two rules for one choice."""
    planning = _prose(SKILL_DIR / "playbooks/planning.md")

    assert (
        "Recommend together when the scope, the definition of done, or the modernization "
        "baseline is unsettled"
    ) in planning
    assert "Otherwise, recommend drafting on your own." in planning
    assert "tilts" not in planning
    assert planning.count("Recommend this when") == 0


def test_a_missing_oracle_is_a_stop_the_line_question():
    """Saving it for the approval request asks for a redesign at the gate."""
    rule = (
        "ask it as a `browser test` or `source proof` "
        "stop-the-line question, and record the answer in the plan"
    )
    for name in ("playbooks/source-contract-and-judge.md", "templates/campaign/MIGRATION.md"):
        assert rule in _prose(SKILL_DIR / name), name
    assert "oracle coverage is a stop-the-line question" in _prose(SKILL)
    assert "never in the approval request" in _prose(SKILL_DIR / "playbooks/delivery.md")


def test_a_pending_question_goes_in_next_action():
    """The validator allows only `- None.` in Blockers outside the blocked phase."""
    text = _prose(SKILL_DIR / "playbooks/human-communication.md")

    assert "Only a `blocked` campaign lists blockers" in text
    assert "put a question you are waiting on in §Next action" in text
    assert (
        "commit it only when it passes, with `RUN.md` §Next action naming whose answers "
        "you are waiting for."
    ) in _prose(SKILL_DIR / "playbooks/planning.md")


def test_the_browser_test_recommendation_is_kept_in_one_place():
    recommendation = (
        "recommend closing the gap, and offer exactly two choices: waive the requirement, "
        "or add a slice that authors the case"
    )

    assert recommendation in _prose(SKILL_DIR / "playbooks/planning.md")
    assert "recommend closing the gap" not in _prose(SKILL)
    assert "The `browser test` entry in that list says what to recommend." in _prose(SKILL)
    assert "Today it would offer only options 1 and 3 below" in _prose(
        SKILL_DIR / "playbooks/human-communication.md"
    )


def test_planning_sends_stop_the_line_questions_with_the_others():
    """In the dry run, each one found during planning cost the person a message."""
    planning = _prose(SKILL_DIR / "playbooks/planning.md")

    assert (
        "One that you find before you send your questions goes in that message, unless "
        "its answer changes what you research next"
    ) in planning
    assert "as a `scope` or `subsystems` answer can" in planning
    assert (
        "A missing browser test does not change what you research, so it goes in that message."
    ) in planning
    assert "after approval, you ask at once" in planning
    assert "Never save one for the approval request." in planning
    assert "with each stop-the-line question you have found" in planning
    for passage in ("ask immediately", "Then raise it and wait", "Raise it when you find it"):
        assert passage not in planning, passage
    assert "the moment you find" not in _prose(SKILL)
    assert "the moment you find" not in _prose(SKILL_DIR / "playbooks/delivery.md")


def test_each_reviewer_key_routes_only_its_own_request():
    """With one key null, the other key's reviewer still gets their request."""
    delivery = _prose(SKILL_DIR / "playbooks/delivery.md")
    planning = _prose(SKILL_DIR / "playbooks/planning.md")

    assert "When that key is null, request review from the `Directed by` handle" in delivery
    assert (
        "A null `reviewers.planApproval` means that the person who started the campaign "
        "approves the plan. A null `reviewers.blocked` means that they hear about blockers."
    ) in planning
    assert "nobody gets that key's request" in planning
    assert "A reviewer key that is null means this person." in _prose(SKILL)
    for name in (
        "SKILL.md",
        "playbooks/planning.md",
        "playbooks/delivery.md",
        "reference/campaign-config.md",
    ):
        text = _prose(SKILL_DIR / name)
        for slip in (
            "either key",
            "approves the plan and hears about blockers",
            "approve a plan or help with a blocker",
        ):
            assert slip not in text, (name, slip)


def test_the_reviewer_defaults_say_who_approves():
    text = _prose(SKILL_DIR / "reference/campaign-config.md")

    assert "With null, the person who directs the campaign approves their own plan." in text
    assert "**Change it when** your repo needs a second person to approve." in text


def test_the_evals_stay_within_four_prompts():
    """AGENTS.md asks for 2-4 realistic prompts."""
    evals = json.loads((SKILL_DIR / "evals/evals.json").read_text(encoding="utf-8"))["evals"]

    assert 2 <= len(evals) <= 4
    assert [case["id"] for case in evals] == list(range(1, len(evals) + 1))
    for case in evals:
        assert case["assertions"] and all(case["assertions"]), case["id"]


def test_the_approval_request_eval_starts_from_its_fixture():
    """Without campaign state, the eval graded a request the agent had no plan for."""
    evals = json.loads((SKILL_DIR / "evals/evals.json").read_text(encoding="utf-8"))["evals"]

    for case in evals:
        for path in case["files"]:
            assert (SKILL_DIR / path).is_dir(), path
    approval = next(case for case in evals if "evals/files/approval-request" in case["files"])
    assert "I opened the campaign pull request" in approval["prompt"]
    link = next(text for text in approval["assertions"] if "pull request link" in text)
    assert re.search(r"https://\S+", link), link
    for case in evals:
        for text in case["assertions"]:
            for url in re.findall(r"https://[^\s,]+", text):
                assert url in case["prompt"], (case["id"], url)


def test_the_counting_rules_are_explained_once():
    """Every other document points at planning.md rather than restating them."""
    for relative, path in shipped_files(suffixes=(".md",)):
        if relative == "playbooks/planning.md" or relative.startswith("evals/"):
            continue
        text = path.read_text(encoding="utf-8")
        for marker in ("**Raised by:**", "**Reopened:**"):
            assert marker not in text, "{0}: {1}".format(relative, marker)
    template = _prose(SKILL_DIR / "templates/campaign/DECISIONS.md")
    for rule in ("which ones count", "first_approved", "question_limit"):
        assert rule not in template, rule


def test_the_kickoff_offers_to_change_the_question_limit():
    text = _prose(SKILL_DIR / "playbooks/planning.md").replace(" > ", " ")

    assert "### The question limit" in text
    assert (
        "Tell the person, in plain words: the limit, and that stop-the-line questions "
        "come on top of it; that a higher limit can mean fewer code changes after the "
        "migration; that a guidance document is the best way to get more accurate "
        "assumptions and fewer questions; how to give one, as a path in the repo or "
        "pasted; and that they can choose a different limit for this campaign."
    ) in text
    assert "plus anything that would stop the campaign." in text
    assert "a higher limit can mean fewer code changes after the migration" in text
    assert "is the best way to make my assumptions more accurate, so I ask fewer" in text
    assert "Give me its path in the repo, or paste it here." in text
    assert "If you want a different limit for this campaign, tell me the number." in text
    assert "means fewer" not in _prose(SKILL_DIR / "reference/campaign-config.md")


def test_the_question_limit_example_keeps_to_the_sentence_limit():
    """Human-facing descriptions get at most 25 words a sentence."""
    raw = (SKILL_DIR / "playbooks/planning.md").read_text(encoding="utf-8")
    section = raw.split("### The question limit", 1)[1].split("\n---\n", 1)[0]
    example = " ".join(line[2:] for line in section.splitlines() if line.startswith("> "))
    sentences = re.split(r"(?<=\.)\s+", example.strip())

    assert len(sentences) == 5, sentences
    for sentence in sentences:
        assert len(sentence.split()) <= 25, sentence


def test_planning_no_longer_asks_one_question_at_a_time():
    """The old rule is what produced fifty-question plans."""
    for name in ("playbooks/planning.md", "SKILL.md", "playbooks/human-communication.md"):
        assert "one question at a time" not in _prose(SKILL_DIR / name), name


def test_the_plan_reviewer_checks_the_question_limit():
    text = _prose(SKILL_DIR / "agents/dart-to-ts-plan-reviewer.md")

    for name in ("`question_limit`", "`thresholds.maxArchitecturalQuestions`"):
        assert name in text, name
    assert "Nothing counts once the log records `first_approved`" in text
    assert "**Questions.**" in text
    assert "Do not report an assumption only because you would have asked about it." in text


def test_an_assumption_says_why_it_was_not_asked():
    """Past the limit, an expensive decision is assumed too, so "cheap" misleads."""
    reason = "a wrong guess is cheap, or the limit went to questions that cost more"
    evals = json.loads((SKILL_DIR / "evals/evals.json").read_text(encoding="utf-8"))["evals"]

    for name in ("playbooks/planning.md", "templates/campaign/DECISIONS.md"):
        assert "why you did not ask: " + reason in _prose(SKILL_DIR / name), name
    assert "why it was not asked: " + reason in evals[2]["assertions"][-1]
    assert "why it was not asked is a `should-fix`" in _prose(
        SKILL_DIR / "agents/dart-to-ts-plan-reviewer.md"
    )
    for path in SKILL_DIR.rglob("*"):
        if path.suffix in (".md", ".json"):
            assert "cheap enough not to ask" not in path.read_text(encoding="utf-8"), path


def test_a_plan_approved_under_0_6_0_may_add_first_approved():
    """Planning forbade what the upgrade note and the plan reviewer allow."""
    note = "(../reference/overview.md#from-060)"

    assert (
        "Never write it yourself, except as the [0.6.0 upgrade note]" + note + " says."
    ) in _prose(SKILL_DIR / "playbooks/planning.md")
    assert (
        "For a campaign started before plugin 0.7.0, follow [From 0.6.0]"
        "(reference/overview.md#from-060)."
    ) in _prose(SKILL)
    assert "For a plan approved before 0.7.0, another commit may add `first_approved`" in (
        _prose(SKILL_DIR / "agents/dart-to-ts-plan-reviewer.md")
    )


def test_registration_commits_the_contract_then_work_md_alone():
    text = _prose(SKILL_DIR / "playbooks/planning.md")

    assert "`dart-to-ts(<slug>): campaign contract`" in text
    assert "Commit `WORK.md` alone as the registration." in text
    for removed in ("candidates.index", "portfolio backlog", "hooks"):
        assert removed not in text, removed


def test_the_state_seams_live_with_interop_and_lifecycle():
    text = (SKILL_DIR / "playbooks/interop-and-lifecycle.md").read_text(encoding="utf-8")

    assert "\n## State\n" in text
    assert "Preserve live-versus-copied collection behavior deliberately." in text


def _bash_blocks(text, heading):
    """Return the bash blocks in one ``##`` section of a document, in order."""
    section = text.split("\n{0}\n".format(heading), 1)[1].split("\n## ", 1)[0]
    return re.findall(r"```bash\n(.*?)```", section, re.DOTALL)


def _shell(script, cwd):
    result = subprocess.run(
        ["bash", "-c", script], cwd=cwd, capture_output=True, text=True, check=True
    )
    assert result.stderr == "", result.stderr
    return result.stdout


SUBAGENT_CHANGES = """
echo first > tracked.txt
git commit --quiet -am "a subagent commit on the campaign branch"
git switch --quiet -c elsewhere
echo changed > tracked.txt
git commit --quiet -am "a subagent commit"
echo edited > tracked.txt
rm kept.txt
echo new > created.txt
echo cache > build.log
"""

UNFINISHED_MERGE = """
git switch --quiet -c elsewhere
echo changed > tracked.txt
git commit --quiet -am "a subagent commit"
git switch --quiet campaign
echo conflict > tracked.txt
git commit --quiet -am "a subagent commit on the campaign branch"
git merge --quiet elsewhere > /dev/null
"""

DELETED_BRANCH = """
git switch --quiet -c elsewhere
git branch --quiet -D campaign
"""


@pytest.fixture
def dispatch_repo(tmp_path):
    """A repo with a parent change that is not committed yet."""
    _shell(
        "git init --quiet -b campaign\n"
        "echo '*.log' > .gitignore\n"
        "echo original > tracked.txt\n"
        "echo kept > kept.txt\n"
        "git add -A\n"
        "git commit --quiet -m start\n"
        "echo parent > parent.txt\n",
        tmp_path,
    )
    return tmp_path


def test_the_subagent_check_names_every_change(dispatch_repo):
    """The parent runs these commands after every subagent, so they must work."""
    record, check, _ = _bash_blocks(SKILL.read_text(encoding="utf-8"), "## Subagents")

    output = _shell(record + SUBAGENT_CHANGES + check, dispatch_repo)

    assert output.splitlines()[1:] == [
        "HEAD moved",
        "created.txt",
        "kept.txt",
        "tracked.txt",
    ]


def test_the_subagent_check_is_silent_when_nothing_changed(dispatch_repo):
    """An ignored file, such as a build cache, is not a change."""
    record, check, _ = _bash_blocks(SKILL.read_text(encoding="utf-8"), "## Subagents")

    output = _shell(record + "echo cache > build.log\n" + check, dispatch_repo)

    assert output.splitlines()[1:] == []


def test_the_subagent_check_names_both_paths_of_a_move(dispatch_repo):
    """A worker that moves RUN.md away must not pass as one that added a file."""
    record, check, _ = _bash_blocks(SKILL.read_text(encoding="utf-8"), "## Subagents")

    output = _shell(record + "mv kept.txt moved.txt\n" + check, dispatch_repo)

    assert output.splitlines()[1:] == ["kept.txt", "moved.txt"]


def test_the_subagent_restore_puts_back_what_was_recorded(dispatch_repo):
    record, check, restore = _bash_blocks(SKILL.read_text(encoding="utf-8"), "## Subagents")
    start = _shell("git rev-parse HEAD", dispatch_repo)

    output = _shell(record + SUBAGENT_CHANGES + restore + check, dispatch_repo)

    assert output.splitlines()[1:] == []
    assert _shell("git branch --show-current", dispatch_repo) == "campaign\n"
    assert _shell("git rev-parse HEAD", dispatch_repo) == start
    assert _shell("git status --porcelain", dispatch_repo) == "A  parent.txt\n"
    assert (dispatch_repo / "tracked.txt").read_text() == "original\n"
    assert (dispatch_repo / "kept.txt").read_text() == "kept\n"
    assert (dispatch_repo / "parent.txt").read_text() == "parent\n"
    assert not (dispatch_repo / "created.txt").exists()
    assert (dispatch_repo / "build.log").read_text() == "cache\n"


@pytest.mark.parametrize(
    "changes",
    [UNFINISHED_MERGE, DELETED_BRANCH],
    ids=["unfinished-merge", "deleted-branch"],
)
def test_the_subagent_restore_survives_a_merge_or_a_deleted_branch(
    dispatch_repo, changes
):
    """git switch refuses to run during a merge, and cannot reach a deleted branch."""
    record, check, restore = _bash_blocks(SKILL.read_text(encoding="utf-8"), "## Subagents")
    start = _shell("git rev-parse HEAD", dispatch_repo)

    output = _shell(record + changes + restore + check, dispatch_repo)

    assert output.splitlines()[1:] == []
    assert _shell("git branch --show-current", dispatch_repo) == "campaign\n"
    assert _shell("git rev-parse HEAD", dispatch_repo) == start
    assert _shell("git status --porcelain", dispatch_repo) == "A  parent.txt\n"


# --------------------------------------------------------------------------- #
# Manifests
# --------------------------------------------------------------------------- #

def test_the_plugin_ships_only_the_campaign_agents():
    """Every plugin agent is listed as a subagent type in every cloud session."""
    agents = sorted(path.name for path in (PLUGIN / "agents").glob("*.md"))

    assert agents == [
        "dart-to-ts-migration-reviewer.md",
        "dart-to-ts-migration-worker.md",
        "dart-to-ts-plan-reviewer.md",
    ]


def test_the_plugin_ships_only_the_scripts_a_campaign_runs():
    scripts = sorted(path.name for path in SCRIPTS_DIR.glob("*.py"))

    assert scripts == [
        "approve_dart_to_ts_plan.py",
        "campaign_config.py",
        "campaign_decisions.py",
        "campaign_review.py",
        "campaign_text.py",
        "check_campaign_contract.py",
        "validate_dart_to_ts_campaign.py",
    ]


"""Offline tests for pr-plan's check_plan.py, plan-reader compatibility, and the pr-lifecycle Step 3/4 text.

Run: python3 -m unittest discover -s tests/pr-plan   (from the repo root)
"""
import importlib.util, os, re, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
LD = os.path.join(ROOT, "skills", "devex", "local-development")
SKILL = os.path.join(LD, "pr-plan")
FILES = os.path.join(SKILL, "evals", "files")

def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


spec = importlib.util.spec_from_file_location("check_plan", os.path.join(SKILL, "scripts", "check_plan.py"))
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)

GOOD = """# Implementation Plan: PROJ-1

**Model:** claude-opus-5-5
Ticket: PROJ-1 | Repo: o/r (PR #1)

## Review these first
Two items need your call.

- [ ] **D1. Answer 429 when over the limit.** Partners see a new status code. *Default: 429.*
- [ ] **D2. Keep counts in Redis.** Three replicas would otherwise each allow the full limit. *Default: Redis.*

## Scope facts
<!-- scope-facts:begin -->
| | |
|---|---|
| Files | 1 new, 1 changed |
<!-- scope-facts:end -->

## Risks and assumptions
- **Risk:** Redis outage. Mitigation: fail open.

## Open questions
None.

---

## [DECIDE] Summary
A paragraph.

## Value gate
- Nothing exists.

## [CHECK] Approach
- Do it.

## [CHECK] Files to change
- `src/limits.py`: new.
- `src/app.py`: changed.
- `docs/`: changed, a directory.

## [CHECK] Out of scope
- More.

## [REFERENCE] Edge-case rules
- One.

## [REFERENCE] Test plan (grouped)
- Tests.

---
**Reviewer role:** Architect drafting from the ticket and code only.
**Usage:** unknown
"""

# Copies of the external plan readers' patterns (agent-ops bin/plan-gate.py and bin/cost-audit.py). CI can't
# run those scripts, so these copies pin the contract: if a reader changes, update the copy and the format.
def plan_gate_model(body):
    for line in body.replace("\r", "").split("\n")[:15]:
        m = re.match(r"^\s*(?:[-*]\s+)?\**Model:\**\s*(.+)$", line)
        if m:
            return m.group(1).strip()
    return None


def cost_audit_model(body):
    m = re.search(r"^\*\*%s:\*\*\s*(.+)$" % "Model", body, re.M)
    return m.group(1).strip() if m else None


def sub(text, old, new, count=1):
    assert old in text, old
    return text.replace(old, new, count)


class CheckPlan(unittest.TestCase):
    def violations(self, text):
        return "\n".join(cp.check(text))

    def assertRejects(self, text, pattern):
        v = self.violations(text)
        self.assertTrue(v, "expected a violation matching %r" % pattern)
        self.assertRegex(v, pattern)

    def test_good_plan_passes(self):
        self.assertEqual(cp.check(GOOD), [])

    def test_zero_items_with_none_line_passes(self):
        text = re.sub(r"Two items need your call\.\n\n(- \[ \].*\n)+", "None; approve to proceed\n", GOOD)
        self.assertNotIn("**D1.", text)
        self.assertEqual(cp.check(text), [])

    def test_zero_items_without_none_line_fails(self):
        text = re.sub(r"(- \[ \].*\n)+", "", GOOD)
        self.assertRejects(text, r"None; approve to proceed")

    def test_fenced_bullets_not_linted(self):
        text = sub(GOOD, "## [CHECK] Files to change\n", "## [CHECK] Files to change\n```\n- not a path\n```\n")
        self.assertEqual(cp.check(text), [])

    def test_gaps_in_d_numbers_allowed(self):
        self.assertEqual(cp.check(sub(GOOD, "**D2.", "**D5.")), [])

    # Model line
    def test_model_after_line_15(self):
        text = sub(GOOD, "**Model:** claude-opus-5-5\n", "Intro\n")
        text = sub(text, "## Risks and assumptions\n", "## Risks and assumptions\n**Model:** claude-opus-5-5\n")
        self.assertIsNone(plan_gate_model(text))
        self.assertRejects(text, r"line 3: must be `\*\*Model:\*\* <id>`.*found on line \d\d")

    def test_model_as_bullet(self):
        text = sub(GOOD, "**Model:** claude", "- **Model:** claude")
        self.assertIsNone(cost_audit_model(text))
        self.assertRejects(text, r"line 3: must be `\*\*Model:\*\*")

    def test_model_inside_code_fence(self):
        text = sub(GOOD, "\n\n**Model:** claude-opus-5-5\n", "\n```\n**Model:** claude-opus-5-5\n```\n")
        self.assertRejects(text, r"line 3: .*code fence")
        text = sub(GOOD, "# Implementation Plan: PROJ-1\n\n", "```\n\n")
        self.assertRejects(text, r"line 3: .*code fence")

    def test_model_value_not_checked(self):
        self.assertEqual(cp.check(sub(GOOD, "claude-opus-5-5", "unknown")), [])

    # Headings and tags
    def test_missing_required_heading(self):
        for title in ("[CHECK] Approach", "[CHECK] Out of scope", "[REFERENCE] Test plan (grouped)", "Value gate"):
            with self.subTest(title=title):
                self.assertRejects(sub(GOOD, "## %s\n" % title, "## Something else\n"), r"missing required heading")

    def test_unknown_tag(self):
        self.assertRejects(sub(GOOD, "## [CHECK] Out of scope", "## [OPTIONAL] Out of scope"), r"unknown tag \[OPTIONAL\]")

    def test_tagged_value_gate(self):
        self.assertRejects(sub(GOOD, "## Value gate", "## [DECIDE] Value gate"), r"`## Value gate` must not be tagged")

    def test_untagged_required_headings_pass(self):
        text = re.sub(r"^## \[[A-Z]+\] ", "## ", GOOD, flags=re.M)
        self.assertEqual(cp.check(text), [])

    def test_review_first_and_scope_second(self):
        text = sub(GOOD, "## Review these first", "## Decisions")
        self.assertRejects(text, r"first `##` heading must be `## Review these first`")

    # Decisions
    def test_seven_decisions(self):
        items = "".join("- [ ] **D%d. Call %d.** Why. *Default: x.*\n" % (n, n) for n in range(1, 8))
        text = re.sub(r"(- \[ \].*\n)+", items, GOOD)
        self.assertRejects(text, r"7 decisions \(max 6\)")

    def test_six_decisions_pass(self):
        items = "".join("- [ ] **D%d. Call %d.** Why. *Default: x.*\n" % (n, n) for n in range(1, 7))
        self.assertEqual(cp.check(re.sub(r"(- \[ \].*\n)+", items, GOOD)), [])

    def test_decision_without_default(self):
        self.assertRejects(sub(GOOD, " *Default: 429.*", ""), r"D1 has no `\*Default: \.\.\.\*`")

    def test_decision_of_60_words_passes(self):
        item = re.search(r"^- \[ \] \*\*D1\..*$", GOOD, re.M).group(0)
        pad = " ".join(["word"] * (60 - (len(item.split()) - 3)))
        self.assertEqual(cp.check(sub(GOOD, item, item + " " + pad)), [])

    def test_fenced_markers_ignored(self):
        text = sub(GOOD, "## [CHECK] Files to change\n",
                   "```\n<!-- scope-facts:begin -->\n<!-- scope-facts:end -->\n```\n## [CHECK] Files to change\n")
        self.assertEqual(cp.check(text), [])

    def test_decision_over_60_words(self):
        long = " ".join(["word"] * 60)
        self.assertRejects(sub(GOOD, "Partners see a new status code.", long), r"D1 is \d+ words \(max 60\)")

    def test_malformed_d_prefix(self):
        for bad in ("- [ ] **D1 Answer 429", "- [ ] **Decision 1. Answer 429", "- **D1. Answer 429", "- [x] **D1. Answer 429"):
            with self.subTest(bad=bad):
                self.assertRejects(sub(GOOD, "- [ ] **D1. Answer 429", bad), r"must start `- \[ \] \*\*Dn\.")

    def test_duplicate_d_number(self):
        self.assertRejects(sub(GOOD, "**D2.", "**D1."), r"D1 is already used")

    # Files to change
    def test_files_bullet_without_leading_path(self):
        self.assertRejects(sub(GOOD, "- `src/app.py`: changed.", "- The app module, changed."), r"must start with one backticked")

    def test_files_bullet_with_second_path(self):
        self.assertRejects(sub(GOOD, "- `src/app.py`: changed.", "- `src/app.py`, `src/routes.py`: changed."), r"names a second path")
        self.assertEqual(cp.check(sub(GOOD, "- `src/app.py`: changed.", "- `src/app.py`: changed, replaces `old.py`.")), [])

    def test_files_bullet_not_repo_relative(self):
        for bad in ("/etc/x.py", "../x.py", "src/*.py", "./", "src/./app.py", "src//app.py"):
            with self.subTest(bad=bad):
                self.assertRejects(sub(GOOD, "`src/app.py`", "`%s`" % bad), r"not a clean repo-relative path")
        self.assertEqual(cp.check(sub(GOOD, "`src/app.py`", "`./src/app.py`")), [])

    def test_line_numbers_match_scope_facts_split(self):
        # scope_facts.py splits with splitlines(), which also breaks on a form feed; the linter must agree.
        text = sub(GOOD, "`src/app.py`", "`/abs.py`").replace("## [DECIDE] Summary\n", "## [DECIDE] Summary\nx\x0cy\n", 1)
        want = next(i + 1 for i, l in enumerate(text.splitlines()) if "`/abs.py`" in l)
        self.assertIn("line %d:" % want, "\n".join(cp.check(text)))

    def test_lazy_continuation_keeps_default(self):
        self.assertEqual(cp.check(sub(GOOD, " *Default: 429.*", "\n*Default: 429.*")), [])

    def test_non_utf8_plan_is_exit_2(self):
        import subprocess, sys, tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "p.md")
            with open(path, "wb") as f:
                f.write(b"# P\n\xff\n")
            r = subprocess.run([sys.executable, os.path.join(SKILL, "scripts", "check_plan.py"), path], capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout), (2, ""))

    def test_empty_files_list(self):
        text = re.sub(r"(## \[CHECK\] Files to change\n)(- .*\n)+", r"\1TBD\n", GOOD)
        self.assertRejects(text, r"lists no files")

    # Footer
    def test_missing_reviewer_role_or_usage(self):
        self.assertRejects(sub(GOOD, "**Usage:** unknown\n", ""), r"last lines must be")
        self.assertRejects(sub(GOOD, "**Reviewer role:** Architect drafting from the ticket and code only.\n", ""), r"last lines must be")
        text = sub(GOOD, "**Reviewer role:** Architect drafting from the ticket and code only.\n**Usage:** unknown\n", "")
        text = sub(text, "**Model:** claude-opus-5-5\n", "**Model:** claude-opus-5-5\n**Reviewer role:** x\n**Usage:** unknown\n")
        self.assertRejects(text, r"last lines must be")

    def test_footer_needs_rule_line(self):
        self.assertRejects(sub(GOOD, "---\n**Reviewer role:**", "**Reviewer role:**"), r"last lines must be `---`")

    # Markers
    def test_missing_markers(self):
        self.assertRejects(sub(GOOD, "<!-- scope-facts:begin -->\n", ""), r"exactly one .*found 0 and 1")
        text = sub(sub(GOOD, "<!-- scope-facts:begin -->\n", ""), "<!-- scope-facts:end -->\n", "")
        self.assertRejects(text, r"found 0 and 0")

    def test_duplicated_markers(self):
        text = sub(GOOD, "## Risks and assumptions\n", "<!-- scope-facts:begin -->\n<!-- scope-facts:end -->\n## Risks and assumptions\n")
        self.assertRejects(text, r"found 2 and 2")

    def test_unbalanced_markers(self):
        text = sub(GOOD, "<!-- scope-facts:begin -->", "<!-- scope-facts:end -->")
        text = sub(text, "| Files | 1 new, 1 changed |\n<!-- scope-facts:end -->", "| Files | 1 new, 1 changed |\n<!-- scope-facts:begin -->")
        self.assertRejects(text, r"comes before")

    def test_markers_outside_scope_facts(self):
        text = sub(GOOD, "<!-- scope-facts:begin -->\n| | |\n|---|---|\n| Files | 1 new, 1 changed |\n<!-- scope-facts:end -->\n", "")
        text = sub(text, "None.\n", "None.\n<!-- scope-facts:begin -->\n<!-- scope-facts:end -->\n")
        self.assertRejects(text, r"must sit inside `## Scope facts`")

    # CLI
    def test_cli_exit_codes(self):
        import subprocess, sys, tempfile
        script = os.path.join(SKILL, "scripts", "check_plan.py")
        with tempfile.TemporaryDirectory() as d:
            good, bad = os.path.join(d, "g.md"), os.path.join(d, "b.md")
            write(good, GOOD)
            write(bad, sub(GOOD, " *Default: 429.*", ""))
            self.assertEqual(subprocess.run([sys.executable, script, good], capture_output=True).returncode, 0)
            r = subprocess.run([sys.executable, script, bad], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertEqual(len(r.stdout.strip().splitlines()), 1)
            self.assertEqual(subprocess.run([sys.executable, script, os.path.join(d, "missing.md")], capture_output=True).returncode, 2)


class Fixtures(unittest.TestCase):
    def test_eval_fixtures(self):
        self.assertEqual(cp.check(read(os.path.join(FILES, "plan-round1.md"))), [])
        bad = "\n".join(cp.check(read(os.path.join(FILES, "bad-plan.md"))))
        for pat in ("line 3", "D2 has no", "7 decisions", "Value gate` must not", "OPTIONAL", "backticked", "scope-facts"):
            self.assertIn(pat, bad)
        self.assertTrue(cp.check(read(os.path.join(FILES, "legacy-plan.md"))))


class ReaderCompat(unittest.TestCase):
    """A pr-plan plan satisfies the external readers' Model patterns (copied above)."""

    def test_plan_gate_first_15_lines(self):
        for text in (GOOD, read(os.path.join(FILES, "plan-round1.md"))):
            self.assertEqual(plan_gate_model(text), "claude-opus-5-5")
            self.assertTrue(re.match(r"(?i)^\s*(claude[- ])?opus\b", plan_gate_model(text)))

    def test_cost_audit_model_field(self):
        self.assertEqual(cost_audit_model(GOOD), "claude-opus-5-5")

    def test_check_plan_pass_implies_readers_pass(self):
        # Any text that passes check_plan has the Model line where both readers find it.
        variants = [GOOD, sub(GOOD, "claude-opus-5-5", "claude-opus-4-1")]
        for text in variants:
            self.assertEqual(cp.check(text), [])
            self.assertIsNotNone(plan_gate_model(text))
            self.assertIsNotNone(cost_audit_model(text))


class SkillText(unittest.TestCase):
    """The pr-lifecycle and pr-plan SKILL.md carry the rules the plan depends on."""

    @classmethod
    def setUpClass(cls):
        cls.pl = read(os.path.join(LD, "pr-lifecycle", "SKILL.md"))
        cls.pp = read(os.path.join(SKILL, "SKILL.md"))

    def test_lifecycle_version(self):
        self.assertRegex(self.pl, r"(?m)^  version: 2\.22\.3$")

    def test_drift_rules_present(self):
        self.assertIn("**Drift guard (the don't-re-raise rule applies to all five angles; the severity filter does not apply to Buried decisions):**", self.pl)
        self.assertIn("[HARDEN]", self.pl)
        self.assertIn("**Drift check (after each revision, from round 3", self.pl)
        self.assertIn("**Plan lines:**", self.pl)
        self.assertIn("## Hardening", self.pl)
        self.assertIn("Drift stop: pending", self.pl)
        self.assertIn("`Simplify removed:` list", self.pl)
        self.assertIn("never treated as answered", self.pl)
        for clause in (
            "grew by more than 25% over those two rounds",
            "They never count as MED+",
            "Hardening items are shown to the human at the approval gate",
            "Exhausted rounds never open the gate while",
            "skip the check for the revision right after it",
            "in that same POST",
            "tell it not to re-list them",
            "promoted items move to Findings",
        ):
            self.assertIn(clause, self.pl)
        for clause in (
            "cut anything that is not needed to implement or review the decisions",
            "never as an argument",
            "Never remove a line that a given `## Resolution` entry cites",
            "`Removed: ...` line before that last line",
            "Build a parallel one only with a one-line reason",
        ):
            self.assertIn(clause, self.pp)
        self.assertIn("**`simplify`**", self.pp)
        self.assertIn("**Reuse check.**", self.pp)

    def test_d_item_word_limit(self):
        self.assertIn("at most 60 words", self.pl)
        self.assertIn("never pad", self.pl)

    def test_attribution_rule(self):
        self.assertIn("`03-dev-plan` (written by `pr-plan`) has `**Model:**` on line 3", self.pl)
        self.assertIn("`**Reviewer role:**` and `**Usage:**` as its last two lines", self.pl)

    def test_fifth_angle(self):
        self.assertIn("five angles", self.pl)
        self.assertIn("**Buried decisions:**", self.pl)

    def test_missing_pr_plan_stops(self):
        self.assertIn("run the pr-plan check block below", self.pl)
        self.assertIn('echo "error: pr-plan not installed" >&2; (exit 3)', self.pl)
        self.assertIn("pnpx skills install https://github.com/Workiva/agent-skills/tree/master/skills/devex/local-development/pr-plan", self.pl)
        self.assertIn("There is no fallback to an inline template", self.pl)
        self.assertNotIn("## Key decisions", self.pl)

    def test_check_before_post(self):
        self.assertIn('`&& python3 "$PR_PLAN_DIR/scripts/scope_facts.py" --plan "<path>" --base {default_branch} --check` appended to its guard line', self.pl)
        self.assertIn("run the same check (the pr-plan check block with the `--check` command appended to its guard line, in one Bash call) on the file it prints", self.pl)
        self.assertIn('--base "$BASE" --check', self.pp)

    def test_revise_fetches_stored_plan(self):
        self.assertIn('get_artifact 03-dev-plan > "$PLAN_TMP/03-dev-plan.md"', self.pl)
        self.assertIn('pr-plan revise "$PLAN_TMP/03-dev-plan.md"', self.pl)

    def test_step4_scope_facts_and_fallback(self):
        self.assertIn('scripts/scope_facts.py" --base {default_branch} --compare "$PLAN_TMP/03-dev-plan.md"', self.pl)
        self.assertIn("scope facts unavailable: {the error line}", self.pl)
        self.assertIn("with or without a tag such as `## [CHECK] Files to change`", self.pl)

    def test_pr_plan_frontmatter(self):
        self.assertRegex(self.pp, r"(?m)^name: pr-plan$")
        self.assertRegex(self.pp, r"(?m)^  owner: jeffrudnick-wk$")
        self.assertRegex(self.pp, r'(?m)^  version: "1\.1\.2"$')

    def test_pr_plan_never_posts(self):
        self.assertIn("never POSTs", self.pp)
        self.assertNotIn("post_artifact", self.pp)


if __name__ == "__main__":
    unittest.main()

"""Every file one skill names inside another skill's directory must exist there.

Skills locate each other with `find_skill_dir <skill>` and then name a file under the
result, either inline (`$(find_skill_dir pr-lifecycle)/cost-report.py`) or through a
variable (`PL_DIR=$(find_skill_dir pr-lifecycle)` ... `$PL_DIR/refresh-cost.py`).
A skill's references to its own directory are not checked. A user config such as
`pr-lifecycle.yml` is created on first run from `pr-lifecycle.example.yml`, so the example
file satisfies the reference.

Skipped on purpose: references with `$`, `{}`, `<>` or `*` in the path, and paths with no file
extension (directories). A variable keeps its skill until it is assigned something else.
"""
import re
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIRS_BY_NAME = defaultdict(list)
for _md in sorted((ROOT / "skills").rglob("SKILL.md")):
    DIRS_BY_NAME[_md.parent.name].append(_md.parent)
SKILLS = {name: dirs[0] for name, dirs in DIRS_BY_NAME.items()}

ASSIGN = re.compile(r"\b(\w+)=(?:\"?\$\(find_skill_dir ([\w-]+)\))?")
INLINE = re.compile(r"\$\(find_skill_dir ([\w-]+)\)/([^\s\"'`)]+)")
VAR_REF = re.compile(r"\$\{?(\w+)\}?/([^\s\"'`)]+)")


def references(skill_md):
    """Yield (line_no, skill, relative_path) for each cross-skill file reference."""
    own = skill_md.parent.name
    var_skill = {}
    for no, line in enumerate(skill_md.read_text().splitlines(), 1):
        for var, skill in ASSIGN.findall(line):
            if skill:
                var_skill[var] = skill
            else:
                var_skill.pop(var, None)
        found = [(s, p) for s, p in INLINE.findall(line)]
        found += [(var_skill[v], p) for v, p in VAR_REF.findall(line) if v in var_skill]
        for skill, rel in found:
            rel = rel.rstrip(".,;:")
            if skill == own or re.search(r"[{}*<>$]", rel) or not re.search(r"\.\w+$", rel):
                continue
            yield no, skill, rel


class CrossSkillRefs(unittest.TestCase):
    def test_skill_names_are_unique(self):
        # Skills find each other by directory name, so a repeated name is ambiguous.
        dupes = {n: [str(d.relative_to(ROOT)) for d in ds] for n, ds in DIRS_BY_NAME.items() if len(ds) > 1}
        self.assertEqual(dupes, {})

    def test_references_are_found(self):
        # Guards against the parser silently matching nothing.
        refs = [r for md in SKILLS.values() for r in references(md / "SKILL.md")]
        self.assertGreater(len(refs), 0)

    def test_referenced_files_exist(self):
        missing = []
        for name, directory in sorted(SKILLS.items()):
            md = directory / "SKILL.md"
            for no, skill, rel in references(md):
                target = SKILLS.get(skill)
                if target is None:
                    missing.append(f"{md.relative_to(ROOT)}:{no}: unknown skill '{skill}'")
                elif not (target / rel).is_file() and not (target / re.sub(r"\.yml$", ".example.yml", rel)).is_file():
                    missing.append(f"{md.relative_to(ROOT)}:{no}: {skill}/{rel} does not exist")
        self.assertEqual(missing, [], "\n" + "\n".join(missing))


if __name__ == "__main__":
    unittest.main()

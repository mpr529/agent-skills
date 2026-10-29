"""pr-lifecycle's bundled pr-plan copy must match the pr-plan skill byte for byte.

Run: python3 -m unittest discover -s tests/pr-plan   (from the repo root)
"""
import filecmp, os, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.join(os.path.dirname(os.path.dirname(HERE)), "skills", "devex", "local-development")
SRC = os.path.join(SKILLS, "pr-plan")
COPY = os.path.join(SKILLS, "pr-lifecycle", "pr-plan")


def scripts(d):
    return sorted(f for f in os.listdir(os.path.join(d, "scripts")) if f.endswith(".py"))


class Bundle(unittest.TestCase):
    def test_copy_matches_source(self):
        pairs = [("SKILL.md", "pr-plan.md"), ("pr-plan.repo.example.yml", "pr-plan.repo.example.yml")]
        pairs += [(os.path.join("scripts", f),) * 2 for f in scripts(SRC)]
        self.assertEqual(scripts(COPY), scripts(SRC), "bundled scripts/ has different files")
        for src, dst in pairs:
            with self.subTest(file=src):
                self.assertTrue(filecmp.cmp(os.path.join(SRC, src), os.path.join(COPY, dst), shallow=False),
                                "pr-lifecycle/pr-plan/%s is stale; see pr-lifecycle/pr-plan/README.md" % dst)

    def test_no_second_skill_md(self):
        self.assertFalse(os.path.exists(os.path.join(COPY, "SKILL.md")))
        self.assertFalse(os.path.exists(os.path.join(COPY, "skill.md")))


if __name__ == "__main__":
    unittest.main()

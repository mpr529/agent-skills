import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

import { lastOwners } from "../lib/codeowners-match.mjs";
import { isGateFile } from "../lib/gate-files.mjs";

const CODEOWNERS = fs.readFileSync(path.resolve(import.meta.dirname, "../../CODEOWNERS"), "utf8");

function ownersOf(filePath) {
  return lastOwners(CODEOWNERS, filePath);
}

describe("gate paths are owned by AI-Enablement", () => {
  const owned = [
    ".github/workflows/mary-pre-check.yml",
    ".github/mary-pre-check/lib/gate-files.mjs",
    "CODEOWNERS",
    "docs/CODEOWNERS",
    ".github/CODEOWNERS",
    "package.json",
    ".github/package.json",
    "skills/x/pnpm-lock.yaml",
    "skills/x/.npmrc",
    "skills/x/.pnpmfile.cjs",
    "package-lock.json",
    "yarn.lock",
    "bun.lock",
    "pubspec.lock",
  ];

  for (const filePath of owned) {
    it(`${filePath} last-matches @Workiva/ai-enablement`, () => {
      assert.equal(isGateFile(filePath), true);
      assert.equal(ownersOf(filePath), "@Workiva/ai-enablement");
    });
  }

  it("keeps the draft-pr skill owner", () => {
    assert.equal(ownersOf("skills/devex/local-development/draft-pr/SKILL.md"), "@scottnedderman-wk");
  });

  it("does not retarget a nested package.json that is not a gate file", () => {
    assert.equal(isGateFile("skills/x/package.json"), false);
    assert.equal(ownersOf("skills/x/package.json").includes("@Workiva/ai-enablement"), false);
  });
});

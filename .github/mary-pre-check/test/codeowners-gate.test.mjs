import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

import { isGateFile } from "../lib/gate-files.mjs";

const CODEOWNERS = fs.readFileSync(path.resolve(import.meta.dirname, "../../CODEOWNERS"), "utf8");

function matches(pattern, filePath) {
  if (pattern.startsWith("/") && pattern.endsWith("/")) {
    const prefix = pattern.slice(1);
    return filePath.startsWith(prefix) || filePath === pattern.slice(1, -1);
  }
  if (pattern.startsWith("/") && !pattern.endsWith("/")) return filePath === pattern.slice(1);
  if (!pattern.includes("/")) return filePath.split("/").pop() === pattern;
  return false;
}

function lastOwners(filePath) {
  let owners = "";
  for (const raw of CODEOWNERS.split("\n")) {
    const line = raw.trim();
    if (line === "" || line.startsWith("#")) continue;
    const parts = line.split(/\s+/);
    if (matches(parts[0], filePath)) owners = parts.slice(1).join(" ");
  }
  return owners;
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
      assert.equal(lastOwners(filePath), "@Workiva/ai-enablement");
    });
  }

  it("keeps the draft-pr skill owner", () => {
    assert.equal(lastOwners("skills/devex/local-development/draft-pr/SKILL.md"), "@scottnedderman-wk");
  });

  it("does not retarget a nested package.json that is not a gate file", () => {
    assert.equal(isGateFile("skills/x/package.json"), false);
    assert.equal(lastOwners("skills/x/package.json").includes("@Workiva/ai-enablement"), false);
  });
});

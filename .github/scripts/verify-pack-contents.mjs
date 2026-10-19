#!/usr/bin/env node
/**
 * Packs @workiva/agent-skills and verifies the tarball excludes
 * development-only content and includes every skill listed in marketplace.yaml.
 *
 * Used by `pnpm test:pack` locally and in the package CI workflow. CI keeps the
 * verified tarball for artifact upload; local runs remove it afterward.
 */

import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync, unlinkSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = fileURLToPath(new URL("../..", import.meta.url));

// Remove stale tarballs so the upload glob can only match the one verified here.
for (const entry of readdirSync(repoRoot)) {
  if (entry.endsWith(".tgz")) {
    unlinkSync(join(repoRoot, entry));
  }
}

const packOutput = execFileSync("pnpm", ["pack", "--json"], {
  cwd: repoRoot,
  encoding: "utf8",
});
const packed = JSON.parse(packOutput.slice(packOutput.search(/[[{]/)));
const { filename } = Array.isArray(packed) ? packed[0] : packed;
const tarballPath = resolve(repoRoot, filename);

const entries = execFileSync("tar", ["-tzf", tarballPath], { encoding: "utf8" })
  .split("\n")
  .filter(Boolean)
  .map((entry) => entry.replace(/^package\//, ""));
const entrySet = new Set(entries);

const forbidden = entries.filter(
  (entry) =>
    entry.includes("/evals/") || entry.includes("/__pycache__/") || entry.endsWith(".pyc"),
);

const unpublished = [
  "skills/engineering/agent-tooling/connect-mcp/quickstart.md",
].filter((entry) => entrySet.has(entry));

const listedSkills = [];
let inSkills = false;
for (const line of readFileSync(join(repoRoot, "marketplace.yaml"), "utf8").split("\n")) {
  if (/^\s*skills:\s*$/.test(line)) {
    inSkills = true;
    continue;
  }
  const item = line.match(/^\s*-\s+(\S+)\s*$/);
  if (inSkills && item) {
    listedSkills.push(item[1]);
  } else if (line.trim() && !line.trim().startsWith("#")) {
    inSkills = false;
  }
}

if (listedSkills.length === 0) {
  console.error("No skills found in marketplace.yaml; cannot verify package contents.");
  process.exit(1);
}

const required = [
  "marketplace.yaml",
  "README.md",
  ...listedSkills.map((skill) => `skills/${skill}/SKILL.md`),
];
const missing = required.filter((path) => !entrySet.has(path));

if (forbidden.length > 0) {
  console.error("Published package must not include development-only paths:");
  for (const entry of forbidden) console.error(`  - ${entry}`);
}
if (unpublished.length > 0) {
  console.error("Published package must not include unpublished paths:");
  for (const entry of unpublished) console.error(`  - ${entry}`);
}
if (missing.length > 0) {
  console.error("Published package is missing required files:");
  for (const path of missing) console.error(`  - ${path}`);
}
if (forbidden.length > 0 || unpublished.length > 0 || missing.length > 0) {
  process.exit(1);
}

console.log(
  `Pack verification passed: ${filename} has ${entries.length} files, ` +
    `no development-only paths, and all ${listedSkills.length} marketplace skills.`,
);

if (!process.env.CI) {
  unlinkSync(tarballPath);
}

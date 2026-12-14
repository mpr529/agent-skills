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
import { dirname, join, resolve } from "node:path";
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
    entry.includes("/evals/") ||
    entry.includes("/__pycache__/") ||
    entry.endsWith(".pyc") ||
    /\/(AGENTS|CLAUDE)\.md$/.test(entry),
);

// Every relative Markdown link in a packed file must resolve to another packed
// file. ai-marketplace's validate:marketplace rejects links that point outside the
// plugin folder, so a link to something that is not shipped (tests/, evals/, ...)
// breaks its "Sync skill sources" job even though this repo's CI looks fine.
const FENCE = /^\s*(```|~~~)/;
const brokenLinks = [];
for (const entry of entries.filter((e) => e.startsWith("skills/") && e.endsWith(".md"))) {
  const text = execFileSync("tar", ["-xzOf", tarballPath, `package/${entry}`], {
    encoding: "utf8",
  });
  let inFence = false;
  for (const line of text.split("\n")) {
    if (FENCE.test(line)) {
      inFence = !inFence;
      continue;
    }
    if (inFence) continue;
    const withoutCode = line.replace(/`[^`]*`/g, "");
    for (const match of withoutCode.matchAll(/\]\(([^)\s]+)[^)]*\)/g)) {
      const target = match[1].split("#")[0];
      if (!target || /^[a-z][a-z0-9+.-]*:/i.test(target) || target.startsWith("/")) continue;
      // Prose shows placeholder links such as [here](url); only path-shaped targets count.
      if (!/[/.]/.test(target)) continue;
      const resolved = join(dirname(entry), decodeURIComponent(target)).replace(/\\/g, "/");
      const isDirectory = resolved.endsWith("/") || entries.some((e) => e.startsWith(`${resolved}/`));
      if (!entrySet.has(resolved) && !isDirectory) brokenLinks.push(`${entry}: ${match[1]}`);
    }
  }
}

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
if (brokenLinks.length > 0) {
  console.error("Published Markdown links must resolve to files inside the package:");
  for (const link of brokenLinks) console.error(`  - ${link}`);
}
if (missing.length > 0) {
  console.error("Published package is missing required files:");
  for (const path of missing) console.error(`  - ${path}`);
}
if (forbidden.length > 0 || missing.length > 0 || brokenLinks.length > 0) {
  process.exit(1);
}

console.log(
  `Pack verification passed: ${filename} has ${entries.length} files, ` +
    `no development-only paths, no unresolved links, and all ${listedSkills.length} marketplace skills.`,
);

if (!process.env.CI) {
  unlinkSync(tarballPath);
}

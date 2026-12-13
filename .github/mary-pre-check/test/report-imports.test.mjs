import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const root = path.resolve(import.meta.dirname, "..");

function specifiers(source) {
  const found = [];
  const patterns = [
    /\bfrom\s+["']([^"']+)["']/g,
    /\bimport\s*\(\s*["']([^"']+)["']\s*\)/g,
    /\brequire\s*\(\s*["']([^"']+)["']\s*\)/g,
  ];
  for (const pattern of patterns) {
    for (const match of source.matchAll(pattern)) found.push(match[1]);
  }
  return found;
}

function walk(relative, seen, bare) {
  if (seen.has(relative)) return;
  seen.add(relative);
  const source = fs.readFileSync(path.join(root, relative), "utf8");
  for (const specifier of specifiers(source)) {
    if (specifier.startsWith("node:")) continue;
    if (specifier.startsWith(".")) {
      const next = path.posix.normalize(path.posix.join(path.posix.dirname(relative), specifier));
      walk(next, seen, bare);
      continue;
    }
    bare.push(`${relative} -> ${specifier}`);
  }
}

describe("report imports", () => {
  it("resolves no bare package specifier", () => {
    const bare = [];
    walk("report.mjs", new Set(), bare);
    assert.deepEqual(bare, []);
  });
});

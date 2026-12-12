import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { parseExclusionFile } from "./lib/exclusions.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));

function hashFile(filePath) {
  const hash = createHash("sha256");
  hash.update(fs.readFileSync(filePath));
  return hash.digest("hex");
}

function walk(dir, root, excluded, lines) {
  const entries = fs.readdirSync(dir, { withFileTypes: true });
  entries.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  for (const entry of entries) {
    const abs = path.join(dir, entry.name);
    const rel = path.relative(root, abs).split(path.sep).join("/");
    if (excluded.has(rel)) continue;
    const stat = fs.lstatSync(abs);
    if (stat.isDirectory()) {
      walk(abs, root, excluded, lines);
      continue;
    }
    const mode = (stat.mode & 0o777777).toString(8);
    if (stat.isSymbolicLink()) {
      const target = fs.readlinkSync(abs);
      lines.push(`${rel}\t${mode}\t-\t${target}`);
      continue;
    }
    if (!stat.isFile()) {
      const failure = new Error(`unsupported node_modules entry: ${rel}`);
      failure.code = "tree_mismatch";
      throw failure;
    }
    lines.push(`${rel}\t${mode}\t${hashFile(abs)}\t-`);
  }
}

export function loadExclusions(root) {
  const file = path.join(root, "tree-digest-exclude.txt");
  return parseExclusionFile(fs.readFileSync(file, "utf8"));
}

export function manifestFor(root) {
  const { paths } = loadExclusions(root);
  const lines = [];
  const modules = path.join(root, "node_modules");
  if (!fs.existsSync(modules)) {
    const failure = new Error("node_modules is missing");
    failure.code = "tree_mismatch";
    throw failure;
  }
  walk(modules, root, paths, lines);
  lines.sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
  return `${lines.join("\n")}\n`;
}

export function checkManifest(root, expectedText) {
  const actual = manifestFor(root);
  if (actual !== expectedText) {
    const failure = new Error("node_modules tree digest does not match");
    failure.code = "tree_mismatch";
    failure.actual = actual;
    throw failure;
  }
  return actual;
}

function main() {
  const args = process.argv.slice(2);
  const rootFlag = args.indexOf("--root");
  const root = rootFlag === -1 ? HERE : path.resolve(args[rootFlag + 1]);
  const write = args.includes("--write");
  const check = args.includes("--check");
  const outFlag = args.indexOf("--out");
  const out = outFlag === -1 ? path.join(root, "node_modules.sha256") : path.resolve(args[outFlag + 1]);
  const text = manifestFor(root);
  if (write) {
    fs.writeFileSync(out, text);
    process.stdout.write(`wrote ${text.length} bytes\n`);
    return;
  }
  if (check) {
    const expected = fs.readFileSync(out, "utf8");
    checkManifest(root, expected);
    process.stdout.write("tree digest matches\n");
    return;
  }
  process.stdout.write(text);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main();
}

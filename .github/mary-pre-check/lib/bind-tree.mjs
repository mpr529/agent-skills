import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";

import { EXPECTED_SDK_VERSION } from "./config.mjs";
import { matchesPlatform, parseLockfileIntegrities } from "./lockfile.mjs";
import { listEntries } from "./tar.mjs";

function fail(message) {
  const error = new Error(message);
  error.code = "tree_mismatch";
  throw error;
}

export function virtualStoreDir(lockKey) {
  return String(lockKey).replaceAll("/", "+").replaceAll("(", "_").replaceAll(")", "");
}

function unquote(key) {
  const trimmed = key.trim();
  if (trimmed.startsWith("'") && trimmed.endsWith("'")) return trimmed.slice(1, -1);
  return trimmed;
}

export function parseSnapshotGraph(lockText) {
  const lines = String(lockText).split("\n");
  let section = "";
  const deps = new Map();
  let current = null;
  let field = "";
  const flush = () => {
    current = null;
    field = "";
  };
  for (const line of lines) {
    if (line === "snapshots:") {
      section = "snapshots";
      continue;
    }
    if (section === "snapshots" && line.length > 0 && !line.startsWith(" ")) break;
    if (section !== "snapshots") continue;
    if (line.startsWith("  ") && !line.startsWith("   ")) {
      flush();
      let raw = line.trim();
      if (raw.endsWith(": {}")) raw = raw.slice(0, -4).trim();
      else if (raw.endsWith(":")) raw = raw.slice(0, -1).trim();
      else continue;
      current = unquote(raw);
      if (!deps.has(current)) deps.set(current, []);
      continue;
    }
    if (!current) continue;
    if (line.startsWith("    ") && !line.startsWith("     ") && line.trim().endsWith(":")) {
      const name = line.trim().slice(0, -1);
      field = name === "dependencies" || name === "optionalDependencies" ? name : "";
      continue;
    }
    if (field && line.startsWith("      ") && !line.startsWith("       ")) {
      const trimmed = line.trim();
      const colon = trimmed.indexOf(":");
      if (colon === -1) continue;
      const name = unquote(trimmed.slice(0, colon).trim());
      const version = trimmed.slice(colon + 1).trim();
      if (version) deps.get(current).push({ name, version, optional: field === "optionalDependencies" });
    }
  }
  return deps;
}

export function parseImporterDeps(lockText) {
  const lines = String(lockText).split("\n");
  let inImporters = false;
  let inRoot = false;
  let inDeps = false;
  const deps = [];
  let pending = null;
  for (const line of lines) {
    if (line === "importers:") {
      inImporters = true;
      continue;
    }
    if (inImporters && line.length > 0 && !line.startsWith(" ")) break;
    if (!inImporters) continue;
    if (line === "  .:") {
      inRoot = true;
      continue;
    }
    if (inRoot && line.startsWith("  ") && !line.startsWith("   ") && line !== "  .:") break;
    if (!inRoot) continue;
    if (line.trim() === "dependencies:") {
      inDeps = true;
      continue;
    }
    if (inDeps && line.startsWith("    ") && !line.startsWith("     ") && line.trim().endsWith(":")) {
      inDeps = false;
    }
    if (!inDeps) continue;
    if (line.startsWith("      ") && !line.startsWith("       ") && line.trim().endsWith(":")) {
      pending = unquote(line.trim().slice(0, -1));
      continue;
    }
    if (pending && line.trim().startsWith("version:")) {
      deps.push({ name: pending, version: line.trim().slice("version:".length).trim() });
      pending = null;
    }
  }
  return deps;
}

function packageMeta(lockText) {
  const { entries } = parseLockfileIntegrities(lockText);
  const byKey = new Map();
  for (const entry of entries) byKey.set(entry.key, entry);
  return byKey;
}

function metaForKey(byKey, key) {
  if (byKey.has(key)) return byKey.get(key);
  const bare = key.replace(/\([^)]*\)$/, "");
  return byKey.get(bare) ?? null;
}

function sha512(buf) {
  return `sha512-${createHash("sha512").update(buf).digest("base64")}`;
}

function tarballFiles(gzipBuf) {
  const entries = listEntries(zlib.gunzipSync(gzipBuf));
  const files = new Map();
  for (const entry of entries) {
    const name = entry.name.replaceAll("\\", "/").replace(/^\.\//, "");
    if (name === "" || name.endsWith("/")) continue;
    if (!name.includes("/")) {
      if (entry.typeflag === "5") continue;
      fail(`unsupported tarball entry ${name}`);
    }
    const relative = name.split("/").slice(1).join("/");
    if (relative === "") continue;
    if (relative.split("/").includes(".bin")) continue;
    if (entry.typeflag === "5") continue;
    if (entry.typeflag === "2") files.set(relative, { type: "link", target: entry.linkname });
    else if (entry.typeflag === "0" || entry.typeflag === "\0") {
      files.set(relative, { type: "file", data: entry.data, executable: (Number(entry.mode) & 0o111) !== 0 });
    }
    else fail(`unsupported tarball entry ${relative}`);
  }
  return files;
}

function treeFiles(dir) {
  const files = new Map();
  const walk = (abs, rel) => {
    for (const ent of fs.readdirSync(abs, { withFileTypes: true })) {
      if (ent.name === ".bin") fail("bin shim is not part of the verified tree");
      const childRel = rel ? `${rel}/${ent.name}` : ent.name;
      const childAbs = path.join(abs, ent.name);
      if (ent.isSymbolicLink()) {
        files.set(childRel, { type: "link", target: fs.readlinkSync(childAbs) });
      } else if (ent.isDirectory()) {
        walk(childAbs, childRel);
      } else if (ent.isFile()) {
        const mode = fs.statSync(childAbs).mode;
        files.set(childRel, { type: "file", data: fs.readFileSync(childAbs), executable: (mode & 0o111) !== 0 });
      } else {
        fail(`unsupported file in package ${childRel}`);
      }
    }
  };
  walk(dir, "");
  return files;
}

function sameFile(actual, expected) {
  if (!actual || actual.type !== expected.type) return false;
  if (expected.type === "link") return path.posix.normalize(actual.target) === path.posix.normalize(expected.target);
  if (!actual.data.equals(expected.data)) return false;
  return Boolean(actual.executable) === Boolean(expected.executable);
}

function comparePackage(dir, expectedFiles) {
  const actual = treeFiles(dir);
  for (const [name, file] of expectedFiles) {
    if (!actual.has(name)) fail(`missing file ${name}`);
    const found = actual.get(name);
    if (found?.type === "file" && file.type === "file" && found.data.equals(file.data) && Boolean(found.executable) !== Boolean(file.executable)) {
      fail(`executable bit ${name}`);
    }
    if (!sameFile(found, file)) fail(`modified file ${name}`);
  }
  for (const name of actual.keys()) {
    if (!expectedFiles.has(name)) fail(`extra file ${name}`);
  }
}

function relativeLink(fromRel, toRel) {
  return path.posix.relative(path.posix.dirname(fromRel), toRel);
}

function readLinkNormal(abs) {
  return path.posix.normalize(fs.readlinkSync(abs).replaceAll("\\", "/"));
}

export function stripUntrustedMetadata(treeRoot) {
  const dropFiles = [
    path.join(treeRoot, ".modules.yaml"),
    path.join(treeRoot, ".package-map.json"),
    path.join(treeRoot, ".pnpm-workspace-state-v1.json"),
    path.join(treeRoot, ".pnpm", "lock.yaml"),
  ];
  for (const file of dropFiles) fs.rmSync(file, { force: true });
  const dropBins = (dir) => {
    if (!fs.existsSync(dir)) return;
    for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
      const abs = path.join(dir, ent.name);
      if (ent.name === ".bin") {
        fs.rmSync(abs, { recursive: true, force: true });
        continue;
      }
      if (ent.isSymbolicLink()) continue;
      if (ent.isDirectory()) dropBins(abs);
    }
  };
  dropBins(treeRoot);
  dropGraphSymlinks(treeRoot);
}

function isPackageContentPath(rel) {
  const parts = rel.split("/");
  if (parts[0] !== ".pnpm" || parts[2] !== "node_modules") return false;
  const inside = parts.slice(3);
  if (inside[0]?.startsWith("@")) return inside.length > 2;
  return inside.length > 1;
}

function dropGraphSymlinks(treeRoot) {
  const walk = (abs, rel) => {
    for (const ent of fs.readdirSync(abs, { withFileTypes: true })) {
      const childRel = rel ? `${rel}/${ent.name}` : ent.name;
      const childAbs = path.join(abs, ent.name);
      if (ent.isSymbolicLink()) {
        if (!isPackageContentPath(childRel)) fs.unlinkSync(childAbs);
        continue;
      }
      if (ent.isDirectory()) walk(childAbs, childRel);
    }
  };
  walk(treeRoot, "");
}

function ensureSymlink(treeRoot, linkRel, target) {
  const parts = linkRel.split("/");
  let cursor = treeRoot;
  for (let i = 0; i < parts.length - 1; i += 1) {
    cursor = path.join(cursor, parts[i]);
    let stat;
    try {
      stat = fs.lstatSync(cursor);
    } catch {
      fs.mkdirSync(cursor);
      continue;
    }
    if (stat.isSymbolicLink()) fail(`symlink parent ${linkRel}`);
    if (!stat.isDirectory()) fail(`extra file ${linkRel}`);
  }
  const abs = path.join(treeRoot, ...parts);
  try {
    const stat = fs.lstatSync(abs);
    if (!stat.isSymbolicLink()) fail(`extra file ${linkRel}`);
    return;
  } catch {
    fs.symlinkSync(target, abs);
  }
}

export function bindInstalledTree(treeRoot, lockText, tarballByIntegrity) {
  const byKey = packageMeta(lockText);
  const snapshots = parseSnapshotGraph(lockText);
  const expectedStores = new Map();
  for (const [key, deps] of snapshots) {
    const meta = metaForKey(byKey, key);
    if (!meta) fail(`snapshot ${key} is not in the lockfile packages`);
    if (!matchesPlatform(meta)) continue;
    expectedStores.set(virtualStoreDir(key), { key, meta, deps });
  }
  const pnpmRoot = path.join(treeRoot, ".pnpm");
  if (!fs.existsSync(pnpmRoot)) fail("missing package store");
  const installed = new Set();
  for (const ent of fs.readdirSync(pnpmRoot, { withFileTypes: true })) {
    if (ent.name === "node_modules") continue;
    if (ent.name === ".bin") fail("bin shim is not part of the verified tree");
    if (!ent.isDirectory() || ent.isSymbolicLink()) fail(`extra file ${ent.name}`);
    installed.add(ent.name);
  }
  for (const name of installed) {
    if (!expectedStores.has(name)) fail(`extra package dir ${name}`);
  }
  for (const name of expectedStores.keys()) {
    if (!installed.has(name)) fail(`missing package dir ${name}`);
  }
  const filesByIntegrity = new Map();
  const filesFor = (integrity) => {
    if (!filesByIntegrity.has(integrity)) {
      const gzip = tarballByIntegrity.get(integrity);
      if (!gzip) fail(`missing tarball for ${integrity}`);
      filesByIntegrity.set(integrity, tarballFiles(gzip));
    }
    return filesByIntegrity.get(integrity);
  };
  for (const [store, info] of expectedStores) {
    const contentRel = `.pnpm/${store}/node_modules/${info.meta.name}`;
    const contentAbs = path.join(treeRoot, ...contentRel.split("/"));
    if (!fs.existsSync(contentAbs) || fs.lstatSync(contentAbs).isSymbolicLink()) {
      fail(`missing package dir ${store}`);
    }
    comparePackage(contentAbs, filesFor(info.meta.integrity));
    const expectedLinks = new Map();
    for (const dep of info.deps) {
      const depKey = `${dep.name}@${dep.version}`;
      const depMeta = metaForKey(byKey, depKey);
      if (depMeta && !matchesPlatform(depMeta)) continue;
      const depStore = virtualStoreDir(depKey);
      if (!installed.has(depStore)) {
        if (dep.optional) continue;
        fail(`missing package dir ${depStore}`);
      }
      const linkRel = `.pnpm/${store}/node_modules/${dep.name}`;
      const destRel = `.pnpm/${depStore}/node_modules/${dep.name}`;
      expectedLinks.set(linkRel, relativeLink(linkRel, destRel));
    }
    for (const [linkRel, target] of expectedLinks) ensureSymlink(treeRoot, linkRel, target);
    assertLinks(path.join(treeRoot, ".pnpm", store, "node_modules"), `.pnpm/${store}/node_modules`, expectedLinks, contentRel);
    for (const linkRel of expectedLinks.keys()) {
      const abs = path.join(treeRoot, ...linkRel.split("/"));
      if (!fs.existsSync(abs) || !fs.lstatSync(abs).isSymbolicLink()) fail(`missing symlink ${linkRel}`);
    }
  }
  assertHoist(treeRoot, expectedStores);
  assertImporterLinks(treeRoot, lockText, expectedStores);
  const sdk = [...expectedStores.values()].find((info) => info.meta.name === "@grok/agent-sdk");
  if (sdk) {
    const pkgPath = path.join(treeRoot, ".pnpm", virtualStoreDir(sdk.key), "node_modules", "@grok", "agent-sdk", "package.json");
    const version = JSON.parse(fs.readFileSync(pkgPath, "utf8")).version;
    if (version !== EXPECTED_SDK_VERSION) fail(`cli version ${version}`);
  }
}

function assertLinks(abs, rel, expectedLinks, contentRel) {
  if (!fs.existsSync(abs)) fail(`missing package dir ${rel}`);
  for (const ent of fs.readdirSync(abs, { withFileTypes: true })) {
    if (ent.name === ".bin") fail("bin shim is not part of the verified tree");
    const childRel = `${rel}/${ent.name}`;
    const childAbs = path.join(abs, ent.name);
    if (ent.isSymbolicLink()) {
      if (!expectedLinks.has(childRel)) fail(`extra symlink ${childRel}`);
      const actual = readLinkNormal(childAbs);
      const expected = path.posix.normalize(expectedLinks.get(childRel));
      if (actual !== expected) fail(`retargeted symlink ${childRel}`);
      continue;
    }
    if (ent.isDirectory()) {
      if (childRel === contentRel) continue;
      const prefix = `${childRel}/`;
      const holdsLink = [...expectedLinks.keys()].some((link) => link.startsWith(prefix));
      if (contentRel.startsWith(prefix) || holdsLink) {
        assertLinks(childAbs, childRel, expectedLinks, contentRel);
        continue;
      }
      fail(`extra package dir ${childRel}`);
    }
    fail(`extra file ${childRel}`);
  }
  for (const linkRel of expectedLinks.keys()) {
    if (!linkRel.startsWith(`${rel}/`)) continue;
    const rest = linkRel.slice(rel.length + 1);
    if (rest.includes("/")) continue;
    if (!fs.existsSync(path.join(abs, rest))) fail(`missing symlink ${linkRel}`);
  }
}

function assertHoist(treeRoot, expectedStores) {
  const hoist = path.join(treeRoot, ".pnpm", "node_modules");
  if (!fs.existsSync(hoist)) return;
  const walk = (abs, relName) => {
    for (const ent of fs.readdirSync(abs, { withFileTypes: true })) {
      if (ent.name === ".bin") fail("bin shim is not part of the verified tree");
      const name = relName ? `${relName}/${ent.name}` : ent.name;
      const child = path.join(abs, ent.name);
      if (ent.isSymbolicLink()) {
        const actual = readLinkNormal(child);
        const linkRel = `.pnpm/node_modules/${name}`;
        const resolved = path.posix.normalize(path.posix.join(path.posix.dirname(linkRel), actual));
        const match = /^\.pnpm\/([^/]+)\/node_modules\/(.+)$/.exec(resolved);
        if (!match || !expectedStores.has(match[1]) || match[2] !== name) {
          fail(`retargeted symlink ${linkRel}`);
        }
        continue;
      }
      if (ent.isDirectory()) {
        walk(child, name);
        continue;
      }
      fail(`extra file .pnpm/node_modules/${name}`);
    }
  };
  walk(hoist, "");
}

function assertImporterLinks(treeRoot, lockText, expectedStores) {
  const expected = new Map();
  for (const dep of parseImporterDeps(lockText)) {
    const key = `${dep.name}@${dep.version}`;
    const store = virtualStoreDir(key);
    if (!expectedStores.has(store)) fail(`missing package dir ${store}`);
    const linkRel = dep.name;
    const destRel = `.pnpm/${store}/node_modules/${dep.name}`;
    expected.set(linkRel, relativeLink(linkRel, destRel));
  }
  for (const [linkRel, target] of expected) ensureSymlink(treeRoot, linkRel, target);
  for (const ent of fs.readdirSync(treeRoot, { withFileTypes: true })) {
    if (ent.name === ".pnpm") continue;
    if (ent.name === ".bin") fail("bin shim is not part of the verified tree");
    walkImporter(path.join(treeRoot, ent.name), ent.name, expected);
  }
  for (const linkRel of expected.keys()) {
    if (!fs.existsSync(path.join(treeRoot, ...linkRel.split("/")))) fail(`missing symlink ${linkRel}`);
  }
}

function walkImporter(abs, rel, expected) {
  const stat = fs.lstatSync(abs);
  if (stat.isSymbolicLink()) {
    if (!expected.has(rel)) fail(`extra symlink ${rel}`);
    const actual = readLinkNormal(abs);
    if (actual !== path.posix.normalize(expected.get(rel))) fail(`retargeted symlink ${rel}`);
    return;
  }
  if (stat.isDirectory()) {
    for (const ent of fs.readdirSync(abs, { withFileTypes: true })) {
      if (ent.name === ".bin") fail("bin shim is not part of the verified tree");
      walkImporter(path.join(abs, ent.name), `${rel}/${ent.name}`, expected);
    }
    return;
  }
  fail(`extra file ${rel}`);
}

export function loadTarballIndex(dir) {
  const index = new Map();
  for (const name of fs.readdirSync(dir)) {
    if (!name.endsWith(".tgz")) continue;
    const bytes = fs.readFileSync(path.join(dir, name));
    index.set(sha512(bytes), bytes);
  }
  return index;
}

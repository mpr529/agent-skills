#!/usr/bin/env zx

import pacote from 'pacote' // @22.0.0
import semver from 'semver' // @7.8.5

$.verbose = false;

const MIN_RELEASE_AGE = parseInt(argv._[0] || "1440", 10);
const REPO_DIR = path.resolve(argv._[1] || ".");

const CUTOFF = Date.now() - MIN_RELEASE_AGE * 60 * 1000;
const DEP_FIELDS = [
  "dependencies",
  "devDependencies",
  "optionalDependencies",
  "peerDependencies",
];
const SKIP_PREFIXES = [
  "workspace:",
  "file:",
  "git:",
  "git+",
  "link:",
  "http:",
  "https:",
];


const excludeArg = argv.exclude;
const EXCLUDE_PATTERNS = excludeArg
  ? Array.isArray(excludeArg)
    ? excludeArg
    : [excludeArg]
  : [];

function globToRegex(pattern) {
  const escaped = pattern.replace(/[.+?^${}()|[\]\\]/g, '\\$&');
  return new RegExp('^' + escaped.replace(/\*/g, '.*') + '$');
}

const EXCLUDE_RES = EXCLUDE_PATTERNS.map(globToRegex);

const packumentCache = new Map();

console.log(`Min release age: ${MIN_RELEASE_AGE} minutes`);
console.log(`Cutoff: ${new Date(CUTOFF).toISOString()}`);
if (EXCLUDE_PATTERNS.length) {
  console.log(`Excluding: ${EXCLUDE_PATTERNS.join(", ")}`);
}
console.log();

async function findPackageJsons(root) {
  const files = new Set();

  const workspacePath = path.join(root, "pnpm-workspace.yaml");
  if (fs.existsSync(workspacePath)) {
    try {
      const raw = fs.readFileSync(workspacePath, "utf8");
      const workspace = YAML.parse(raw);
      const patterns = workspace?.packages || [];

      for (const pattern of patterns) {
        const matches = await glob(path.join(root, pattern, "package.json"));
        for (const f of matches) {
          files.add(path.resolve(f));
        }
      }
    } catch {}
  }

  const rootPkg = path.join(root, "package.json");
  if (fs.existsSync(rootPkg)) files.add(path.resolve(rootPkg));

  return [...files];
}

async function getPackumentTimes(pkgName) {
  if (packumentCache.has(pkgName)) return packumentCache.get(pkgName);

  try {
    const doc = await pacote.packument(pkgName, { fullMetadata: true });
    const times = doc.time || null;
    packumentCache.set(pkgName, times);
    return times;
  } catch {
    packumentCache.set(pkgName, null);
    return null;
  }
}

function findMaxSafeVersion(times) {
  let best = null;

  for (const [version, dateStr] of Object.entries(times)) {
    if (!semver.valid(version)) continue;
    if (semver.prerelease(version)) continue;

    const ts = new Date(dateStr).getTime();
    if (ts > CUTOFF) continue;

    if (!best || semver.gt(version, best)) {
      best = version;
    }
  }

  return best;
}

async function checkSpec(name, spec) {
  if (EXCLUDE_RES.some((re) => re.test(name))) return null;
  if (SKIP_PREFIXES.some((p) => spec.startsWith(p))) return null;
  if (spec === "*" || spec === "latest" || spec === "next") return null;
  if (spec === "catalog:" || spec.startsWith("catalog:")) return null;

  const version = semver.valid(semver.coerce(spec));
  if (!version) return null;

  const times = await getPackumentTimes(name);
  if (!times) {
    console.log(`  SKIP ${name} (registry lookup failed)`);
    return null;
  }

  const versionDate = times[version];
  if (!versionDate) return null;

  const versionTs = new Date(versionDate).getTime();
  if (versionTs <= CUTOFF) return null;

  const safeVersion = findMaxSafeVersion(times);
  if (!safeVersion) {
    console.log(`  WARNING: no safe version for ${name}`);
    return null;
  }

  return { version, safeVersion, newSpec: `^${safeVersion}` };
}

function detectIndent(text) {
  const match = text.match(/^[ \t]+/m);
  if (!match) return 2;
  if (match[0][0] === "\t") return "\t";
  return match[0].length;
}

async function processPackageJson(filePath) {
  const raw = fs.readFileSync(filePath, "utf8");
  const pkg = JSON.parse(raw);

  const indent = detectIndent(raw);
  let changed = false;

  console.log(`Processing: ${filePath}`);

  for (const field of DEP_FIELDS) {
    const deps = pkg[field];
    if (!deps || typeof deps !== "object") continue;

    for (const [name, spec] of Object.entries(deps)) {
      const result = await checkSpec(name, spec);
      if (!result) continue;

      console.log(
        `  ${field}.${name}: ${spec} -> ${result.newSpec}`
      );
      deps[name] = result.newSpec;
      changed = true;
    }
  }

  if (changed) {
    fs.writeFileSync(filePath, JSON.stringify(pkg, null, indent) + "\n");
  } else {
    console.log("  No changes needed");
  }
}

async function processWorkspaceCatalog(workspacePath) {
  let changed = false;

  console.log(`Processing catalog: ${workspacePath}`);

  const raw = fs.readFileSync(workspacePath, "utf8");
  const workspace = YAML.parse(raw);

  const defaultCatalog = workspace?.catalog || {};
  for (const [name, spec] of Object.entries(defaultCatalog)) {
    const result = await checkSpec(name, String(spec));
    if (!result) continue;``

    console.log(
      `  catalog.${name}: ${spec} -> ${result.newSpec}`
    );
    workspace.catalog[name] = result.newSpec;
    changed = true;
  }

  const namedCatalogs = workspace?.catalogs || {};
  for (const [catalogName, deps] of Object.entries(namedCatalogs)) {
    if (!deps || typeof deps !== "object") continue;
    for (const [name, spec] of Object.entries(deps)) {
      const result = await checkSpec(name, String(spec));
      if (!result) continue;

      console.log(
        `  catalogs.${catalogName}.${name}: ${spec} -> ${result.newSpec}`
      );
      workspace.catalogs[catalogName][name] = result.newSpec;
      changed = true;
    }
  }

  if (changed) {
    fs.writeFileSync(workspacePath, YAML.stringify(workspace));
  } else {
    console.log("  No changes needed");
  }
}

const workspacePath = path.join(REPO_DIR, "pnpm-workspace.yaml");
if (fs.existsSync(workspacePath)) {
  await processWorkspaceCatalog(workspacePath);
  console.log();
}

const pkgFiles = await findPackageJsons(REPO_DIR);
for (const f of pkgFiles) {
  await processPackageJson(f);
  console.log();
}

console.log("Done.");

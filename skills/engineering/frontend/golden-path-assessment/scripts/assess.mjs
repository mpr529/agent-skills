#!/usr/bin/env node
// Usage: node assess.mjs <repo-path> [--json] [--write]
// Deterministic golden-path detection. Emits a scorecard; the agent turns it into a PR plan.
// --write records the result in the repo: a badge in README.md and, below 100%, GOLDEN_PATH.md.
import { readFileSync, existsSync, readdirSync, statSync, writeFileSync, rmSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = process.argv[2] ?? ".";
const asJson = process.argv.includes("--json");
const write = process.argv.includes("--write");
if (!statSync(root, { throwIfNoEntry: false })?.isDirectory()) {
  console.error(`assess.mjs: ${root} is not a directory`);
  process.exit(2);
}
const spec = JSON.parse(readFileSync(join(fileURLToPath(new URL("..", import.meta.url)), "references/checks.json"), "utf8"));

const read = (p) => { try { return readFileSync(join(root, p), "utf8"); } catch { return null; } };
const readJson = (p) => { try { return JSON.parse(read(p)); } catch { return null; } };
// tsconfig files are JSONC: strip comments and trailing commas outside strings before parsing.
const readJsonc = (p) => {
  const t = read(p); if (t == null) return null;
  let out = "", str = false;
  for (let i = 0; i < t.length; i++) {
    const c = t[i], n = t[i + 1];
    if (str) { out += c; if (c === "\\") { out += n ?? ""; i++; } else if (c === '"') str = false; continue; }
    if (c === '"') { str = true; out += c; continue; }
    if (c === "/" && n === "/") { while (i < t.length && t[i] !== "\n") i++; out += "\n"; continue; }
    if (c === "/" && n === "*") { i += 2; while (i < t.length && !(t[i] === "*" && t[i + 1] === "/")) i++; i++; continue; }
    out += c;
  }
  try { return JSON.parse(out.replace(/,(\s*[}\]])/g, "$1")); } catch { return null; }
};
const has = (p) => existsSync(join(root, p));
const isDir = (p) => { try { return statSync(join(root, p)).isDirectory(); } catch { return false; } };
// Directory entries without following symlinks (pnpm links skill dirs into node_modules; they can dangle).
const entries = (p) => { try { return readdirSync(join(root, p), { withFileTypes: true }).filter((e) => !e.isSymbolicLink()); } catch { return []; } };
const SKIP = ["node_modules", ".git", "dist", ".worktrees"];
const major = (range) => { const m = String(range ?? "").match(/(\d+)(?:\.\d+)?/); return m ? Number(m[1]) : null; };

function findPackages(dir = ".", depth = 0, out = []) {
  if (depth > 4) return out;
  for (const e of entries(dir)) {
    if (!e.isDirectory() || SKIP.includes(e.name)) continue;
    const p = join(dir, e.name);
    if (has(join(p, "package.json"))) out.push(p);
    findPackages(p, depth + 1, out);
  }
  return out;
}

// pnpm-workspace.yaml catalogs: the default `catalog:` block, named `catalogs:` blocks, and YAML anchors/aliases.
const workspaceYaml = read("pnpm-workspace.yaml") ?? "";
const catalogs = { default: {} };
{
  const anchors = {};
  let section = null, named = null;
  for (const line of workspaceYaml.split("\n")) {
    if (/^\S/.test(line)) { section = /^catalog:/.test(line) ? "default" : /^catalogs:/.test(line) ? "named" : null; named = null; continue; }
    if (section === "named" && /^ {2}["']?[\w@/.-]+["']?:\s*$/.test(line)) { named = line.trim().replace(/["':]/g, ""); catalogs[named] ??= {}; continue; }
    const target = section === "default" ? catalogs.default : section === "named" && named ? catalogs[named] : null;
    const m = target && line.match(/^\s+["']?([^"':]+)["']?:\s*(?:&(\S+)\s+)?(\*\S+|["']?[^"'\s#]+)/);
    if (!m) continue;
    const value = m[3].startsWith("*") ? anchors[m[3].slice(1)] : m[3].replace(/["']/g, "");
    if (m[2]) anchors[m[2]] = value;
    target[m[1]] = value;
  }
}
// Resolves catalog references and npm aliases to a version range.
const resolve = (name, v) => {
  if (typeof v !== "string") return v;
  const cat = v.match(/^catalog:(.*)$/);
  if (cat) v = catalogs[cat[1] || "default"]?.[name] ?? v;
  const alias = v.match(/^npm:(@?[^@]+)@(.+)$/);
  return alias ? alias[2] : v;
};

const rootPkg = readJson("package.json") ?? {};
const packages = [".", ...findPackages()].map((dir) => {
  const pkg = readJson(join(dir, "package.json")) ?? {};
  const deps = Object.fromEntries(Object.entries({ ...pkg.dependencies, ...pkg.devDependencies }).map(([k, v]) => [k, resolve(k, v)]));
  const exists = (f) => has(join(dir, f));
  // "library" means published to a registry; private and unpublished workspace packages are "internal".
  const published = !pkg.private && (pkg.publishConfig || pkg.files);
  const isWorkspaceRoot = dir === "." && (pkg.workspaces || workspaceYaml.includes("packages:")) && !exists("src") && !exists("vite.config.ts");
  const kind = isWorkspaceRoot ? "root"
    : deps["@tanstack/react-start"] ? "tanstack-start"
    : exists("manifest.yaml") || deps["@workiva/microfrontend"] ? "mfe"
    : published ? "library"
    : pkg.exports || pkg.main ? "internal" : "app";
  return { dir, pkg, deps, kind };
});

const allDeps = {};
for (const p of packages) for (const [k, v] of Object.entries(p.deps)) allDeps[k] ??= v;
const rootDeps = packages[0].deps;
const scripts = rootPkg.scripts ?? {};
const T = spec.targets;
const R = (status, evidence) => ({ status, evidence });
const versionCheck = (v, t) => v == null ? R("missing", "not found") : v >= t.target ? R("aligned", `v${v}`) : v >= t.floor ? R("behind", `v${v}, target v${t.target}`) : R("behind", `v${v}, below floor v${t.floor}`);
// devEngines entries may be an object or an array of objects (npm spec).
const engine = (e, name) => (Array.isArray(e) ? e.find((x) => x?.name === name) ?? e[0] : e) ?? undefined;
const devEngines = rootPkg.devEngines ?? {};
const runtime = engine(devEngines.runtime, "node");
const devPm = engine(devEngines.packageManager, "pnpm");
const pinnedPm = devPm?.name ?? (String(rootPkg.packageManager ?? "").split("@")[0] || undefined);
const pinnedPmVersion = devPm?.version ?? String(rootPkg.packageManager ?? "").split("@")[1];
const lockfiles = { "pnpm-lock.yaml": "pnpm", "package-lock.json": "npm", "yarn.lock": "yarn", "bun.lockb": "bun", "bun.lock": "bun" };
const foreignManagers = Object.entries(lockfiles).filter(([f, m]) => m !== "pnpm" && has(f)).map(([f, m]) => `${m} (${f})`);
const usesPnpm = !foreignManagers.length && (pinnedPm === "pnpm" || has("pnpm-lock.yaml"));
const lintStagedText = [".lintstagedrc", ".lintstagedrc.json", ".lintstagedrc.yaml", ".lintstagedrc.yml", ".lintstagedrc.mjs", ".lintstagedrc.cjs", ".lintstagedrc.js",
  "lint-staged.config.js", "lint-staged.config.mjs", "lint-staged.config.cjs", "lint-staged.config.ts"].map(read).join("\n") + JSON.stringify(rootPkg["lint-staged"] ?? "");

const detect = {
  "package-manager-pnpm": () => foreignManagers.length ? R("behind", `uses ${foreignManagers.join(", ")}`)
    : pinnedPm && pinnedPm !== "pnpm" ? R("behind", `pinned package manager is ${pinnedPm}`)
    : usesPnpm ? R("aligned", has("pnpm-lock.yaml") ? "pnpm + pnpm-lock.yaml" : "pnpm pinned, no lockfile yet")
    : R("missing", "no lockfile or package manager pin"),
  // Without pnpm, or without a pinned version, this gap is already reported by package-manager-pnpm or dev-engines.
  "pnpm-version": () => usesPnpm && pinnedPmVersion ? versionCheck(major(pinnedPmVersion), T.pnpm) : null,
  "dev-engines": () => {
    const exact = /^\d+\.\d+\.\d+/.test(devPm?.version ?? "");
    if (runtime && devPm?.name === "pnpm" && exact) {
      // Radar package-json-devEngines; ADR 13 (amended 2026-12-11) retires .nvmrc/.tool-versions and engines.node for apps.
      const leftovers = [...[".nvmrc", ".tool-versions"].filter(has), rootPkg.packageManager && "packageManager", rootPkg.engines?.node && packages[0].kind !== "library" && "engines.node"].filter(Boolean);
      return leftovers.length ? R("behind", `devEngines set; remove ${leftovers.join(", ")} (radar package-json-devEngines, ADR 13)`) : R("aligned", `devEngines runtime + pnpm@${devPm.version}`);
    }
    if (runtime && devPm) return R("behind", `devEngines.packageManager must be pnpm with an exact version (ADR 24); got ${devPm.name}@${devPm.version ?? "unset"}`);
    const legacy = [has(".nvmrc") && ".nvmrc", has(".tool-versions") && ".tool-versions", rootPkg.engines && "engines", rootPkg.packageManager && "packageManager"].filter(Boolean);
    return R(legacy.length ? "behind" : "missing", `legacy only: ${legacy.join(", ") || "none"}`);
  },
  "node-version": () => {
    const legacy = read(".nvmrc")?.trim() || read(".tool-versions")?.match(/^nodejs\s+(\S+)/m)?.[1];
    return versionCheck(major(runtime?.version ?? rootPkg.engines?.node ?? legacy), T.node);
  },
  renovate: () => {
    const f = ["renovate.json", "renovate.json5", ".github/renovate.json", ".github/renovate.json5", ".renovaterc"].find(has);
    const dependabot = has(".github/dependabot.yml") || has(".github/dependabot.yaml");
    const shared = f && /Workiva\/gha-renovate/.test(read(f) ?? "");
    return f && shared && !dependabot ? R("aligned", `${f} extends Workiva/gha-renovate`)
      : f && !shared ? R("behind", `${f} does not extend github>Workiva/gha-renovate`) : f || dependabot ? R("behind", `${f ?? "no renovate config"}; dependabot=${dependabot}`) : R("missing", "no renovate or dependabot config");
  },
  "pnpm-plugin-config": () => {
    const v = major(workspaceYaml.match(/@workiva\/pnpm-plugin-config["']?:\s*["']?[\^~]?([\d.]+)/)?.[1]);
    return v == null ? R("missing", "@workiva/pnpm-plugin-config not in configDependencies") : v >= 3 ? R("aligned", `plugin v${v}`) : R("behind", `plugin v${v}, target v3`);
  },
  lint: () => {
    const ox = rootDeps.oxlint && rootDeps["@workiva/oxlint-config"];
    const es = rootDeps.eslint;
    return ox ? R("aligned", "oxlint + @workiva/oxlint-config") : es ? R("behind", rootDeps["@workiva/eslint-config"] ? "eslint + @workiva/eslint-config (supported; oxlint is the FEDX target)" : "eslint without @workiva/eslint-config") : R("missing", "no linter");
  },
  format: () => rootDeps.oxfmt ? R("aligned", "oxfmt") : rootDeps.prettier ? R("avoid", "prettier (Avoid); replace with oxfmt") : R("missing", "no formatter"),
  knip: () => rootDeps.knip ? R("aligned", "knip") : rootDeps.depcheck ? R("behind", "depcheck") : R("missing", "no unused-dependency tool"),
  "husky-lint-staged": () => {
    if (!rootDeps.husky || !rootDeps["lint-staged"]) return R(rootDeps.husky || rootDeps["lint-staged"] ? "behind" : "missing", `husky=${!!rootDeps.husky} lint-staged=${!!rootDeps["lint-staged"]}`);
    if (!/lint-staged/.test(read(".husky/pre-commit") ?? "")) return R("behind", "no .husky/pre-commit hook running lint-staged, so nothing runs on commit");
    if (!/oxfmt/.test(lintStagedText)) return R("behind", "lint-staged config does not run oxfmt");
    return R("aligned", "husky pre-commit runs lint-staged with oxfmt");
  },
  "standard-scripts": () => {
    // Reference repos use `test`; wdesk_ts uses `test:unit`. Accept either.
    const want = ["format", "lint", "typecheck", "test"];
    const miss = want.filter((s) => !(scripts[s] || (s === "test" && scripts["test:unit"])));
    return miss.length ? R(miss.length === want.length ? "missing" : "behind", `missing: ${miss.join(", ")}`) : R("aligned", want.join(", "));
  },
  "typescript-version": () => {
    // The radar's early TypeScript 7 setup aliases `typescript` to @typescript/typescript6 and adds @typescript/native.
    const native = ["@typescript/native", "@typescript/native-preview"].filter((d) => allDeps[d]);
    const v = major(allDeps.typescript);
    if (native.length || v >= 7) return R("avoid", `TypeScript 7 (${native.length ? native.join(", ") : `typescript v${v}`}) is Avoid`);
    return versionCheck(v, T.typescript);
  },
  "typecheck-tsc-b": () => /tsc\s+(-b|--build)/.test(scripts.typecheck ?? "") ? R("aligned", scripts.typecheck) : R(scripts.typecheck ? "behind" : "missing", scripts.typecheck ?? "no typecheck script"),
  "workiva-tsconfig": () => allDeps["@workiva/tsconfig"] ? R("aligned", "@workiva/tsconfig") : R("missing", "not installed"),
  "project-references": () => {
    const presets = /^@workiva\/tsconfig\/(base|browser|node)$/;
    const configs = [];
    const walk = (dir, depth) => {
      if (depth > 4) return;
      for (const e of entries(dir)) {
        if (SKIP.includes(e.name)) continue;
        const rel = join(dir, e.name);
        if (e.isDirectory()) walk(rel, depth + 1);
        else if (e.isFile() && /^tsconfig.*\.json$/.test(e.name)) configs.push(rel);
      }
    };
    walk(".", 0);
    // Follows relative extends chains; a later extends entry and the config's own compilerOptions win.
    const compositeOf = (file, seen = new Set()) => {
      const cfg = readJsonc(file);
      if (!cfg || seen.has(file)) return undefined;
      seen.add(file);
      let value;
      for (const e of [].concat(cfg.extends ?? [])) {
        if (typeof e !== "string") continue;
        if (presets.test(e)) value = true;
        else if (e.startsWith(".")) {
          const v = compositeOf(join(file, "..", e.endsWith(".json") ? e : `${e}.json`), seen);
          if (v !== undefined) value = v;
        }
      }
      return cfg.compilerOptions?.composite ?? value;
    };
    const withRefs = configs.filter((f) => readJsonc(f)?.references?.length);
    if (!withRefs.length) return R("missing", "no references");
    const problems = [];
    for (const f of withRefs) for (const ref of readJsonc(f).references) {
      if (typeof ref?.path !== "string") { problems.push(`${f} has a reference without a "path"`); continue; }
      let target = join(f, "..", ref.path);
      if (isDir(target)) target = join(target, "tsconfig.json");
      const cfg = readJsonc(target);
      if (!cfg) { problems.push(`${target} missing or unparsable (referenced from ${f})`); continue; }
      const ext = [].concat(cfg.extends ?? []).filter((e) => typeof e === "string");
      const badExt = ext.filter((e) => e.startsWith("@workiva/tsconfig") && !presets.test(e));
      if (badExt.length) problems.push(`${target} extends ${badExt.join(", ")}, which @workiva/tsconfig does not export (use /base, /browser or /node)`);
      const solution = Array.isArray(cfg.files) && cfg.files.length === 0 && cfg.references?.length;
      if (!solution && compositeOf(target) !== true) problems.push(`${target} is referenced but not composite, so tsc -b fails (TS6306)`);
    }
    if (problems.length) return R("behind", [...new Set(problems)].join("; "));
    const tools = allDeps["@workiva/tsconfig-tools"];
    // sync-references keeps cross-package references in step; one package has none to sync.
    if (packages.length === 1) return tools ? R("behind", "single package: references valid, but @workiva/tsconfig-tools is for multi-package workspaces; remove it and the sync-references script") : R("aligned", `${withRefs.length} configs with valid references (single package, no tsconfig-tools needed)`);
    return tools ? R("aligned", `${withRefs.length} configs with valid references + tsconfig-tools`) : R("behind", "references valid, no @workiva/tsconfig-tools");
  },
  "vite-version": (p) => p.deps.vite ? versionCheck(major(p.deps.vite), T.vite) : R("missing", "vite not a dependency"),
  vitest: (p) => p.deps.vitest ? R("aligned", "vitest") : p.deps.jest ? R("behind", "jest") : R("missing", "no test runner"),
  tsdown: (p) => p.deps.tsdown ? R("aligned", "tsdown") : R(p.deps.tsup || p.deps.rollup || p.deps.webpack ? "behind" : "missing", "no tsdown"),
  "module-type": () => rootPkg.type === "module" ? R("aligned", '"type": "module"') : R("behind", `type=${rootPkg.type ?? "unset"}`),
  "gha-ts": () => {
    const wf = entries(".github/workflows").filter((e) => e.isFile() && /\.ya?ml$/.test(e.name)).map((e) => e.name);
    const hit = wf.filter((f) => /Workiva\/gha-ts/.test(read(`.github/workflows/${f}`) ?? ""));
    return hit.length ? R("aligned", `gha-ts in ${hit.join(", ")}`) : R(wf.length ? "behind" : "missing", wf.length ? "workflows do not use Workiva/gha-ts" : "no workflows");
  },
  "security-scanner": () => has(".github/workflows/gha-security-scanner.yaml") || has(".github/workflows/gha-security-scanner.yml") ? R("aligned", "gha-security-scanner workflow") : R("missing", "no gha-security-scanner workflow"),
  publint: (p) => p.deps.publint ? R("aligned", "publint") : R("missing", "published library without publint"),
  "tanstack-routetree-ignore": (p) => {
    const cfg = [read("oxlint.config.ts"), read(join(p.dir, "oxlint.config.ts")), read(".oxlintrc.json")].join("\n");
    return /routeTree\.gen\.ts|\*\.gen\.(?:ts|\*)/.test(cfg) ? R("aligned", "routeTree.gen.ts covered by oxlint ignorePatterns") : R("behind", "generated routeTree.gen.ts not in oxlint ignorePatterns");
  },
  // One row per Avoid tool, in the PR group of the work that replaces it. Prettier and TypeScript 7 are
  // reported (as avoid) by the format and typescript-version checks, so they are not repeated here.
  "avoid-list": () => {
    const hits = [
      ["biome", allDeps["@biomejs/biome"], "3-lint", "replace with oxlint + oxfmt"],
      ["madge", allDeps.madge, "3-lint", "replace with oxlint import/no-cycle (file cycles) and project references (package cycles)"],
      ["vite-plus", allDeps["vite-plus"], "2-toolchain", "replace with vite"],
      ["dev container", has(".devcontainer") || has(".devcontainer.json"), "2-toolchain", "use local pnpm + devEngines"],
    ].filter(([, found]) => found);
    return hits.length ? hits.map(([tool, , pr_group, fix]) => ({ status: "avoid", evidence: `${tool} (Avoid); ${fix}`, pr_group })) : R("aligned", "none");
  },
};

const results = [];
for (const c of spec.checks) {
  const scopes = c.applies_to.includes("root") ? [packages[0]] : packages.filter((p) => c.applies_to.includes(p.kind));
  for (const p of scopes) {
    const out = detect[c.id](p);
    if (out == null) continue;
    for (const r of [].concat(out)) {
      results.push({ id: c.id, title: c.title, ring: c.ring, ...(c.radar_ring && { radar_ring: c.radar_ring, ring_override: c.ring_override }), package: p.dir, kind: p.kind, pr_group: c.pr_group, fix: c.fix, ...r });
    }
  }
}

// trial and reference-repo conventions are advisory: reported, never scored.
const scored = results.filter((r) => r.ring === "adopt" || r.ring === "avoid");
const advisory = results.filter((r) => !(r.ring === "adopt" || r.ring === "avoid"));
const aligned = scored.filter((r) => r.status === "aligned").length;
const counts = { scored_aligned: aligned, scored_total: scored.length, advisory_open: advisory.filter((r) => r.status !== "aligned").length, advisory_total: advisory.length };
const overrides = spec.checks.filter((c) => c.radar_ring).map((c) => ({ id: c.id, ring: c.ring, radar_ring: c.radar_ring, note: c.ring_override }));
const report = { repo: root, counts, assessed: new Date().toISOString().slice(0, 10), targets_as_of: T.as_of, ring_overrides: overrides, packages: packages.map((p) => ({ dir: p.dir, kind: p.kind })), score: scored.length ? Math.round((100 * aligned) / scored.length) : null, results };

if (write) report.written = writeResults();

if (asJson) {
  // No process.exit: it can cut off piped stdout before the buffer drains.
  process.stdout.write(JSON.stringify(report, null, 2) + "\n");
} else {
  console.log(`Golden path score: ${report.score}% (targets as of ${T.as_of})`);
  console.log(`Scored: ${counts.scored_aligned}/${counts.scored_total} aligned. Advisory: ${counts.advisory_open} of ${counts.advisory_total} open.`);
  for (const o of overrides) console.log(`Ring override: ${o.id} scored as ${o.ring} (radar: ${o.radar_ring}). ${o.note}`);
  console.log(`Packages: ${report.packages.map((p) => `${p.dir} [${p.kind}]`).join(", ")}\n`);
  const mark = { aligned: "OK ", behind: "BEH", missing: "MIS", avoid: "AVD" };
  for (const r of results) console.log(`${mark[r.status]} ${r.pr_group.padEnd(18)} ${r.id}${r.package === "." ? "" : ` (${r.package})`} - ${r.evidence}`);
  if (report.written) console.log(`\nWrote: ${report.written.join(", ")}`);
}

// Writes the badge and findings file. Touches only README.md and GOLDEN_PATH.md at the repo root.
function writeResults() {
  const FINDINGS = "GOLDEN_PATH.md";
  const START = "<!-- golden-path-badge:start -->", END = "<!-- golden-path-badge:end -->";
  const score = report.score;
  const complete = score === 100;
  const color = score == null ? "lightgrey" : complete ? "brightgreen" : score >= 80 ? "yellow" : score >= 50 ? "orange" : "red";
  const label = score == null ? "n%2Fa" : `${score}%25`;
  const link = complete ? "https://radar.frontend.workiva.dev" : FINDINGS;
  const badge = `${START}\n[![Golden path: ${score ?? "n/a"}%](https://img.shields.io/badge/golden%20path-${label}-${color})](${link})\n${END}`;

  const readme = read("README.md");
  let next;
  if (readme == null) next = `${badge}\n`;
  else if (readme.includes(START) && readme.includes(END)) next = readme.slice(0, readme.indexOf(START)) + badge + readme.slice(readme.indexOf(END) + END.length);
  else {
    // Below the first heading when the README opens with one, otherwise at the top.
    const lines = readme.split("\n");
    const h = lines.findIndex((l) => l.trim() !== "");
    next = h >= 0 && /^#\s/.test(lines[h]) ? [...lines.slice(0, h + 1), "", badge, ...lines.slice(h + 1)].join("\n") : `${badge}\n\n${readme}`;
  }
  writeFileSync(join(root, "README.md"), next);
  const written = ["README.md"];

  if (complete || score == null) {
    if (has(FINDINGS)) { rmSync(join(root, FINDINGS)); written.push(`${FINDINGS} (removed)`); }
    return written;
  }
  const cell = (t) => String(t ?? "").replace(/\|/g, "\\|").replace(/\n/g, " ");
  const rows = (rs) => ["| Check | Package | Status | Evidence | Fix |", "| --- | --- | --- | --- | --- |",
    ...rs.map((r) => `| ${cell(r.title)} (\`${r.id}\`) | \`${r.package}\` | ${r.status} | ${cell(r.evidence)} | ${cell(r.fix)} |`)];
  const open = scored.filter((r) => r.status !== "aligned");
  const md = [
    "# Golden path findings", "",
    `Score: **${score}%** (${counts.scored_aligned}/${counts.scored_total} scored checks aligned). Assessed ${report.assessed}; radar reviewed ${spec.radar.last_reviewed}; version targets as of ${T.as_of}.`, "",
    "Generated by `golden-path-assessment` (`assess.mjs --write`). Re-run it to update this file; it is deleted when the score reaches 100%.", "",
    "## To fix", "",
  ];
  for (const g of Object.keys(spec.pr_groups).sort()) {
    const rs = open.filter((r) => r.pr_group === g);
    if (!rs.length) continue;
    const skills = spec.pr_groups[g].skills;
    md.push(`### ${g}: ${spec.pr_groups[g].title}`, "", `Risk: ${spec.pr_groups[g].risk}. Skills: ${skills.length ? skills.map((k) => `\`${k}\``).join(", ") : "none yet"}.`, "", ...rows(rs), "");
  }
  const adv = advisory.filter((r) => r.status !== "aligned");
  if (adv.length) md.push("## Advisory", "", "Trial and reference-repo conventions. Not scored.", "", ...adv.map((r) => `- \`${r.id}\`${r.package === "." ? "" : ` (\`${r.package}\`)`}: ${r.evidence}. ${r.fix}`), "");
  writeFileSync(join(root, FINDINGS), md.join("\n"));
  written.push(FINDINGS);
  return written;
}

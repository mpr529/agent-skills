#!/usr/bin/env node
// Usage: node assess.mjs <repo-path> [--json]
// Deterministic golden-path detection. Emits a scorecard; the agent turns it into a PR plan.
import { readFileSync, existsSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const root = process.argv[2] ?? ".";
const asJson = process.argv.includes("--json");
const spec = JSON.parse(readFileSync(join(fileURLToPath(new URL("..", import.meta.url)), "references/checks.json"), "utf8"));

const read = (p) => (existsSync(join(root, p)) ? readFileSync(join(root, p), "utf8") : null);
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
const major = (range) => { const m = String(range ?? "").match(/(\d+)(?:\.\d+)?/); return m ? Number(m[1]) : null; };

function findPackages(dir, depth = 0, out = []) {
  if (depth > 4) return out;
  for (const name of readdirSync(dir)) {
    if (["node_modules", ".git", "dist", ".worktrees"].includes(name)) continue;
    const p = join(dir, name);
    if (!statSync(p).isDirectory()) continue;
    if (existsSync(join(p, "package.json"))) out.push(relative(root, p));
    findPackages(p, depth + 1, out);
  }
  return out;
}

const rootPkg = readJson("package.json") ?? {};
const workspaceYaml = read("pnpm-workspace.yaml") ?? "";
const packages = [".", ...findPackages(root)].map((dir) => {
  const pkg = readJson(join(dir, "package.json")) ?? {};
  const deps = { ...pkg.dependencies, ...pkg.devDependencies };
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

const catalog = {};
let inCatalog = false;
for (const line of workspaceYaml.split("\n")) {
  if (/^catalog:/.test(line)) { inCatalog = true; continue; }
  if (/^\S/.test(line)) inCatalog = false;
  const m = inCatalog && line.match(/^\s+["']?([^"':]+)["']?:\s*(?:&\S+\s+)?["']?([^"'\s#]+)/);
  if (m) catalog[m[1]] = m[2];
}
const allDeps = {};
for (const p of packages) for (const [k, v] of Object.entries(p.deps)) allDeps[k] ??= v === "catalog:" ? catalog[k] ?? v : v;
const rootDeps = { ...rootPkg.dependencies, ...rootPkg.devDependencies };
const scripts = rootPkg.scripts ?? {};
const T = spec.targets;
const R = (status, evidence) => ({ status, evidence });
const versionCheck = (v, t) => v == null ? R("missing", "not found") : v >= t.target ? R("aligned", `v${v}`) : v >= t.floor ? R("behind", `v${v}, target v${t.target}`) : R("behind", `v${v}, below floor v${t.floor}`);

const detect = {
  "package-manager-pnpm": () => {
    const pm = rootPkg.devEngines?.packageManager?.name ?? String(rootPkg.packageManager ?? "").split("@")[0];
    const foreign = ["package-lock.json", "yarn.lock", "bun.lockb"].filter(has);
    return pm === "pnpm" && has("pnpm-lock.yaml") && !foreign.length ? R("aligned", "pnpm + pnpm-lock.yaml") : R(pm ? "behind" : "missing", `manager=${pm || "none"} foreign=${foreign.join(",") || "none"}`);
  },
  "pnpm-version": () => {
    const v = rootPkg.devEngines?.packageManager?.version ?? String(rootPkg.packageManager ?? "").split("@")[1];
    return versionCheck(major(v), T.pnpm);
  },
  "dev-engines": () => {
    const d = rootPkg.devEngines;
    const pm = d?.packageManager;
    const exact = /^\d+\.\d+\.\d+/.test(pm?.version ?? "");
    if (d?.runtime && pm?.name === "pnpm" && exact) {
      // The radar wins over ADR 13 (predates devEngines): legacy version files should be retired.
      const legacy = [".nvmrc", ".tool-versions"].filter(has);
      return legacy.length ? R("behind", `devEngines set; retire ${legacy.join(", ")} (radar)`) : R("aligned", `devEngines runtime + pnpm@${pm.version}`);
    }
    if (d?.runtime && pm) return R("behind", `devEngines.packageManager must be pnpm with an exact version (ADR 24); got ${pm.name}@${pm.version ?? "unset"}`);
    return R(rootPkg.engines || rootPkg.packageManager || has(".nvmrc") ? "behind" : "missing", `legacy only: ${[has(".nvmrc") && ".nvmrc", rootPkg.engines && "engines", rootPkg.packageManager && "packageManager"].filter(Boolean).join(", ") || "none"}`);
  },
  "node-version": () => {
    const legacy = read(".nvmrc")?.trim() || read(".tool-versions")?.match(/^nodejs\s+(\S+)/m)?.[1];
    return versionCheck(major(rootPkg.devEngines?.runtime?.version ?? rootPkg.engines?.node ?? legacy), T.node);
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
    return ox ? R("aligned", "oxlint + @workiva/oxlint-config") : es ? R("behind", rootDeps["@workiva/eslint-config"] ? "eslint + @workiva/eslint-config (supported)" : "eslint without @workiva/eslint-config") : R("missing", "no linter");
  },
  format: () => rootDeps.oxfmt ? R("aligned", "oxfmt") : rootDeps.prettier ? R("behind", "prettier (Avoid)") : R("missing", "no formatter"),
  knip: () => rootDeps.knip ? R("aligned", "knip") : rootDeps.depcheck ? R("behind", "depcheck") : R("missing", "no unused-dependency tool"),
  "husky-lint-staged": () => {
    if (!rootDeps.husky || !rootDeps["lint-staged"]) return R(rootDeps.husky || rootDeps["lint-staged"] ? "behind" : "missing", `husky=${!!rootDeps.husky} lint-staged=${!!rootDeps["lint-staged"]}`);
    if (!/lint-staged/.test(read(".husky/pre-commit") ?? "")) return R("behind", "no .husky/pre-commit hook running lint-staged, so nothing runs on commit");
    if (!/oxfmt/.test(read(".lintstagedrc.json") ?? "")) return R("behind", "lint-staged config does not run oxfmt");
    return R("aligned", "husky pre-commit runs lint-staged with oxfmt");
  },
  "standard-scripts": () => {
    // Reference repos use `test`; wdesk_ts uses `test:unit`. Accept either.
    const want = ["format", "lint", "typecheck", "test"];
    const miss = want.filter((s) => !(scripts[s] || (s === "test" && scripts["test:unit"])));
    return miss.length ? R(miss.length === want.length ? "missing" : "behind", `missing: ${miss.join(", ")}`) : R("aligned", want.join(", "));
  },
  "typescript-version": () => {
    const v = major(allDeps.typescript);
    return v >= 7 ? R("avoid", `v${v} is Avoid`) : versionCheck(v, T.typescript);
  },
  "typecheck-tsc-b": () => /tsc\s+(-b|--build)/.test(scripts.typecheck ?? "") ? R("aligned", scripts.typecheck) : R(scripts.typecheck ? "behind" : "missing", scripts.typecheck ?? "no typecheck script"),
  "workiva-tsconfig": () => allDeps["@workiva/tsconfig"] ? R("aligned", "@workiva/tsconfig") : R("missing", "not installed"),
  "project-references": () => {
    const presets = /^@workiva\/tsconfig\/(base|browser|node)$/;
    const configs = [];
    const walk = (dir, depth) => {
      if (depth > 4) return;
      for (const name of readdirSync(join(root, dir))) {
        if (["node_modules", ".git", "dist", ".worktrees"].includes(name)) continue;
        const rel = join(dir, name);
        if (statSync(join(root, rel)).isDirectory()) walk(rel, depth + 1);
        else if (/^tsconfig.*\.json$/.test(name)) configs.push(rel);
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
        if (presets.test(e)) value = true;
        else if (e.startsWith(".")) {
          const base = join(file, "..", e.endsWith(".json") ? e : `${e}.json`);
          const v = compositeOf(base, seen);
          if (v !== undefined) value = v;
        }
      }
      return cfg.compilerOptions?.composite ?? value;
    };
    const withRefs = configs.filter((f) => readJsonc(f)?.references?.length);
    if (!withRefs.length) return R("missing", "no references");
    const problems = [];
    for (const f of withRefs) for (const ref of readJsonc(f).references) {
      let target = join(f, "..", ref.path);
      if (has(target) && statSync(join(root, target)).isDirectory()) target = join(target, "tsconfig.json");
      const cfg = readJsonc(target);
      if (!cfg) { problems.push(`${target} missing or unparsable (referenced from ${f})`); continue; }
      const ext = [].concat(cfg.extends ?? []);
      const badExt = ext.filter((e) => e.startsWith("@workiva/tsconfig") && !presets.test(e));
      if (badExt.length) problems.push(`${target} extends ${badExt.join(", ")}, which @workiva/tsconfig does not export (use /base, /browser or /node)`);
      const solution = Array.isArray(cfg.files) && cfg.files.length === 0 && cfg.references?.length;
      const composite = compositeOf(target) === true;
      if (!solution && !composite) problems.push(`${target} is referenced but not composite, so tsc -b fails (TS6306)`);
    }
    if (problems.length) return R("behind", [...new Set(problems)].join("; "));
    return allDeps["@workiva/tsconfig-tools"] ? R("aligned", `${withRefs.length} configs with valid references + tsconfig-tools`) : R("behind", "references valid, no @workiva/tsconfig-tools");
  },
  "vite-version": (p) => p.deps.vite ? versionCheck(major(p.deps.vite === "catalog:" ? catalog.vite : p.deps.vite), T.vite) : R("missing", "vite not a dependency"),
  vitest: (p) => p.deps.vitest ? R("aligned", "vitest") : p.deps.jest ? R("behind", "jest") : R("missing", "no test runner"),
  tsdown: (p) => p.deps.tsdown ? R("aligned", "tsdown") : R(p.deps.tsup || p.deps.rollup || p.deps.webpack ? "behind" : "missing", "no tsdown"),
  "module-type": () => rootPkg.type === "module" ? R("aligned", '"type": "module"') : R("behind", `type=${rootPkg.type ?? "unset"}`),
  "gha-ts": () => {
    const wf = existsSync(join(root, ".github/workflows")) ? readdirSync(join(root, ".github/workflows")) : [];
    const hit = wf.filter((f) => /Workiva\/gha-ts/.test(read(`.github/workflows/${f}`) ?? ""));
    return hit.length ? R("aligned", `gha-ts in ${hit.join(", ")}`) : R(wf.length ? "behind" : "missing", wf.length ? "workflows do not use Workiva/gha-ts" : "no workflows");
  },
  "security-scanner": () => has(".github/workflows/gha-security-scanner.yaml") || has(".github/workflows/gha-security-scanner.yml") ? R("aligned", "gha-security-scanner workflow") : R("missing", "no gha-security-scanner workflow"),
  publint: (p) => p.deps.publint ? R("aligned", "publint") : R("missing", "published library without publint"),
  "tanstack-routetree-ignore": () => /routeTree\.gen\.ts/.test(read("oxlint.config.ts") ?? "") ? R("aligned", "routeTree.gen.ts ignored") : R("behind", "generated routeTree.gen.ts not in oxlint ignorePatterns"),
  "avoid-list": () => {
    const hits = [["prettier", allDeps.prettier], ["biome", allDeps["@biomejs/biome"]], ["madge", allDeps.madge], ["vite-plus", allDeps["vite-plus"]], ["typescript@7", major(allDeps.typescript) >= 7], ["devcontainer", has(".devcontainer")]].filter(([, v]) => v).map(([k]) => k);
    return hits.length ? R("avoid", hits.join(", ")) : R("aligned", "none");
  },
};

const results = [];
for (const c of spec.checks) {
  const scopes = c.applies_to.includes("root") ? [packages[0]] : packages.filter((p) => c.applies_to.includes(p.kind));
  for (const p of scopes) results.push({ id: c.id, title: c.title, ring: c.ring, package: p.dir, kind: p.kind, pr_group: c.pr_group, fix: c.fix, ...detect[c.id](p) });
}

const weight = { adopt: 3, trial: 1, avoid: 3, convention: 1 };
// trial and reference-repo conventions are advisory: reported, never scored.
const scored = results.filter((r) => r.ring === "adopt" || r.ring === "avoid");
const earned = scored.filter((r) => r.status === "aligned").reduce((s, r) => s + weight[r.ring], 0);
const total = scored.reduce((s, r) => s + weight[r.ring], 0);
const advisory = results.filter((r) => !(r.ring === "adopt" || r.ring === "avoid"));
const counts = { scored_aligned: scored.filter((r) => r.status === "aligned").length, scored_total: scored.length, advisory_open: advisory.filter((r) => r.status !== "aligned").length, advisory_total: advisory.length };
const report = { repo: root, counts, assessed: new Date().toISOString().slice(0, 10), targets_as_of: T.as_of, packages: packages.map((p) => ({ dir: p.dir, kind: p.kind })), score: total ? Math.round((100 * earned) / total) : null, results };

if (asJson) { console.log(JSON.stringify(report, null, 2)); process.exit(0); }
console.log(`Golden path score: ${report.score}% (targets as of ${T.as_of})`);
console.log(`Scored: ${counts.scored_aligned}/${counts.scored_total} aligned. Advisory: ${counts.advisory_open} of ${counts.advisory_total} open.`);
console.log(`Packages: ${report.packages.map((p) => `${p.dir} [${p.kind}]`).join(", ")}\n`);
const mark = { aligned: "OK ", behind: "BEH", missing: "MIS", avoid: "AVD" };
for (const r of results) console.log(`${mark[r.status]} ${r.pr_group.padEnd(18)} ${r.id}${r.package === "." ? "" : ` (${r.package})`} - ${r.evidence}`);

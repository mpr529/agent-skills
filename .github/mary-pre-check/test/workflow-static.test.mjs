import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const root = path.resolve(import.meta.dirname, "../../..");
const trusted = fs.readFileSync(path.join(root, ".github/workflows/mary-pre-check.yml"), "utf8");
const tests = fs.readFileSync(path.join(root, ".github/workflows/mary-pre-check-tests.yml"), "utf8");
const ci = fs.readFileSync(path.join(root, ".github/workflows/ci.yml"), "utf8");

function runBlocks(yaml) {
  const lines = yaml.split("\n");
  const blocks = [];
  let indent = null;
  let buf = [];
  const flush = () => {
    if (indent !== null) blocks.push(buf.join("\n"));
    indent = null;
    buf = [];
  };
  for (const line of lines) {
    const match = /^(\s*)(?:run|script):\s*(.*)$/.exec(line);
    if (match) {
      flush();
      const body = match[2];
      if (body === "|" || body === ">" || body === "|-" || body === ">-") {
        indent = match[1].length;
        continue;
      }
      blocks.push(body);
      continue;
    }
    if (indent !== null) {
      if (line.trim() !== "" && line.search(/\S/) <= indent) {
        flush();
      } else {
        buf.push(line);
        continue;
      }
    }
  }
  flush();
  return blocks;
}

describe("static workflow checks", () => {
  it("ci.yml has no top-level id-token write and the release job permissions are exact", () => {
    const head = ci.slice(0, ci.indexOf("\njobs:"));
    assert.equal(head.includes("id-token:"), false);
    const job = ci.slice(ci.indexOf("  mary-release-guard:"), ci.indexOf("  package:"));
    assert.match(job, /permissions:\n\s+actions: read\n\s+contents: read\n/);
    assert.equal(job.includes("id-token:"), false);
    assert.equal(job.includes("check-runs"), false);
    assert.equal(job.includes("checks:"), false);
  });

  it("report can check out a private repo, every job has runs-on, and ask is ubuntu-24.04", () => {
    const report = trusted.slice(trusted.indexOf("  report:"));
    assert.match(report, /permissions:\n\s+contents: read\n\s+checks: write\n/);
    assert.equal(report.includes("id-token:"), false);
    assert.equal(report.includes("gha-setup-credentials"), false);
    assert.equal(report.includes("pnpm"), false);
    assert.equal(report.includes("setup-node"), false);
    assert.equal(report.includes("npm install"), false);
    for (const job of ["collect", "install", "ask", "report"]) {
      const start = trusted.indexOf(`\n  ${job}:`);
      const next = trusted.slice(start + 1).search(/\n  [a-z]/);
      const body = next === -1 ? trusted.slice(start) : trusted.slice(start, start + 1 + next);
      assert.match(body, /runs-on:/, job);
    }
    const ask = trusted.slice(trusted.indexOf("  ask:"), trusted.indexOf("  report:"));
    assert.match(ask, /runs-on: ubuntu-24\.04/);
    assert.match(ask, /environment: mary-pre-check/);
    assert.match(ask, /pull-requests: read/);
    assert.equal(ask.includes("id-token:"), false);
  });

  it("keeps event values out of run and script blocks", () => {
    const forbidden = /\$\{\{\s*(github\.event\.|github\.head_ref|github\.event\.pull_request\.|steps\.|needs\.)/;
    for (const block of [...runBlocks(trusted), ...runBlocks(ci.slice(ci.indexOf("  mary-release-guard:"), ci.indexOf("  package:")))]) {
      assert.equal(forbidden.test(block), false, block);
    }
  });

  it("collect outputs are the only GITHUB_OUTPUT writes", () => {
    const allowed = new Set(["call_mary", "reason", "pr_number", "base_sha", "head_sha", "collect_notes"]);
    const files = [trusted, ...fs.readdirSync(path.resolve(import.meta.dirname, "..")).filter((name) => name.endsWith(".mjs")).map((name) => fs.readFileSync(path.resolve(import.meta.dirname, "..", name), "utf8"))];
    const text = files.join("\n");
    assert.equal(text.includes("GITHUB_ENV"), false);
    for (const match of trusted.matchAll(/echo "([a-z_]+)=/g)) {
      assert.ok(allowed.has(match[1]), match[1]);
    }
  });

  it("pins actions, skips caches, and keeps the secret on the Ask step", () => {
    assert.equal(trusted.replaceAll("package-manager-cache: false", "").includes("cache:"), false);
    assert.equal(trusted.includes("run-id:"), false);
    assert.equal(trusted.includes("github-token:"), false);
    assert.equal(trusted.includes("npx"), false);
    assert.equal(trusted.includes("registry.npmjs.org"), false);
    assert.equal(trusted.includes("pull_request:"), false);
    assert.equal(trusted.includes("head.sha"), false);
    assert.equal(trusted.includes("head.ref"), false);
    assert.equal(trusted.includes("refs/pull"), false);
    assert.equal(trusted.includes("--ignore-scripts"), true);
    assert.equal(trusted.includes("cancel-in-progress: true"), false);
    assert.match(trusted, /^permissions:\s*\{\}\s*$/m);
    assert.match(tests, /^permissions:\s*\{\}\s*$/m);
    assert.equal(tests.includes("id-token:"), false);
    assert.equal(tests.includes("secrets."), false);
    assert.match(tests, /run: node --test '\.github\/mary-pre-check\/test\/\*\*\/\*\.mjs'/);
    assert.equal(tests.includes("node --test .github/mary-pre-check/"), false);
    const uses = [...trusted.matchAll(/uses:\s*(\S+)/g)].map((match) => match[1]);
    assert.ok(uses.length > 0);
    for (const use of uses) {
      const pin = use.split("@")[1];
      assert.match(pin, /^[0-9a-f]{40}$/, use);
    }
    const ask = trusted.slice(trusted.indexOf("  ask:"), trusted.indexOf("  report:"));
    const secret = "secrets.MARY_PRE_CHECK_CURSOR_API_KEY";
    assert.equal(trusted.split(secret).length - 1, 1);
    assert.equal(ask.includes(secret), true);
    const askStep = ask.slice(ask.indexOf("- name: Ask Mary"), ask.indexOf("- name: Validate the verdict"));
    assert.equal(askStep.includes(secret), true);
    assert.match(ask, /github\.event\.pull_request\.head\.repo\.full_name == github\.repository/);
    const install = trusted.slice(trusted.indexOf("  install:"), trusted.indexOf("  ask:"));
    assert.match(install, /github\.event\.pull_request\.head\.repo\.full_name == github\.repository/);
    assert.equal(install.includes(secret), false);
    assert.ok(ask.indexOf("read-trusted-manifest.mjs") < ask.indexOf("download-artifact@"));
    assert.match(ask, /retention-days: \$\{\{ github\.event_name == 'push' && 90 \|\| 14 \}\}/);
  });

  it("checks out only the trusted sha without credentials", () => {
    const checkouts = [...trusted.matchAll(/uses: actions\/checkout@([0-9a-f]{40})[\s\S]*?persist-credentials: false/g)];
    assert.ok(checkouts.length >= 4);
    assert.equal(trusted.includes("ref: ${{ github.sha }}"), true);
  });

  it("ask has no pnpm setup, no pnpm invocation, and no registry access", () => {
    const ask = trusted.slice(trusted.indexOf("  ask:"), trusted.indexOf("  report:"));
    assert.equal(ask.includes("pnpm/action-setup"), false);
    assert.equal(ask.includes("registry.npmjs.org"), false);
    assert.equal(ask.includes("registry:"), false);
    for (const use of ask.match(/uses:\s*\S+/g) ?? []) assert.equal(use.includes("pnpm"), false);
    for (const block of runBlocks(ask)) {
      assert.equal(/\bpnpm\b/.test(block), false, block);
      assert.equal(block.includes("registry.npmjs.org"), false, block);
    }
    assert.ok(ask.indexOf("bind-tree.mjs") < ask.indexOf("- name: Ask Mary"));
    assert.ok(ask.indexOf("--extract \"$ARCHIVE\"") < ask.indexOf("bind-tree.mjs"));
    assert.equal(ask.includes("github.workspace"), false);
    assert.match(ask, /MARY_PACKAGE_ROOT: \$\{\{ runner\.temp \}\}\/mary-tree/);
    assert.equal(trusted.split("package-manager-cache: false").length - 1, 2);
  });

  it("puts GITHUB_TOKEN only on Decide, Validate the verdict, and Post the check", () => {
    assert.equal(trusted.split("GITHUB_TOKEN").length - 1, 3);
    const ask = trusted.slice(trusted.indexOf("  ask:"), trusted.indexOf("  report:"));
    const beforeSteps = ask.slice(0, ask.indexOf("\n    steps:"));
    assert.equal(beforeSteps.includes("GITHUB_TOKEN"), false);
    const token = "GITHUB_TOKEN: ${{ github.token }}";
    const step = (yaml, name) => {
      const start = yaml.indexOf(`- name: ${name}`);
      const rest = yaml.slice(start + 1);
      const next = rest.search(/\n {6}- name: |\n {2}[a-z]/);
      return yaml.slice(start, next === -1 ? undefined : start + 1 + next);
    };
    assert.equal(step(trusted, "Decide whether to call Mary").includes(token), true);
    assert.equal(step(ask, "Ask Mary").includes("GITHUB_TOKEN"), false);
    assert.equal(step(ask, "Validate the verdict").includes(token), true);
    assert.equal(step(trusted, "Post the check").includes(token), true);
  });
});

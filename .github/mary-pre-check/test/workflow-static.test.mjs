import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

import { readMode } from "../lib/release-rules.mjs";

const root = path.resolve(import.meta.dirname, "../../..");
const entry = fs.readFileSync(path.join(root, ".github/workflows/mary-pre-check.yml"), "utf8");
const worker = fs.readFileSync(path.join(root, ".github/workflows/mary-pre-check-worker.yml"), "utf8");
const tests = fs.readFileSync(path.join(root, ".github/workflows/mary-pre-check-tests.yml"), "utf8");
const ci = fs.readFileSync(path.join(root, ".github/workflows/ci.yml"), "utf8");
const SECRET = "secrets.MARY_PRE_CHECK_CURSOR_API_KEY";
const WORKER_GUARD = "github.event_name == 'workflow_dispatch' && github.actor == 'github-actions[bot]' && github.ref == 'refs/heads/master'";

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

function jobNames(yaml) {
  const jobs = yaml.slice(yaml.indexOf("\njobs:"));
  return [...jobs.matchAll(/^ {2}([a-z][a-z0-9_-]*):\s*$/gm)].map((match) => match[1]);
}

function job(yaml, name) {
  const start = yaml.indexOf(`\n  ${name}:`);
  const rest = yaml.slice(start + 1);
  const next = rest.search(/\n {2}[a-z]/);
  return next === -1 ? yaml.slice(start) : yaml.slice(start, start + 1 + next);
}

function step(yaml, name) {
  const start = yaml.indexOf(`- name: ${name}`);
  assert.ok(start >= 0, name);
  const rest = yaml.slice(start + 1);
  const next = rest.search(/\n {6}- name: |\n {2}[a-z]/);
  return yaml.slice(start, next === -1 ? undefined : start + 1 + next);
}

function count(text, needle) {
  return text.split(needle).length - 1;
}

describe("static workflow checks", () => {
  it("ci.yml has no top-level id-token write and the release job permissions are exact", () => {
    const head = ci.slice(0, ci.indexOf("\njobs:"));
    assert.equal(head.includes("id-token:"), false);
    const guard = ci.slice(ci.indexOf("  mary-release-guard:"), ci.indexOf("  package:"));
    assert.match(guard, /permissions:\n\s+actions: read\n\s+contents: read\n/);
    assert.equal(guard.includes("id-token:"), false);
    assert.equal(guard.includes("check-runs"), false);
    assert.equal(guard.includes("checks:"), false);
  });

  it("no other pull request check reads as a Mary check", () => {
    const checkNames = (yaml) => [...yaml.matchAll(/^(?:name|    name):\s*(.+)$/gm)].map((match) => match[1]);
    for (const name of [...checkNames(ci), ...checkNames(tests)]) {
      assert.equal(/mary|pre-check/i.test(name), false, name);
    }
    assert.match(ci, /^ {4}name: Release verdict guard$/m);
    assert.match(tests, /^name: Gate script tests$/m);
  });

  it("the entry workflow splits triage and Mary Infosec Review fail-closed with no secrets or installs", () => {
    assert.match(entry, /^name: Mary Infosec Review$/m);
    assert.deepEqual(jobNames(entry), ["triage", "review"]);
    const triage = job(entry, "triage");
    assert.match(triage, /\n {4}name: Mary gate triage\n/);
    assert.match(triage, /permissions:\n\s+contents: read\n\s+pull-requests: read\n\s+actions: read\n/);
    assert.match(triage, /runs-on: small-al2023/);
    const review = job(entry, "review");
    assert.match(review, /\n {4}name: Mary Infosec Review\n/);
    assert.match(review, /\n {4}needs: triage\n/);
    assert.match(
      review,
      /\n {4}if: always\(\) && !\(needs\.triage\.result == 'success' && needs\.triage\.outputs\.reason == 'gate_files' && needs\.triage\.outputs\.call_mary == 'false'\)\n/,
    );
    assert.match(review, /MARY_COLLECT_REASON: \$\{\{ needs\.triage\.result == 'success' && needs\.triage\.outputs\.reason \|\| 'api_error' \}\}/);
    assert.match(review, /permissions:\n\s+contents: read\n\s+pull-requests: read\n\s+checks: read\n\s+actions: write\n/);
    assert.match(review, /runs-on: small-al2023/);
    assert.equal(entry.includes("checks: write"), false);
    for (const banned of ["id-token:", "gha-setup-credentials", "pnpm", "setup-node", "npm install", "secrets.", "environment:"]) {
      assert.equal(entry.includes(banned), false, banned);
    }
    assert.equal(worker.includes("checks: write"), false);
    const triggers = entry.slice(entry.indexOf("\non:"), entry.indexOf("\npermissions:"));
    assert.match(triggers, /pull_request_target:/);
    assert.match(triggers, /push:/);
    assert.equal(/\n {2}pull_request:/.test(triggers), false);
    assert.equal(triggers.includes("workflow_dispatch"), false);
  });

  it("the entry workflow keeps the release mode in shadow and enforces the review", () => {
    assert.equal(readMode(entry), "shadow");
    assert.match(entry, /^ {2}MARY_REVIEW_MODE: enforce$/m);
    const upload = step(entry, "Upload the verdict for the release guard");
    assert.match(upload, /if: always\(\) && github\.event_name == 'push'/);
    assert.match(upload, /name: mary-pre-check-verdict/);
    assert.match(upload, /retention-days: 90/);
  });

  it("the worker runs only from a trusted dispatch and keeps the runner split", () => {
    const triggers = worker.slice(worker.indexOf("\non:"), worker.indexOf("\npermissions:"));
    assert.deepEqual([...triggers.matchAll(/^ {2}([a-z_]+):/gm)].map((match) => match[1]), ["workflow_dispatch"]);
    assert.deepEqual(jobNames(worker), ["verify", "install", "ask"]);
    for (const name of ["verify", "install", "ask"]) {
      const body = job(worker, name);
      assert.match(body, /runs-on:/, name);
      assert.ok(body.includes(WORKER_GUARD), name);
    }
    const ask = job(worker, "ask");
    assert.match(ask, /runs-on: ubuntu-24\.04/);
    assert.match(ask, /concurrency:\n\s+group: mary-ask\n\s+cancel-in-progress: false\n\s+queue: max\n/);
    assert.match(ask, /environment: mary-pre-check/);
    assert.match(ask, /pull-requests: read/);
    assert.equal(ask.includes("id-token:"), false);
    assert.match(job(worker, "install"), /runs-on: small-al2023/);
    assert.match(job(worker, "verify"), /permissions:\n\s+contents: read\n\s+pull-requests: read\n\s+actions: read\n/);
    assert.match(worker, /^run-name: Mary worker pr=\$\{\{ inputs\.pr_number \|\| 'none' \}\} head=\$\{\{ inputs\.head_sha \}\} entry=\$\{\{ inputs\.entry_run_id \}\}$/m);
  });

  it("keeps event values and dispatch inputs out of run and script blocks", () => {
    const forbidden = /\$\{\{\s*(github\.event\.|github\.head_ref|inputs\.|steps\.|needs\.)/;
    const guard = ci.slice(ci.indexOf("  mary-release-guard:"), ci.indexOf("  package:"));
    for (const block of [...runBlocks(entry), ...runBlocks(worker), ...runBlocks(guard)]) {
      assert.equal(forbidden.test(block), false, block);
    }
  });

  it("collect outputs are the only GITHUB_OUTPUT writes", () => {
    const allowed = new Set(["call_mary", "reason", "pr_number", "base_sha", "head_sha", "collect_notes"]);
    const dir = path.resolve(import.meta.dirname, "..");
    const scripts = fs.readdirSync(dir).filter((name) => name.endsWith(".mjs")).map((name) => fs.readFileSync(path.join(dir, name), "utf8"));
    assert.equal([entry, worker, ...scripts].join("\n").includes("GITHUB_ENV"), false);
    for (const yaml of [entry, worker]) {
      for (const match of yaml.matchAll(/echo "([a-z_]+)=/g)) {
        assert.ok(allowed.has(match[1]), match[1]);
      }
    }
  });

  it("pins actions, skips caches, and keeps the secret on the worker's Ask step", () => {
    for (const yaml of [entry, worker]) {
      assert.equal(yaml.replaceAll("package-manager-cache: false", "").includes("cache:"), false);
      for (const banned of ["run-id:", "github-token:", "npx", "registry.npmjs.org", "head.sha", "head.ref", "refs/pull", "cancel-in-progress: true"]) {
        assert.equal(yaml.includes(banned), false, banned);
      }
      assert.match(yaml, /^permissions:\s*\{\}\s*$/m);
      const uses = [...yaml.matchAll(/uses:\s*(\S+)/g)].map((match) => match[1]);
      assert.ok(uses.length > 0);
      for (const use of uses) assert.match(use.split("@")[1], /^[0-9a-f]{40}$/, use);
    }
    assert.equal(worker.includes("--ignore-scripts"), true);
    assert.match(tests, /^permissions:\s*\{\}\s*$/m);
    assert.equal(tests.includes("id-token:"), false);
    assert.equal(tests.includes("secrets."), false);
    assert.match(tests, /run: node --test '\.github\/mary-pre-check\/test\/\*\*\/\*\.mjs'/);
    assert.equal(tests.includes("node --test .github/mary-pre-check/"), false);

    assert.equal(count(entry, SECRET) + count(worker, SECRET), 1);
    const ask = job(worker, "ask");
    assert.equal(step(ask, "Ask Mary").includes(SECRET), true);
    assert.equal(job(worker, "install").includes(SECRET), false);
    assert.equal(job(worker, "verify").includes(SECRET), false);
    assert.ok(ask.indexOf("read-trusted-manifest.mjs") < ask.indexOf("download-artifact@"));
    assert.match(ask, /retention-days: \$\{\{ inputs\.event_name == 'push' && 90 \|\| 14 \}\}/);
  });

  it("checks out only the trusted sha without credentials", () => {
    for (const [yaml, minimum] of [[entry, 1], [worker, 3]]) {
      const checkouts = count(yaml, "uses: actions/checkout@");
      assert.ok(checkouts >= minimum);
      assert.equal(count(yaml, "ref: ${{ github.sha }}"), checkouts);
      assert.equal(count(yaml, "persist-credentials: false"), checkouts);
      assert.equal(count(yaml, "sparse-checkout: |"), checkouts);
      assert.equal(count(yaml, "sparse-checkout-cone-mode: false"), checkouts);
      assert.equal(count(yaml, "\n            /.github/mary-pre-check\n"), checkouts);
      assert.equal(count(yaml, "\n            /.github/CODEOWNERS\n"), checkouts);
    }
  });

  it("ask has no pnpm setup, no pnpm invocation, and no registry access", () => {
    const ask = job(worker, "ask");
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
    assert.equal(count(worker, "package-manager-cache: false"), 2);
  });

  it("puts GITHUB_TOKEN only on the steps that call the GitHub API", () => {
    const token = "GITHUB_TOKEN: ${{ github.token }}";
    assert.equal(count(entry, "GITHUB_TOKEN"), 4);
    for (const name of ["Decide whether to call Mary", "Run the review worker", "Post the result", "Cancel the review worker if this job was cancelled"]) {
      assert.equal(step(entry, name).includes(token), true, name);
    }
    assert.equal(count(worker, "GITHUB_TOKEN"), 2);
    assert.equal(step(worker, "Verify the dispatch and re-run collect").includes(token), true);
    assert.equal(step(worker, "Validate the verdict").includes(token), true);
    const ask = job(worker, "ask");
    assert.equal(ask.slice(0, ask.indexOf("\n    steps:")).includes("GITHUB_TOKEN"), false);
    assert.equal(step(ask, "Ask Mary").includes("GITHUB_TOKEN"), false);
  });
});

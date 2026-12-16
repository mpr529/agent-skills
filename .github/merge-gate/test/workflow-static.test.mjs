import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const root = path.resolve(import.meta.dirname, "../../..");
const gate = fs.readFileSync(path.join(root, ".github/workflows/merge-gate.yml"), "utf8");
const tests = fs.readFileSync(path.join(root, ".github/workflows/merge-gate-tests.yml"), "utf8");
const script = fs.readFileSync(path.join(root, ".github/merge-gate/evaluate.mjs"), "utf8");

function runLines(yaml) {
  return yaml.split("\n").filter((line) => /^\s*run:/.test(line));
}

describe("merge-gate workflow", () => {
  it("triggers only on pull_request_target and checks out github.sha", () => {
    const on = gate.slice(gate.indexOf("\non:"), gate.indexOf("\npermissions:"));
    assert.match(on, /pull_request_target:/);
    assert.equal(/\bpull_request:/.test(on), false);
    assert.equal(on.includes("workflow_run"), false);
    assert.equal(on.includes("workflow_dispatch"), false);
    assert.equal(on.includes("push:"), false);
    for (const type of ["opened", "synchronize", "reopened", "ready_for_review"]) {
      assert.ok(on.includes(type), type);
    }
    assert.equal(gate.split("uses: actions/checkout@").length - 1, 1);
    assert.match(gate, /uses: actions\/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1/);
    assert.match(gate, /ref: \$\{\{ github\.sha \}\}/);
    assert.equal(gate.includes("ref: ${{ github.event"), false);
    assert.match(gate, /persist-credentials: false/);
    assert.match(gate, /sparse-checkout: \.github\/merge-gate/);
  });

  it("names the only job merge-gate and does not skip it", () => {
    const jobs = gate.slice(gate.indexOf("\njobs:\n"));
    const ids = [...jobs.matchAll(/^ {2}([a-z0-9-]+):\s*$/gm)].map((match) => match[1]);
    assert.deepEqual(ids, ["merge-gate"]);
    assert.match(jobs, /\n {4}name: merge-gate\n/);
    assert.equal(gate.includes("if:"), false);
    assert.match(gate, /runs-on: small-al2023/);
    assert.match(gate, /timeout-minutes: 100/);
    assert.match(gate, /group: merge-gate-\$\{\{ github\.event\.pull_request\.number \}\}\n/);
    assert.equal(/group:.*head\.sha/.test(gate), false);
    assert.match(gate, /cancel-in-progress: true/);
    assert.equal(gate.includes("cancel-in-progress: false"), false);
  });

  it("locks the job token to the five read scopes", () => {
    assert.match(gate, /^permissions:\s*\{\}\s*$/m);
    assert.match(
      gate,
      / {4}permissions:\n {6}contents: read\n {6}checks: read\n {6}statuses: read\n {6}pull-requests: read\n {6}actions: read\n/,
    );
    assert.equal(gate.includes("id-token"), false);
    assert.equal(gate.includes("secrets."), false);
    assert.equal(gate.includes(": write"), false);
    assert.equal(gate.includes("protection"), false);
    assert.equal(script.includes("protection"), false);
    assert.equal(script.includes("/branches/"), false);
    assert.equal(script.includes("ruleset"), false);
  });

  it("keeps event fields out of the run script", () => {
    const runs = runLines(gate);
    assert.deepEqual(runs.map((line) => line.trim()), ["run: node .github/merge-gate/evaluate.mjs"]);
    assert.equal(runs.join("\n").includes("${{"), false);
    assert.match(gate, /MERGE_GATE_HEAD_SHA: \$\{\{ github\.event\.pull_request\.head\.sha \|\| '' \}\}/);
    assert.match(gate, /MERGE_GATE_BASE_REF: \$\{\{ github\.event\.pull_request\.base\.ref \|\| '' \}\}/);
    assert.match(gate, /MERGE_GATE_HEAD_REPOSITORY: \$\{\{ github\.event\.pull_request\.head\.repo\.full_name \|\| '' \}\}/);
    assert.match(gate, /MERGE_GATE_EVENT_NAME: \$\{\{ github\.event_name \|\| '' \}\}/);
    assert.match(gate, /MERGE_GATE_PULL_NUMBER: \$\{\{ github\.event\.pull_request\.number \|\| '' \}\}/);
    assert.match(gate, /REQUIRED_CHECKS: \$\{\{ vars\.REQUIRED_CHECKS \}\}/);
    assert.equal(script.includes("github.event"), false);
    assert.equal(script.includes("check_suite_id"), false);
    assert.match(script, /\/actions\/runs\/\$\{id\}/);
    assert.match(script, /details_url/);
    assert.match(script, /\.github\/workflows\/mary-pre-check\.yml/);
  });
});

describe("merge-gate test workflow", () => {
  it("names the job Merge gate tests", () => {
    assert.match(tests, /^name: Merge gate tests$/m);
    assert.match(tests, /\n {4}name: Merge gate tests\n/);
    assert.match(tests, /^on:\n {2}pull_request:\s*$/m);
    assert.match(tests, /^permissions:\s*\{\}\s*$/m);
    assert.match(tests, /contents: read/);
    assert.match(tests, /actions\/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1/);
    assert.match(tests, /actions\/setup-node@8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce/);
    assert.match(tests, /node-version: 24/);
    assert.match(tests, /run: node --test '\.github\/merge-gate\/test\/\*\*\/\*\.mjs'/);
    assert.equal(tests.includes("id-token"), false);
    assert.equal(tests.includes("secrets."), false);
  });
});

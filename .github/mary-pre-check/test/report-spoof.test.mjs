import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { CHECK_NAME, WORKFLOW_PATH } from "../lib/config.mjs";
import { buildReport } from "../report.mjs";

const SHA = "b".repeat(40);
const ACTIONS = { slug: "github-actions" };

function job(runId) {
  return `https://github.com/Workiva/agent-skills/actions/runs/${runId}/job/1`;
}

function check(id, runId, app = ACTIONS) {
  return { id, name: CHECK_NAME, app, details_url: job(runId) };
}

function harness(listings, runs = {}) {
  const calls = [];
  let listed = 0;
  const github = {
    async listCheckRuns(sha, name) {
      calls.push(`list:${name}`);
      const next = listings[Math.min(listed, listings.length - 1)];
      listed += 1;
      return next;
    },
    async getWorkflowRun(id) {
      calls.push(`run:${id}`);
      const info = runs[id];
      if (!info) throw new Error("missing run");
      return info;
    },
    async listJobs(runId) {
      return { complete: true, jobs: [{ id: 7, html_url: `https://github.com/Workiva/agent-skills/actions/runs/${runId}/job/7` }] };
    },
    async createCheckRun() {},
  };
  return { calls, github };
}

function complete(checkRuns) {
  return { complete: true, check_runs: checkRuns };
}

function input(extra) {
  return {
    mode: "enforce",
    reason: "ready",
    headSha: SHA,
    runId: "99",
    eventName: "pull_request_target",
    callMary: true,
    worker: { runUrl: "https://github.com/Workiva/agent-skills/actions/runs/7000", verify: "success", install: "success", ask: "success", reason: "" },
    verdict: { outcome: "pass", reason: "pass", status: "complete", head_sha: SHA, max_severity: "none", findings: [], withheld: false },
    ...extra,
  };
}

function deps(github) {
  return { github, sleep: async () => {}, writeStdout() {}, relistMs: 0 };
}

describe("same-name check detection", () => {
  it("this job's own check is not a spoof", async () => {
    const { calls, github } = harness([complete([check(1, "99")])]);
    const result = await buildReport(input(), deps(github));
    assert.equal(result.green, true);
    assert.equal(result.exitCode, 0);
    assert.equal(calls.includes(`list:${CHECK_NAME}`), true);
    assert.equal(calls.some((call) => call.startsWith("run:")), false);
  });

  it("an earlier run of this workflow on pull_request_target or push is not a spoof", async () => {
    const { calls, github } = harness([complete([check(1, "99"), check(2, "42"), check(3, "43")])], {
      42: { path: WORKFLOW_PATH, event: "pull_request_target" },
      43: { path: WORKFLOW_PATH, event: "push" },
    });
    const result = await buildReport(input(), deps(github));
    assert.equal(result.green, true);
    assert.equal(calls.includes("run:42"), true);
    assert.equal(calls.includes("run:43"), true);
  });

  it("a branch copy of this workflow running on pull_request is a spoof", async () => {
    const { github } = harness([complete([check(1, "99"), check(2, "50")])], {
      50: { path: WORKFLOW_PATH, event: "pull_request" },
    });
    const result = await buildReport(input(), deps(github));
    assert.equal(result.green, false);
    assert.equal(result.reason, "spoofed_check");
    assert.match(result.summary, /did not come from this workflow/);
  });

  it("another workflow's job with this name is a spoof", async () => {
    const { github } = harness([complete([check(2, "51")])], {
      51: { path: ".github/workflows/sneaky.yml", event: "pull_request_target" },
    });
    const result = await buildReport(input(), deps(github));
    assert.equal(result.reason, "spoofed_check");
  });

  it("a check posted by another app is a spoof without a run lookup", async () => {
    const { calls, github } = harness([complete([check(2, "99", { slug: "someone-else" })])]);
    const result = await buildReport(input(), deps(github));
    assert.equal(result.reason, "spoofed_check");
    assert.equal(calls.some((call) => call.startsWith("run:")), false);
  });

  it("a spoof that appears only on the re-list is still red", async () => {
    const { github } = harness([complete([check(1, "99")]), complete([check(1, "99"), check(2, "52", { slug: "x" })])]);
    const result = await buildReport(input(), deps(github));
    assert.equal(result.reason, "spoofed_check");
  });

  it("an incomplete check list or a failed run lookup is red", async () => {
    const incomplete = harness([{ complete: false, check_runs: [] }]);
    assert.equal((await buildReport(input(), deps(incomplete.github))).reason, "api_error");
    const lookup = harness([complete([check(2, "404")])]);
    assert.equal((await buildReport(input(), deps(lookup.github))).reason, "api_error");
  });

  it("an empty head sha skips the API and stays red", async () => {
    const { calls, github } = harness([complete([])]);
    const result = await buildReport({ mode: "enforce", reason: "fork_pr", headSha: "", runId: "9", eventName: "pull_request_target" }, deps(github));
    assert.equal(result.exitCode, 1);
    assert.deepEqual(calls, []);
    assert.match(result.summary, /Reason: fork_pr/);
    assert.match(result.summary, /Mary is not called on fork pull requests/);
  });
});

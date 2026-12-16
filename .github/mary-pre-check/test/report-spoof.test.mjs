import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { CHECK_NAME, WORKFLOW_PATH } from "../lib/config.mjs";
import { buildReport } from "../report.mjs";

const SHA = "b".repeat(40);
const ACTIONS = { slug: "github-actions" };
const OWN_SUITE = 77;

function job(runId) {
  return `https://github.com/Workiva/agent-skills/actions/runs/${runId}/job/1`;
}

function check({ id, suite = OWN_SUITE, app = ACTIONS, detailsRun = "99" }) {
  const body = { id, name: CHECK_NAME, app, details_url: job(detailsRun) };
  if (suite != null) body.check_suite = { id: suite };
  return body;
}

function harness(listings, { suite = OWN_SUITE, failRun = false } = {}) {
  const calls = [];
  const posted = [];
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
      if (failRun || String(id) !== "99") throw new Error("missing run");
      return { id: 99, check_suite_id: suite, path: WORKFLOW_PATH, event: "pull_request_target" };
    },
    async listJobs(runId) {
      return { complete: true, jobs: [{ id: 7, html_url: `https://github.com/Workiva/agent-skills/actions/runs/${runId}/job/7` }] };
    },
    async createCheckRun(body) {
      posted.push(body);
    },
  };
  return { calls, github, posted };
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
  it("this run's check suite is not a spoof even when details_url names another run", async () => {
    const { calls, github, posted } = harness([complete([check({ id: 1, suite: OWN_SUITE, detailsRun: "50" })])]);
    const result = await buildReport(input(), deps(github));
    assert.equal(result.green, true);
    assert.equal(result.exitCode, 0);
    assert.equal(posted[0].conclusion, "success");
    assert.equal(calls.includes(`list:${CHECK_NAME}`), true);
    assert.deepEqual(calls.filter((call) => call.startsWith("run:")), ["run:99"]);
  });

  it("a check whose details_url names this run but whose check suite does not is a spoof", async () => {
    const { calls, github, posted } = harness([complete([check({ id: 2, suite: 88, detailsRun: "99" })])]);
    const result = await buildReport(input(), deps(github));
    assert.equal(result.green, false);
    assert.equal(result.exitCode, 1);
    assert.equal(result.reason, "spoofed_check");
    assert.equal(posted[0].conclusion, "failure");
    assert.match(result.summary, /did not come from this workflow/);
    assert.deepEqual(calls.filter((call) => call.startsWith("run:")), ["run:99"]);
  });

  it("an earlier run of this workflow is a spoof", async () => {
    const { github, posted } = harness([complete([
      check({ id: 1, suite: OWN_SUITE }),
      check({ id: 2, suite: 42 }),
      check({ id: 3, suite: 43 }),
    ])]);
    const result = await buildReport(input(), deps(github));
    assert.equal(result.reason, "spoofed_check");
    assert.equal(posted[0].conclusion, "failure");
  });

  it("a branch copy of this workflow running on pull_request is a spoof", async () => {
    const { github } = harness([complete([check({ id: 1, suite: OWN_SUITE }), check({ id: 2, suite: 50 })])]);
    const result = await buildReport(input(), deps(github));
    assert.equal(result.green, false);
    assert.equal(result.reason, "spoofed_check");
    assert.match(result.summary, /did not come from this workflow/);
  });

  it("another workflow's job with this name is a spoof", async () => {
    const { github } = harness([complete([check({ id: 2, suite: 51 })])]);
    const result = await buildReport(input(), deps(github));
    assert.equal(result.reason, "spoofed_check");
  });

  it("a check posted by another app is a spoof", async () => {
    const { calls, github } = harness([complete([check({ id: 2, suite: 12, app: { slug: "someone-else" }, detailsRun: "99" })])]);
    const result = await buildReport(input(), deps(github));
    assert.equal(result.reason, "spoofed_check");
    assert.deepEqual(calls.filter((call) => call.startsWith("run:")), ["run:99"]);
  });

  it("a spoof that appears only on the re-list is still red", async () => {
    const { github } = harness([
      complete([check({ id: 1, suite: OWN_SUITE })]),
      complete([check({ id: 1, suite: OWN_SUITE }), check({ id: 2, suite: 52, app: { slug: "x" } })]),
    ]);
    const result = await buildReport(input(), deps(github));
    assert.equal(result.reason, "spoofed_check");
  });

  it("an incomplete check list, a failed run lookup, or a missing check suite is red", async () => {
    const incomplete = harness([{ complete: false, check_runs: [] }]);
    assert.equal((await buildReport(input(), deps(incomplete.github))).reason, "api_error");
    const lookup = harness([complete([])], { failRun: true });
    assert.equal((await buildReport(input(), deps(lookup.github))).reason, "api_error");
    const missingSuite = harness([complete([check({ id: 1, suite: OWN_SUITE })])], { suite: null });
    const missed = await buildReport(input(), deps(missingSuite.github));
    assert.equal(missed.reason, "api_error");
    assert.equal(missingSuite.posted[0].conclusion, "failure");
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

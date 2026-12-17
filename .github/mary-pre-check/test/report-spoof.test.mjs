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

function trustedRun({ suite = OWN_SUITE, event = "pull_request_target", id = 99, head_branch } = {}) {
  return {
    id,
    path: WORKFLOW_PATH,
    event,
    head_branch: head_branch ?? (event === "push" ? "master" : "feature"),
    head_sha: SHA,
    check_suite_id: suite,
  };
}

function runList(runs, complete = true) {
  return { complete, runs };
}

function harness(listings, { runs, failRuns = false } = {}) {
  const calls = [];
  const posted = [];
  let listed = 0;
  let runLists = 0;
  const pages = runs ?? [runList([trustedRun()])];
  const github = {
    async listCheckRuns(sha, name) {
      calls.push(`list:${name}`);
      const next = listings[Math.min(listed, listings.length - 1)];
      listed += 1;
      return next;
    },
    async listRunsForHead(sha) {
      calls.push(`runs:${sha}`);
      if (failRuns) throw new Error("missing runs");
      const next = pages[Math.min(runLists, pages.length - 1)];
      runLists += 1;
      return next;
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
    assert.deepEqual(calls.filter((call) => call.startsWith("runs:")), [`runs:${SHA}`, `runs:${SHA}`]);
  });

  it("a forged details_url with a different check suite is a spoof", async () => {
    const { calls, github, posted } = harness([complete([check({ id: 2, suite: 88, detailsRun: "99" })])]);
    const result = await buildReport(input(), deps(github));
    assert.equal(result.green, false);
    assert.equal(result.exitCode, 1);
    assert.equal(result.reason, "spoofed_check");
    assert.equal(posted[0].conclusion, "failure");
    assert.match(result.summary, /did not come from a pull_request_target run of this workflow, or from a push run of this workflow on master/);
    assert.deepEqual(calls.filter((call) => call.startsWith("runs:")), [`runs:${SHA}`, `runs:${SHA}`]);
  });

  it("an earlier pull_request_target run, or a push run on master, is not a spoof", async () => {
    const earlier = [
      { ...check({ id: 2, suite: 42 }), conclusion: "failure" },
      { ...check({ id: 3, suite: 43 }), conclusion: "failure" },
    ];
    const runs = [runList([
      trustedRun({ suite: OWN_SUITE, event: "pull_request_target", id: 99 }),
      trustedRun({ suite: 42, event: "pull_request_target", id: 80 }),
      trustedRun({ suite: 43, event: "push", head_branch: "master", id: 81 }),
    ])];
    const passed = harness([complete([check({ id: 1, suite: OWN_SUITE }), ...earlier])], { runs });
    const result = await buildReport(input(), deps(passed.github));
    assert.equal(result.green, true);
    assert.equal(result.reason, "pass");
    assert.equal(passed.posted[0].conclusion, "success");
    const deferred = harness([complete(earlier)], { runs });
    const neutral = await buildReport(input({ reason: "gate_files", callMary: false, worker: null, verdict: null }), deps(deferred.github));
    assert.equal(neutral.reason, "gate_files");
    assert.equal(neutral.exitCode, 0);
    assert.equal(deferred.posted[0].conclusion, "neutral");
  });

  it("a push run on another branch with a same-named success check is a spoof", async () => {
    const success = { ...check({ id: 2, suite: 50 }), conclusion: "success" };
    const { github, posted } = harness(
      [complete([success])],
      {
        runs: [runList([
          trustedRun({ suite: OWN_SUITE, event: "pull_request_target", id: 99 }),
          { id: 70, path: WORKFLOW_PATH, event: "push", head_branch: "topic", head_sha: SHA, check_suite_id: 50 },
        ])],
      },
    );
    const result = await buildReport(input(), deps(github));
    assert.equal(result.green, false);
    assert.equal(result.exitCode, 1);
    assert.equal(result.reason, "spoofed_check");
    assert.equal(posted[0].conclusion, "failure");
    assert.match(result.summary, /push run of this workflow on master/);
  });

  it("a branch copy of this workflow running on pull_request is a spoof", async () => {
    const { github } = harness(
      [complete([check({ id: 1, suite: OWN_SUITE }), check({ id: 2, suite: 50, detailsRun: "70" })])],
      { runs: [runList([trustedRun(), trustedRun({ suite: 50, event: "pull_request", id: 70 })])] },
    );
    const result = await buildReport(input(), deps(github));
    assert.equal(result.green, false);
    assert.equal(result.reason, "spoofed_check");
    assert.match(result.summary, /did not come from a pull_request_target run of this workflow, or from a push run of this workflow on master/);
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
    assert.deepEqual(calls.filter((call) => call.startsWith("runs:")), [`runs:${SHA}`, `runs:${SHA}`]);
  });

  it("an earlier run that appears only on the re-list is not a spoof", async () => {
    const earlier = { ...check({ id: 2, suite: 42 }), conclusion: "failure" };
    const { github, posted } = harness(
      [complete([earlier]), complete([earlier])],
      {
        runs: [
          runList([trustedRun()]),
          runList([trustedRun(), trustedRun({ suite: 42, event: "push", head_branch: "master", id: 80 })]),
        ],
      },
    );
    const result = await buildReport(input(), deps(github));
    assert.equal(result.green, true);
    assert.equal(result.reason, "pass");
    assert.equal(posted[0].conclusion, "success");
  });

  it("a spoof that appears only on the re-list is still red", async () => {
    const { github } = harness([
      complete([check({ id: 1, suite: OWN_SUITE })]),
      complete([check({ id: 1, suite: OWN_SUITE }), check({ id: 2, suite: 52, app: { slug: "x" } })]),
    ]);
    const result = await buildReport(input(), deps(github));
    assert.equal(result.reason, "spoofed_check");
  });

  it("an incomplete list, a failed run lookup, or a missing check suite is red", async () => {
    const incompleteChecks = harness([{ complete: false, check_runs: [] }]);
    assert.equal((await buildReport(input(), deps(incompleteChecks.github))).reason, "api_error");
    const incompleteRuns = harness([complete([])], { runs: [runList([], false)] });
    assert.equal((await buildReport(input(), deps(incompleteRuns.github))).reason, "api_error");
    const lookup = harness([complete([])], { failRuns: true });
    assert.equal((await buildReport(input(), deps(lookup.github))).reason, "api_error");
    const missingRunSuite = harness(
      [complete([check({ id: 1, suite: OWN_SUITE })])],
      { runs: [runList([{ id: 99, path: WORKFLOW_PATH, event: "pull_request_target", head_sha: SHA, check_suite_id: null }])] },
    );
    const missedRun = await buildReport(input(), deps(missingRunSuite.github));
    assert.equal(missedRun.reason, "api_error");
    assert.equal(missingRunSuite.posted[0].conclusion, "failure");
    const missingCheckSuite = harness([complete([check({ id: 4, suite: null })])]);
    const missedCheck = await buildReport(input(), deps(missingCheckSuite.github));
    assert.equal(missedCheck.reason, "api_error");
    assert.equal(missingCheckSuite.posted[0].conclusion, "failure");
    const otherSha = harness(
      [complete([])],
      { runs: [runList([{ id: 99, path: WORKFLOW_PATH, event: "push", head_branch: "master", head_sha: "c".repeat(40), check_suite_id: OWN_SUITE }])] },
    );
    assert.equal((await buildReport(input(), deps(otherSha.github))).reason, "api_error");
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

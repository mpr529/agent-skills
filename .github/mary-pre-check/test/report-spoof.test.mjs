import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

import { CHECK_NAME, WORKFLOW_PATH } from "../lib/config.mjs";
import { buildReport } from "../report.mjs";
import { tempDir } from "./helpers.mjs";

const SHA = "b".repeat(40);

function harness(checks, runs = {}) {
  const calls = [];
  const github = {
    async listCheckRuns() {
      calls.push("list");
      return { check_runs: checks, complete: true };
    },
    async createCheckRun() {
      calls.push("create");
      return { id: 50 };
    },
    async updateCheckRun() {
      calls.push("update");
      return {};
    },
    async getWorkflowRun(id) {
      calls.push(`run:${id}`);
      const info = runs[id];
      if (!info) throw new Error("missing run");
      return info;
    },
  };
  return { calls, github };
}

function input(extra) {
  return {
    mode: "shadow",
    reason: "ready",
    headSha: SHA,
    runId: "99",
    eventName: "pull_request_target",
    verdict: {
      outcome: "pass",
      reason: "pass",
      head_sha: SHA,
      findings: [],
      max_severity: "none",
      withheld: false,
    },
    ...extra,
  };
}

describe("check posting", () => {
  it("a draft writes the summary and posts no check", async () => {
    const summary = path.join(tempDir(), "summary.txt");
    const { calls, github } = harness([]);
    const result = await buildReport({
      mode: "shadow",
      reason: "draft",
      headSha: SHA,
      runId: "9",
      eventName: "pull_request_target",
    }, { github, sleep: async () => {}, writeStdout() {}, summaryFile: summary, relistMs: 0 });
    assert.equal(result.posted, false);
    assert.equal(result.exitCode, 0);
    assert.equal(calls.includes("create"), false);
    assert.match(fs.readFileSync(summary, "utf8"), /Draft: not reviewed/);
  });

  it("a same-name check from an earlier run of this workflow is a spoof", async () => {
    const own = { id: 3, name: CHECK_NAME, external_id: "42", app: { slug: "github-actions" } };
    const { calls, github } = harness([own], { 42: { path: WORKFLOW_PATH } });
    const result = await buildReport(input(), {
      github, sleep: async () => {}, writeStdout() {}, relistMs: 0,
    });
    assert.equal(result.posted, true);
    assert.equal(result.reason, "spoofed_check");
    assert.equal(calls.includes("update"), true);
    assert.equal(calls.includes("run:42"), false);
  });

  it("a re-run treats an earlier same-name check as a spoof", async () => {
    const earlier = { id: 7, name: CHECK_NAME, external_id: "15", app: { slug: "github-actions" } };
    const { calls, github } = harness([earlier], { 15: { path: WORKFLOW_PATH } });
    const result = await buildReport(input({ runId: "16" }), {
      github, sleep: async () => {}, writeStdout() {}, relistMs: 0,
    });
    assert.equal(result.reason, "spoofed_check");
    assert.equal(calls.includes("update"), true);
  });

  it("a foreign same-name check is still a spoof", async () => {
    const foreign = { id: 8, name: CHECK_NAME, external_id: "1", app: { slug: "someone-else" } };
    const { calls, github } = harness([foreign]);
    const result = await buildReport(input(), {
      github, sleep: async () => {}, writeStdout() {}, relistMs: 0,
    });
    assert.equal(result.reason, "spoofed_check");
    assert.equal(calls.includes("update"), true);
    assert.equal(calls.includes("run:1"), false);
  });

  it("an empty head sha writes the summary and does not call the API", async () => {
    const summary = path.join(tempDir(), "summary.txt");
    const shadow = harness([]);
    const shadowResult = await buildReport({
      mode: "shadow",
      reason: "fork_pr",
      headSha: "",
      eventName: "pull_request_target",
    }, { github: shadow.github, sleep: async () => {}, writeStdout() {}, summaryFile: summary, relistMs: 0 });
    assert.equal(shadowResult.exitCode, 0);
    assert.equal(shadowResult.posted, false);
    assert.deepEqual(shadow.calls, []);
    const written = fs.readFileSync(summary, "utf8");
    assert.match(written, /Reason: fork_pr/);
    assert.match(written, /Mary is not called on fork pull requests/);
    const enforce = harness([]);
    const enforceResult = await buildReport({
      mode: "enforce",
      reason: "fork_pr",
      headSha: "",
    }, { github: enforce.github, sleep: async () => {}, writeStdout() {}, relistMs: 0 });
    assert.equal(enforceResult.exitCode, 1);
    assert.deepEqual(enforce.calls, []);
  });
});

import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

import { buildReport } from "../report.mjs";
import { HEAD, tempDir } from "./helpers.mjs";

const WORKER_URL = "https://github.com/Workiva/agent-skills/actions/runs/7000";
const DEFERRED = "Deferred: changes Mary's own gate, needs code-owner review";
const OK_WORKER = { runUrl: WORKER_URL, verify: "success", install: "success", ask: "success", reason: "" };

function verdict(maxSeverity, overrides = {}) {
  const findings = maxSeverity === "none" ? [] : [{ id: "F1", severity: maxSeverity, title: `A ${maxSeverity} finding` }];
  const reason = maxSeverity === "high" ? "severity_high" : maxSeverity === "critical" ? "severity_critical" : "pass";
  return {
    schema: "mary-gate/v1",
    repo: "Workiva/agent-skills",
    pr: 7,
    head_sha: HEAD,
    status: "complete",
    status_reason: null,
    max_severity: maxSeverity,
    findings,
    outcome: reason === "pass" ? "pass" : "fail",
    reason,
    gate_files_changed: false,
    withheld: false,
    ...overrides,
  };
}

function quietGithub() {
  const posted = [];
  return {
    posted,
    async listCheckRuns() {
      return { complete: true, check_runs: [] };
    },
    async listRunsForHead(sha) {
      return {
        complete: true,
        runs: [{
          id: 99,
          path: ".github/workflows/mary-pre-check.yml",
          event: "pull_request_target",
          head_sha: sha,
          check_suite_id: "1",
        }],
      };
    },
    async listJobs(runId) {
      return {
        complete: true,
        jobs: [{ id: 4242, name: "Mary review runner", html_url: `https://github.com/Workiva/agent-skills/actions/runs/${runId}/job/4242` }],
      };
    },
    async createCheckRun(body) {
      posted.push(body);
    },
  };
}

async function review(input, extraDeps = {}) {
  const stdout = [];
  const { github: githubOverride, ...rest } = extraDeps;
  const github = githubOverride ?? quietGithub();
  const result = await buildReport(
    { mode: "enforce", releaseMode: "shadow", reason: "ready", headSha: HEAD, runId: "99", eventName: "pull_request_target", callMary: true, worker: OK_WORKER, ...input },
    { github, sleep: async () => {}, relistMs: 0, writeStdout: (text) => stdout.push(text), ...rest },
  );
  return { ...result, stdout: stdout.join(""), github };
}

describe("green only for a determination at Low or below", () => {
  for (const severity of ["none", "info", "low"]) {
    it(`a valid verdict with max severity ${severity} is green`, async () => {
      const result = await review({ verdict: verdict(severity) });
      assert.equal(result.green, true);
      assert.equal(result.exitCode, 0);
      assert.match(result.summary, /^Green/);
      assert.match(result.summary, /Mary Infosec Review: green/);
      assert.equal(result.github.posted.length, 1);
      assert.equal(result.github.posted[0].conclusion, "success");
      assert.equal(result.github.posted[0].output.summary, result.summary);
      assert.match(result.github.posted[0].output.title, /^Green/);
      assert.match(result.summary, /Mary's determination: made/);
      assert.match(result.summary, new RegExp(`Max severity: ${severity}`));
      assert.ok(result.summary.includes(`Mary's report: ${WORKER_URL}`));
    });
  }

  for (const [severity, reason] of [["moderate", "severity_moderate"], ["high", "severity_high"], ["critical", "severity_critical"]]) {
    it(`a valid verdict with max severity ${severity} is red`, async () => {
      const result = await review({ verdict: verdict(severity) });
      assert.equal(result.green, false);
      assert.equal(result.exitCode, 1);
      assert.equal(result.reason, reason);
      assert.match(result.summary, /Mary Infosec Review: red/);
      assert.equal(result.github.posted[0].conclusion, "failure");
      assert.equal(result.github.posted[0].output.summary, result.summary);
      assert.match(result.summary, /Mary's determination: made/);
      assert.match(result.summary, new RegExp(`Max severity: ${severity}`));
      assert.ok(result.summary.includes(`Mary's report: ${WORKER_URL}`));
    });
  }

  it("lists findings in the summary", async () => {
    const result = await review({ verdict: verdict("low") });
    assert.match(result.summary, /low: A low finding/);
  });
});

describe("red when no determination was made", () => {
  const collectFailures = ["tripwire", "fork_pr", "dependabot", "cap_reached", "cap_unreadable", "timeout", "superseded", "draft"];
  for (const reason of collectFailures) {
    it(`collect ${reason} is red and says Mary was not called`, async () => {
      const result = await review({ reason, callMary: false, worker: null });
      assert.equal(result.exitCode, 1);
      assert.equal(result.reason, reason);
      assert.match(result.summary, /Mary's determination: not made/);
      assert.match(result.summary, /Max severity: not determined/);
      assert.match(result.summary, /Mary's report: none/);
    });
  }

  it("a gate_files pull request is neutral and posts that summary", async () => {
    const result = await review({ reason: "gate_files", callMary: false, worker: null });
    assert.equal(result.exitCode, 0);
    assert.equal(result.green, false);
    assert.equal(result.reason, "gate_files");
    assert.equal(result.summary, DEFERRED);
    assert.equal(result.github.posted.length, 1);
    assert.equal(result.github.posted[0].conclusion, "neutral");
    assert.equal(result.github.posted[0].output.title, DEFERRED);
    assert.equal(result.github.posted[0].output.summary, DEFERRED);
    assert.equal(result.github.posted[0].detailsUrl, "https://github.com/Workiva/agent-skills/actions/runs/99/job/4242");
  });

  it("a prose_stricter_than_json verdict stays red", async () => {
    const result = await review({ verdict: verdict("low", { outcome: "fail", reason: "prose_stricter_than_json" }) });
    assert.equal(result.exitCode, 1);
    assert.equal(result.green, false);
    assert.equal(result.reason, "prose_stricter_than_json");
    assert.equal(result.github.posted[0].conclusion, "failure");
  });

  it("a missing job url, an incomplete jobs list, or a failed post exits 1", async () => {
    const green = { verdict: verdict("none") };
    const missing = quietGithub();
    missing.listJobs = async () => ({ complete: true, jobs: [{}] });
    assert.equal((await review(green, { github: missing })).exitCode, 1);
    assert.equal(missing.posted.length, 0);
    const incomplete = quietGithub();
    incomplete.listJobs = async () => ({ complete: false, jobs: [{ id: 1 }] });
    assert.equal((await review(green, { github: incomplete })).exitCode, 1);
    const broken = quietGithub();
    broken.createCheckRun = async () => {
      throw new Error("github 403");
    };
    assert.equal((await review(green, { github: broken })).exitCode, 1);
    const noSha = quietGithub();
    const skipped = await review({ verdict: verdict("none"), headSha: "" }, { github: noSha });
    assert.equal(skipped.exitCode, 1);
    assert.equal(noSha.posted.length, 0);
  });

  it("a draft is titled Draft: not reviewed", async () => {
    const result = await review({ reason: "draft", callMary: false, worker: null });
    assert.match(result.summary, /^Red: Draft: not reviewed/);
  });

  const workerCases = [
    ["install failed", { install: "failure", ask: "skipped" }, "install_error"],
    ["install skipped", { install: "skipped", ask: "skipped" }, "unexpected_skip"],
    ["ask failed", { ask: "failure" }, "cli_exit"],
    ["ask skipped", { ask: "skipped" }, "unexpected_skip"],
    ["ask cancelled", { ask: "cancelled" }, "cancelled"],
    ["verify failed", { verify: "failure", install: "skipped", ask: "skipped" }, "worker_rejected"],
    ["verify skipped", { verify: "skipped", install: "skipped", ask: "skipped" }, "worker_rejected"],
    ["finished without a verdict", {}, "missing_verdict"],
    ["timed out", { reason: "worker_timeout" }, "worker_timeout"],
    ["not the trusted worker", { reason: "worker_mismatch" }, "worker_mismatch"],
    ["could not be dispatched", { reason: "dispatch_error", runUrl: "" }, "dispatch_error"],
  ];
  for (const [name, overrides, reason] of workerCases) {
    it(`worker ${name} is red (${reason})`, async () => {
      const result = await review({ worker: { ...OK_WORKER, ...overrides } });
      assert.equal(result.exitCode, 1);
      assert.equal(result.reason, reason);
      assert.match(result.summary, /Max severity: not determined/);
    });
  }

  it("a worker failure wins over a verdict file", async () => {
    const result = await review({ worker: { ...OK_WORKER, reason: "worker_mismatch" }, verdict: verdict("none") });
    assert.equal(result.reason, "worker_mismatch");
  });

  it("a missing worker outcome is a dispatch error", async () => {
    const result = await review({ worker: null });
    assert.equal(result.reason, "dispatch_error");
  });

  it("a malformed or withheld verdict is red", async () => {
    const malformed = await review({ verdict: { outcome: "fail", reason: "malformed_json", head_sha: HEAD, withheld: true } });
    assert.equal(malformed.reason, "malformed_json");
    assert.equal(malformed.exitCode, 1);
    const secret = await review({ verdict: { outcome: "fail", reason: "secret_pattern", head_sha: HEAD, withheld: true } });
    assert.equal(secret.reason, "secret_pattern");
    assert.equal(secret.exitCode, 1);
    const moved = await review({ verdict: verdict("none", { outcome: "fail", reason: "head_moved" }) });
    assert.equal(moved.reason, "head_moved");
    assert.equal(moved.exitCode, 1);
  });

  it("a pass reason without a complete status is red", async () => {
    const result = await review({ verdict: verdict("none", { status: "partial" }) });
    assert.equal(result.reason, "invalid_status");
    assert.equal(result.exitCode, 1);
  });

  it("a ready collect reason with no verdict is red", async () => {
    const result = await review({ callMary: false, worker: null });
    assert.equal(result.reason, "api_error");
  });

  it("a cancelled job is red", async () => {
    const result = await review({ cancelled: true, verdict: verdict("none") });
    assert.equal(result.reason, "cancelled");
  });

  it("an empty collect reason is red", async () => {
    const result = await review({ reason: "", callMary: false, worker: null, headSha: "" });
    assert.equal(result.reason, "api_error");
  });
});

describe("summary output", () => {
  it("writes the summary to the job summary file and a stop-commands block to stdout", async () => {
    const summaryFile = path.join(tempDir(), "summary.md");
    const result = await review({ verdict: verdict("low") }, { summaryFile });
    assert.equal(fs.readFileSync(summaryFile, "utf8"), `${result.summary}\n`);
    assert.match(result.stdout, /^::stop-commands::[0-9a-f]+\n/);
    assert.match(result.summary, /Automated pre-check, not a security review\./);
  });

  it("a push with a high verdict annotates the release block in shadow", async () => {
    const result = await review({ eventName: "push", verdict: verdict("high", { pr: null }) });
    assert.equal(result.exitCode, 1);
    assert.match(result.stdout, /::error::Mary pre-check: release of b{40} would be blocked/);
    assert.match(result.summary, /Release of this commit would be blocked\./);
  });

  it("a push with a moderate verdict is red but does not annotate a release block", async () => {
    const result = await review({ eventName: "push", verdict: verdict("moderate", { pr: null }) });
    assert.equal(result.exitCode, 1);
    assert.equal(result.stdout.includes("::error::"), false);
  });
});

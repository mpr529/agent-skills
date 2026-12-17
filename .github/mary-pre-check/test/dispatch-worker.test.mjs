import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { decisionLines, evaluateDispatch } from "../collect.mjs";
import { WORKER_WORKFLOW_FILE, WORKER_WORKFLOW_PATH, WORKFLOW_PATH } from "../lib/config.mjs";
import { cancelWorker, runWorker } from "../dispatch-worker.mjs";
import { BASE, HEAD, REPO, storedZip } from "./helpers.mjs";

const TRUSTED_RUN = {
  path: WORKER_WORKFLOW_PATH,
  event: "workflow_dispatch",
  head_branch: "master",
  actor: "github-actions[bot]",
  status: "completed",
};

const JOBS = {
  complete: true,
  jobs: [
    { name: "verify", status: "completed", conclusion: "success" },
    { name: "install", status: "completed", conclusion: "success" },
    { name: "ask", status: "completed", conclusion: "success" },
  ],
};

function workerInput(extra = {}) {
  return { entryRunId: "500", eventName: "pull_request_target", prNumber: "7", baseSha: BASE, headSha: HEAD, gateFiles: false, ...extra };
}

function workerGithub(overrides = {}) {
  const calls = [];
  const github = {
    calls,
    async getPull(number) {
      calls.push(`pull:${number}`);
      return { state: "open", draft: false, headSha: HEAD, baseRef: "master" };
    },
    async getRef(ref) {
      calls.push(`ref:${ref}`);
      return { sha: HEAD };
    },
    async listAnnotations(id) {
      calls.push(`annotations:${id}`);
      return [];
    },
    async dispatchWorkflow(workflow, body) {
      calls.push({ dispatch: workflow, body });
      return { runId: 7000, htmlUrl: "" };
    },
    async getWorkflowRun(id) {
      calls.push(`run:${id}`);
      return TRUSTED_RUN;
    },
    async cancelRun(id) {
      calls.push(`cancel:${id}`);
    },
    async listJobs() {
      return JOBS;
    },
    async listArtifacts() {
      return { complete: true, artifacts: [{ id: 3, name: "mary-pre-check-verdict", expired: false }] };
    },
    async downloadArtifact() {
      return storedZip("verdict.json", JSON.stringify({ outcome: "pass", reason: "pass", head_sha: HEAD, max_severity: "low", withheld: false }));
    },
    ...overrides,
  };
  return github;
}

function workerDeps(github, extra = {}) {
  let clock = 0;
  return { github, now: () => clock, sleep: async (ms) => { clock += ms; }, pollMs: 1000, timeoutMs: 10_000, ...extra };
}

describe("runWorker", () => {
  it("dispatches the worker at master with the collect inputs and returns its verdict", async () => {
    const github = workerGithub();
    const recorded = [];
    const outcome = await runWorker(workerInput({ gateFiles: true }), workerDeps(github, { recordRunId: (id) => recorded.push(id) }));
    assert.equal(github.calls[0], "pull:7");
    assert.deepEqual(github.calls[1], {
      dispatch: WORKER_WORKFLOW_FILE,
      body: {
        ref: "master",
        inputs: { entry_run_id: "500", event_name: "pull_request_target", pr_number: "7", base_sha: BASE, head_sha: HEAD, gate_files: "true" },
      },
    });
    assert.deepEqual(recorded, ["7000"]);
    assert.equal(outcome.reason, "");
    assert.equal(outcome.runUrl, "https://github.com/Workiva/agent-skills/actions/runs/7000");
    assert.equal(outcome.verify, "success");
    assert.equal(outcome.install, "success");
    assert.equal(outcome.ask, "success");
    assert.equal(outcome.verdict.max_severity, "low");
  });

  it("polls until the worker completes", async () => {
    let polls = 0;
    const github = workerGithub({
      async getWorkflowRun() {
        polls += 1;
        return polls < 3 ? { ...TRUSTED_RUN, status: "in_progress" } : TRUSTED_RUN;
      },
    });
    const outcome = await runWorker(workerInput(), workerDeps(github));
    assert.equal(polls, 3);
    assert.equal(outcome.reason, "");
  });

  it("a failed dispatch or a missing run id is a dispatch error", async () => {
    const thrown = await runWorker(workerInput(), workerDeps(workerGithub({ async dispatchWorkflow() { throw new Error("403"); } })));
    assert.equal(thrown.reason, "dispatch_error");
    const noId = await runWorker(workerInput(), workerDeps(workerGithub({ async dispatchWorkflow() { return { runId: null }; } })));
    assert.equal(noId.reason, "dispatch_error");
  });

  it("cancels the worker and reports a timeout when it never completes", async () => {
    const github = workerGithub({
      async getWorkflowRun() {
        return { ...TRUSTED_RUN, status: "in_progress" };
      },
    });
    const outcome = await runWorker(workerInput(), workerDeps(github));
    assert.equal(outcome.reason, "worker_timeout");
    assert.equal(github.calls.includes("cancel:7000"), true);
  });

  for (const [field, value] of [["path", WORKFLOW_PATH], ["event", "push"], ["head_branch", "topic"], ["actor", "octocat"]]) {
    it(`a worker run with a different ${field} is a mismatch`, async () => {
      const github = workerGithub({
        async getWorkflowRun() {
          return { ...TRUSTED_RUN, [field]: value };
        },
      });
      const outcome = await runWorker(workerInput(), workerDeps(github));
      assert.equal(outcome.reason, "worker_mismatch");
      assert.equal(outcome.verdict, null);
    });
  }

  it("a verdict for another commit is a mismatch", async () => {
    const github = workerGithub({
      async downloadArtifact() {
        return storedZip("verdict.json", JSON.stringify({ outcome: "pass", reason: "pass", head_sha: "d".repeat(40) }));
      },
    });
    const outcome = await runWorker(workerInput(), workerDeps(github));
    assert.equal(outcome.reason, "worker_mismatch");
  });

  it("no verdict artifact leaves the job results for the report", async () => {
    const github = workerGithub({
      async listJobs() {
        return { complete: true, jobs: [{ name: "verify", conclusion: "success" }, { name: "install", conclusion: "failure" }, { name: "ask", conclusion: "skipped" }] };
      },
      async listArtifacts() {
        return { complete: true, artifacts: [] };
      },
    });
    const outcome = await runWorker(workerInput(), workerDeps(github));
    assert.equal(outcome.reason, "");
    assert.equal(outcome.install, "failure");
    assert.equal(outcome.ask, "skipped");
    assert.equal(outcome.verdict, null);
  });

  it("an unreadable or non-object verdict is a missing verdict", async () => {
    const broken = await runWorker(workerInput(), workerDeps(workerGithub({ async downloadArtifact() { return Buffer.from("not a zip"); } })));
    assert.equal(broken.reason, "missing_verdict");
    const array = await runWorker(workerInput(), workerDeps(workerGithub({ async downloadArtifact() { return storedZip("verdict.json", "[]"); } })));
    assert.equal(array.reason, "missing_verdict");
  });

  it("an incomplete jobs list is an API error", async () => {
    const outcome = await runWorker(workerInput(), workerDeps(workerGithub({ async listJobs() { return { complete: false, jobs: [] }; } })));
    assert.equal(outcome.reason, "api_error");
  });
});

function dispatched(github) {
  return github.calls.some((call) => typeof call === "object" && call.dispatch);
}

describe("runWorker checks the live PR or master before dispatching", () => {
  for (const [name, pull, reason] of [
    ["merged", { state: "closed", draft: false, headSha: HEAD, baseRef: "master" }, "superseded"],
    ["closed", { state: "closed", draft: false, headSha: HEAD, baseRef: "master" }, "superseded"],
    ["pushed to since triage", { state: "open", draft: false, headSha: "d".repeat(40), baseRef: "master" }, "superseded"],
    ["retargeted", { state: "open", draft: false, headSha: HEAD, baseRef: "release" }, "superseded"],
    ["converted to a draft", { state: "open", draft: true, headSha: HEAD, baseRef: "master" }, "draft"],
  ]) {
    it(`a PR that was ${name} is ${reason} and no worker is dispatched`, async () => {
      const github = workerGithub({ async getPull() { return pull; } });
      const outcome = await runWorker(workerInput(), workerDeps(github));
      assert.equal(outcome.reason, reason);
      assert.equal(outcome.runUrl, "");
      assert.equal(dispatched(github), false);
    });
  }

  it("a push whose commit is no longer master's head is superseded", async () => {
    const github = workerGithub({ async getRef() { return { sha: "d".repeat(40) }; } });
    const outcome = await runWorker(workerInput({ eventName: "push", prNumber: "" }), workerDeps(github));
    assert.equal(outcome.reason, "superseded");
    assert.equal(dispatched(github), false);
  });

  it("a push at master's head is dispatched", async () => {
    const github = workerGithub();
    const outcome = await runWorker(workerInput({ eventName: "push", prNumber: "" }), workerDeps(github));
    assert.equal(github.calls[0], "ref:heads/master");
    assert.equal(outcome.reason, "");
    assert.equal(dispatched(github), true);
  });

  it("an API failure reading the PR is an API error and no worker is dispatched", async () => {
    const github = workerGithub({ async getPull() { throw new Error("502"); } });
    const outcome = await runWorker(workerInput(), workerDeps(github));
    assert.equal(outcome.reason, "api_error");
    assert.equal(dispatched(github), false);
  });
});

describe("runWorker reads verify's reason when verify rejects the dispatch", () => {
  const REJECTED = {
    complete: true,
    jobs: [
      { id: 61, name: "verify", status: "completed", conclusion: "failure" },
      { id: 62, name: "install", status: "completed", conclusion: "skipped" },
      { id: 63, name: "ask", status: "completed", conclusion: "skipped" },
    ],
  };
  const NO_VERDICT = { async listArtifacts() { return { complete: true, artifacts: [] }; } };

  function rejected(annotations) {
    return workerGithub({
      ...NO_VERDICT,
      async listJobs() {
        return REJECTED;
      },
      async listAnnotations(id) {
        if (id !== 61) throw new Error(`wrong job ${id}`);
        return annotations;
      },
    });
  }

  it("takes the reason from verify's titled annotation", async () => {
    const outcome = await runWorker(workerInput(), workerDeps(rejected([
      { title: "", message: "Process completed with exit code 1." },
      { title: "Mary verify", message: "superseded" },
    ])));
    assert.equal(outcome.reason, "");
    assert.equal(outcome.verify, "failure");
    assert.equal(outcome.verifyReason, "superseded");
  });

  for (const [name, note] of [
    ["an untitled annotation", { title: "", message: "superseded" }],
    ["an unknown reason code", { title: "Mary verify", message: "<b>click me</b>" }],
    ["a ready reason", { title: "Mary verify", message: "ready" }],
  ]) {
    it(`ignores ${name}`, async () => {
      const outcome = await runWorker(workerInput(), workerDeps(rejected([note])));
      assert.equal(outcome.verifyReason, "");
    });
  }

  it("an annotation API failure leaves the reason empty", async () => {
    const github = rejected([]);
    github.listAnnotations = async () => {
      throw new Error("500");
    };
    const outcome = await runWorker(workerInput(), workerDeps(github));
    assert.equal(outcome.reason, "");
    assert.equal(outcome.verifyReason, "");
  });

  it("does not read annotations when verify succeeded", async () => {
    const github = workerGithub();
    await runWorker(workerInput(), workerDeps(github));
    assert.equal(github.calls.some((call) => String(call).startsWith("annotations:")), false);
  });
});

describe("cancelWorker", () => {
  it("cancels only a recorded worker run when the job was cancelled", async () => {
    const github = workerGithub();
    assert.equal(await cancelWorker({ cancelled: false, runId: "7000" }, github), false);
    assert.equal(await cancelWorker({ cancelled: true, runId: "" }, github), false);
    assert.equal(await cancelWorker({ cancelled: true, runId: "7000" }, github), true);
    assert.deepEqual(github.calls, ["cancel:7000"]);
  });
});

function pullPayload(overrides = {}) {
  return {
    number: 7,
    state: "open",
    draft: false,
    user: { login: "octocat" },
    title: "Update the docs",
    body: "Small clarification",
    base: { ref: "master", sha: BASE },
    head: { ref: "docs", sha: HEAD, repo: { full_name: REPO } },
    ...overrides,
  };
}

function verifyGithub(overrides = {}) {
  return {
    async getWorkflowRun() {
      return { path: WORKFLOW_PATH, event: "pull_request_target", status: "in_progress", head_sha: HEAD };
    },
    async getPullPayload() {
      return pullPayload();
    },
    async getPull() {
      return { state: "open", headSha: HEAD, baseRef: "master" };
    },
    async listPullFiles() {
      return { complete: true, files: [{ filename: "README.md", patch: "@@ doc", additions: 1, deletions: 0 }] };
    },
    async listPullCommits() {
      return { complete: true, commits: [{ message: "docs" }] };
    },
    async compare() {
      return { status: "ahead", complete: true, files: [{ filename: "README.md", patch: "@@", additions: 1, deletions: 0 }], commits: [{ message: "docs" }] };
    },
    async getRef() {
      return { sha: HEAD };
    },
    async listWorkflowRuns() {
      return { complete: true, runs: [] };
    },
    async listJobs() {
      return { complete: true, jobs: [] };
    },
    ...overrides,
  };
}

function verify(extra = {}, github = verifyGithub()) {
  return evaluateDispatch(
    {
      actor: "github-actions[bot]",
      ref: "refs/heads/master",
      repository: REPO,
      runId: "800",
      mode: "enforce",
      entryRunId: "500",
      entryEvent: "pull_request_target",
      prNumber: "7",
      baseSha: BASE,
      headSha: HEAD,
      gateFiles: "false",
      ...extra,
    },
    { github, sleep: async () => {}, now: () => new Date("2026-12-15T12:00:00Z") },
  );
}

describe("worker verify (evaluateDispatch)", () => {
  it("a trusted dispatch for an unchanged PR calls Mary", async () => {
    const result = await verify();
    assert.equal(result.callMary, true);
    assert.equal(result.reason, "ready");
    assert.equal(result.headSha, HEAD);
  });

  it("a trusted dispatch for a master push calls Mary", async () => {
    const github = verifyGithub({
      async getWorkflowRun() {
        return { path: WORKFLOW_PATH, event: "push", status: "in_progress", head_sha: HEAD };
      },
    });
    const result = await verify({ entryEvent: "push", prNumber: "" }, github);
    assert.equal(result.callMary, true);
  });

  it("a dispatch from anyone but github-actions[bot] is refused", async () => {
    const result = await verify({ actor: "octocat" });
    assert.equal(result.callMary, false);
    assert.equal(result.reason, "dispatch_mismatch");
  });

  it("a dispatch on a ref other than master is refused", async () => {
    const result = await verify({ ref: "refs/heads/topic" });
    assert.equal(result.reason, "dispatch_mismatch");
  });

  for (const [name, run] of [
    ["finished", { path: WORKFLOW_PATH, event: "pull_request_target", status: "completed", head_sha: HEAD }],
    ["from another workflow", { path: ".github/workflows/sneaky.yml", event: "pull_request_target", status: "in_progress", head_sha: HEAD }],
    ["from another event", { path: WORKFLOW_PATH, event: "pull_request", status: "in_progress", head_sha: HEAD }],
    ["for another commit", { path: WORKFLOW_PATH, event: "pull_request_target", status: "in_progress", head_sha: "d".repeat(40) }],
  ]) {
    it(`an entry run ${name} is refused`, async () => {
      const result = await verify({}, verifyGithub({ async getWorkflowRun() { return run; } }));
      assert.equal(result.reason, "dispatch_mismatch");
    });
  }

  it("a non-numeric entry run id is refused", async () => {
    const result = await verify({ entryRunId: "abc" });
    assert.equal(result.reason, "dispatch_mismatch");
  });

  it("a PR whose head moved since dispatch is refused", async () => {
    const github = verifyGithub({
      async getPullPayload() {
        return pullPayload({ head: { ref: "docs", sha: "d".repeat(40), repo: { full_name: REPO } } });
      },
      async getPull() {
        return { state: "open", headSha: "d".repeat(40), baseRef: "master" };
      },
    });
    const result = await verify({}, github);
    assert.equal(result.callMary, false);
    assert.equal(result.reason, "dispatch_mismatch");
  });

  it("a base SHA that does not match the PR is refused", async () => {
    const result = await verify({ baseSha: "e".repeat(40) });
    assert.equal(result.reason, "dispatch_mismatch");
  });

  it("a gate-file flag that does not match a fresh collect is refused", async () => {
    const result = await verify({ gateFiles: "true" });
    assert.equal(result.reason, "dispatch_mismatch");
  });

  it("re-runs collect, so a gate-file or tripwire PR is refused even with valid inputs", async () => {
    const gate = await verify({}, verifyGithub({
      async listPullFiles() {
        return { complete: true, files: [{ filename: ".github/workflows/ci.yml", patch: "+x", additions: 1, deletions: 0 }] };
      },
    }));
    assert.equal(gate.reason, "gate_files");
    const trip = await verify({}, verifyGithub({ async getPullPayload() { return pullPayload({ body: "<!-- planted -->" }); } }));
    assert.equal(trip.reason, "tripwire");
  });

  it("a closed PR is superseded", async () => {
    const result = await verify({}, verifyGithub({ async getPullPayload() { return pullPayload({ state: "closed" }); } }));
    assert.equal(result.reason, "superseded");
  });

  it("an unknown entry event is refused", async () => {
    const result = await verify({ entryEvent: "schedule" }, verifyGithub({
      async getWorkflowRun() {
        return { path: WORKFLOW_PATH, event: "schedule", status: "in_progress", head_sha: HEAD };
      },
    }));
    assert.equal(result.reason, "dispatch_mismatch");
  });

  it("an API failure reading the entry run is an API error", async () => {
    const result = await verify({}, verifyGithub({ async getWorkflowRun() { throw new Error("boom"); } }));
    assert.equal(result.reason, "api_error");
  });
});

describe("collect logs its decision", () => {
  it("logs the reason in both modes", () => {
    assert.deepEqual(decisionLines({ call_mary: "true", reason: "ready" }), ["Mary gate: call_mary=true reason=ready"]);
    assert.deepEqual(decisionLines({ call_mary: "false", reason: "superseded" }), ["Mary gate: call_mary=false reason=superseded"]);
  });

  it("annotates a verify rejection with the title the review job reads", () => {
    assert.deepEqual(decisionLines({ call_mary: "false", reason: "superseded" }, { annotate: true }), [
      "Mary gate: call_mary=false reason=superseded",
      "::error title=Mary verify::superseded",
    ]);
    assert.deepEqual(decisionLines({ call_mary: "true", reason: "ready" }, { annotate: true }), ["Mary gate: call_mary=true reason=ready"]);
  });
});

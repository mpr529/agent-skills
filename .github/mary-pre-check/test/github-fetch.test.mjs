import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { CHECK_NAME } from "../lib/config.mjs";
import { evaluateCollect } from "../collect.mjs";
import { githubFetch } from "../lib/github.mjs";
import { BASE, HEAD, REPO } from "./helpers.mjs";

function jsonFetch(body) {
  return async () => new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
}

function client(body) {
  return githubFetch({ token: "test-token", repo: REPO, fetchImpl: jsonFetch(body) });
}

describe("githubFetch listJobs", () => {
  it("reads the jobs array from the run jobs response", async () => {
    const result = await client({
      total_count: 2,
      jobs: [
        { name: "collect", status: "completed", conclusion: "success" },
        { name: "ask", status: "completed", conclusion: "skipped" },
      ],
    }).listJobs(1);
    assert.equal(result.complete, true);
    assert.deepEqual(result.jobs.map((job) => job.name), ["collect", "ask"]);
  });

  it("is incomplete when the jobs array is missing", async () => {
    const result = await client({ total_count: 1 }).listJobs(1);
    assert.equal(result.complete, false);
    assert.deepEqual(result.jobs, []);
  });

  it("is incomplete when fewer jobs come back than total_count", async () => {
    const result = await client({ total_count: 3, jobs: [{ name: "ask" }] }).listJobs(1);
    assert.equal(result.complete, false);
  });

  it("is incomplete when total_count is missing", async () => {
    const result = await client({ jobs: [{ name: "ask" }] }).listJobs(1);
    assert.equal(result.complete, false);
  });
});

describe("githubFetch getWorkflowRun", () => {
  it("returns the check suite id", async () => {
    const fromField = await client({
      id: 9,
      path: ".github/workflows/mary-pre-check.yml",
      event: "pull_request_target",
      status: "in_progress",
      conclusion: null,
      head_branch: "master",
      head_sha: HEAD,
      actor: { login: "github-actions[bot]" },
      triggering_actor: { login: "octocat" },
      html_url: "https://github.com/Workiva/agent-skills/actions/runs/9",
      check_suite_id: 4242,
    }).getWorkflowRun(9);
    assert.equal(fromField.check_suite_id, "4242");
    assert.equal(fromField.path, ".github/workflows/mary-pre-check.yml");
    const fromObject = await client({ check_suite: { id: 7 } }).getWorkflowRun(9);
    assert.equal(fromObject.check_suite_id, "7");
    const missing = await client({ id: 9 }).getWorkflowRun(9);
    assert.equal(missing.check_suite_id, null);
  });
});

describe("githubFetch listRunsForHead", () => {
  it("reads check suite ids for the head sha and follows the next page", async () => {
    const seen = [];
    const fetchImpl = async (url) => {
      seen.push(url);
      const page = url.includes("page=2") ? 2 : 1;
      const body = page === 1
        ? {
            total_count: 2,
            workflow_runs: [{
              id: 9,
              path: ".github/workflows/mary-pre-check.yml",
              event: "pull_request_target",
              head_branch: "feature",
              head_sha: HEAD,
              check_suite_id: 77,
            }],
          }
        : {
            total_count: 2,
            workflow_runs: [{
              id: 8,
              path: ".github/workflows/mary-pre-check.yml",
              event: "push",
              head_branch: "master",
              head_sha: HEAD,
              check_suite: { id: 78 },
            }],
          };
      const headers = page === 1
        ? { link: `<https://api.github.com/repos/${REPO}/actions/workflows/mary-pre-check.yml/runs?head_sha=${HEAD}&per_page=100&page=2>; rel="next"` }
        : {};
      return new Response(JSON.stringify(body), { status: 200, headers });
    };
    const result = await githubFetch({ token: "test-token", repo: REPO, fetchImpl }).listRunsForHead(HEAD);
    assert.equal(result.complete, true);
    assert.deepEqual(result.runs.map((run) => run.check_suite_id), ["77", "78"]);
    assert.deepEqual(result.runs.map((run) => run.head_branch), ["feature", "master"]);
    assert.match(seen[0], new RegExp(`/actions/workflows/mary-pre-check.yml/runs\\?head_sha=${HEAD}&per_page=100`));
    assert.equal(seen.length, 2);
  });

  it("is incomplete when a page does not cover total_count", async () => {
    const fetchImpl = async () => new Response(JSON.stringify({
      total_count: 3,
      workflow_runs: [{ id: 1, path: ".github/workflows/mary-pre-check.yml", event: "push", head_sha: HEAD, check_suite_id: 1 }],
    }), { status: 200 });
    const result = await githubFetch({ token: "test-token", repo: REPO, fetchImpl }).listRunsForHead(HEAD);
    assert.equal(result.complete, false);
    assert.equal(result.runs.length, 1);
    assert.equal(result.runs[0].head_branch, "");
  });

  it("is incomplete when workflow_runs is missing or the next link leaves GitHub", async () => {
    const missing = await client({ total_count: 0 }).listRunsForHead(HEAD);
    assert.equal(missing.complete, false);
    const fetchImpl = async () => new Response(JSON.stringify({
      total_count: 1,
      workflow_runs: [{ id: 1, path: ".github/workflows/mary-pre-check.yml", event: "push", head_sha: HEAD, check_suite_id: 4 }],
    }), { status: 200, headers: { link: '<https://example.test/runs?page=2>; rel="next"' } });
    const foreign = await githubFetch({ token: "test-token", repo: REPO, fetchImpl }).listRunsForHead(HEAD);
    assert.equal(foreign.complete, false);
  });
});

describe("githubFetch createCheckRun", () => {
  it("posts the fixed check name to /check-runs", async () => {
    let seen;
    const fetchImpl = async (url, options) => {
      seen = { url, options };
      return new Response(JSON.stringify({ id: 1 }), { status: 201 });
    };
    await githubFetch({ token: "test-token", repo: REPO, fetchImpl }).createCheckRun({
      sha: HEAD,
      conclusion: "neutral",
      detailsUrl: "https://github.com/Workiva/agent-skills/actions/runs/9/job/8",
      output: { title: "Deferred: changes Mary's own gate, needs code-owner review", summary: "Deferred: changes Mary's own gate, needs code-owner review" },
    });
    assert.equal(seen.url, `https://api.github.com/repos/${REPO}/check-runs`);
    assert.equal(seen.options.method, "POST");
    const body = JSON.parse(seen.options.body);
    assert.equal(body.name, CHECK_NAME);
    assert.equal(body.head_sha, HEAD);
    assert.equal(body.status, "completed");
    assert.equal(body.conclusion, "neutral");
    assert.equal(body.details_url, "https://github.com/Workiva/agent-skills/actions/runs/9/job/8");
    assert.equal(body.output.summary, "Deferred: changes Mary's own gate, needs code-owner review");
    assert.equal(Object.keys(body).includes("actions"), false);
  });

  it("throws when GitHub rejects the check run", async () => {
    const fetchImpl = async () => new Response("no", { status: 403 });
    await assert.rejects(
      () => githubFetch({ token: "test-token", repo: REPO, fetchImpl }).createCheckRun({
        sha: HEAD,
        conclusion: "failure",
        detailsUrl: "https://github.com/Workiva/agent-skills/actions/runs/9/job/8",
        output: { title: "Red", summary: "Red" },
      }),
      /github 403/,
    );
  });
});

describe("collect daily cap over the real client", () => {
  it("calls Mary when an earlier worker run that day skipped ask", async () => {
    const routes = {
      "/actions/workflows/mary-pre-check-worker.yml/runs": {
        total_count: 1,
        workflow_runs: [{ id: 41, event: "workflow_dispatch", display_title: `Mary worker pr=7 head=${HEAD} entry=40` }],
      },
      "/actions/runs/41/jobs": {
        total_count: 2,
        jobs: [
          { name: "collect", status: "completed", conclusion: "success" },
          { name: "ask", status: "completed", conclusion: "skipped" },
        ],
      },
    };
    const fetchImpl = async (url) => {
      const { pathname } = new URL(url);
      const route = Object.keys(routes).find((suffix) => pathname.endsWith(suffix));
      assert.ok(route, `unexpected request ${pathname}`);
      return new Response(JSON.stringify(routes[route]), { status: 200 });
    };
    const live = githubFetch({ token: "test-token", repo: REPO, fetchImpl });
    const github = {
      async listPullFiles() {
        return { complete: true, files: [{ filename: "README.md", patch: "@@ doc", additions: 1, deletions: 0 }] };
      },
      async listPullCommits() {
        return { complete: true, commits: [{ message: "docs" }] };
      },
      async getPull() {
        return { state: "open", headSha: HEAD, baseRef: "master" };
      },
      listWorkflowRuns: live.listWorkflowRuns,
      listJobs: live.listJobs,
    };
    const pull = {
      number: 7,
      draft: false,
      user: { login: "octocat" },
      title: "Update the docs",
      body: "Please review this change",
      base: { ref: "master", sha: BASE },
      head: { sha: HEAD, ref: "docs-update", repo: { full_name: REPO } },
    };
    const result = await evaluateCollect(
      { eventName: "pull_request_target", repository: REPO, payload: { pull_request: pull }, sha: HEAD, runId: "99", mode: "shadow" },
      { github, sleep: async () => {}, debounceMs: 0, now: () => new Date("2026-12-13T16:00:00Z") },
    );
    assert.equal(result.reason, "ready");
    assert.equal(result.callMary, true);
  });
});

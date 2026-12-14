import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { buildDeps, evaluateCollect } from "../collect.mjs";
import { BASE, HEAD, REPO, tempDir } from "./helpers.mjs";

const COLLECT_PATH = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../collect.mjs");

function stubGithub() {
  return {
    async listPullFiles() {
      return { complete: true, files: [{ filename: "README.md", patch: "@@ doc", additions: 1, deletions: 0 }] };
    },
    async listPullCommits() {
      return { complete: true, commits: [{ message: "docs" }] };
    },
    async getPull() {
      return { state: "open", headSha: HEAD, baseRef: "master" };
    },
    async compare() {
      return {
        status: "ahead",
        complete: true,
        files: [{ filename: "README.md", patch: "@@ doc", additions: 1, deletions: 0 }],
        commits: [{ message: "docs" }],
      };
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
  };
}

describe("collect main entry and default deps", () => {
  it("buildDeps provides a callable sleep, github, and root", async () => {
    const gh = stubGithub();
    const deps = buildDeps({ github: gh });
    assert.equal(deps.github, gh);
    assert.equal(typeof deps.root, "string");
    assert.equal(typeof deps.sleep, "function");
    await deps.sleep(0);
  });

  it("evaluateCollect succeeds on pull_request_target using buildDeps without injected sleep", async () => {
    const deps = { ...buildDeps({ github: stubGithub() }), debounceMs: 0, now: () => new Date("2026-12-12T00:00:00Z") };
    const result = await evaluateCollect(
      {
        eventName: "pull_request_target",
        repository: REPO,
        payload: {
          pull_request: {
            number: 42,
            draft: false,
            user: { login: "octocat" },
            title: "Update docs",
            body: "Small clarification",
            base: { ref: "master", sha: BASE },
            head: { sha: HEAD, repo: { full_name: REPO } },
          },
        },
        sha: HEAD,
        runId: "101",
        mode: "shadow",
      },
      deps,
    );
    assert.equal(result.callMary, true);
    assert.equal(result.reason, "ready");
  });

  it("evaluateCollect succeeds on push using buildDeps without injected sleep", async () => {
    const deps = { ...buildDeps({ github: stubGithub() }), debounceMs: 0, now: () => new Date("2026-12-12T00:00:00Z") };
    const result = await evaluateCollect(
      {
        eventName: "push",
        repository: REPO,
        payload: {
          ref: "refs/heads/master",
          before: BASE,
          after: HEAD,
          forced: false,
        },
        sha: HEAD,
        runId: "102",
        mode: "shadow",
      },
      deps,
    );
    assert.equal(result.callMary, true);
    assert.equal(result.reason, "ready");
  });

  it("main() logs error name and message to stderr and writes fail-closed outputs on crash", () => {
    const dir = tempDir();
    const eventPath = path.join(dir, "event.json");
    const outputPath = path.join(dir, "github-output.txt");
    fs.writeFileSync(eventPath, "{not-valid-json", "utf8");
    fs.writeFileSync(outputPath, "", "utf8");

    const run = spawnSync(process.execPath, [COLLECT_PATH], {
      env: {
        ...process.env,
        GITHUB_EVENT_NAME: "pull_request_target",
        GITHUB_REPOSITORY: REPO,
        GITHUB_EVENT_PATH: eventPath,
        GITHUB_OUTPUT: outputPath,
        MARY_PRE_CHECK_MODE: "shadow",
      },
      encoding: "utf8",
    });

    assert.equal(run.status, 1);
    assert.match(run.stderr, /::error::SyntaxError:/);
    const outputs = fs.readFileSync(outputPath, "utf8");
    assert.match(outputs, /call_mary=false/);
    assert.match(outputs, /reason=api_error/);
  });
});

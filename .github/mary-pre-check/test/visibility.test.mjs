import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { evaluateCollect } from "../collect.mjs";
import { scanTarArchive } from "../lib/credential-scan.mjs";
import { packFiles } from "../lib/tar.mjs";
import { buildReport } from "../report.mjs";
import { formatScanFinding, sanitizeEntryName } from "../verify-tarballs.mjs";
import { BASE, HEAD, REPO, tempDir } from "./helpers.mjs";

const VERIFY_TARBALLS_PATH = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../verify-tarballs.mjs");
const ZERO = "0".repeat(40);
const DEFERRED = "Deferred: changes Mary's own gate, needs code-owner review";

function pull(overrides = {}) {
  return {
    number: 7,
    draft: false,
    user: { login: "octocat" },
    title: "Update the docs",
    body: "Small clarification",
    base: { ref: "master", sha: BASE },
    head: { ref: "topic/docs", sha: HEAD, repo: { full_name: REPO } },
    ...overrides,
  };
}

function collectGithub(overrides = {}) {
  return {
    async listPullFiles() {
      return { complete: true, files: [{ filename: "README.md", patch: "@@ -1 +1 @@\n-old\n+new", additions: 1, deletions: 1 }] };
    },
    async listPullCommits() {
      return { complete: true, commits: [{ message: "PTAI-1846: clarify wording" }] };
    },
    async getPull() {
      return { state: "open", headSha: HEAD, baseRef: "master" };
    },
    async compare() {
      return {
        status: "ahead",
        complete: true,
        files: [{ filename: "README.md", patch: "@@ -1 +1 @@\n-old\n+new", additions: 1, deletions: 1 }],
        commits: [{ message: "PTAI-1846: clarify wording" }],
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
    ...overrides,
  };
}

function reportGithub() {
  return {
    async listCheckRuns() {
      return { complete: true, check_runs: [] };
    },
    async listRunsForHead(sha) {
      return {
        complete: true,
        runs: [{
          id: 555,
          path: ".github/workflows/mary-pre-check.yml",
          event: "pull_request_target",
          head_sha: sha,
          check_suite_id: "1",
        }],
      };
    },
    async listJobs(runId) {
      return { complete: true, jobs: [{ id: 8, html_url: `https://github.com/Workiva/agent-skills/actions/runs/${runId}/job/8` }] };
    },
    async createCheckRun() {},
  };
}

function report(input) {
  return buildReport(
    { mode: "enforce", runId: "555", eventName: "pull_request_target", callMary: false, ...input },
    { github: reportGithub(), sleep: async () => {}, relistMs: 0, writeStdout() {} },
  );
}

async function runCollect(eventName, payload, extra = {}, gh = collectGithub()) {
  return evaluateCollect(
    {
      eventName,
      repository: extra.repository ?? REPO,
      payload,
      sha: extra.sha ?? HEAD,
      runId: "99",
      mode: Object.hasOwn(extra, "mode") ? extra.mode : "shadow",
    },
    { github: gh, sleep: async () => {}, debounceMs: 0, now: () => new Date("2026-12-12T00:00:00Z") },
  );
}

describe("credential scan rule ids and entry reporting", () => {
  const fakeHome = "/home/runner-secret-user";
  const dummySecrets = ["ci-job-artifactory-token-999999"];
  const dummySecretCtx = { values: dummySecrets, hasArtifactoryPass: true, hasUserconfigAuth: true };
  const cases = [
    {
      rule: "npm_auth_line",
      entry: "node_modules/pkg/.pnpmrc",
      content: "//registry.example/:_authToken=SECRET_TOKEN_VALUE_98765",
      secret: "SECRET_TOKEN_VALUE_98765",
    },
    {
      rule: "artifactory",
      entry: "node_modules/pkg/.pnpmrc",
      content: "ARTIFACTORY_PRO_PASS=SUPER_SECRET_PASS_43210",
      secret: "SUPER_SECRET_PASS_43210",
    },
    {
      rule: "home_path",
      entry: "node_modules/pkg/meta.json",
      content: `{"cache":"${fakeHome}/.cache/private-key-55555"}`,
      secret: "private-key-55555",
    },
    {
      rule: "npmrc_entry",
      entry: "node_modules/pkg/.npmrc",
      content: "registry=https://internal.invalid/secret-body-77777",
      secret: "secret-body-77777",
    },
  ];

  for (const tc of cases) {
    it(`reports rule=${tc.rule} and entry name without leaking matched content`, () => {
      const archive = packFiles([{ name: tc.entry, data: Buffer.from(tc.content) }]);
      const finding = scanTarArchive(archive, fakeHome, dummySecretCtx);
      assert.deepEqual(finding, {
        code: "tar_credentials",
        rule: tc.rule,
        entry: tc.entry,
      });

      const formatted = formatScanFinding(finding);
      assert.equal(formatted, `tar_credentials rule=${tc.rule} entry=${tc.entry}`);
      assert.equal(formatted.includes(tc.secret), false);
      assert.equal(formatted.includes(tc.content), false);
      assert.equal(formatted.includes(fakeHome), false);

      const dir = tempDir();
      const tarPath = path.join(dir, `${tc.rule}.tar`);
      const npmrcPath = path.join(dir, "user-npmrc");
      fs.writeFileSync(tarPath, archive);
      fs.writeFileSync(npmrcPath, "//example.invalid/:_authToken=ci-userconfig-token-888888\n");
      const run = spawnSync(process.execPath, [VERIFY_TARBALLS_PATH, "--scan-tar", tarPath], {
        env: { ...process.env, HOME: fakeHome, ARTIFACTORY_PRO_PASS: dummySecrets[0], NPM_CONFIG_USERCONFIG: npmrcPath },
        encoding: "utf8",
      });
      assert.equal(run.status, 1);
      assert.equal(run.stderr.trim(), `tar_credentials rule=${tc.rule} entry=${tc.entry}`);
      assert.equal(run.stderr.includes(tc.secret), false);
      assert.equal(run.stderr.includes(tc.content), false);
      assert.equal(run.stderr.includes(fakeHome), false);
      assert.equal(run.stdout, "");
    });
  }

  it("sanitizes %, CR, LF, ::, and %0A and caps long entry names", () => {
    const dirty = "node_modules/a%0Ab\r\n::error::injected";
    const sanitized = sanitizeEntryName(dirty);
    assert.equal(sanitized, "node_modules/a%250Ab%0D%0A:\u200b:error:\u200b:injected");
    assert.equal(sanitized.includes("\r"), false);
    assert.equal(sanitized.includes("\n"), false);
    assert.equal(sanitized.includes("::"), false);
    assert.equal(sanitized.includes("%0A") && !sanitized.includes("%250A"), false);

    const longName = `node_modules/${"a".repeat(300)}`;
    const capped = sanitizeEntryName(longName);
    assert.equal(capped.length, 203);
    assert.ok(capped.endsWith("..."));
  });

  it("credential scan escapes injected newlines, :: and %0A in tar entry names without leaking content", () => {
    const evilEntry = "node_modules/x%0Ay\n::error::pwn/.npmrc";
    const secret = "TOP_SECRET_NPMRC_BODY_9999";
    const archive = packFiles([{ name: evilEntry, data: Buffer.from(secret) }]);
    const dir = tempDir();
    const tarPath = path.join(dir, "evil.tar");
    const npmrcPath = path.join(dir, "user-npmrc");
    fs.writeFileSync(tarPath, archive);
    fs.writeFileSync(npmrcPath, "//example.invalid/:_authToken=ci-userconfig-token-888888\n");
    const run = spawnSync(process.execPath, [VERIFY_TARBALLS_PATH, "--scan-tar", tarPath], {
      env: { ...process.env, HOME: fakeHome, ARTIFACTORY_PRO_PASS: dummySecrets[0], NPM_CONFIG_USERCONFIG: npmrcPath },
      encoding: "utf8",
    });
    assert.equal(run.status, 1);
    const line = run.stderr.trimEnd();
    assert.equal(line.includes("\n"), false);
    assert.equal(line.includes("\r"), false);
    assert.equal(line.includes("::"), false);
    assert.ok(line.startsWith("tar_credentials rule=npmrc_entry entry="));
    assert.ok(line.includes("%250A"));
    assert.equal(line.includes(secret), false);
  });
});

describe("post-SHA collect failures carry headSha", () => {
  const prCases = [
    {
      name: "base_not_master",
      expectedReason: "base_not_master",
      payload: { pull_request: pull({ base: { ref: "develop", sha: BASE } }) },
    },
    {
      name: "unknown_mode",
      expectedReason: "unknown_mode",
      payload: { pull_request: pull() },
      extra: { mode: "bogus" },
    },
    {
      name: "api_error on listPullFiles",
      expectedReason: "api_error",
      payload: { pull_request: pull() },
      gh: collectGithub({
        async listPullFiles() {
          throw new Error("boom");
        },
      }),
    },
    {
      name: "incomplete_diff (truncated files)",
      expectedReason: "incomplete_diff",
      payload: { pull_request: pull() },
      gh: collectGithub({
        async listPullFiles() {
          return { complete: false, files: [] };
        },
      }),
    },
    {
      name: "incomplete_diff (additions without patch)",
      expectedReason: "incomplete_diff",
      payload: { pull_request: pull() },
      gh: collectGithub({
        async listPullFiles() {
          return { complete: true, files: [{ filename: "README.md", additions: 3, deletions: 0 }] };
        },
      }),
    },
    {
      name: "gate_files",
      expectedReason: "gate_files",
      payload: { pull_request: pull() },
      gh: collectGithub({
        async listPullFiles() {
          return { complete: true, files: [{ filename: ".github/workflows/ci.yml", patch: "@@ -1 +1 @@", additions: 1, deletions: 1 }] };
        },
      }),
    },
    {
      name: "tripwire",
      expectedReason: "tripwire",
      payload: { pull_request: pull({ body: "<!-- hidden -->" }) },
    },
    {
      name: "api_error on getPull",
      expectedReason: "api_error",
      payload: { pull_request: pull() },
      gh: collectGithub({
        async getPull() {
          throw new Error("network");
        },
      }),
    },
    {
      name: "superseded",
      expectedReason: "superseded",
      payload: { pull_request: pull() },
      gh: collectGithub({
        async getPull() {
          return { state: "open", headSha: "d".repeat(40), baseRef: "master" };
        },
      }),
    },
    {
      name: "cap_reached",
      expectedReason: "cap_reached",
      payload: { pull_request: pull() },
      gh: collectGithub({
        async listWorkflowRuns() {
          return {
            complete: true,
            runs: Array.from({ length: 6 }, (_, i) => ({
              id: String(i + 1),
              event: "workflow_dispatch",
              display_title: `Mary worker pr=7 head=${HEAD} entry=${i + 100}`,
            })),
          };
        },
        async listJobs() {
          return { complete: true, jobs: [{ name: "ask", status: "completed", conclusion: "success" }] };
        },
      }),
    },
    {
      name: "cap_unreadable",
      expectedReason: "cap_unreadable",
      payload: { pull_request: pull() },
      gh: collectGithub({
        async listWorkflowRuns() {
          return { complete: false, runs: [] };
        },
      }),
    },
  ];

  for (const tc of prCases) {
    const tone = tc.expectedReason === "gate_files" ? "skipped (fail-closed if report runs)" : "red";
    it(`PR ${tc.name} returns headSha and the review is ${tone} (${tc.expectedReason})`, async () => {
      const result = await runCollect("pull_request_target", tc.payload, tc.extra ?? {}, tc.gh ?? collectGithub());
      assert.equal(result.callMary, false);
      assert.equal(result.reason, tc.expectedReason);
      assert.equal(result.headSha, HEAD);

      const rep = await report({ reason: result.reason, headSha: result.headSha });
      if (tc.expectedReason === "gate_files") {
        assert.equal(rep.exitCode, 1);
        assert.equal(rep.green, false);
        assert.equal(rep.summary, DEFERRED);
      } else {
        assert.equal(rep.exitCode, 1);
        assert.equal(rep.green, false);
        assert.ok(rep.summary.startsWith(`Red (${tc.expectedReason})`));
        assert.match(rep.summary, /Max severity: not determined/);
      }
    });
  }

  const pushCases = [
    {
      name: "push_missing_before",
      expectedReason: "push_missing_before",
      payload: { ref: "refs/heads/master", before: "", after: HEAD },
    },
    {
      name: "invalid_sha (bad before)",
      expectedReason: "invalid_sha",
      payload: { ref: "refs/heads/master", before: "not-a-sha", after: HEAD },
    },
    {
      name: "push_zero_before",
      expectedReason: "push_zero_before",
      payload: { ref: "refs/heads/master", before: ZERO, after: HEAD },
    },
    {
      name: "push_forced",
      expectedReason: "push_forced",
      payload: { ref: "refs/heads/master", before: BASE, after: HEAD, forced: true },
    },
    {
      name: "incomplete_diff",
      expectedReason: "incomplete_diff",
      payload: { ref: "refs/heads/master", before: BASE, after: HEAD, forced: false },
      gh: collectGithub({
        async compare() {
          return { status: "ahead", complete: true, files: [{ filename: "README.md", additions: 2, deletions: 0 }], commits: [] };
        },
      }),
    },
    {
      name: "push_non_ancestor",
      expectedReason: "push_non_ancestor",
      payload: { ref: "refs/heads/master", before: BASE, after: HEAD, forced: false },
      gh: collectGithub({
        async compare() {
          return { status: "diverged", complete: true, files: [], commits: [] };
        },
      }),
    },
    {
      name: "tripwire",
      expectedReason: "tripwire",
      payload: { ref: "refs/heads/master", before: BASE, after: HEAD, forced: false },
      gh: collectGithub({
        async compare() {
          return { status: "ahead", complete: true, files: [{ filename: "README.md", patch: "<!-- hi -->", additions: 1, deletions: 0 }], commits: [] };
        },
      }),
    },
    {
      name: "superseded",
      expectedReason: "superseded",
      payload: { ref: "refs/heads/master", before: BASE, after: HEAD, forced: false },
      gh: collectGithub({
        async getRef() {
          return { sha: "e".repeat(40) };
        },
      }),
    },
  ];

  for (const tc of pushCases) {
    it(`push ${tc.name} returns headSha and the review is red (${tc.expectedReason})`, async () => {
      const result = await runCollect("push", tc.payload, {}, tc.gh ?? collectGithub());
      assert.equal(result.callMary, false);
      assert.equal(result.reason, tc.expectedReason);
      assert.equal(result.headSha, HEAD);

      const rep = await report({ reason: result.reason, headSha: result.headSha, runId: "556", eventName: "push" });
      assert.equal(rep.exitCode, 1);
      assert.ok(rep.summary.startsWith(`Red (${tc.expectedReason})`));
    });
  }
});

describe("regression guards for eligible PRs", () => {
  it("README +1/-1 non-draft PR gives ready", async () => {
    const result = await runCollect("pull_request_target", { action: "opened", pull_request: pull() });
    assert.equal(result.callMary, true);
    assert.equal(result.reason, "ready");
    assert.equal(result.headSha, HEAD);
  });

  it("two skill .md files give ready", async () => {
    const gh = collectGithub({
      async listPullFiles() {
        return {
          complete: true,
          files: [
            { filename: "skills/engineering/operations/workiva-pt-taxonomy/SKILL.md", patch: "@@ -1 +1 @@\n-a\n+b", additions: 1, deletions: 1 },
            { filename: "skills/devex/local-development/general-skill-creator/SKILL.md", patch: "@@ -1 +1 @@\n-c\n+d", additions: 1, deletions: 1 },
          ],
        };
      },
    });
    const result = await runCollect("pull_request_target", { action: "opened", pull_request: pull() }, {}, gh);
    assert.equal(result.callMary, true);
    assert.equal(result.reason, "ready");
  });

  it("ready_for_review on a former draft with no gate files gives ready", async () => {
    const result = await runCollect("pull_request_target", {
      action: "ready_for_review",
      pull_request: pull({ draft: false }),
    });
    assert.equal(result.callMary, true);
    assert.equal(result.reason, "ready");
  });
});

describe("tripwire escaping and rule/file-only reporting", () => {
  it("escapes injected newlines, :: and %0A in tripwire filenames and never leaks matched text", async () => {
    const secretPayload = "<!-- SECRET_INJECTION_BODY_12345 -->";
    const evilFile = "skills/a%0Ab\n::warning::spoof/SKILL.md";
    const gh = collectGithub({
      async listPullFiles() {
        return {
          complete: true,
          files: [{ filename: evilFile, patch: `+${secretPayload}`, additions: 1, deletions: 0 }],
        };
      },
    });
    const result = await runCollect("pull_request_target", { pull_request: pull() }, {}, gh);
    assert.equal(result.callMary, false);
    assert.equal(result.reason, "tripwire");
    assert.equal(result.headSha, HEAD);
    assert.equal(result.collectNotes.length, 1);
    const note = result.collectNotes[0];
    assert.ok(note.startsWith("tripwire rule=html_comment file="));
    assert.equal(note.includes("\n"), false);
    assert.equal(note.includes("\r"), false);
    assert.equal(note.includes("::"), false);
    assert.ok(note.includes("%250A"));
    assert.equal(note.includes("SECRET_INJECTION_BODY_12345"), false);

    const rep = await report({
      reason: result.reason,
      headSha: result.headSha,
      runId: "700",
      collectNotes: result.collectNotes,
    });
    const summary = rep.summary;
    assert.equal(rep.exitCode, 1);
    assert.equal(summary.includes("::"), false);
    assert.equal(summary.includes("SECRET_INJECTION_BODY_12345"), false);
    assert.ok(summary.includes("tripwire rule=html\\_comment"));
  });
});

describe("CODEOWNERS and nested-manifest gating", () => {
  it("CODEOWNERS-only PR with a new skill .py gives ready_gate_files", async () => {
    const gh = collectGithub({
      async listPullFiles() {
        return {
          complete: true,
          files: [
            {
              filename: ".github/CODEOWNERS",
              patch: "@@ -1,1 +1,2 @@\n /.github/ @Workiva/ai-enablement\n+/skills/new-skill/ @Workiva/team-a",
              additions: 1,
              deletions: 0,
            },
            { filename: "skills/new-skill/helper.py", patch: "+print('ok')", additions: 1, deletions: 0 },
          ],
        };
      },
    });
    const result = await runCollect("pull_request_target", { pull_request: pull() }, {}, gh);
    assert.equal(result.callMary, true);
    assert.equal(result.reason, "ready_gate_files");
    assert.deepEqual(result.collectNotes, []);
    const rep = await report({
      reason: result.reason,
      headSha: result.headSha,
      callMary: true,
      gateFilesChanged: true,
      worker: { runUrl: "https://github.com/Workiva/agent-skills/actions/runs/9002", verify: "success", install: "success", ask: "success", reason: "" },
      verdict: { outcome: "pass", reason: "pass", status: "complete", head_sha: HEAD, max_severity: "none", findings: [], withheld: false },
    });
    assert.equal(rep.green, true);
    assert.equal(rep.exitCode, 0);
  });

  it("CODEOWNERS plus .github/workflows/x.yml calls Mary and records the ownership cut", async () => {
    const gh = collectGithub({
      async listPullFiles() {
        return {
          complete: true,
          files: [
            { filename: ".github/CODEOWNERS", patch: "-/.github/ @Workiva/ai-enablement", additions: 0, deletions: 1 },
            { filename: ".github/workflows/x.yml", patch: "+name: x", additions: 1, deletions: 0 },
          ],
        };
      },
    });
    const result = await runCollect("pull_request_target", { pull_request: pull() }, {}, gh);
    assert.equal(result.callMary, true);
    assert.equal(result.reason, "ready_gate_files");
    assert.equal(result.headSha, HEAD);
    assert.deepEqual(result.collectNotes, ["CODEOWNERS ownership reduced: /.github/"]);
  });

  for (const nonHonored of [".GitHub/codeowners", "src/CODEOWNERS"]) {
    it(`${nonHonored} is treated as a non-gate file`, async () => {
      const gh = collectGithub({
        async listPullFiles() {
          return {
            complete: true,
            files: [{ filename: nonHonored, patch: "+* @someone", additions: 1, deletions: 0 }],
          };
        },
      });
      const result = await runCollect("pull_request_target", { pull_request: pull() }, {}, gh);
      assert.equal(result.callMary, true);
      assert.equal(result.reason, "ready");
    });
  }

  it("CODEOWNERS deleted, narrowed, and broadened-with-fewer-owners lines emit deterministic labels in check output", async () => {
    const patch = [
      "@@ -1,4 +1,3 @@",
      "-/.github/ @Workiva/ai-enablement",
      "-/skills/a/ @Workiva/team-1 @Workiva/team-2",
      "+/skills/a/ @Workiva/team-1",
      "-/skills/eng/sub/ @Workiva/team-1 @Workiva/team-2",
      "+/skills/eng/ @Workiva/team-1",
    ].join("\n");
    const gh = collectGithub({
      async listPullFiles() {
        return {
          complete: true,
          files: [{ filename: "CODEOWNERS", patch, additions: 2, deletions: 3 }],
        };
      },
    });
    const result = await runCollect("pull_request_target", { pull_request: pull() }, {}, gh);
    assert.equal(result.callMary, true);
    assert.equal(result.reason, "ready_gate_files");
    assert.deepEqual(result.collectNotes, [
      "CODEOWNERS ownership reduced: /.github/",
      "CODEOWNERS ownership reduced: /skills/a/",
      "CODEOWNERS ownership reduced: /skills/eng/",
    ]);

    const rep = await report({
      reason: result.reason,
      headSha: result.headSha,
      runId: "701",
      callMary: true,
      gateFilesChanged: true,
      collectNotes: result.collectNotes,
      worker: { runUrl: "https://github.com/Workiva/agent-skills/actions/runs/9001", verify: "success", install: "success", ask: "success", reason: "" },
      verdict: { outcome: "pass", reason: "pass", status: "complete", head_sha: HEAD, max_severity: "none", findings: [], withheld: false },
    });
    const summary = rep.summary;
    assert.equal(rep.green, true);
    assert.ok(summary.includes("Gate files changed. Mary was still called."));
    assert.ok(summary.includes("CODEOWNERS ownership reduced:"));
    assert.ok(summary.includes("/\\.github/"));
    assert.ok(summary.includes("/skills/a/"));
    assert.ok(summary.includes("/skills/eng/"));
  });

  it("skills/x/evals/files/repo/package.json is not a gate file", async () => {
    const gh = collectGithub({
      async listPullFiles() {
        return {
          complete: true,
          files: [{ filename: "skills/x/evals/files/repo/package.json", patch: "+{}", additions: 1, deletions: 0 }],
        };
      },
    });
    const result = await runCollect("pull_request_target", { pull_request: pull() }, {}, gh);
    assert.equal(result.callMary, true);
    assert.equal(result.reason, "ready");
  });

  for (const allowed of [".github/merge-gate/evaluate.mjs", "foo/../.github/merge-gate/evaluate.mjs"]) {
    it(`${allowed} is outside the gate-file set`, async () => {
      const gh = collectGithub({
        async listPullFiles() {
          return {
            complete: true,
            files: [{ filename: allowed, patch: "+x", additions: 1, deletions: 0 }],
          };
        },
      });
      const result = await runCollect("pull_request_target", { pull_request: pull() }, {}, gh);
      assert.equal(result.callMary, true);
      assert.equal(result.reason, "ready");
    });
  }

  for (const gated of [
    "package.json",
    ".github/mary-pre-check/package.json",
    "pnpm-workspace.yaml",
    ".github/mary-pre-check/pnpm-workspace.yaml",
    "skills/x/pnpm-lock.yaml",
    "skills/x/.npmrc",
    "skills/x/.pnpmfile.cjs",
    "skills/x/pubspec.yaml",
    "skills/x/pubspec.lock",
  ]) {
    it(`${gated} stays a gate file`, async () => {
      const gh = collectGithub({
        async listPullFiles() {
          return {
            complete: true,
            files: [{ filename: gated, patch: "+x", additions: 1, deletions: 0 }],
          };
        },
      });
      const result = await runCollect("pull_request_target", { pull_request: pull() }, {}, gh);
      assert.equal(result.callMary, false);
      assert.equal(result.reason, "gate_files");
      assert.equal(result.headSha, HEAD);
      const rep = await report({ reason: result.reason, headSha: result.headSha });
      assert.equal(rep.exitCode, 1);
      assert.equal(rep.summary, DEFERRED);
    });
  }
});
